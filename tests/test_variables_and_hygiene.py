"""Tests for variables generation/validation, small-float guard, hardcoded numbers, and hygiene."""

from __future__ import annotations

from pathlib import Path

from manuscript_kit.config import load_config
from manuscript_kit.hygiene import check_hygiene
from manuscript_kit.scaffold import scaffold_manuscript
from manuscript_kit.variables import audit_hardcoded_numbers, generate_variables, validate_variables


def test_generate_and_validate_variables_and_small_float_guard(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "vars-demo", preset_id="nature-methods")
    src = tmp_path / "manuscript_results.yml"
    src.write_text(
        "cohort:\n  n_samples: 1200\nmetrics:\n  p_value: 0.008\n  recall: 0.96\n", encoding="utf-8"
    )

    generate_variables(
        src, dest / "manuscript" / "_variables.yml", dest / "docs" / "variables_index.md"
    )
    assert (dest / "docs" / "variables_index.md").exists()
    index_txt = (dest / "docs" / "variables_index.md").read_text(encoding="utf-8")
    assert "0.008" in index_txt
    assert "1,200" in index_txt

    # Raw small float in prose must be blocked; fmt.* mirror must pass
    qmd = dest / "manuscript" / "manuscript.qmd"
    qmd.write_text(
        "# Results\n\nP value was {{< var metrics.p_value >}} and {{< var missing.key >}}.\n",
        encoding="utf-8",
    )
    cfg = load_config(dest)
    _, issues = validate_variables(cfg)
    kinds = {i.kind for i in issues}
    assert "small_float" in kinds
    assert "unresolved" in kinds

    qmd.write_text(
        "# Results\n\nP value was {{< var fmt.metrics.p_value >}} across {{< var fmt.cohort.n_samples >}} samples.\n",
        encoding="utf-8",
    )
    (dest / "manuscript" / "supplementary.qmd").write_text(
        "# Supp\n\nN={{< var cohort.n_samples >}}.\n", encoding="utf-8"
    )
    used, clean_issues = validate_variables(cfg)
    assert used == 3
    assert clean_issues == []


def test_hardcoded_number_audit(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "num-demo", preset_id="clinical-cohort")
    (dest / "manuscript" / "manuscript.qmd").write_text(
        "# Results\n\nIn 2022, Fig. 1 showed 94.3% sensitivity across 1,127 patients (chr1, c.428dupC).\n",
        encoding="utf-8",
    )
    issues = audit_hardcoded_numbers(load_config(dest))
    details = " ".join(i.detail for i in issues)
    assert "94.3%" in details
    assert "1,127" in details
    assert "2022" not in details


def test_hygiene_blocks_leaks_pii_slugs_and_placeholders(tmp_path: Path) -> None:
    dest = scaffold_manuscript(
        tmp_path / "hyg-demo", preset_id="ajhg-oup", tool_repo="secret-bench"
    )
    (dest / "manuscript" / "manuscript.qmd").write_text(
        "---\ntitle: Test\n---\n\n"
        "# Results\n\n"
        "Ran claude-opus-4 on secret-bench-sim commit abcdef123456 for patient LB24-00123.\n"
        "See Supplementary Table 1 and [[FILL IN LATER]].\n",
        encoding="utf-8",
    )
    issues = check_hygiene(load_config(dest))
    rules = {i.rule for i in issues}
    assert "llm_model_slug" in rules
    assert "private_repo_ref" in rules
    assert "git_commit_hash" in rules
    assert "pii_pattern" in rules
    assert "forbid_supplementary" in rules
    assert "placeholder:double_bracket" in rules
