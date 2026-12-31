# Unified Results Bundle Contract (`results-bundle/v1`) & Analysis Repositories

`results-bundle/v1` is the immutable, cryptographically sealed, PII/IP-scrubbed handoff contract between **analysis / benchmark / cohort / web-DB repositories** and **Quarto manuscript repositories**.

It replaces 100% of git submodules, ad-hoc sibling filesystem paths, and cross-repo Python probe hacks with an **offline-verifiable Gate 0** (`mskit bundle verify`).

---

## 1. Four Clean Repo Archetypes (Zero Git Submodules)

| Archetype | Example Use Cases | Topology | Bundle Transport |
| :--- | :--- | :--- | :--- |
| **`software-benchmark`** | CLI callers, read simulators, ML scorers, web calculators | Public/Private `tool` + `tool-bench`/`tool-sim` → Private `tool-manuscript` | `gh://owner/repo@results-vX.Y.Z/<bundle>.tar.gz` (`committed-light` <2 MB) |
| **`closed-source-ruo`** | Proprietary RUO engines / commercial apps (`eval-kit` for reviewers) | Private engine/app → Private `*-manuscript` | IP-scrubbed, `min_cell_n >= 5`, clean-room `forbidden_terms` checked tarball |
| **`clinical-cohort`** | Single- or multi-center clinical genomics cohorts | Raw PII stays on encrypted/institutional mounts. Single-site: 1 or 2 private repos. Multi-site: 1 bundle per site (`mskit bundle import site_b.tar.gz`) | Collaborator `.tar.gz` drop-in or private GH Release → `data/bundles/<site>/` |
| **`web-database`** | Public curated disease/variant databases | Public DB repo + `mskit bundle fetch-api` → Private `*-manuscript` | Frozen REST API JSON + `*.meta.json` + RO-Crate 1.1 |

---

## 2. Canonical Directory Layout (`results-bundle/v1`)

```text
<bundle_id>-<version>/
├── manifest.json                 # REQUIRED: schema, producer git/binary/config hashes, gates, governance
├── manuscript_results.yml        # REQUIRED: raw typed numeric metrics (ZERO pre-formatted prose!)
├── SHA256SUMS                    # REQUIRED: GNU sha256sum of every file in bundle
├── tables/                       # OPTIONAL: tidy aggregate CSV/TSV tables (zero sample_id/patient_id)
├── figures/
│   ├── data/                     #   aggregated plotting CSVs (enforced min_cell_n)
│   └── rendered/                 #   optional producer-rendered PDF/SVG/PNG
├── provenance/                   # OPTIONAL: software_versions.json, raw_inputs.sha256
└── ro-crate-metadata.json        # OPTIONAL (--ro-crate): W3C RO-Crate 1.1 JSON-LD
```

---

## 3. Scaffolding an Analysis Repository (`mskit analysis init`)

```bash
mskit analysis init ../demo-analyses \
  --archetype software-benchmark \
  --lang python \
  --manuscript-repo acme-lab/demo-manuscript

cd ../demo-analyses
make bundle          # Stages metrics + packs & firewall-checks results-bundle/v1
make bundle-strict   # Fails on dirty git tree, non-PASS gates, PII, host paths, or min_cell_n
make verify          # Offline SHA256SUMS + privacy firewall check
```

Supported `--lang` producers: `python`, `rust`, `r-snakemake`, `ts-node`.

---

## 4. Built-In Fail-Closed Firewall (Runs at BOTH `pack` and `import`/`verify`)

1. **Host Path Scrubber:** Blocks `/home/`, `/Users/`, `/tmp/`, `/data/cephfs`, `/mnt/nas-`, `C:\Users\`.
2. **PII & Raw-Identifier Guard:** Blocks configured PII regexes (`PAT_xxxx`, `SUBJ_xxxx`, plus any institutional patterns added in `manuscript-kit.toml`) AND raw identifier CSV/TSV column headers (`sample_id`, `patient_id`, `case_id`, `donor_id`, `lab_id`, `dob`, `mrn`, `first_name`, `last_name`) unless explicitly allowlisted via `hygiene.allow_pseudonymised_columns`.
3. **`min_cell_n` Disclosure Floor:** Rejects any integer count `0 < val < min_cell_n` in aggregate `tables/` or `figures/data/`.
4. **Clean-Room Forbidden Terms:** Enforces `hygiene.forbidden_terms` (private repo names or clean-room excluded commercial tool names).
5. **Release Honesty (`--strict`):** Rejects `dirty_tree: true`, `gates.verdict == "FAIL"`, `local://` sources, and missing `bundle.lock.json`.

---

## 5. Multi-Bundle Manuscript Consumer (`manuscript-kit.toml`)

```toml
[project]
bundles_dir = "data/bundles"
bundle_lock = "bundle.lock.json"
literature_values_yml = "data/literature-values.yml"   # optional -> {{< var lit.* >}}
config_values_yml = "config/analysis.yml"              # optional -> {{< var config.* >}}

[[bundles]]
namespace = "cohort_a"
source = "gh://acme-lab/cohort-a-analyses@results-v2.1.0/cohort-a-2.1.0.tar.gz"
mode = "committed-light"
min_cell_n = 5

[[bundles]]
namespace = "cohort_b"
source = "local://imports/cohort_b_2026-12-08.tar.gz"
mode = "committed-light"
min_cell_n = 5

[[format_rules]]
pattern = "p_value$"
style = "p_value"

[[format_rules]]
pattern = "_usd$"
style = "usd"
decimals = 2
```

Commands in the manuscript repository:

```bash
mskit bundle fetch                                  # Download, verify, and lock all [[bundles]]
mskit bundle import cohort_b.tar.gz --namespace cohort_b  # Import collaborator tarball directly
mskit bundle verify --strict                        # Gate 0 offline verification
mskit bundle status                                 # Inspect mounted versions, commits & gates
mskit vars generate --from-bundles                  # Merge namespaces + lit/config + fmt.* mirrors
```

In `blueprint/claims.yaml`, assertions can bind directly to mounted bundles with zero upstream checkouts:

```yaml
claims:
  - id: gate-bench-honesty
    section: results
    statement: "Benchmark bundle passed all external oracle gates on a clean commit."
    verifies_bundle:
      namespace: demo_bench
      require_gate_pass: true
      require_clean_tree: true
      require_oracle_verified: true

  - id: res-cohort-yield
    section: results
    verifies_csv:
      bundle: cohort_a
      artifact: tables/summary.csv
      row_query: "stratum == 'overall' and n_cases >= 200"
```
