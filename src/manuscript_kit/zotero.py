"""Full 7-stage config-driven Zotero pipeline: add, export, sync, extract, attach, push, tag-sources."""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import random
import re
import time
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import requests

from manuscript_kit.config import ManuscriptConfig
from manuscript_kit.extract import extract_pdf_text

PRESIGNED_URL_RE = re.compile(
    r"(https?://[^\s\"']+\?[^\s\"']*(?:X-Amz-Signature|Signature|AWSAccessKeyId)=[^\s\"']+)",
    re.I,
)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>()\[\]{},;]+", re.I)
STORED_FILE_MODES = ("imported_file", "imported_url")
SUPPLEMENT_EXTS = frozenset({".pdf", ".docx", ".xlsx", ".xls", ".csv", ".txt"})
MIN_TITLE_MATCH_CHARS = 30

CITATION_KEY_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "some",
        "from",
        "on",
        "in",
        "to",
        "of",
        "do",
        "with",
        "der",
        "die",
        "das",
        "ein",
        "eine",
        "fur",
        "und",
        "or",
        "and",
        "as",
        "at",
        "but",
        "by",
        "for",
        "if",
        "nor",
        "so",
        "yet",
    }
)

DEFAULT_LEDGER_SOURCE_TAGS: dict[str, str] = {
    "pack.json": "cited:pack",
    "note": "cited:curation",
    "strchive": "cited:strchive",
}


# ---------------------------------------------------------------------------
# Environment, Retry & Redaction Helpers
# ---------------------------------------------------------------------------


def redact_presigned_urls(text: str) -> str:
    """Redact AWS/S3 presigned URLs before logging."""
    return PRESIGNED_URL_RE.sub("<REDACTED_PRESIGNED_URL>", text)


def load_dotenv_file(env_path: Path) -> dict[str, str]:
    """Zero-dependency .env parser (never overrides already-set os.environ keys)."""
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip("\"'")
    return values


def resolve_zotero_credentials(cfg: ManuscriptConfig) -> tuple[str, str, str]:
    """Return (library_id, library_type, api_key) from os.environ -> .env -> manuscript-kit.toml."""
    file_env = load_dotenv_file(cfg.root / ".env")
    merged = {**file_env, **os.environ}
    api_key = merged.get("ZOTERO_API_KEY", "").strip()
    lib_id = merged.get("ZOTERO_LIBRARY_ID", "").strip() or cfg.zotero.library_id
    lib_type = merged.get("ZOTERO_LIBRARY_TYPE", "").strip() or cfg.zotero.library_type
    if not api_key or not lib_id:
        raise RuntimeError(
            "Set ZOTERO_API_KEY and ZOTERO_LIBRARY_ID in environment/.env "
            "(or zotero.library_id in manuscript-kit.toml)."
        )
    return lib_id, lib_type, api_key


def make_zotero_client(cfg: ManuscriptConfig) -> Any:
    """Instantiate a Pyzotero client from config + .env."""
    try:
        from pyzotero import zotero  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Install optional extra `manuscript-kit[zotero]` (pyzotero, bibtexparser) for Zotero API access."
        ) from exc
    lib_id, lib_type, api_key = resolve_zotero_credentials(cfg)
    return zotero.Zotero(lib_id, lib_type, api_key)


def fetch_with_retry(
    fn: Callable[..., Any],
    *args: Any,
    max_retries: int = 3,
    base_delay: float = 1.0,
    **kwargs: Any,
) -> Any:
    """Execute a Zotero API call with exponential backoff and presigned-URL error redaction."""
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(base_delay * (2**attempt) + random.uniform(0.0, 0.5))
    if last_exc is not None:
        raise RuntimeError(redact_presigned_urls(str(last_exc))) from last_exc
    raise RuntimeError("Zotero API request failed after retries")


# ---------------------------------------------------------------------------
# Normalization & Metadata Resolvers (`mskit zotero add`)
# ---------------------------------------------------------------------------


def normalize_doi(doi: str) -> str:
    cleaned = doi.strip()
    cleaned = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", cleaned, flags=re.I)
    cleaned = re.sub(r"^doi:\s*", "", cleaned, flags=re.I)
    return cleaned.strip()


def normalize_arxiv_to_doi(arxiv_id: str) -> str:
    clean = re.sub(r"^arXiv:\s*", "", arxiv_id.strip(), flags=re.I)
    clean = re.sub(r"v\d+$", "", clean)
    return f"10.48550/arXiv.{clean}"


