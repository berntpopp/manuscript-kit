"""Turnkey agent-first manuscript repository scaffolding (`mskit init`)."""

from __future__ import annotations

import datetime as dt
import shutil
import stat
from pathlib import Path

from manuscript_kit.presets import VenuePreset, get_preset

ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def _write(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable:
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _render_manuscript_kit_toml(
    slug: str, preset: VenuePreset, zotero_id: str, tool_repo: str
) -> str:
    priv = f'["{tool_repo}-sim", "{slug}"]' if tool_repo else f'["{slug}"]'
    results_src = f"../{tool_repo}/manuscript/manuscript_results.yml" if tool_repo else ""
    return f'''# manuscript-kit configuration contract (single source of truth for CLI & CI)
[project]
name = "{slug}"
preset = "{preset.id}"
manuscript_dir = "manuscript"
main_qmd = "manuscript/manuscript.qmd"
supp_qmd = "manuscript/supplementary.qmd"
variables_yml = "manuscript/_variables.yml"
variables_index_md = "docs/variables_index.md"
claims_yaml = "blueprint/claims.yaml"
results_source = "{results_src}"
bundles_dir = "data/bundles"
bundle_lock = "bundle.lock.json"

# Optional multi-bundle results-bundle/v1 declarations (eliminates git submodules):
# [[bundles]]
# namespace = "bench"
# source = "gh://berntpopp/{tool_repo or "my-analysis"}@results-v0.1.0/{tool_repo or "my-analysis"}-0.1.0.tar.gz"
# mode = "committed-light"
# min_cell_n = 0

[prose]
# Calibrated to Bernt Popp's 16-paper pre-2023 Zotero corpus (72,540 words, p95=49w, CV=0.522)
max_sent_len = 55
warn_sent_len = 50
max_para_words = 250
min_cv = 0.30
min_adj = 6.0
min_short_pct = 0.08
max_ing_rate = 0.12
max_nom_density = 5.5
no_semicolons = false

[hygiene]
private_repo_patterns = {priv}
pii_patterns = ["\\\\bLB\\\\d{{2}}-\\\\d{{4,6}}\\\\b", "\\\\bPAT[_-]?\\\\d{{4,}}\\\\b"]
forbid_supplementary_word = {"true" if preset.forbid_supplementary_word else "false"}
allow_placeholders = false

[zotero]
library_id = "{zotero_id}"
library_type = "group"
bib_path = "bibliography/references.bib"
summaries_dir = "data/summaries"
fulltext_dir = "data/fulltext"
pdf_cache_dir = "data/.pdf_cache"
citation_keys_file = "bibliography/citation-keys.json"
'''


def _render_quarto_yml(title: str, preset: VenuePreset) -> str:
    wc_secs = "\n".join(f"  - {s}" for s in preset.wordcount_sections)
    extra_filters = ""
    if preset.requires_alt_text:
        extra_filters += "  - ../assets/filters/alt-text.lua\n"
    return f'''project:
  type: default
  output-dir: ../rendered/main

title: "{title}"
running-title: "{title[:48]}"
bibliography: ../bibliography/references.bib
wordcount: true
wordcount-sections:
{wc_secs}

metadata-files:
  - _authors.yml

filters:
  - ../assets/filters/affiliation-numbering.lua
  - ../assets/filters/wordcount.lua
  - ../assets/filters/placeholder-highlight.lua
{extra_filters}  - ../assets/filters/author-block.lua
  - at: post-render
    path: ../assets/filters/docx-table-align.lua

format:
  pdf:
    documentclass: article
    pdf-engine: lualatex
    fontsize: 11pt
    linestretch: 1.5
    geometry:
      - margin=1in
    include-in-header:
      text: |
        \\usepackage{{lineno}}
        \\usepackage{{lua-ul}}
        \\usepackage{{pdflscape}}
    template-partials:
      - partials/title.tex
  docx:
    reference-doc: ../assets/templates/reference.docx
  html:
    embed-resources: true
    toc: true
'''


def _render_agents_md(title: str, slug: str, preset: VenuePreset) -> str:
    return f"""# AGENTS.md — Canonical Rules for `{slug}`

> Single source of truth for Claude, Codex, Gemini, and human contributors. `CLAUDE.md` and `GEMINI.md` point here.

## Target Venue & Preset
- **Title:** {title}
- **Preset:** `{preset.id}` — **{preset.title}** ({preset.publisher}, {preset.article_type})
- **Limits:** Abstract <= {preset.abstract_limit}w{" (structured)" if preset.abstract_structured else ""}{" (NO abbreviations)" if preset.abstract_no_abbreviations else ""} · Main text {"<=" + str(preset.main_word_limit) + "w" if preset.main_word_limit else "no hard cap"} · Display items {preset.display_item_limit or "flexible"} · References {preset.reference_limit or "flexible"} · {preset.english_variant}
- **AI Disclosure:** `{preset.ai_disclosure_heading}` ({preset.ai_disclosure_location})

## Non-Negotiable Engineering Invariants

1. **Zero Hardcoded Numbers:** Never type study metrics directly into `.qmd` prose. Upstream pipelines emit `manuscript_results.yml`; `mskit vars generate` builds `manuscript/_variables.yml` and `docs/variables_index.md`. Cite metrics exclusively via `{{{{< var path.to.metric >}}}}` (and `{{{{< var fmt.path >}}}}` for floats `0 < |x| < 0.1`).
2. **BioBlueprint Claim Ledger (`blueprint/claims.yaml`):** Every quantitative, relational, comparative, or superlative prose claim (*"highest"*, *"outperforms"*, *"exceeded"*) MUST have an entry in `blueprint/claims.yaml` verified by `mskit claims check` so upstream refreshes cannot silently invert prose truth.
3. **Zotero-Only Citations:** Never hand-edit `bibliography/references.bib`. Add references via `mskit zotero add --doi "..." --dry-run` (or `--pmid`), export from Zotero, and validate verbatim quotes in `data/summaries/*.json` via `mskit refs validate-summaries`.
4. **Publication-Surface Hygiene:** Zero internal file paths, git commit hashes, raw LLM slugs (`claude-*`, `gemini-*`, `gpt-*`), private repo names, or patient identifiers (`PAT_xxxx`) in `manuscript/` or figures. Verified by `mskit hygiene check`.
5. **Four-Stage C-C-C Drafting & Calibrated Prose CI:**
   - Never draft cold from raw numbers. Write a terse 3–6 bullet Mensh & Kording **Context–Content–Conclusion** outline first (see `.agents/skills/ccc-section-draft/SKILL.md`).
   - Run `make check` (`mskit check` + `pytest`) before every commit.
   - Calibrated to authentic human scientific cadence (`CV >= 0.30`, median S–V distance `<= 16w`, `>= 8%` short anchors `<= 14w`, max `55w`, **zero** em dashes, **zero** promotional `-ing` tails, **zero** AI blacklist vocabulary).
6. **Co-Author Word Reviews:** Never parse reviewed `.docx` files with Pandoc (drops comments on unaccepted tracked insertions). Use `mskit review extract reviews/<file>.docx` and `.agents/skills/docx-review-integrate/SKILL.md`.

## Essential Commands

```bash
make check          # Run all 4 gates: variables, BioBlueprint claims, hygiene, prose-ci + pytest
make claims-dag     # Render Mermaid claim dependency DAG (Orange -> Blue -> Green)
make render         # Compile PDF (LuaLaTeX), DOCX (reference.docx), and self-contained HTML
make prose          # Run calibrated structural prose linter + Vale BerntBioinfo
make doctor         # Verify local quarto, lualatex, vale, uv, pandoc toolchain
```
"""


def _render_manuscript_qmd(title: str, preset: VenuePreset) -> str:
    today = dt.date.today().isoformat()
    teaser = (
        "\n## Teaser Text\n\n"
        "A concise one-sentence summary for readers describing the core advance in under fifty words.\n"
        if preset.requires_teaser
        else ""
    )
    alt_example = (
        "\nAlt text: Schematic overview showing inputs, verification pipeline, and benchmark outputs.\n"
        if preset.requires_alt_text
        else ""
    )
    supp_word = "Supplemental" if preset.forbid_supplementary_word else "Supplementary"
    return f'''---
title: "{title}"
date: "{today}"
---

## Abstract

We developed a reproducible workflow and evaluated it across {{{{< var cohort.n_samples >}}}} samples (`{{{{< var fmt.metrics.primary_score >}}}}` primary score) [@popp2022example].
{teaser}
# Introduction

Clinical genomics and bioinformatics pipelines depend on deterministic verification from raw evidence to published prose [@popp2022example].
Standard drafting workflows decouple code from writing, allowing numbers and comparative claims to drift silently across revisions.
Here we introduce the study design, define executable claim checks, and evaluate performance across {{{{< var cohort.n_samples >}}}} benchmark samples.

# Methods

We assembled {{{{< var cohort.n_samples >}}}} benchmark samples and ran every statistical computation in an isolated upstream analysis pipeline before rendering the manuscript.
Each reported number enters prose through generated variables (`{{{{< var fmt.metrics.primary_score >}}}}`).
We compared the primary method against the baseline implementation under identical filtering criteria, fixed random seeds, and pre-registered quality thresholds across all strata.
All checks run deterministically.
Separating verified computation from prose drafting eliminates stale hand-typed numbers across revisions.

# Results

Across {{{{< var cohort.n_samples >}}}} evaluated samples, the primary pipeline achieved a score of {{{{< var fmt.metrics.primary_score >}}}} compared with {{{{< var fmt.metrics.baseline_score >}}}} for the baseline implementation ({supp_word} Table S1).
All checks passed.
Sensitivity remained stable across coverage regimes, confirming consistent behavior even on difficult edge-case inputs with low flanking depth.
False positives clustered solely below the coverage cutoff.
Runtime stayed within routine clinical laboratory budgets across standard workstation hardware.
{alt_example}
# Discussion

Our results show that coupling deterministic verification to manuscript drafting prevents numerical and relational claim drift [@popp2022example].
Two limitations remain.
First, prospective external cohorts are still needed to test generalizability across independent laboratories.
Second, non-standard edge cases require explicit manual review before routine clinical deployment.
Overall, separating verified computation from prose drafting simplifies revision and auditability.

# {preset.ai_disclosure_heading}

Generative AI tools assisted only with language editing and software engineering under full author oversight; full task-level provenance is recorded in `AI_DISCLOSURE.md` (GAIDeT taxonomy).
No generative AI was used to create or modify scientific data or figures.

# References

::: {{#refs}}
:::
'''


def _render_claims_yaml(slug: str) -> str:
    return f"""# blueprint/claims.yaml — Canonical BioBlueprint Claim Ledger for {slug}
# Run `mskit claims check` in CI and `mskit claims dag` to inspect Orange -> Blue -> Green progress.
claims:
  - id: lit-baseline-grounded
    section: introduction
    depends_on: []
    statement: "Core domain background reference is present in the Zotero-exported BibTeX bibliography."
    verifies_citation:
      keys:
        - popp2022example

  - id: res-primary-beats-baseline
    section: results
    depends_on:
      - lit-baseline-grounded
    statement: "Primary method achieves >= 0.90 and strictly outperforms the baseline score across all cohort samples."
    verifies_metrics:
      assertions:
        - "cohort.n_samples >= 100"
        - "metrics.primary_score >= 0.90"
        - "metrics.primary_score > metrics.baseline_score"
      binds_variables:
        - "cohort.n_samples"
        - "fmt.metrics.primary_score"
        - "fmt.metrics.baseline_score"

  - id: res-external-replication
    section: discussion
    depends_on:
      - res-primary-beats-baseline
    planned: true
    statement: "External multi-center replication cohort confirms diagnostic yield (planned milestone -> BLUE once upstream is GREEN)."
"""


def _render_ai_disclosure(title: str, preset: VenuePreset) -> str:
    today = dt.date.today().isoformat()
    return f"""# AI-Assisted Technology Disclosure (`AI_DISCLOSURE.md`)

**Manuscript:** {title}  
**Target Venue Preset:** `{preset.id}` ({preset.title})  
**Last Updated:** {today}  
**Standards:** ICMJE Recommendations (Jan 2026, Section V) · GAIDeT Taxonomy (`10.1080/08989621.2025.2544331`) · GAMER Checklist (`10.1136/bmjebm-2025-113825`)

## 1. Author Accountability Declaration
All authors reviewed, edited, and take full scientific and legal responsibility for every word, citation, analysis, and figure in this manuscript. No AI system is listed as an author. **Zero generative AI pixels** were used to create, alter, or enhance scientific images or figures.

## 2. Task-Level Provenance (GAIDeT Persistent URIs)

| Task | GAIDeT URI | Tool & Version | Human Oversight & Verification |
| :--- | :--- | :--- | :--- |
| Literature search & full-text screening | `https://w3id.org/gaidet/0000007` | Zotero + `mskit refs validate-summaries` | Every quoted statement verified verbatim against PDF full text |
| Software & visualization code assistance | `https://w3id.org/gaidet/0000024` | Coding agent (record exact model & date) | Unit tests, `ruff`, `mypy`, deterministic artifact pinning |
| Language editing & clarity review | `https://w3id.org/gaidet/0000031` | Editing pass + `mskit prose lint` / Vale | Line-by-line author edit; zero fabricated facts or citations |

## 3. Venue-Specific Placement ({preset.publisher})
- **Heading:** `{preset.ai_disclosure_heading}`
- **Required Location:** {preset.ai_disclosure_location}
- **Reporting Checklists:** {", ".join(preset.reporting_checklists)}
"""


def _render_makefile(slug: str) -> str:
    return f"""# GNU Makefile for {slug} (powered by manuscript-kit)
.PHONY: help check bundle-verify bundle-fetch bundle-status vars claims claims-dag prose hygiene refs render pdf docx html zotero-add zotero-export zotero-sync zotero-extract zotero-attach zotero-push zotero-tag-sources doctor test

help: ## Show available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {{FS = ":.*?## "}}; {{printf "  \\033[36m%-18s\\033[0m %s\\n", $$1, $$2}}'

check: ## Run all manuscript-kit gates (Gate 0 bundles -> vars -> claims -> refs -> hygiene -> prose) + pytest
	mskit check
	pytest -q

bundle-verify: ## Gate 0: verify sealed data/bundles/* SHA256SUMS, bundle.lock.json & privacy firewall
	mskit bundle verify

bundle-fetch: ## Fetch declared [[bundles]] from manuscript-kit.toml & regenerate _variables.yml
	mskit bundle fetch
	mskit vars generate

bundle-status: ## Show mounted results-bundle/v1 versions, commits, gate verdicts & lock state
	mskit bundle status

vars: ## Validate {{< var >}} resolution and Pandoc small-float safety
	mskit vars validate

claims: ## Verify BioBlueprint blueprint/claims.yaml assertions
	mskit claims check

claims-dag: ## Render Mermaid BioBlueprint dependency DAG
	mskit claims dag

prose: ## Run calibrated structural prose linter (+ Vale if installed)
	mskit prose lint

hygiene: ## Check publication hygiene, private repo leaks, PII, and placeholders
	mskit hygiene check

refs: ## Audit cited bibliography keys (add --online for Crossref + Retraction Watch)
	mskit refs audit

render: ## Render main and supplementary manuscripts (PDF, DOCX, HTML)
	./render.sh

pdf: ## Render PDF only (LuaLaTeX)
	./render.sh --pdf-only

docx: ## Render DOCX only (reference.docx)
	./render.sh --docx-only

html: ## Render self-contained HTML only
	./render.sh --html-only

zotero-add: ## Add reference safely (quoted for parenthetical DOIs): make zotero-add DOI="10.1016/S2589-7500(24)00124-9"
	mskit zotero add $(if $(DOI),--doi "$(DOI)",) $(if $(ARXIV),--arxiv "$(ARXIV)",) $(if $(PMID),--pmid "$(PMID)",) $(foreach t,$(TAGS),--tag "$(t)") --dry-run

zotero-export: ## Export bibliography/references.bib from Zotero (NEVER hand-edit .bib)
	mskit zotero export

zotero-sync: ## Download Zotero metadata JSONs & PDF/supplement attachments to gitignored cache
	mskit zotero sync

zotero-extract: ## Extract full text from cached PDFs & supplements into data/fulltext/
	mskit zotero extract

zotero-attach: ## Match & attach local PDFs from DIR=~/Downloads (dry-run by default)
	mskit zotero attach --dir "$(or $(DIR),$(HOME)/Downloads)" --dry-run

zotero-push: ## Push validated data/summaries/*.json back to Zotero as child notes
	mskit zotero push --dry-run

zotero-tag-sources: ## Bulk-tag Zotero items from docs/literature_ledger.tsv
	mskit zotero tag-sources --dry-run

doctor: ## Check local Quarto, LuaLaTeX, Vale, Pandoc, and uv toolchain
	mskit doctor

test: ## Run repository pytest suite
	pytest -q
"""


def _render_render_sh() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail

MODE="all"
PROFILE=""
for arg in "$@"; do
  case "$arg" in
    --pdf-only) MODE="pdf" ;;
    --docx-only) MODE="docx" ;;
    --html-only) MODE="html" ;;
    --profile=*) PROFILE="${arg#*=}" ;;
  esac
