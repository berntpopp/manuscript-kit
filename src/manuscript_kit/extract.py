"""PDF and supplementary file full-text extractor with SHA-256 incremental caching (`mskit zotero extract`)."""

from __future__ import annotations

import hashlib
import json
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from manuscript_kit.config import ManuscriptConfig

GOOD_QUALITY_THRESHOLD = 100  # minimum average chars/page for "good" quality
SUPP_TEXT_EXTS = frozenset({".pdf", ".xlsx", ".xlsm", ".docx", ".csv", ".tsv", ".txt", ".md"})
MAX_ZIP_MEMBER_BYTES = 200 * 1024 * 1024  # 200 MB zip-bomb guard
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


@dataclass
class ExtractionStats:
    total: int = 0
    good: int = 0
    poor: int = 0
    failed_no_text: int = 0
    errors: int = 0
    skipped: int = 0
    supplements_extracted: int = 0


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_pdf_text(pdf_path: Path) -> dict[str, Any]:
    """Extract text and quality metrics from a PDF using PyMuPDF (`pymupdf` / `fitz`)."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Install optional extra `manuscript-kit[pdf]` (pymupdf) to extract PDFs."
        ) from exc

    try:
        doc = fitz.open(pdf_path)
        text_parts: list[str] = []
        empty_pages = 0
        for page in doc:
            page_text = str(page.get_text())
            text_parts.append(page_text)
            if not page_text.strip():
                empty_pages += 1
        page_count = int(doc.page_count)
        doc.close()

        full_text = "\n\f".join(text_parts)
        char_count = len(full_text)
        if page_count == 0:
            quality = "error"
        elif empty_pages == page_count:
            quality = "failed_no_text"
        elif char_count < page_count * GOOD_QUALITY_THRESHOLD:
            quality = "poor"
        else:
            quality = "good"

        return {
            "page_count": page_count,
            "extraction_quality": quality,
            "char_count": char_count,
            "text": full_text,
            "error": None,
        }
    except Exception as exc:
        return {
            "page_count": 0,
            "extraction_quality": "error",
            "char_count": 0,
            "text": "",
            "error": str(exc),
        }


def extract_docx_plain_text(docx_path: Path) -> str:
    """Zero-dependency OOXML plain-text extractor for supplementary .docx files (paragraphs + tables)."""
    with zipfile.ZipFile(docx_path, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    w = f"{{{W_NS}}}"
    lines: list[str] = []
    body = root.find(f"{w}body")
    if body is None:
        return ""
    for child in body:
        if child.tag == f"{w}p":
            txt = "".join(t.text or "" for t in child.iter(f"{w}t")).strip()
            if txt:
                lines.append(txt)
        elif child.tag == f"{w}tbl":
            for tr in child.findall(f".//{w}tr"):
                cells = [
                    "".join(t.text or "" for t in tc.iter(f"{w}t")).strip()
                    for tc in tr.findall(f"{w}tc")
                ]
                if any(cells):
                    lines.append("\t".join(cells))
    return "\n".join(lines)


def extract_supplement_file_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return str(extract_pdf_text(path)["text"])
    if suffix == ".docx":
        return extract_docx_plain_text(path)
    if suffix in (".xlsx", ".xlsm"):
        import importlib

        try:
            openpyxl = importlib.import_module("openpyxl")
        except ImportError as exc:
            raise RuntimeError("Install `openpyxl` to extract .xlsx/.xlsm supplements.") from exc
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        lines: list[str] = []
        for ws in wb.worksheets:
            lines.append(f"## Sheet: {ws.title}")
            for row in ws.iter_rows(values_only=True):
                if any(c is not None for c in row):
                    lines.append("\t".join("" if c is None else str(c) for c in row))
        wb.close()
        return "\n".join(lines)
    return path.read_text(encoding="utf-8", errors="replace")


def _supplement_entry(name: str, path: Path, data: bytes) -> dict[str, Any]:
    try:
        text, error = extract_supplement_file_text(path), None
    except Exception as exc:
        text, error = "", str(exc)
    return {
        "name": name,
        "sha256": sha256_bytes(data),
        "char_count": len(text),
        "text": text,
        "error": error,
    }


def extract_supplements_dir(
    pdf_cache_dir: Path,
    fulltext_dir: Path,
    *,
    force: bool = False,
) -> int:
    """Extract supplementary files under <pdf_cache_dir>/supplements/<key>/ into JSON (with zip-bomb & dedup guards)."""
    supp_in = pdf_cache_dir / "supplements"
    supp_out = fulltext_dir / "supplements"
    if not supp_in.exists():
        return 0
    supp_out.mkdir(parents=True, exist_ok=True)
    done = 0

    for folder in sorted(p for p in supp_in.iterdir() if p.is_dir()):
        key = folder.name
        main_pdf = pdf_cache_dir / f"{key}.pdf"
        seen = {sha256_bytes(main_pdf.read_bytes())} if main_pdf.exists() else set()
        sources = sorted(f for f in folder.iterdir() if f.is_file())
        if not sources:
            continue
        out_path = supp_out / f"{key}.json"
        fingerprint = sha256_bytes(b"".join(sha256_bytes(f.read_bytes()).encode() for f in sources))
        if (
            not force
            and out_path.exists()
            and json.loads(out_path.read_text(encoding="utf-8")).get("fingerprint") == fingerprint
        ):
            done += 1
            continue

        entries: list[dict[str, Any]] = []
        with tempfile.TemporaryDirectory() as tmp:
            for src in sources:
                data = src.read_bytes()
                if src.suffix.lower() == ".zip":
                    with zipfile.ZipFile(src, "r") as zf:
                        for member in zf.infolist():
                            mname = Path(member.filename).name
                            if (
                                member.is_dir()
                                or mname.startswith(".")
                                or Path(mname).suffix.lower() not in SUPP_TEXT_EXTS
                                or member.file_size > MAX_ZIP_MEMBER_BYTES
                            ):
                                continue
                            inner = zf.read(member)
                            digest = sha256_bytes(inner)
                            if digest in seen:
                                continue
                            seen.add(digest)
                            target = Path(tmp) / mname
                            target.write_bytes(inner)
                            entries.append(_supplement_entry(f"{src.name}/{mname}", target, inner))
                    continue

                if src.suffix.lower() not in SUPP_TEXT_EXTS:
                    continue
                digest = sha256_bytes(data)
                if digest in seen:
                    continue
                seen.add(digest)
                entries.append(_supplement_entry(src.name, src, data))

        out_path.write_text(
            json.dumps(
                {
                    "citation_key": key,
                    "fingerprint": fingerprint,
                    "extracted_at": datetime.now(UTC).isoformat(),
                    "files": entries,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        done += 1
    return done


def extract_fulltexts(cfg: ManuscriptConfig, *, force: bool = False) -> ExtractionStats:
    """Extract all cached article PDFs + supplements into data/fulltext/<citation_key>.json."""
    pdf_dir = cfg.resolve(cfg.zotero.pdf_cache_dir)
    out_dir = cfg.resolve(cfg.zotero.fulltext_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = ExtractionStats()

    if pdf_dir.exists():
        log_entries: list[dict[str, Any]] = []
        for pdf_path in sorted(pdf_dir.glob("*.pdf")):
            stats.total += 1
            citation_key = pdf_path.stem
            out_path = out_dir / f"{citation_key}.json"
            digest = sha256_bytes(pdf_path.read_bytes())

            if not force and out_path.exists():
                existing = json.loads(out_path.read_text(encoding="utf-8"))
                if existing.get("source_sha256") == digest:
                    stats.skipped += 1
                    continue

            extracted = extract_pdf_text(pdf_path)
            record = {
                "citation_key": citation_key,
                "source_pdf": pdf_path.name,
                "page_count": extracted["page_count"],
                "extraction_quality": extracted["extraction_quality"],
                "char_count": extracted["char_count"],
                "text": extracted["text"],
                "error": extracted["error"],
                "extracted_at": datetime.now(UTC).isoformat(),
                "source_sha256": digest,
            }
            out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

            q = extracted["extraction_quality"]
            if q == "good":
                stats.good += 1
            elif q == "poor":
                stats.poor += 1
            elif q == "failed_no_text":
                stats.failed_no_text += 1
            else:
                stats.errors += 1
            log_entries.append({k: v for k, v in record.items() if k != "text"})

        (out_dir / "extraction_log.json").write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(UTC).isoformat(),
                    "stats": asdict(stats),
                    "entries": log_entries,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    stats.supplements_extracted = extract_supplements_dir(pdf_dir, out_dir, force=force)
    return stats