def _key_part(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_text.lower())


def normalise_text_words(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text.lower()))


def crossref_to_zotero_item(record: dict[str, Any]) -> dict[str, Any]:
    """Map a Crossref JSON message into a Zotero item dict (preferring published-print year)."""
    rtype = str(record.get("type", "journal-article"))
    item_type = "preprint" if rtype == "posted-content" else "journalArticle"
    creators = []
    for author in record.get("author") or []:
        if author.get("family"):
            creators.append(
                {
                    "creatorType": "author",
                    "firstName": author.get("given", ""),
                    "lastName": author.get("family", ""),
                }
            )
        elif author.get("name"):
            creators.append({"creatorType": "author", "name": author["name"]})

    year = ""
    for k in ("published-print", "published-online", "issued"):
        parts = (record.get(k) or {}).get("date-parts") or [[]]
        if parts and parts[0] and parts[0][0]:
            year = str(parts[0][0])
            break

    return {
        "itemType": item_type,
        "title": (record.get("title") or [""])[0],
        "creators": creators,
        "publicationTitle": (record.get("container-title") or [""])[0],
        "volume": str(record.get("volume", "")),
        "issue": str(record.get("issue", "")),
        "pages": str(record.get("page", "")),
        "date": year,
        "DOI": normalize_doi(str(record.get("DOI", ""))),
        "url": str(record.get("URL", "")),
        "tags": [],
    }


def fetch_doi_metadata(doi: str, timeout: int = 20) -> dict[str, Any]:
    """Resolve DOI via Crossref, falling back to DataCite (arXiv/Zenodo)."""
    clean_doi = normalize_doi(doi)
    resp = requests.get(f"https://api.crossref.org/works/{clean_doi}", timeout=timeout)
    if resp.status_code == 200:
        return crossref_to_zotero_item(resp.json()["message"])
    dc = requests.get(f"https://api.datacite.org/dois/{clean_doi}", timeout=timeout)
    dc.raise_for_status()
    attrs = dc.json()["data"]["attributes"]
    creators = [
        {
            "creatorType": "author",
            "firstName": c.get("givenName", ""),
            "lastName": c.get("familyName", c.get("name", "")),
        }
        for c in attrs.get("creators", [])
    ]
    return {
        "itemType": "preprint" if "arxiv" in clean_doi.lower() else "journalArticle",
        "title": (attrs.get("titles") or [{}])[0].get("title", ""),
        "creators": creators,
        "publicationTitle": attrs.get("publisher", ""),
        "date": str(attrs.get("publicationYear", "")),
        "DOI": clean_doi,
        "url": attrs.get("url", f"https://doi.org/{clean_doi}"),
        "tags": [],
    }


def fetch_pmid_metadata(pmid: str, timeout: int = 20) -> dict[str, Any]:
    """Resolve PMID via NCBI E-utilities esummary (handles GeneReviews bookSection chapters)."""
    clean_pmid = re.sub(r"\D", "", pmid)
    url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={clean_pmid}&retmode=json"
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    rec = resp.json()["result"][clean_pmid]
    doi = ""
    for aid in rec.get("articleids", []):
        if aid.get("idtype") == "doi":
            doi = normalize_doi(str(aid.get("value", "")))
    if doi:
        item = fetch_doi_metadata(doi, timeout=timeout)
        item["extra"] = f"PMID: {clean_pmid}"
        return item

    is_chapter = rec.get("doctype") == "chapter"
    creators = []
    for a in rec.get("authors", []):
        name = str(a.get("name", ""))
        parts = name.rsplit(" ", 1)
        creators.append(
            {
                "creatorType": "author",
                "lastName": parts[0],
                "firstName": parts[1] if len(parts) > 1 else "",
            }
        )
    return {
        "itemType": "bookSection" if is_chapter else "journalArticle",
        "title": str(rec.get("title", "")).rstrip("."),
        "creators": creators,
        "publicationTitle": str(rec.get("fulljournalname") or rec.get("source") or ""),
        "date": str(rec.get("pubdate", ""))[:4],
        "extra": f"PMID: {clean_pmid}",
        "tags": [],
    }