done

PROFILE_ARGS=()
if [[ -n "$PROFILE" ]]; then
  PROFILE_ARGS=(--profile "$PROFILE")
fi

pushd manuscript >/dev/null
if [[ "$MODE" == "all" ]]; then
  quarto render manuscript.qmd "${PROFILE_ARGS[@]}"
  quarto render supplementary.qmd "${PROFILE_ARGS[@]}"
else
  quarto render manuscript.qmd --to "$MODE" "${PROFILE_ARGS[@]}"
  quarto render supplementary.qmd --to "$MODE" "${PROFILE_ARGS[@]}"
fi
popd >/dev/null
"""


def _render_ci_yml() -> str:
    return """name: Manuscript Verification CI

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false

      - uses: astral-sh/setup-uv@v6
        with:
          enable-cache: true

      - name: Configure read-only access to private manuscript-kit
        env:
          MSKIT_DEPLOY_KEY: ${{ secrets.MANUSCRIPT_KIT_DEPLOY_KEY }}
          MSKIT_TOKEN: ${{ secrets.MANUSCRIPT_KIT_TOKEN }}
        run: |
          if [ -n "$MSKIT_DEPLOY_KEY" ]; then
            mkdir -p ~/.ssh
            printf '%s\n' "$MSKIT_DEPLOY_KEY" > ~/.ssh/mskit_ro
            chmod 600 ~/.ssh/mskit_ro
            ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
            git config --global core.sshCommand "ssh -i ~/.ssh/mskit_ro -o IdentitiesOnly=yes"
            git config --global url."ssh://git@github.com/berntpopp/manuscript-kit.git".insteadOf "https://github.com/berntpopp/manuscript-kit.git"
          elif [ -n "$MSKIT_TOKEN" ]; then
            git config --global url."https://x-access-token:${MSKIT_TOKEN}@github.com/berntpopp/manuscript-kit.git".insteadOf "https://github.com/berntpopp/manuscript-kit.git"
          fi

      - name: Install dependencies
        run: uv sync --locked --extra dev || uv sync --extra dev

      - name: Gate 1-3 — Variables, BioBlueprint Claims, Hygiene, Prose & Tests
        run: |
          uv run mskit check
          uv run pytest -q

  render-smoke:
    runs-on: ubuntu-latest
    needs: verify
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false

      - uses: quarto-dev/quarto-actions/setup@v2
        with:
          version: "1.8.26"

      - name: Gate 4 — Quarto HTML & DOCX render smoke test
        run: |
          cd manuscript
          quarto render manuscript.qmd --to html
          quarto render manuscript.qmd --to docx

      - uses: actions/upload-artifact@v4
        with:
          name: rendered-manuscript
          path: rendered/main/
