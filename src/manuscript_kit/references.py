"""Zero-LLM citation & retraction auditor (Crossref + DataCite + Retraction Watch) + verbatim summary validator."""

from __future__ import annotations

import difflib
import json
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from manuscript_kit.config import ManuscriptConfig

BIB_ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,(.*?)\n\}", re.S)
BIB_FIELD_RE = re.compile(r"\b(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", re.S)
CITE_KEY_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_:.-]+[A-Za-z0-9_])")


@dataclass(frozen=True)
class ReferenceProblem:
    key: str
    kind: str  # "missing_in_bib" | "retracted" | "doi_404" | "title_mismatch" | "year_mismatch" | "author_mismatch" | "quote_unverified"
    detail: str


def normalize_text(text: str) -> str:
    # Normalize Unicode ligatures (fi/fl/ff) and strip soft hyphens + real HTML/XML tags
    # (e.g. <i>MUC1</i>), never scientific inequalities like `< 0.05 ... > 10`.
    nfkc = unicodedata.normalize("NFKC", text or "").replace("\u00ad", "")
    cleaned = re.sub(r"</?[A-Za-z][^>]*>|[{}\\]", "", nfkc)
    return re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()


def _pdf_normalized_variants(raw_text: str) -> tuple[str, str, str]:
    """Return progressively PDF-artifact-cleaned normalizations of extracted fulltext."""
    base = normalize_text(raw_text)
    dehyph_raw = re.sub(
        r"([A-Za-z])[\u2010\u2011\u2012\u2013\u2014\-]\s*\n\s*([A-Za-z])",
        r"\1\2",
        raw_text.replace("\u00ad", ""),
    )
    dehyph = normalize_text(dehyph_raw)
    # Strip standalone margin line numbers from proof/preprint PDFs and superscript refs right after punctuation.
    cleaned_proof = re.sub(r"(?m)^\s*\d{1,4}\s+", " ", dehyph_raw)
    cleaned_proof = re.sub(r"(?m)\s+\d{1,4}\s*$", " ", cleaned_proof)
    cleaned_proof = re.sub(r"([,.;)])\d{1,3}(?:[,–\-]\d{1,3})*(?=\s)", r"\1", cleaned_proof)
    return base, dehyph, normalize_text(cleaned_proof)


def parse_bibtex_entries(bib_text: str) -> list[dict[str, str]]:
    """Zero-dependency BibTeX parser sufficient for key/DOI/title/year/author auditing."""
    entries: list[dict[str, str]] = []
    for m in BIB_ENTRY_RE.finditer(bib_text):
        entry: dict[str, str] = {"ENTRYTYPE": m.group(1).lower(), "ID": m.group(2).strip()}
        body = m.group(3)
        for fm in BIB_FIELD_RE.finditer(body):
            val = (
                fm.group(2)
                if fm.group(2) is not None
                else (fm.group(3) if fm.group(3) is not None else (fm.group(4) or ""))
            )
            entry[fm.group(1).lower()] = re.sub(r"\s+", " ", val).strip()
        entries.append(entry)
    return entries


def extract_cited_keys(qmd_files: list[Path]) -> set[str]:
    keys: set[str] = set()
    for p in qmd_files:
        text = p.read_text(encoding="utf-8", errors="ignore")
        for m in CITE_KEY_RE.finditer(text):
            k = m.group(1)
            if not k.startswith(
                (
                    "fig-",
                    "tbl-",
                    "sec-",
                    "eq-",
                    "lst-",
                    "alg-",
                    "app-",
                    "supfig-",
                    "suptbl-",
                    "supalg-",
                    "supsec-",
                )
            ):
                keys.add(k)
    return keys


def fetch_crossref(doi: str, timeout: int = 20) -> dict[str, Any] | None:
    url = f"https://api.crossref.org/works/{doi}"
    for attempt in range(3):
        try:
            resp = requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": "manuscript-kit/0.1 (mailto:bernt.popp.md@gmail.com)"},
            )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            msg = resp.json().get("message")
            return msg if isinstance(msg, dict) else None
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))
    return None


def is_retracted_crossref(record: dict[str, Any]) -> str | None:
    """Detect Crossref / Retraction Watch retraction notices via updated-by / relation metadata."""
    for upd in record.get("updated-by", []) or []:
        if isinstance(upd, dict):
            utype = str(upd.get("type", "")).lower()
            label = str(upd.get("label", "")).lower()
            if "retract" in utype or "retract" in label:
                return f"Retracted via Crossref updated-by ({upd.get('DOI', 'unknown')})"
    for rel_key, rel_items in (record.get("relation") or {}).items():
        if "retract" in str(rel_key).lower() and rel_items:
            return f"Retracted via Crossref relation '{rel_key}'"
    title = " ".join(record.get("title") or []).lower()
    if title.startswith("retracted:") or title.startswith("retraction:"):
        return "Title marked RETRACTED in Crossref"
    return None