def _index_existing_items(zot: Any) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_doi: dict[str, dict[str, Any]] = {}
    by_pmid: dict[str, dict[str, Any]] = {}
    for item in fetch_with_retry(lambda: zot.everything(zot.top())):
        data = item.get("data", {})
        if data.get("DOI"):
            by_doi[normalize_doi(str(data["DOI"])).lower()] = data
        m = re.search(r"PMID:\s*(\d+)", str(data.get("extra", "")))
        if m:
            by_pmid[m.group(1)] = data
    return by_doi, by_pmid


def _resolve_collection_key(zot: Any, collection_name: str) -> str | None:
    if not collection_name:
        return None
    target = collection_name.strip().lower()
    for col in fetch_with_retry(lambda: zot.everything(zot.collections())):
        data = col.get("data", {})
        if str(data.get("name", "")).strip().lower() == target:
            return str(col["key"])
    raise ValueError(f"Zotero collection not found: {collection_name!r}")


@dataclass(frozen=True)
class AddResult:
    identifier: str
    status: str  # "created" | "would_create" | "duplicate_skipped" | "duplicate_tagged"
    title: str
    item: dict[str, Any]


def add_items_to_zotero(
    cfg: ManuscriptConfig,
    *,
    dois: list[str] | None = None,
    arxivs: list[str] | None = None,
    pmids: list[str] | None = None,
    tags: list[str] | None = None,
    collection: str = "",
    tag_existing: bool = False,
    dry_run: bool = True,
    zot: Any | None = None,
) -> list[AddResult]:
    """Resolve DOIs/arXivs/PMIDs, deduplicate against Zotero, optionally tag existing items, and create new items."""
    resolved_jobs: list[tuple[str, dict[str, Any]]] = []
    for d in dois or []:
        resolved_jobs.append((d, fetch_doi_metadata(d)))
    for ax in arxivs or []:
        ax_doi = normalize_arxiv_to_doi(ax)
        resolved_jobs.append((f"arXiv:{ax}", fetch_doi_metadata(ax_doi)))
    for pm in pmids or []:
        resolved_jobs.append((f"PMID:{pm}", fetch_pmid_metadata(pm)))

    if not resolved_jobs:
        raise ValueError("Provide at least one --doi, --arxiv, or --pmid")

    want_tags = list(dict.fromkeys(tags or []))
    client = zot
    by_doi: dict[str, dict[str, Any]] = {}
    by_pmid: dict[str, dict[str, Any]] = {}
    col_key: str | None = None

    if client is None and not dry_run:
        client = make_zotero_client(cfg)
    if client is not None:
        by_doi, by_pmid = _index_existing_items(client)
        col_key = _resolve_collection_key(client, collection) if collection else None

    results: list[AddResult] = []
    for ident, item in resolved_jobs:
        if want_tags:
            item["tags"] = [{"tag": t} for t in want_tags]
        if col_key:
            item["collections"] = [col_key]

        doi_l = normalize_doi(str(item.get("DOI", ""))).lower()
        pmid_m = re.search(r"PMID:\s*(\d+)", str(item.get("extra", "")))
        pmid_s = pmid_m.group(1) if pmid_m else ""
        existing = (by_doi.get(doi_l) if doi_l else None) or (
            by_pmid.get(pmid_s) if pmid_s else None
        )

        if existing is not None:
            if tag_existing and want_tags:
                have = {t.get("tag", "") for t in existing.get("tags", [])}
                missing = [t for t in want_tags if t not in have]
                if missing and not dry_run and client is not None:
                    existing["tags"] = existing.get("tags", []) + [{"tag": t} for t in missing]
                    fetch_with_retry(client.update_item, existing)
                results.append(
                    AddResult(ident, "duplicate_tagged", str(existing.get("title", "")), existing)
                )
            else:
                results.append(
                    AddResult(ident, "duplicate_skipped", str(existing.get("title", "")), existing)
                )
            continue

        if dry_run:
            results.append(AddResult(ident, "would_create", str(item.get("title", "")), item))
        else:
            assert client is not None
            fetch_with_retry(client.create_items, [item])
            if doi_l:
                by_doi[doi_l] = item
            if pmid_s:
                by_pmid[pmid_s] = item
            results.append(AddResult(ident, "created", str(item.get("title", "")), item))

    return results


# ---------------------------------------------------------------------------
# BibTeX Export (`mskit zotero export`)
# ---------------------------------------------------------------------------