"""


def scaffold_manuscript(
    target_dir: Path,
    *,
    preset_id: str = "clinical-cohort",
    title: str | None = None,
    zotero_id: str = "",
    tool_repo: str = "",
    force: bool = False,
) -> Path:
    """Create a complete, agent-first, verifier-backed manuscript repository at target_dir."""
    preset = get_preset(preset_id)
    dest = target_dir.resolve()
    if dest.exists() and any(dest.iterdir()) and not force:
        raise FileExistsError(f"Target directory {dest} is not empty (pass --force to overwrite).")

    slug = dest.name
    ms_title = title or slug.replace("-", " ").title()

    # Copy bundled Quarto Lua filters, title.tex partial, and reference.docx
    quarto_assets = ASSETS_DIR / "quarto"
    shutil.copytree(quarto_assets / "filters", dest / "assets" / "filters", dirs_exist_ok=True)
    shutil.copytree(quarto_assets / "templates", dest / "assets" / "templates", dirs_exist_ok=True)
    shutil.copytree(
        quarto_assets / "partials", dest / "manuscript" / "partials", dirs_exist_ok=True
    )

    # Core configs & docs
    _write(
        dest / "manuscript-kit.toml",
        _render_manuscript_kit_toml(slug, preset, zotero_id, tool_repo),
    )
    _write(dest / "AGENTS.md", _render_agents_md(ms_title, slug, preset))
    _write(dest / "CLAUDE.md", "Read and follow `AGENTS.md` in full before making any edits.\n")
    _write(dest / "GEMINI.md", "Read and follow `AGENTS.md` in full before making any edits.\n")
    _write(dest / "AI_DISCLOSURE.md", _render_ai_disclosure(ms_title, preset))
    _write(dest / "Makefile", _render_makefile(slug))
    _write(dest / "render.sh", _render_render_sh(), executable=True)
    _write(dest / ".github" / "workflows" / "ci.yml", _render_ci_yml())
    _write(
        dest / ".env.tpl",
        "# Secret-free 1Password reference template (aligned to credential-architecture 4-vault taxonomy).\n"
        "# Run locally or on agents VM: op run --env-file=.env.tpl -- mskit zotero export\n"
        "# Safe to commit — contains zero raw secrets; Agent-Dev vault is read-only for automated agents.\n"
        "ZOTERO_API_KEY=op://Agent-Dev/Zotero-ReadOnly/api_key\n"
        "NCBI_API_KEY=op://Agent-Dev/NCBI-EUtils/api_key\n"
        f"ZOTERO_LIBRARY_ID={zotero_id}\n"
        "ZOTERO_LIBRARY_TYPE=group\n",
    )
    _write(
        dest / ".env.example",
        f"ZOTERO_API_KEY=\nZOTERO_LIBRARY_ID={zotero_id}\nZOTERO_LIBRARY_TYPE=group\n",
    )
    _write(
        dest / ".gitignore",
        "rendered/\n.quarto/\n_freeze/\ndata/references/\ndata/.pdf_cache/\ndata/fulltext/\n.mskit/\n.env\n.env.*\n!.env.tpl\n!.env.example\n.venv/\n__pycache__/\n.pytest_cache/\n.ruff_cache/\n",
    )
    _write(
        dest / "README.md",
        f"# {ms_title}\n\n"
        f"Verifier-backed Quarto manuscript scaffolded with `manuscript-kit` preset **`{preset.id}`** ({preset.title}).\n\n"
        "See [`AGENTS.md`](AGENTS.md), [`blueprint/claims.yaml`](blueprint/claims.yaml), and [`docs/STYLE_GUIDE.md`](docs/STYLE_GUIDE.md).\n\n"
        "```bash\nmake doctor\nmake check\nmake render\n```\n",
    )
    _write(
        dest / "pyproject.toml",
        f'[project]\nname = "{slug}"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["manuscript-kit>=0.1.0", "PyYAML>=6.0.1"]\n\n'
        '[project.optional-dependencies]\ndev = ["pytest>=8.3.0", "ruff>=0.8.0"]\n',
    )
    _write(
        dest / "conda" / "environment.yml",
        f"name: {slug}\nchannels:\n  - conda-forge\ndependencies:\n  - python=3.11\n  - quarto>=1.8\n  - pip\n",
    )

    # Manuscript files & profiles
    _write(dest / "manuscript" / "_quarto.yml", _render_quarto_yml(ms_title, preset))
    _write(
        dest / "manuscript" / "_quarto-preprint.yml",
        "wordcount: false\n# Strip target journal name before medRxiv/bioRxiv upload\n",
    )
    if "report" in preset.profiles:
        _write(dest / "manuscript" / "_quarto-article.yml", "wordcount: true\n")
        _write(dest / "manuscript" / "_quarto-report.yml", "wordcount: true\n")
    if "kir" in preset.profiles:
        _write(dest / "manuscript" / "_quarto-ki.yml", "wordcount: true\n")
        _write(dest / "manuscript" / "_quarto-kir.yml", "wordcount: false\n")
    if preset.supports_anonymous:
        _write(dest / "manuscript" / "_quarto-anonymous.yml", "anonymous: true\nwordcount: false\n")
    if preset.requires_highlights:
        _write(
            dest / "manuscript" / "highlights.qmd",
            "---\ntitle: Highlights\n---\n\n"
            "- Concise finding one (<=85 characters).\n"
            "- Concise finding two (<=85 characters).\n"
            "- Concise finding three (<=85 characters).\n",
        )

    _write(
        dest / "manuscript" / "_authors.yml",
        "author:\n"
        "  - name: Bernt Popp\n"
        "    orcid: 0000-0002-3679-1081\n"
        "    degrees: MD\n"
        "    email: bernt.popp.md@gmail.com\n"
        "    attributes:\n"
        "      corresponding: true\n"
        "    affiliations:\n"
        "      - ref: bih\n"
        "affiliations:\n"
        "  - id: bih\n"
        "    name: Berlin Institute of Health at Charité - Universitätsmedizin Berlin\n"
        "    city: Berlin\n"
        "    country: Germany\n",
    )
    _write(
        dest / "manuscript" / "_variables.yml",
        "# AUTO-GENERATED by `mskit vars generate` — starter values for initial verification.\n"
        f"meta:\n  generated: '{dt.date.today().isoformat()}'\n  status: starter\n"
        "cohort:\n  n_samples: 250\n"
        "metrics:\n  primary_score: 0.94\n  baseline_score: 0.81\n"
        "fmt:\n  cohort:\n    n_samples: '250'\n"
        "  metrics:\n    primary_score: '0.94'\n    baseline_score: '0.81'\n",
    )
    _write(dest / "manuscript" / "manuscript.qmd", _render_manuscript_qmd(ms_title, preset))
    supp_title = (
        "Supplemental Material" if preset.forbid_supplementary_word else "Supplementary Material"
    )
    _write(
        dest / "manuscript" / "supplementary.qmd",
        f'---\ntitle: "{supp_title}: {ms_title}"\nwordcount: false\n---\n\n'
        f"# {supp_title}\n\n"
        "## Table S1: Cohort Summary {#suptbl-cohort}\n\n"
        "All {{{{< var cohort.n_samples >}}}} samples passed quality control.\n",
    )

    # Bibliography & BioBlueprint
    _write(
        dest / "bibliography" / "references.bib",
        "@article{popp2022example,\n"
        "  author = {Popp, Bernt and Example, Author},\n"
        "  title = {Deterministic clinical genomics benchmarking},\n"
        "  journal = {European Journal of Human Genetics},\n"
        "  year = {2022},\n"
        "  doi = {10.1038/s41431-022-00000-0}\n"
        "}\n",
    )
    _write(dest / "blueprint" / "claims.yaml", _render_claims_yaml(slug))

    # Docs & agent skills
    outline_md = "\n".join(f"{i}. {s}" for i, s in enumerate(preset.section_outline, 1))
    _write(
        dest / "docs" / "STYLE_GUIDE.md",
        f"# Style Guide — {preset.title} (`{preset.id}`)\n\n"
        f"- **Publisher:** {preset.publisher} ({preset.article_type})\n"
        f"- **Language:** {preset.english_variant}\n"
        f"- **Notes:** {preset.notes}\n\n"
        f"## Required Section Outline\n\n{outline_md}\n\n"
        "## Voice & Prose CI Targets (Calibrated to 16 Pre-2023 Papers, 72,540w)\n\n"
        "- Burstiness `CV >= 0.30` (target `0.40–0.53`), `|Delta_adj| >= 6.0w`, `>= 8%` short anchors (`<= 14w`), max `55w`.\n"
        "- Median Subject–Verb distance `<= 16w` (Gopen & Swan).\n"
        "- Zero em dashes, zero promotional `-ing` tails (`highlighting`, `underscoring`, `enabling`), zero AI excess lexicon.\n"
        "- Operational verbs (`identified`, `used`, `performed`, `found`, `compared`, `excluded`) and strict Term Lock.\n",
    )
    if preset.id in ("fsig-forensic", "nature-methods"):
        _write(
            dest / "docs" / "LEAKAGE_LOG.md",
            "# Holdout & Confirmatory Evaluation Leakage Log\n\n"
            "| Date | Event | Commit | Held-Out Touch? | Disclosure Impact |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n",
        )

    _write(
        dest / ".agents" / "skills" / "ccc-section-draft" / "SKILL.md",
        "---\nname: ccc-section-draft\ndescription: Draft or revise a manuscript section using the 4-stage C-C-C + Gopen-Swan + BioBlueprint protocol\n---\n\n"
        "1. **Epistemic Ledger First:** Inspect `manuscript/_variables.yml` and `blueprint/claims.yaml`. Never invent numbers.\n"
        "2. **C-C-C Skeleton:** Write 3–6 terse bullets fixing Context -> Content -> Conclusion per paragraph.\n"
        "3. **Drafting (250–600w):** Use concrete subjects, operational verbs (`identified`, `used`, `compared`), `{{< var >}}` metrics, and Term Lock.\n"
        "4. **Isolated Editor + CI:** Run `mskit check` (`vars`, `claims`, `hygiene`, `prose`) and fix all errors.\n",
    )
    _write(
        dest / ".agents" / "skills" / "publication-hygiene" / "SKILL.md",
        "---\nname: publication-hygiene\ndescription: Audit manuscript sources for internal repo paths, git hashes, model slugs, PII, and stale relational claims\n---\n\n"
        "Run `mskit hygiene check` and `mskit claims check`. Verify zero internal build-log narration, zero LLM slugs, zero patient IDs, and every comparative claim has a `blueprint/claims.yaml` assertion.\n",
    )
    _write(
        dest / ".agents" / "skills" / "docx-review-integrate" / "SKILL.md",
        "---\nname: docx-review-integrate\ndescription: Extract and integrate Word co-author tracked changes and margin comments via raw OOXML\n---\n\n"
        "1. Extract via `mskit review extract reviews/<file>.docx --out reviews/extracted.md` (never use Pandoc DOCX reader).\n"
        "2. Triage every comment and tracked change into a decision table before editing `manuscript/*.qmd`.\n"
        "3. Run `mskit check` after integrating edits.\n",
    )

    # Starter pytest suite
    _write(
        dest / "tests" / "test_manuscript.py",
        "from pathlib import Path\n"
        "from manuscript_kit.claims import verify_claims\n"
        "from manuscript_kit.config import load_config\n"
        "from manuscript_kit.hygiene import check_hygiene\n"
        "from manuscript_kit.prose import lint_project\n"
        "from manuscript_kit.variables import validate_variables\n\n"
        "ROOT = Path(__file__).resolve().parents[1]\n\n"
        "def test_variables_resolve() -> None:\n"
        "    _, issues = validate_variables(load_config(ROOT))\n"
        "    assert issues == []\n\n"
        "def test_claims_green() -> None:\n"
        "    results = verify_claims(load_config(ROOT))\n"
        "    assert not any(r.status == 'RED' for r in results)\n\n"
        "def test_hygiene_clean() -> None:\n"
        "    assert check_hygiene(load_config(ROOT)) == []\n\n"
        "def test_prose_no_errors() -> None:\n"
        "    issues = lint_project(load_config(ROOT))\n"
        "    assert not any(i.severity == 'ERROR' for i in issues)\n",
    )

    # Empty conventional directories
    for d in ("data/summaries", "figures", "reviews", "submission"):
        (dest / d).mkdir(parents=True, exist_ok=True)
        _write(dest / d / ".gitkeep", "")

    return dest
