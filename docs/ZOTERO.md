# Zotero 7-Stage Literature Pipeline (`mskit zotero`)

`manuscript-kit` replaces the 60+ copy-pasted Zotero scripts across your manuscript fleet (`zotero_add.py`, `bibtex_export.py`, `zotero_sync.py`, `zotero_extract.py`, `zotero_attach.py`, `zotero_push.py`, `zotero_tag_sources.py`) with one config-driven CLI backed by `manuscript-kit.toml` and `.env`.

## Configuration (`manuscript-kit.toml` + `.env`)

```toml
[zotero]
library_id = "1234567"
library_type = "group"
bib_path = "bibliography/references.bib"
references_dir = "data/references"
summaries_dir = "data/summaries"
fulltext_dir = "data/fulltext"
pdf_cache_dir = "data/.pdf_cache"
citation_keys_file = "bibliography/citation-keys.json"
ledger_tsv = "docs/literature_ledger.tsv"

[zotero.citation_key_overrides]
# Pin any key that would otherwise drift when Zotero regenerates keys:
# "smith_old_2022" = "smith2022cohort"

[zotero.field_overrides.husson_exploratory_2017]
# Repair publisher-export metadata defects cleanly without hand-editing .bib:
# edition = "2nd"
```

Put your API key in gitignored `.env` (`ZOTERO_API_KEY=...`; never commit `.env`).

## The 7 Stages

| Stage | Command | What It Does |
| :---: | :--- | :--- |
| **1** | `mskit zotero add --doi "..." --arxiv ... --pmid ... --tag ... [--tag-existing] [--collection "..."] [--dry-run]` | Resolves DOIs via Crossref → DataCite, arXiv IDs via `10.48550/arXiv.*`, PMIDs via NCBI `esummary` (incl. GeneReviews `bookSection`). Deduplicates by DOI and PMID; safely handles parenthetical DOIs like `10.1016/S2589-7500(24)00124-9`. |
| **2** | `mskit zotero attach --dir ~/Downloads [--since ISO] [--supplement] [--dry-run]` | Matches local PDFs to Zotero items by DOI (URL-decoded filename, squashed underscore DOI `10.1111_j.x_92_y`, DOI suffix, or first-2-page PDF text) or page-1 title; `--supplement` uploads `<doi>__<label>.<ext>` files. |
| **3** | `mskit zotero export` | Exports BibTeX from Zotero with deterministic `author_firstword_year` keys (stopwords + Unicode NFKD + internal hyphens), injects `pmid`/`pmcid`, normalizes `\u2010`, and applies `citation_key_overrides` + `field_overrides`. |
| **4** | `mskit zotero sync [--no-pdfs]` | Downloads top-level item JSONs (`data/references/<key>.json`, ordered oldest-added first so collision suffixes never shift) and PDF + supplement attachments (`data/.pdf_cache/`) with presigned S3 URL redaction in logs. |
| **5** | `mskit zotero extract [--force]` | Extracts full text from cached PDFs (PyMuPDF + quality grading) and supplements (PDF, OOXML DOCX, XLSX, CSV/TSV/TXT, and ZIP with 200 MB zip-bomb & SHA-256 dedup guards) into `data/fulltext/` with SHA-256 incremental caching. |
| **6** | `mskit refs validate-summaries` & `mskit zotero push [--dry-run]` | Deterministically verifies every `quotable_statement` in `data/summaries/*.json` appears verbatim in `data/fulltext/<key>.json` (+ supplements), then pushes summaries back to Zotero as idempotent HTML child notes (with `item_key` mismatch guard). |
| **7** | `mskit zotero tag-sources [--ledger path] [--dry-run]` | Idempotently tags Zotero items from a TSV provenance ledger (`doi`, `pmid`, `source`, `tags`, `status`) — e.g. `cited:pack`, `cited:curation`, `cited:strchive`, `strchive-only`. |

## Installation Extras

```bash
uv pip install "manuscript-kit[zotero,pdf]"   # or manuscript-kit[all]
```