def audit_references(
    cfg: ManuscriptConfig,
    *,
    online: bool = False,
    year_slack: int = 1,
    min_title_sim: float = 0.88,
) -> tuple[int, int, list[ReferenceProblem]]:
    """Verify every cited @key exists in bibliography and optionally cross-check DOIs & retractions via Crossref."""
    bib_path = cfg.resolve(cfg.zotero.bib_path)
    if not bib_path.exists():
        return (
            0,
            0,
            [
                ReferenceProblem(
                    "*", "missing_in_bib", f"Bibliography not found: {cfg.zotero.bib_path}"
                )
            ],
        )

    entries = parse_bibtex_entries(bib_path.read_text(encoding="utf-8", errors="ignore"))
    by_key = {e["ID"]: e for e in entries}
    cited = extract_cited_keys(cfg.qmd_files)
    problems: list[ReferenceProblem] = []

    for k in sorted(cited):
        if k not in by_key:
            problems.append(
                ReferenceProblem(
                    k, "missing_in_bib", f"Cited @{k} missing from {cfg.zotero.bib_path}"
                )
            )

    if online:
        for entry in entries:
            key = entry["ID"]
            doi = entry.get("doi", "").strip()
            if not doi:
                continue
            record = fetch_crossref(doi)
            if record is None:
                resp = requests.head(f"https://doi.org/{doi}", timeout=15, allow_redirects=True)
                if not resp.ok:
                    problems.append(
                        ReferenceProblem(key, "doi_404", f"DOI does not resolve: {doi}")
                    )
                continue

            retract_msg = is_retracted_crossref(record)
            if retract_msg:
                problems.append(ReferenceProblem(key, "retracted", retract_msg))

            cr_title = (record.get("title") or [""])[0]
            if cr_title and entry.get("title"):
                sim = difflib.SequenceMatcher(
                    None, normalize_text(entry["title"]), normalize_text(cr_title)
                ).ratio()
                if sim < min_title_sim:
                    problems.append(
                        ReferenceProblem(
                            key,
                            "title_mismatch",
                            f"similarity={sim:.2f} vs Crossref '{cr_title[:60]}'",
                        )
                    )

            # ±1 year Epub/print slack (HALLMARK false-positive reduction)
            years: set[int] = set()
            for field in ("issued", "published", "published-print", "published-online"):
                parts = (record.get(field) or {}).get("date-parts") or [[]]
                if parts and parts[0] and isinstance(parts[0][0], int):
                    years.add(parts[0][0])
            bib_year_m = re.search(r"\b(19|20)\d{2}\b", entry.get("year", ""))
            if years and bib_year_m:
                bib_y = int(bib_year_m.group(0))
                if not any(abs(bib_y - y) <= year_slack for y in years):
                    problems.append(
                        ReferenceProblem(
                            key, "year_mismatch", f"bib={bib_y} vs Crossref={sorted(years)}"
                        )
                    )

            cr_authors = record.get("author") or []
            if cr_authors and entry.get("author"):
                cr_first = normalize_text(str(cr_authors[0].get("family", "")))
                bib_first = normalize_text(entry["author"].split(" and ")[0].split(",")[0])
                if (
                    cr_first
                    and bib_first
                    and cr_first not in bib_first
                    and bib_first not in cr_first
                ):
                    problems.append(
                        ReferenceProblem(
                            key, "author_mismatch", f"bib='{bib_first}' vs Crossref='{cr_first}'"
                        )
                    )

    return len(entries), len(cited & set(by_key)), problems


def _load_fulltext_corpus(ft_dir: Path, stem: str, key: str) -> tuple[str, str] | None:
    """Read extracted fulltext from either Zotero JSON (`data/fulltext/<key>.json`) or plain `.txt`."""
    candidates = [
        ft_dir / f"{stem}.json",
        ft_dir / f"{key}.json",
        ft_dir / f"{stem}.txt",
        ft_dir / f"{key}.txt",
    ]
    for path in candidates:
        if not path.exists():
            continue
        if path.suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            parts = [str(payload.get("text", ""))]
            supp = ft_dir / "supplements" / f"{path.stem}.json"
            if supp.exists():
                spayload = json.loads(supp.read_text(encoding="utf-8"))
                for fentry in spayload.get("files", []):
                    if isinstance(fentry, dict):
                        parts.append(str(fentry.get("text", "")))
            return path.name, "\n".join(parts)
        return path.name, path.read_text(encoding="utf-8", errors="ignore")
    return None


def validate_literature_summaries(cfg: ManuscriptConfig) -> tuple[int, list[ReferenceProblem]]:
    """Deterministically verify that every quotable_statement in data/summaries/*.json appears verbatim in extracted fulltext."""
    sum_dir = cfg.resolve(cfg.zotero.summaries_dir)
    ft_dir = cfg.resolve(cfg.zotero.fulltext_dir)
    if not sum_dir.exists():
        return 0, []

    checked = 0
    problems: list[ReferenceProblem] = []
    for sp in sorted(sum_dir.glob("*.json")):
        if sp.name.startswith("_"):
            continue
        data = json.loads(sp.read_text(encoding="utf-8"))
        key = str(data.get("citation_key") or sp.stem)
        quotes = data.get("quotable_statements") or data.get("quotes") or []
        if not quotes:
            continue
        loaded = _load_fulltext_corpus(ft_dir, sp.stem, key)
        if loaded is None:
            continue
        src_name, raw_text = loaded
        ft_ws = " ".join(unicodedata.normalize("NFKC", raw_text).split())
        ft_variants = _pdf_normalized_variants(raw_text)
        for q in quotes:
            text = q.get("quote", "") if isinstance(q, dict) else str(q)
            q_ws = " ".join(unicodedata.normalize("NFKC", text).split())
            q_norm = normalize_text(text)
            if len(q_norm) < 12:
                continue
            checked += 1
            if q_ws not in ft_ws and not any(q_norm in v for v in ft_variants):
                problems.append(
                    ReferenceProblem(
                        key,
                        "quote_unverified",
                        f"Quote not found verbatim in {src_name}: '{text[:70]}...'",
                    )
                )
    return checked, problems