def default_citation_key(data: dict[str, Any]) -> str:
    """Deterministic Zotero-style `author_firstword_year` key with stopword & Unicode handling."""
    creators = [c for c in data.get("creators", []) if c.get("creatorType") in ("author", "editor")]
    creators = creators or data.get("creators", [])
    name = (
        _key_part(str(creators[0].get("lastName") or creators[0].get("name", "")))
        if creators
        else ""
    )
    word = ""
    title_norm = re.sub(r"[\u2010\u2011\u2012\u2013]", "-", str(data.get("title", "")))
    for token in title_norm.split():
        if not _key_part(token) or _key_part(token) in CITATION_KEY_STOPWORDS:
            continue
        candidate = "-".join(
            "" if _key_part(part) in CITATION_KEY_STOPWORDS else _key_part(part)
            for part in token.split("-")
        ).strip("-")
        if candidate:
            word = candidate
            break
    year_m = re.search(r"\d{4}", str(data.get("date") or ""))
    return f"{name}_{word}_{year_m.group(0) if year_m else ''}"


def apply_bibtex_overrides(
    entries: list[dict[str, Any]],
    *,
    key_overrides: dict[str, str] | None = None,
    field_overrides: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Normalize Unicode hyphens, apply key/field overrides, and ensure unique BibTeX IDs."""
    k_ovr = key_overrides or {}
    f_ovr = field_overrides or {}
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for entry in entries:
        norm = {k: v.replace("\u2010", "-") if isinstance(v, str) else v for k, v in entry.items()}
        eid = str(norm.get("ID", ""))
        if eid in k_ovr:
            eid = k_ovr[eid]
            norm["ID"] = eid
        if eid in f_ovr:
            norm.update(f_ovr[eid])
        if eid in seen_ids:
            # Deterministic suffix if two distinct papers share author_word_year
            suffix = ord("a")
            while f"{eid}{chr(suffix)}" in seen_ids:
                suffix += 1
            eid = f"{eid}{chr(suffix)}"
            norm["ID"] = eid
        seen_ids.add(eid)
        out.append(norm)
    return out


def _format_bibtex_entry(entry: dict[str, Any]) -> str:
    etype = entry.get("ENTRYTYPE", "article")
    eid = entry.get("ID", "unknown")
    lines = [f"@{etype}{{{eid},"]
    for k, v in entry.items():
        if k in ("ENTRYTYPE", "ID") or v in ("", None):
            continue
        lines.append(f"  {k} = {{{v}}},")
    lines.append("}")
    return "\n".join(lines)


def export_bibtex_from_zotero(
    cfg: ManuscriptConfig,
    *,
    zot: Any | None = None,
) -> tuple[int, Path]:
    """Export Zotero group library to BibTeX with stable keys, PMID/PMCID injection, and configured overrides."""
    client = zot or make_zotero_client(cfg)
    all_entries: list[dict[str, Any]] = []

    bib_db = fetch_with_retry(lambda: client.top(limit=100, format="bibtex"))
    all_entries.extend(bib_db.entries)
    while (getattr(client, "links", None) or {}).get("next"):
        bib_db = fetch_with_retry(lambda: client.follow())
        if bib_db and bib_db.entries:
            all_entries.extend(bib_db.entries)

    items = [it["data"] for it in fetch_with_retry(lambda: client.everything(client.top()))]
    by_doi = {normalize_doi(str(d["DOI"])).lower(): d for d in items if d.get("DOI")}
    by_url = {str(d["url"]).lower(): d for d in items if d.get("url")}
    by_title = {_key_part(str(d["title"])): d for d in items if _key_part(str(d.get("title", "")))}

    key_map: dict[str, str] = {}
    for entry in all_entries:
        doi_l = normalize_doi(str(entry.get("doi", ""))).lower()
        data = (
            (by_doi.get(doi_l) if doi_l else None)
            or by_url.get(str(entry.get("url", "")).lower())
            or by_title.get(
                _key_part(str(entry.get("title", "")).replace("{", "").replace("}", ""))
            )
            or {}
        )
        if data:
            for field in ("pmid", "pmcid"):
                val = data.get(field.upper())
                if not val and data.get("extra"):
                    m = re.search(rf"{field.upper()}:\s*([A-Za-z0-9]+)", str(data["extra"]))
                    val = m.group(1) if m else None
                if val and field not in entry:
                    entry[field] = str(val)
            entry["ID"] = default_citation_key(data)
            if data.get("key"):
                key_map[f"zotero:{data['key']}"] = entry["ID"]

    # Merge optional persistent citation-keys.json overrides
    ck_path = cfg.resolve(cfg.zotero.citation_keys_file)
    merged_key_overrides = dict(cfg.zotero.citation_key_overrides)
    if ck_path.exists():
        loaded = json.loads(ck_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("overrides"), dict):
            merged_key_overrides.update({str(k): str(v) for k, v in loaded["overrides"].items()})

    final_entries = apply_bibtex_overrides(
        all_entries,
        key_overrides=merged_key_overrides,
        field_overrides=cfg.zotero.field_overrides,
    )
    out_bib = cfg.resolve(cfg.zotero.bib_path)
    out_bib.parent.mkdir(parents=True, exist_ok=True)
    header = "% AUTO-GENERATED by `mskit zotero export` — NEVER hand-edit.\n\n"
    out_bib.write_text(
        header + "\n\n".join(_format_bibtex_entry(e) for e in final_entries) + "\n",
        encoding="utf-8",
    )
    return len(final_entries), out_bib


# ---------------------------------------------------------------------------
# Sync Metadata & PDFs (`mskit zotero sync`)
# ---------------------------------------------------------------------------


def order_for_citation_keys(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort oldest-added first so author+year collision suffixes stay stable across edits."""
    return sorted(
        items, key=lambda it: (str(it.get("data", {}).get("dateAdded", "")), str(it.get("key", "")))
    )


def generate_sync_citation_key(item: dict[str, Any], used_keys: set[str]) -> str:
    data = item.get("data", {})
    creators = data.get("creators", [])
    if creators:
        first = creators[0]
        last = str(
            first.get("lastName")
            or (str(first.get("name", "")).split()[-1] if first.get("name") else "unknown")
        )
    else:
        last = "unknown"
    ym = re.search(r"\b(19|20)\d{2}\b", str(data.get("date", "")))
    year = ym.group(0) if ym else "nodate"
    base = re.sub(r"[^a-z0-9]", "", _key_part(last)) + year
    if base not in used_keys:
        used_keys.add(base)
        return base
    for code in range(ord("a"), ord("z") + 1):
        cand = f"{base}{chr(code)}"
        if cand not in used_keys:
            used_keys.add(cand)
            return cand
    cand = f"{base}_{len(used_keys)}"
    used_keys.add(cand)
    return cand


def split_attachments(
    children: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Oldest stored PDF is the article; all other stored files are supplements."""
    files = sorted(
        (c["data"] for c in children if c.get("data", {}).get("linkMode") in STORED_FILE_MODES),
        key=lambda d: str(d.get("dateAdded", "")),
    )
    main = next((d for d in files if d.get("contentType") == "application/pdf"), None)
    return main, [d for d in files if d is not main]


@dataclass
class SyncStats:
    references_saved: int = 0
    pdfs_downloaded: int = 0
    supplements_downloaded: int = 0
    skipped: int = 0
    warnings: list[str] | None = None


def sync_zotero_library(
    cfg: ManuscriptConfig,
    *,
    download_pdfs: bool = True,
    zot: Any | None = None,
) -> SyncStats:
    """Download top-level Zotero reference JSONs and PDF/supplement attachments into gitignored caches."""
    client = zot or make_zotero_client(cfg)
    refs_dir = cfg.resolve(cfg.zotero.references_dir)
    pdf_dir = cfg.resolve(cfg.zotero.pdf_cache_dir)
    refs_dir.mkdir(parents=True, exist_ok=True)
    pdf_dir.mkdir(parents=True, exist_ok=True)

    items = order_for_citation_keys(fetch_with_retry(lambda: client.everything(client.top())))
    used_keys: set[str] = set()
    stats = SyncStats(warnings=[])

    for item in items:
        data = item.get("data", {})
        if data.get("itemType") in ("attachment", "note", "annotation"):
            stats.skipped += 1
            continue
        ckey = generate_sync_citation_key(item, used_keys)
        (refs_dir / f"{ckey}.json").write_text(
            json.dumps(item, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        stats.references_saved += 1

        if not download_pdfs:
            continue

        item_key = str(data.get("key") or item.get("key") or "")
        try:
            children = fetch_with_retry(client.children, item_key)
            main, supps = split_attachments(children)
            if main is not None:
                target_pdf = pdf_dir / f"{ckey}.pdf"
                if not target_pdf.exists():
                    raw = fetch_with_retry(client.file, main["key"])
                    target_pdf.write_bytes(raw)
                stats.pdfs_downloaded += 1
            for s in supps:
                sname = Path(str(s.get("filename") or s["key"])).name
                starget = pdf_dir / "supplements" / ckey / sname
                starget.parent.mkdir(parents=True, exist_ok=True)
                if not starget.exists():
                    raw_s = fetch_with_retry(client.file, s["key"])
                    starget.write_bytes(raw_s)
                stats.supplements_downloaded += 1
        except Exception as exc:
            assert stats.warnings is not None
            stats.warnings.append(f"{ckey}: {redact_presigned_urls(str(exc))}")

    return stats


# ---------------------------------------------------------------------------
# Attach Local PDFs & Supplements (`mskit zotero attach`)
# ---------------------------------------------------------------------------


def candidate_dois(file_name: str, text: str) -> list[str]:
    stem = unquote(Path(file_name).stem)
    found = [stem] if stem.lower().startswith("10.") else []
    found += [m.group(0) for m in DOI_RE.finditer(text)]
    return list(dict.fromkeys(d.rstrip(".").lower() for d in found))


def match_pdf_to_item(
    file_name: str,
    text: str,
    by_doi: dict[str, str],
    titles: dict[str, str],
) -> tuple[str | None, str]:
    """Match a local PDF to a Zotero item key by DOI, underscore-DOI, DOI suffix, or page-1 title."""
    stem = unquote(Path(file_name).stem).lower()
    for doi in candidate_dois(file_name, text):
        if doi in by_doi:
            return by_doi[doi], f"doi {doi}"
    squashed = re.sub(r"[^a-z0-9]", "", stem)
    for doi, key in by_doi.items():
        if len(stem) >= 6 and doi.endswith("/" + stem):
            return key, f"doi suffix {doi}"
        if stem.startswith("10.") and squashed == re.sub(r"[^a-z0-9]", "", doi):
            return key, f"doi (filename) {doi}"
    page = normalise_text_words(text)
    hits = [k for k, t in titles.items() if len(t) >= MIN_TITLE_MATCH_CHARS and t in page]
    if len(hits) == 1:
        return hits[0], "title"
    return None, "ambiguous title" if hits else "no match"


def supplement_target(file_name: str, by_doi: dict[str, str]) -> tuple[str | None, str]:
    """Resolve `<doi, / as _>__<label>.<ext>` to (item_key, attachment_title)."""
    doi_part, sep, label = Path(file_name).stem.partition("__")
    if not sep or not label or Path(file_name).suffix.lower() not in SUPPLEMENT_EXTS:
        return None, ""
    title = (
        "Published version" if label == "published" else f"Supplement: {label.replace('_', ' ')}"
    )
    squashed = re.sub(r"[^a-z0-9]", "", doi_part.lower())
    hits = [k for d, k in by_doi.items() if re.sub(r"[^a-z0-9]", "", d) == squashed]
    return (hits[0] if len(hits) == 1 else None), title


def attach_local_files(
    cfg: ManuscriptConfig,
    folder: Path,
    *,
    since: dt.datetime | None = None,
    supplement: bool = False,
    dry_run: bool = True,
    zot: Any | None = None,
) -> list[tuple[str, str, str, str]]:
    """Match and upload local PDFs or `<doi>__<label>` supplements to Zotero items."""
    client = zot or make_zotero_client(cfg)
    by_doi: dict[str, str] = {}
    titles: dict[str, str] = {}
    has_pdf: set[str] = set()
    for item in fetch_with_retry(lambda: client.everything(client.items())):
        data = item.get("data", {})
        itype = data.get("itemType")
        if itype == "attachment":
            if data.get("contentType") == "application/pdf" and data.get("parentItem"):
                has_pdf.add(str(data["parentItem"]))
            continue
        if itype == "note":
            continue
        if data.get("DOI"):
            by_doi[normalize_doi(str(data["DOI"])).lower()] = str(item["key"])
        titles[str(item["key"])] = normalise_text_words(str(data.get("title", "")))

    pattern = "*__*" if supplement else "*.pdf"
    files = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime)
    if since is not None:
        files = [p for p in files if dt.datetime.fromtimestamp(p.stat().st_mtime) >= since]

    rows: list[tuple[str, str, str, str]] = []
    for path in files:
        if supplement:
            key, title = supplement_target(path.name, by_doi)
            if key is None:
                status = "no match"
            elif dry_run:
                status = "would attach"
            else:
                fetch_with_retry(client.attachment_both, [(title, str(path))], parentid=key)
                status = "attached"
            rows.append((status, key or "-", title, path.name))
        else:
            txt = ""
            try:
                txt = str(extract_pdf_text(path).get("text", ""))[:8000]
            except Exception:
                txt = ""
            key, how = match_pdf_to_item(path.name, txt, by_doi, titles)
            if key is None:
                status = how
            elif key in has_pdf:
                status = "item already has a PDF"
            elif dry_run:
                status = "would attach"
            else:
                fetch_with_retry(client.attachment_simple, [str(path)], parentid=key)
                has_pdf.add(key)
                status = "attached"
            rows.append((status, key or "-", how, path.name))
    return rows


# ---------------------------------------------------------------------------
# Push Structured Summaries as Child Notes (`mskit zotero push`)
# ---------------------------------------------------------------------------


def escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def build_summary_html_note(summary: dict[str, Any], manuscript_name: str = "manuscript") -> str:
    """Convert a structured literature summary JSON into clean Zotero-safe HTML."""
    parts = [
        f"<p><strong>Paper Type:</strong> {escape_html(str(summary.get('paper_type', 'unknown')))}</p>"
    ]
    if summary.get("key_findings"):
        parts.append("<h2>Key Findings</h2><ul>")
        parts.extend(f"<li>{escape_html(str(f))}</li>" for f in summary["key_findings"])
        parts.append("</ul>")
    if summary.get("methods_summary"):
        parts.append(f"<h2>Methods</h2><p>{escape_html(str(summary['methods_summary']))}</p>")
    rel = summary.get("relevance_to_manuscript") or {}
    if isinstance(rel, dict) and rel:
        parts.append(f"<h2>Relevance to {escape_html(manuscript_name)}</h2>")
        if "score" in rel:
            parts.append(f"<p><strong>Score:</strong> {escape_html(str(rel['score']))}/5</p>")
        if rel.get("rationale"):
            parts.append(f"<p><strong>Rationale:</strong> {escape_html(str(rel['rationale']))}</p>")
        if rel.get("manuscript_use"):
            parts.append(f"<p><strong>Use:</strong> {escape_html(str(rel['manuscript_use']))}</p>")
    quotes = summary.get("quotable_statements") or []
    if quotes:
        parts.append("<h2>Quotable Statements</h2>")
        for q in quotes:
            qt = q.get("quote", "") if isinstance(q, dict) else str(q)
            ctx = q.get("context", "") if isinstance(q, dict) else ""
            parts.append(f'<p><em>"{escape_html(str(qt))}"</em></p>')
            if ctx:
                parts.append(f"<p>Context: {escape_html(str(ctx))}</p>")
    if summary.get("limitations"):
        parts.append("<h2>Limitations</h2><ul>")
        parts.extend(f"<li>{escape_html(str(lim))}</li>" for lim in summary["limitations"])
        parts.append("</ul>")
    return "\n".join(parts)


@dataclass
class PushStats:
    pushed: int = 0
    skipped: int = 0
    failed: int = 0


def push_summaries_to_zotero(
    cfg: ManuscriptConfig,
    *,
    dry_run: bool = True,
    zot: Any | None = None,
) -> PushStats:
    """Push validated data/summaries/*.json back to Zotero as idempotent child notes."""
    sum_dir = cfg.resolve(cfg.zotero.summaries_dir)
    refs_dir = cfg.resolve(cfg.zotero.references_dir)
    stats = PushStats()
    if not sum_dir.exists():
        return stats

    summary_files = [f for f in sorted(sum_dir.glob("*.json")) if not f.name.startswith("_")]
    if not summary_files:
        return stats

    client = zot or (None if dry_run else make_zotero_client(cfg))
    month_tag = dt.datetime.now(dt.UTC).strftime("summarized-%Y-%m")

    for sf in summary_files:
        ckey = sf.stem
        summary = json.loads(sf.read_text(encoding="utf-8"))
        ref_path = refs_dir / f"{ckey}.json"
        if not ref_path.exists():
            stats.skipped += 1
            continue
        item_key = str(json.loads(ref_path.read_text(encoding="utf-8")).get("key", ""))
        # Guard against shifted collision keys attaching a summary to the wrong paper
        if not item_key or summary.get("item_key", item_key) != item_key:
            stats.skipped += 1
            continue

        if dry_run:
            stats.pushed += 1
            continue

        assert client is not None
        for child in fetch_with_retry(client.children, item_key):
            if child.get("data", {}).get("itemType") != "note":
                continue
            tag_names = [t.get("tag", "") for t in child["data"].get("tags", [])]
            if any(t.startswith("summarized-") for t in tag_names):
                fetch_with_retry(client.delete_item, child)

        note = client.item_template("note")
        note["note"] = build_summary_html_note(summary, manuscript_name=cfg.name)
        note["tags"] = [{"tag": month_tag}, {"tag": f"summary:{ckey}"}]
        resp = fetch_with_retry(client.create_items, [note], parentid=item_key)
        if resp.get("success"):
            stats.pushed += 1
        else:
            stats.failed += 1
    return stats


# ---------------------------------------------------------------------------
# Bulk Source Tagging from Ledger TSV (`mskit zotero tag-sources`)
# ---------------------------------------------------------------------------


def compute_ledger_tags(
    rows: list[dict[str, str]],
    *,
    source_tag_map: dict[str, str] | None = None,
) -> dict[str, set[str]]:
    """Map ledger `doi:<d>` / `pmid:<p>` keys to tags (adds `strchive-only` if STRchive is sole source)."""
    tag_map = source_tag_map or DEFAULT_LEDGER_SOURCE_TAGS
    sources: dict[str, set[str]] = defaultdict(set)
    explicit_tags: dict[str, set[str]] = defaultdict(set)

    for row in rows:
        if str(row.get("status", "")).startswith("unresolved"):
            continue
        doi = normalize_doi(str(row.get("doi", ""))).lower()
        pmid = str(row.get("pmid", "")).strip()
        if not doi and not pmid:
            continue
        lkey = f"doi:{doi}" if doi else f"pmid:{pmid}"
        for src in str(row.get("source", "")).split(";"):
            s = src.strip()
            if s:
                sources[lkey].add(s)
        for tg in str(row.get("tags", "")).split(";"):
            t = tg.strip()
            if t:
                explicit_tags[lkey].add(t)

    result: dict[str, set[str]] = {}
    for lkey in set(sources) | set(explicit_tags):
        found = sources.get(lkey, set())
        named = {tag_map[s] for s in found if s in tag_map} | explicit_tags.get(lkey, set())
        if found == {"strchive"}:
            named.add("strchive-only")
        if named:
            result[lkey] = named
    return result


def tag_zotero_from_ledger(
    cfg: ManuscriptConfig,
    *,
    ledger_path: Path | None = None,
    dry_run: bool = True,
    zot: Any | None = None,
) -> tuple[int, int]:
    """Idempotently add source tags from a TSV literature ledger to matching Zotero items."""
    lpath = ledger_path or cfg.resolve(cfg.zotero.ledger_tsv)
    if not lpath.exists():
        raise FileNotFoundError(f"Literature ledger TSV not found: {lpath}")
    with lpath.open(encoding="utf-8", newline="") as fh:
        wanted = compute_ledger_tags(list(csv.DictReader(fh, delimiter="\t")))

    client = zot or make_zotero_client(cfg)
    changed = 0
    untagged = 0
    for item in fetch_with_retry(lambda: client.everything(client.top())):
        data = item.get("data", {})
        keys: list[str] = []
        if data.get("DOI"):
            keys.append(f"doi:{normalize_doi(str(data['DOI'])).lower()}")
        pm = re.search(r"PMID:\s*(\d+)", str(data.get("extra", "")))
        if pm:
            keys.append(f"pmid:{pm.group(1)}")

        add_tags: set[str] = set().union(*(wanted.get(k, set()) for k in keys)) if keys else set()
        if not add_tags:
            untagged += 1
            continue
        have = {str(t.get("tag", "")) for t in data.get("tags", [])}
        if add_tags <= have:
            continue
        changed += 1
        if not dry_run:
            data["tags"] = data.get("tags", []) + [{"tag": t} for t in sorted(add_tags - have)]
            fetch_with_retry(client.update_item, data)
    return changed, untagged
