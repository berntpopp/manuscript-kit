"""Tests for calibrated structural Prose CI & bundled BerntBioinfo Vale rules."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from manuscript_kit.config import ProseConfig
from manuscript_kit.prose import lint_text, run_vale


def test_prose_recalibrated_rules() -> None:
    qmd = (
        "---\ntitle: Test\n---\n\n"
        "## Results\n\n"
        "We show precise calling across 250 clinical exomes, confirming biallelic variants in 14 probands. "
        "We identified a novel variant in PKD1 across this cohort. "
        "The model separated groups cleanly, highlighting an F1 of 0.98 across regimes.\n"
    )
    issues = lint_text(qmd, filename="sample.qmd")
    rules = [i.rule for i in issues]
    assert "promo-ing-tail" in rules
    assert "gopen-swan-sv" not in rules
    assert "novel-hype" not in rules


def test_prose_optional_semicolons_and_8gram_seams() -> None:
    gram = "this exact eight word clause repeats across sections"
    qmd = (
        "## Introduction\n\n"
        f"We noted that {gram} in practice; recall stayed high.\n\n"
        "## Discussion\n\n"
        f"In summary {gram} without cleanup.\n"
    )
    issues_default = lint_text(qmd, filename="s.qmd")
    assert any(i.rule == "seam-8gram" for i in issues_default)
    assert not any(i.rule == "no-semicolons" for i in issues_default)

    issues_semi = lint_text(qmd, filename="s.qmd", prose_cfg=ProseConfig(no_semicolons=True))
    assert any(i.rule == "no-semicolons" for i in issues_semi)


@pytest.mark.skipif(shutil.which("vale") is None, reason="vale binary not installed")
def test_bundled_vale_config_catches_slop_and_respects_qmd(tmp_path: Path) -> None:
    f = tmp_path / "slop.qmd"
    f.write_text(
        "---\ntitle: Demo\n---\n\n"
        "## Discussion\n\n"
        "Crucially, this pivotal paradigm—enabled via claude-opus-4—works, enabling 0.98 precision.\n",
        encoding="utf-8",
    )
    # Use a temp ini without external Journals package so test runs 100% offline!
    ini = tmp_path / ".vale.ini"
    styles_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "manuscript_kit"
        / "assets"
        / "vale"
        / "styles"
    )
    ini.write_text(
        f"StylesPath = {styles_dir}\nMinAlertLevel = warning\n[formats]\nqmd = md\n[*.{{qmd,md}}]\nBasedOnStyles = BerntBioinfo\n",
        encoding="utf-8",
    )
    code, data = run_vale([f], vale_ini=ini)
    assert code == 1
    checks = {a["Check"] for alerts in data.values() for a in alerts}
    assert "BerntBioinfo.ThroatClearing" in checks
    assert "BerntBioinfo.ExcessVocabulary" in checks
    assert "BerntBioinfo.EmDash" in checks
    assert "BerntBioinfo.WorkflowNarration" in checks
    assert "BerntBioinfo.ParticipialSlopTail" in checks
