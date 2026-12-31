# Migrating Existing Manuscript Repositories to `manuscript-kit`

This playbook migrates existing Quarto manuscript repositories onto `manuscript-kit` incrementally without disrupting active submissions.

## Step 1 — Add `manuscript-kit` Dependency & Config Contract

Add `manuscript-kit` to `pyproject.toml` (with `uv lock`) and drop a minimal `manuscript-kit.toml` at repo root:

```toml
[project]
name = "demo-manuscript"
preset = "nature-methods"
results_source = "../demo-bench/manuscript/manuscript_results.yml"

[hygiene]
private_repo_patterns = ["demo-bench", "demo-manuscript"]

[zotero]
library_id = "1234567"
bib_path = "bibliography/references.bib"
```

## Step 2 — Replace Copy-Pasted Scripts & Lua Filters

1. Replace local `scripts/validate_variables.py`, `scripts/prose_lint.py`, `scripts/publication_hygiene.py`, `scripts/extract_review.py`, and `scripts/audit_references.py` with `mskit` subcommands in `Makefile`:
   - `mskit vars validate` (includes the `0 < |x| < 0.1` small-float guard)
   - `mskit hygiene check` (includes LLM slugs, git hashes, PII, private repos)
   - `mskit prose lint` + `mskit prose vale`
   - `mskit refs audit --online` + `mskit refs validate-summaries`
   - `mskit review extract <file.docx>`
2. Replace duplicated `assets/filters/*.lua` with the unified Quarto extension (`_extensions/berntpopp/manuscript-kit/`), automatically gaining:
   - `[CAKUT]` one-word abbreviation fix (`placeholder-highlight.lua`)
   - Ascending affiliation superscript sorting (`affiliation-numbering.lua`)
   - Merged `degrees` + `†` co-first + `anonymous` + ORCID support (`author-block.lua`)
   - YAML-configured `wordcount-sections` (`wordcount.lua`)

## Step 3 — Adopt BioBlueprint & Reusable 4-Gate CI

1. Convert existing ad-hoc claim tests (`claims.yml`, `test_prose_claims.py`, `test_*_relational_claims.py`) into `blueprint/claims.yaml`.
2. Replace per-repo `.github/workflows/*.yml` with a 12-line caller to `berntpopp/manuscript-kit/.github/workflows/manuscript-ci-reusable.yml@main`.
3. Add `AI_DISCLOSURE.md` and purge contradictory legacy style guides (e.g., 2025 QuillBot or passive-voice guides).
