# Architecture: Manuscript-as-Verified-Software

`manuscript-kit` implements a deterministic four-layer publishing architecture refined across 17 bioinformatics and clinical genomics manuscripts.

## Core Design Invariants

1. **Strict Compute/Prose Separation:** No heavy statistical or bioinformatics computation runs inside `.qmd` files. Upstream tool/benchmark repositories emit a curated `manuscript_results.yml` (or pinned CSV/JSON artifacts). `mskit vars generate` transforms raw results into `manuscript/_variables.yml` (with `meta.source_commit` provenance and plain-decimal `fmt.*` string mirrors preventing Pandoc's `8.0e-3` float bug) plus a human/agent lookup table (`docs/variables_index.md`).
2. **Pragmatic Quarto (`project: type: default`) + LuaLaTeX + Reference-DOCX:**
   - Main text (`manuscript/manuscript.qmd`) and supplement (`manuscript/supplementary.qmd`) compile independently into `rendered/main/` and `rendered/supplementary/`.
   - **LuaLaTeX** powers `lua-ul` multi-line yellow placeholder highlighting, `\linenumbers`, `pdflscape`, and `partials/title.tex`.
   - **Reference-DOCX** (`assets/templates/reference.docx` + `author-block.lua` + post-render `docx-table-align.lua`) guarantees clinical co-authors receive clean Word drafts without Quarto 1.8's centered-table bug.
   - **Quarto profiles** (`_quarto-preprint.yml`, `_quarto-report.yml`, `_quarto-kir.yml`, `_quarto-anonymous.yml`) switch target journals or double-blind mode without duplicating prose.
3. **Single Configuration Contract (`manuscript-kit.toml`):** Eliminates 160+ copy-pasted scripts across repositories by externalizing `preset`, `zotero.library_id`, `bib_path`, `private_repo_patterns`, `pii_patterns`, and `prose` thresholds into one typed config file (or `[tool.manuscript-kit]` in `pyproject.toml`).
4. **Four Deterministic CI Gates (`mskit check`):**
   - **Gate 1 — Variables & BioBlueprint Claims:** Every `{{< var >}}` resolves; zero raw small floats; every quantitative, relational, CSV, citation, code-symbol, and file-hash assertion in `blueprint/claims.yaml` is GREEN.
   - **Gate 2 — References & Verbatim Literature Quotes:** Every `@citation` exists in `bibliography/references.bib`; optional live Crossref + Retraction Watch `updated-by` check (`±1y` Epub slack); every `quotable_statement` in `data/summaries/*.json` verified verbatim against extracted PDF full text.
   - **Gate 3 — Publication Hygiene, PII & Calibrated Prose CI:** Zero git hashes, LLM slugs (`claude-*`, `gemini-*`, `gpt-*`), internal paths, private repo names, clinical patient IDs (`PAT_xxxx`, `SUBJ_xxxx`), unfinished placeholders, promotional `-ing` tails, or flat LLM cadence (`CV < 0.30`).
   - **Gate 4 — Quarto Render Smoke Test (GitHub Actions):** Renders HTML + DOCX on every PR using least-privilege permissions (`contents: read`, `persist-credentials: false`).
