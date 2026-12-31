"""Tests for BioBlueprint (`blueprint/claims.yaml`) verifier & DAG coloring."""

from __future__ import annotations

import hashlib
from pathlib import Path

from manuscript_kit.claims import render_dag_mermaid, verify_claims
from manuscript_kit.config import load_config
from manuscript_kit.scaffold import scaffold_manuscript


def test_claims_all_verifier_types_and_dag_colors(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "bp-demo", preset_id="nature-methods")

    # Create a fake paired tool repo with a Rust test symbol
    tool_dir = tmp_path / "demo-tool"
    (tool_dir / "src").mkdir(parents=True)
    (tool_dir / "src" / "lib.rs").write_text(
        "#[test]\nfn strand_invariance_ok() {}\n", encoding="utf-8"
    )

    # Create a CSV artifact & compute its hash
    csv_path = dest / "data" / "results.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_text(
        "period,hr_ci_lower,hr_ci_upper\n0-5 years,1.15,2.10\n5-10 years,0.80,1.25\n",
        encoding="utf-8",
    )
    csv_sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()[:16]

    (dest / "blueprint" / "claims.yaml").write_text(
        f"""claims:
  - id: code-test
    section: methods
    statement: "Rust strand test exists."
    verifies_code:
      repo: "../demo-tool"
      cargo_test: "genotyper::strand_invariance_ok"

  - id: csv-and-hash
    section: results
    depends_on: [code-test]
    statement: "0-5y HR CI exceeds 1.0 and CSV matches pinned hash."
    verifies_csv:
      artifact: "data/results.csv"
      row_query: "period == '0-5 years' and hr_ci_lower > 1.0"
    verifies_file_hash:
      path: "data/results.csv"
      sha256: "{csv_sha}"

  - id: relational-flip
    section: results
    statement: "Fails when baseline beats primary."
    verifies_metrics:
      assertions:
        - "metrics.baseline_score > metrics.primary_score"

  - id: next-ready
    section: discussion
    depends_on: [csv-and-hash]
    planned: true
    statement: "Ready to implement once csv-and-hash is GREEN -> BLUE."
""",
        encoding="utf-8",
    )

    results = verify_claims(load_config(dest))
    status_by_id = {r.claim_id: r.status for r in results}
    assert status_by_id["code-test"] == "GREEN"
    assert status_by_id["csv-and-hash"] == "GREEN"
    assert status_by_id["relational-flip"] == "RED"
    assert status_by_id["next-ready"] == "BLUE"

    mermaid = render_dag_mermaid(results)
    assert "flowchart TD" in mermaid
    assert "code_test --> csv_and_hash" in mermaid
    assert ":::blue" in mermaid
    assert ":::red" in mermaid
