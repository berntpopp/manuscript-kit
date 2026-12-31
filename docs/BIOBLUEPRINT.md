# BioBlueprint: Executable Claim Ledgers (`blueprint/claims.yaml`)

## Why BioBlueprint?

`{{< var >}}` keeps numbers synchronized on data refresh, **but surrounding English comparatives (*"highest"*, *"outperformed"*, *"exceeded"*) can silently become false for months** while CI stays green. Inspired by Terence Tao's `LeanBlueprint` (`checkdecls`), **`blueprint/claims.yaml`** is the single canonical executable claim-ledger contract.

## Supported Verifier Types

All expressions use a safe AST evaluator (`manuscript_kit.claims.safe_eval_expr` — zero `eval()`/`exec()`):

```yaml
claims:
  - id: alg-strand-invariance
    section: methods
    depends_on: []
    statement: "Motif scoring is invariant to read strand orientation."
    verifies_code:
      repo: "../demo-tool"
      cargo_test: "strand_orientation_invariance"

  - id: res-muc1-recall
    section: results
    depends_on: [alg-strand-invariance]
    statement: "Caller achieves >=98% recall at 30x and strictly outperforms baseline."
    verifies_metrics:
      # Optional: defaults to manuscript/_variables.yml
      source: "manuscript/_variables.yml"
      assertions:
        - "metrics.recall_30x >= 0.98"
        - "metrics.recall_30x > metrics.baseline_recall_30x"
      binds_variables:
        - "fmt.metrics.recall_30x"

  - id: res-survival-csv
    section: results
    statement: "Hazard ratio CI excludes 1.0 in years 0-5."
    verifies_csv:
      artifact: "data/cox_period_hrs.csv"
      row_query: "period == '0-5 years' and hr_ci_lower > 1.0"
      min_rows: 1

  - id: lit-prior-cohort
    section: introduction
    statement: "Prior cohort citation exists in Zotero-exported BibTeX."
    verifies_citation:
      keys: [smith2022cohort]

  - id: pin-results-hash
    section: methods
    statement: "Pinned results artifact matches SHA-256 prefix."
    verifies_file_hash:
      path: "manuscript/_variables.yml"
      sha256: "deadbeef"
```

## DAG Node Colors (`mskit claims dag`)

- **GREEN:** All verifiers pass and `planned: false`.
- **BLUE:** `planned: true` (or no verifier yet), but **all `depends_on` predecessors are GREEN** → ready to implement or run next!
- **ORANGE:** `planned: true` with unverified upstream dependencies.
- **RED:** One or more assertions, symbols, citations, or hashes **failed** → blocks CI (`exit 1`).
