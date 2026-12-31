# `manuscript-kit` (`mskit`)

**Verifier-backed scientific manuscript toolkit for bioinformatics and clinical genomics.**

`manuscript-kit` consolidates the deterministic **"Manuscript-as-Verified-Software"** stack developed across 17 biomedical and bioinformatics papers into one `uv`-packaged Python CLI (`mskit`), one shared Quarto Lua extension (`_extensions/berntpopp/manuscript-kit/`), one canonical **BioBlueprint** claim ledger (`blueprint/claims.yaml`), calibrated **Prose CI** (grounded in 16 pre-2023 published full texts, 72,540 words), raw **OOXML Word review extraction**, and **6 turnkey agent-first journal presets**.

```mermaid
flowchart LR
    Tool["Tool / Benchmark Repo\n(manuscript_results.yml)"] --> Vars["mskit vars generate\n(_variables.yml + index)"]
    Zotero["Zotero Group Library"] --> Refs["mskit refs audit\n(Crossref + Retraction Watch)"]
    Vars --> Claims["BioBlueprint\nblueprint/claims.yaml\n(mskit claims check/dag)"]
    Refs --> Claims
    Claims --> Gate["mskit check\n(4 Deterministic Gates)"]
    Prose["mskit prose lint + Vale\n(16-Paper Pre-2023 Baseline)"] --> Gate
    Hygiene["mskit hygiene check\n(PII, Private Repos, Slugs)"] --> Gate
    Gate --> Render["Quarto (type: default)\nLuaLaTeX PDF · Styled DOCX · HTML"]
```

---

## Quickstart (Start a New Agent-Ready Manuscript in 10 Seconds)

```bash
# Install locally with uv (or uv tool install)
uv sync --extra dev

# See all 6 journal presets
uv run mskit presets

# Scaffold a new manuscript repo (copies Lua filters, reference.docx, AGENTS.md,
# .agents/skills/, blueprint/claims.yaml, AI_DISCLOSURE.md, Makefile, CI, and pytest)
uv run mskit init ../my-new-manuscript \
  --preset nature-methods \
  --title "Deterministic Repeat Genotyping Across Clinical Exomes" \
  --tool-repo demo-tool \
  --zotero-id 1234567

cd ../my-new-manuscript
mskit doctor
mskit check
```

## Available Journal Presets (`mskit presets`)

| Preset ID | Target Venue | Abstract | Main Text | Key Built-In Features |
| :--- | :--- | :---: | :---: | :--- |
| `nature-methods` | *Nature Methods* (Article) | `<=150w` | `3,000–5,000w` (excl. Online Methods) | Excludes Methods from main wordcount, `preprint` profile, `docs/LEAKAGE_LOG.md` |
| `ajhg-oup` | *AJHG* (OUP) | `<=250w` (no abbrev) | No cap (Report `<=4,000w`) | Dual `article`/`report` profiles, Teaser text, `alt-text.lua`, bans `"Supplementary"` |
| `kidney-international` | *Kidney International* / *KI Reports* | `<=250w` (structured) | `<=4,000w` | `ki`, `kir` transfer & `preprint` profiles, degrees/phone/fax title page, STROBE |
| `bioinformatics-appnote` | *Bioinformatics* (App Note) | `<=150w` (structured) | `<=2,000w` (1 display item) | Ultra-compact 4-page layout, Availability & Implementation mandate |
| `fsig-forensic` | *FSI: Genetics* | `<=250w` | `<=6,000w` | Double-anonymised `anonymous` profile, `highlights.qmd`, British English, `LEAKAGE_LOG.md` |
| `clinical-cohort` | General Clinical Genomics (*NEJM*/*EJHG*/*Genet Med*) | `<=250w` (structured) | `<=3,500w` | PII guard (`PAT_xxxx`, `SUBJ_xxxx`), OOXML Word review workflow, GAIDeT + GAMER disclosure |

## Unified CLI Reference (`mskit`)

| Command | Purpose |
| :--- | :--- |
| `mskit init <dir> --preset <id>` | Scaffold a complete agent-first, verifier-backed manuscript repository (includes 1Password `.env.tpl`) |
| `mskit analysis init <dir> --archetype <type> --lang <lang>` | Scaffold a paired `results-bundle/v1` analysis/benchmark companion repo (`python`, `rust`, `r-snakemake`, `ts-node`) |
| `mskit bundle pack / import / fetch / verify / fetch-api / status` | Seal, privacy-check (`min_cell_n`, PII, host paths, banned columns, forbidden terms), lock, and verify `results-bundle/v1` packages (eliminates git submodules) |
| `mskit check` | Run all deterministic gates (`Gate 0 bundles` → `vars` → `claims` → `refs` → `hygiene` → `prose`) |
| `mskit vars generate / validate / audit-numbers` | Generate `_variables.yml` from multi-bundle namespaces (`--from-bundles`) or single YAML + `Decimal` `fmt.*`/CI mirrors + `docs/variables_index.md` |
| `mskit claims check / dag` | Verify `blueprint/claims.yaml` (`verifies_bundle`, `verifies_metrics`, `verifies_csv`, `verifies_citation`, `verifies_code`, `verifies_file_hash`) & emit Mermaid DAG |
| `mskit prose lint / vale` | Calibrated structural/cognitive prose linter + bundled `BerntBioinfo` Vale rules |
| `mskit hygiene check` | Block git hashes, LLM slugs (`claude-*`, `gemini-*`), internal paths, private repos, PII, and placeholders |
| `mskit refs audit [--online] / validate-summaries` | Check BibTeX coverage, Crossref + Retraction Watch `updated-by` retractions (`±1y` slack), and verbatim PDF summary quotes |
| `mskit zotero add / export / sync / extract / attach / push / tag-sources` | Full 7-stage Zotero pipeline: Crossref/DataCite/NCBI add + dedup, BibTeX export w/ overrides, PDF/supplement sync (redacted URLs), PyMuPDF/ZIP extract, local PDF attach, HTML note push, ledger tagging |
| `mskit review extract <file.docx>` | Raw OOXML extractor for Word tracked insertions, deletions, and margin comments (bypasses Pandoc comment loss) |
| `mskit doctor` | Verify local `quarto`, `lualatex`, `vale`, `pandoc`, `uv`, `ruff`, `pytest`, and repo config |

## Documentation

- **[Architecture & 4-Gate Verification Model](docs/ARCHITECTURE.md)**
- **[Unified Results Bundles (`results-bundle/v1`) & Analysis Repos](docs/BUNDLES.md)**
- **[Cloud Automation & 1Password-First Credentials](docs/CLOUD_AUTOMATION.md)**
- **[Journal Presets & Venue Compliance](docs/PRESETS.md)**
- **[BioBlueprint (`blueprint/claims.yaml`) Guide](docs/BIOBLUEPRINT.md)**
- **[Calibrated Prose CI & Pre-2023 Voice Baseline](docs/PROSE_CI.md)**
- **[Zotero 7-Stage Literature Pipeline](docs/ZOTERO.md)**
- **[Agent Co-Writing Playbook (Claude / Codex / Gemini)](docs/AGENT_WORKFLOW.md)**
- **[2025–2026 Publishing Standards (ICMJE, GAIDeT, GAMER, RO-Crate)](docs/STANDARDS.md)**
- **[Migrating Existing Manuscript Repositories](docs/MIGRATION.md)**
