"""Turnkey scaffolding for paired analysis/benchmark/cohort repositories (`mskit analysis init`).

Aligns analysis repos with `results-bundle/v1` and the 1Password-first credential architecture:
- Zero raw secrets in repo (`.env.tpl` with `op://Agent-Dev/...`)
- Strict compute-vs-prose separation (analysis computes; manuscript formats & verifies)
- Built-in PII/IP/min_cell_n bundle packer + GitHub Release / repository_dispatch workflow
"""

from __future__ import annotations

import stat
from pathlib import Path

ARCHETYPES: tuple[str, ...] = (
    "software-benchmark",
    "closed-source-ruo",
    "clinical-cohort",
    "web-database",
)
LANGUAGES: tuple[str, ...] = ("python", "rust", "r-snakemake", "ts-node")


def _write(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable:
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _render_analysis_agents_md(
    slug: str, archetype: str, lang: str, manuscript_repo: str, min_cell_n: int
) -> str:
    ms_line = f"`{manuscript_repo}`" if manuscript_repo else "paired `*-manuscript` repository"
    return f"""# AGENTS.md — Analysis & Results-Bundle Rules for `{slug}`

> Single source of truth for Claude, Codex, Gemini, and human contributors. `CLAUDE.md` and `GEMINI.md` point here.

## Repository Role
- **Archetype:** `{archetype}` · **Producer Language:** `{lang}`
- **Downstream Consumer:** {ms_line} via **`results-bundle/v1`** (zero git submodules!)
- **Minimum Cell Disclosure Floor:** `min_cell_n = {min_cell_n}`

## Non-Negotiable Invariants

1. **Compute Here, Format Downstream:** Emit **raw numeric scalars** (`int`/`float`, plus optional `ci_lo`/`ci_hi`/`unit`/`source`) in `manuscript_results.yml`. Never pre-format journal prose strings here—`mskit vars generate` owns formatting in the manuscript repo.
2. **Zero Raw PII or Unscrubbed Paths in Bundles:** Raw clinical cohorts, BAMs, and heavy inputs stay under gitignored `data/raw/` or external/NAS mounts. Every release bundle MUST pass `mskit bundle pack --strict` (blocks `/home/`, `/tmp/`, NAS mounts, PII regexes, raw identifier columns, and `min_cell_n < {min_cell_n}`).
3. **1Password-First Secrets (Zero Plaintext `.env`):** Commit only secret-free `.env.tpl` (`op://Agent-Dev/...`). Run local jobs via `op run --env-file=.env.tpl -- <cmd>`. Never commit `.env` or private keys.
4. **HPC Hygiene (SLURM / Shared Clusters):** Offload code via `git archive <sha>` (never `rsync` dirty trees), run containers with `apptainer exec --containall --cleanenv`, and declare `#SBATCH --export=NONE` + `umask 077`.
5. **No Silent Gate Overrides:** Never hand-edit summary tables to mark failing benchmarks as passing. Fix the upstream code/data and re-run `make bundle-strict`.

## Essential Commands

```bash
make bundle          # Build & firewall-check results-bundle/v1 into dist/bundle/
make bundle-strict   # Strict release pack (fails on dirty git tree, PII, paths, min_cell_n)
make verify          # Offline SHA-256 + privacy check on dist/bundle/
```
"""


def _render_producer_script(slug: str, lang: str, archetype: str) -> tuple[str, str]:
    if lang == "python":
        return (
            "scripts/export_bundle.py",
            f'''#!/usr/bin/env python3
"""Produce a raw-metrics results-bundle/v1 staging directory for `{slug}`."""

from __future__ import annotations

import csv
from pathlib import Path

import yaml


def main() -> None:
    out = Path("dist/bundle")
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "figures" / "data").mkdir(parents=True, exist_ok=True)

    # 1. Emit raw numeric metrics (never pre-formatted prose strings!)
    metrics = {{
        "schema": "results-bundle/v1",
        "bundle_id": "{slug}",
        "cohort": {{"n_samples": 250}},
        "benchmark": {{
            "primary_f1": {{
                "value": 0.9642,
                "ci_lo": 0.9510,
                "ci_hi": 0.9754,
                "unit": "proportion",
                "precision": 3,
                "source": "tables/summary.csv#row=primary",
            }},
            "baseline_f1": {{
                "value": 0.8810,
                "unit": "proportion",
                "precision": 3,
                "source": "tables/summary.csv#row=baseline",
            }},
        }},
    }}
    (out / "manuscript_results.yml").write_text(
        yaml.safe_dump(metrics, sort_keys=False), encoding="utf-8"
    )

    # 2. Emit aggregate-only table (zero sample_id/patient_id columns!)
    with (out / "tables" / "summary.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["method", "n_samples", "f1"])
        w.writerow(["primary", 250, 0.9642])
        w.writerow(["baseline", 250, 0.8810])

    print(f"Staged raw bundle at {{out}} — run `mskit bundle pack` next.")


if __name__ == "__main__":
    main()
''',
        )
    if lang == "rust":
        return (
            "scripts/export_bundle.sh",
            f"""#!/usr/bin/env bash
# Wrapper for Rust benchmark / Divan / simulator JSON -> results-bundle/v1 staging dir
set -euo pipefail

OUT="dist/bundle"
mkdir -p "$OUT/tables" "$OUT/figures/data"

# Replace with: cargo run --release -- export-metrics --out "$OUT/manuscript_results.yml"
cat > "$OUT/manuscript_results.yml" <<'YAML'
schema: results-bundle/v1
bundle_id: {slug}
cohort:
  n_loci: 78
benchmark:
  primary_f1:
    value: 0.9642
    ci_lo: 0.9510
    ci_hi: 0.9754
    unit: proportion
    precision: 3
YAML

printf 'method,n_samples,f1\\nprimary,250,0.9642\\n' > "$OUT/tables/summary.csv"
echo "Staged Rust bundle at $OUT — run 'mskit bundle pack' next."
""",
        )
    if lang == "r-snakemake":
        return (
            "scripts/export_bundle.R",
            f"""#!/usr/bin/env Rscript
# Produce aggregate-only tables and raw numeric manuscript_results.yml for `{slug}`
dir.create("dist/bundle/tables", recursive = TRUE, showWarnings = FALSE)
dir.create("dist/bundle/figures/data", recursive = TRUE, showWarnings = FALSE)

summary_df <- data.frame(
  stratum = c("overall", "confirmed"),
  n_cases = c(250L, 42L),
  yield_pct = c(16.8, 100.0)
)
write.csv(summary_df, "dist/bundle/tables/summary.csv", row.names = FALSE)

yaml_lines <- c(
  "schema: results-bundle/v1",
  "bundle_id: {slug}",
  "cohort:",
  "  n_cases: 250",
  "  n_confirmed: 42",
  "  diagnostic_yield_pct: 16.8"
)
writeLines(yaml_lines, "dist/bundle/manuscript_results.yml")
cat("Staged R/Snakemake bundle at dist/bundle — run mskit bundle pack next.\\n")
""",
        )
    # ts-node
    return (
        "scripts/export_bundle.mjs",
        f"""#!/usr/bin/env node
// Produce raw-metrics results-bundle/v1 staging dir from Node / TypeScript / Bun benchmarks
import fs from "node:fs";
import path from "node:path";

const out = path.resolve("dist/bundle");
fs.mkdirSync(path.join(out, "tables"), {{ recursive: true }});
fs.mkdirSync(path.join(out, "figures", "data"), {{ recursive: true }});

const yaml = [
  "schema: results-bundle/v1",
  "bundle_id: {slug}",
  "benchmark:",
  "  n_genes: 120",
  "  median_latency_ms: 4.2",
].join("\\n") + "\\n";

fs.writeFileSync(path.join(out, "manuscript_results.yml"), yaml, "utf8");
fs.writeFileSync(
  path.join(out, "tables", "summary.csv"),
  "backend,n_queries,median_latency_ms\\nsqlite,120,4.2\\npostgres,120,6.8\\n",
  "utf8",
);
console.log("Staged TS/Node bundle at dist/bundle — run `mskit bundle pack` next.");
""",
    )


def _render_analysis_makefile(
    slug: str, lang: str, archetype: str, script_rel: str, min_cell_n: int
) -> str:
    runner = {
        "python": f"python3 {script_rel}",
        "rust": f"bash {script_rel}",
        "r-snakemake": f"Rscript {script_rel}",
        "ts-node": f"node {script_rel}",
    }[lang]
    return f"""# GNU Makefile for {slug} ({archetype}, results-bundle/v1 producer)
VERSION ?= $(shell git describe --tags --always 2>/dev/null || echo "0.1.0-dev")
MIN_CELL_N ?= {min_cell_n}

.PHONY: help stage bundle bundle-strict verify clean

help: ## Show available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {{FS = ":.*?## "}}; {{printf "  \\033[36m%-16s\\033[0m %s\\n", $$1, $$2}}'

stage: ## Run producer script to stage raw metrics & aggregate tables into dist/bundle/
	{runner}

bundle: stage ## Pack and privacy-check results-bundle/v1 (draft mode)
	mskit bundle pack dist/bundle --id {slug} --version "$(VERSION)" --archetype {archetype} --min-cell-n $(MIN_CELL_N) --ro-crate --out "dist/{slug}-$(VERSION).tar.gz"

bundle-strict: stage ## Pack release-grade results-bundle/v1 (fails on dirty tree, PII, host paths, min_cell_n)
	mskit bundle pack dist/bundle --id {slug} --version "$(VERSION)" --archetype {archetype} --min-cell-n $(MIN_CELL_N) --ro-crate --strict --out "dist/{slug}-$(VERSION).tar.gz"

verify: ## Verify staged bundle offline (SHA256SUMS + privacy firewall)
	mskit bundle verify-dir dist/bundle --min-cell-n $(MIN_CELL_N)

clean: ## Remove generated staging artifacts
	rm -rf dist/
"""


def _render_publish_workflow(slug: str, manuscript_repo: str) -> str:
    dispatch_step = ""
    if manuscript_repo:
        dispatch_step = f"""
      - name: Notify paired manuscript repo ({manuscript_repo})
        if: env.NOTIFY_TOKEN != ''
        env:
          NOTIFY_TOKEN: ${{{{ secrets.MANUSCRIPT_DISPATCH_TOKEN }}}}
        run: |
          gh api repos/{manuscript_repo}/dispatches \\
            -f event_type=results-bundle-published \\
            -f client_payload[bundle_id]={slug} \\
            -f client_payload[tag]=${{{{ github.ref_name }}}}
"""
    return f"""name: Publish Results Bundle (results-bundle/v1)

on:
  push:
    tags:
      - "results-v*"

permissions:
  contents: write

jobs:
  publish-bundle:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false

      - uses: astral-sh/setup-uv@v6
        with:
          enable-cache: true

      - name: Verify and pack strict results-bundle/v1
        run: |
          VERSION="${{{{ github.ref_name#results-v }}}}"
          make bundle-strict VERSION="$VERSION"

      - name: Attach immutable bundle tarball to GitHub Release
        env:
          GH_TOKEN: ${{{{ secrets.GITHUB_TOKEN }}}}
        run: |
          VERSION="${{{{ github.ref_name#results-v }}}}"
          gh release create "${{{{ github.ref_name }}}}" \\
            "dist/{slug}-${{VERSION}}.tar.gz" \\
            dist/bundle/manifest.json \\
            dist/bundle/SHA256SUMS \\
            --title "Results Bundle ${{VERSION}}" \\
            --notes "Immutable results-bundle/v1 verified by mskit." \\
            || gh release upload "${{{{ github.ref_name }}}}" "dist/{slug}-${{VERSION}}.tar.gz" --clobber
{dispatch_step}"""


def scaffold_analysis(
    target_dir: Path,
    *,
    archetype: str = "software-benchmark",
    lang: str = "python",
    manuscript_repo: str = "",
    min_cell_n: int = 0,
    force: bool = False,
) -> Path:
    """Scaffold a results-bundle/v1 analysis/benchmark companion repository."""
    if archetype not in ARCHETYPES:
        raise ValueError(f"Unknown archetype {archetype!r}. Choose from: {', '.join(ARCHETYPES)}")
    if lang not in LANGUAGES:
        raise ValueError(f"Unknown language {lang!r}. Choose from: {', '.join(LANGUAGES)}")

    dest = target_dir.resolve()
    if dest.exists() and any(dest.iterdir()) and not force:
        raise FileExistsError(f"Target directory {dest} is not empty (pass --force to overwrite).")

    slug = dest.name
    eff_min_n = (
        min_cell_n
        if min_cell_n > 0
        else (5 if archetype in ("closed-source-ruo", "clinical-cohort") else 0)
    )
    script_rel, script_content = _render_producer_script(slug, lang, archetype)

    _write(
        dest / "AGENTS.md",
        _render_analysis_agents_md(slug, archetype, lang, manuscript_repo, eff_min_n),
    )
    _write(dest / "CLAUDE.md", "Read and follow `AGENTS.md` in full before making any edits.\n")
    _write(dest / "GEMINI.md", "Read and follow `AGENTS.md` in full before making any edits.\n")
    _write(
        dest / ".env.tpl",
        "# Secret-free 1Password reference template (credential-architecture 4-vault taxonomy).\n"
        "# Run with: op run --env-file=.env.tpl -- <command>\n"
        "# Never put Infra-Prod or Clinical secrets into Agent-Dev.\n"
        "NCBI_API_KEY=op://Agent-Dev/NCBI-EUtils/api_key\n",
    )
    _write(
        dest / ".gitignore",
        "data/raw/\nresults/raw/\ndist/\n.env\n.env.*\n!.env.tpl\n!.env.example\n.venv/\n__pycache__/\n",
    )
    _write(dest / script_rel, script_content, executable=True)
    _write(
        dest / "Makefile",
        _render_analysis_makefile(slug, lang, archetype, script_rel, eff_min_n),
    )
    _write(
        dest / ".github" / "workflows" / "bundle-publish.yml",
        _render_publish_workflow(slug, manuscript_repo),
    )
    _write(
        dest / "README.md",
        f"# {slug}\n\n"
        f"Analysis & benchmark producer (`{archetype}`, `{lang}`) emitting sealed **`results-bundle/v1`** packages for downstream Quarto manuscripts via `manuscript-kit`.\n\n"
        "```bash\nmake bundle\nmake verify\n```\n",
    )

    for d in ("data/raw", "results/raw"):
        (dest / d).mkdir(parents=True, exist_ok=True)
        _write(dest / d / ".gitkeep", "")

    return dest
