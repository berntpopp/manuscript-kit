"""End-to-end tests for CLI, presets, doctor, and `mskit init` across all 6 presets."""

from __future__ import annotations

from pathlib import Path

import pytest

from manuscript_kit.cli import main
from manuscript_kit.config import load_config
from manuscript_kit.presets import PRESETS, get_preset
from manuscript_kit.scaffold import scaffold_manuscript


def test_all_six_presets_registered() -> None:
    expected = {
        "nature-methods",
        "ajhg-oup",
        "kidney-international",
        "bioinformatics-appnote",
        "fsig-forensic",
        "clinical-cohort",
    }
    assert set(PRESETS) == expected


def test_unknown_preset_raises() -> None:
    with pytest.raises(KeyError, match="Unknown preset"):
        get_preset("nonexistent-journal")


@pytest.mark.parametrize("preset_id", sorted(PRESETS))
def test_scaffold_and_mskit_check_pass_for_every_preset(tmp_path: Path, preset_id: str) -> None:
    dest = tmp_path / f"demo-{preset_id}"
    scaffold_manuscript(
        dest,
        preset_id=preset_id,
        title=f"Demo Paper for {preset_id}",
        zotero_id="1234567",
        tool_repo="demo-tool",
    )
    assert (dest / "manuscript-kit.toml").exists()
    assert (dest / "AGENTS.md").exists()
    assert (dest / "CLAUDE.md").exists()
    assert (dest / "GEMINI.md").exists()
    assert (dest / "AI_DISCLOSURE.md").exists()
    assert (dest / "blueprint" / "claims.yaml").exists()
    assert (dest / "assets" / "templates" / "reference.docx").exists()
    assert (dest / "manuscript" / "partials" / "title.tex").exists()
    assert (dest / ".agents" / "skills" / "ccc-section-draft" / "SKILL.md").exists()

    if preset_id == "fsig-forensic":
        assert (dest / "manuscript" / "highlights.qmd").exists()
        assert (dest / "manuscript" / "_quarto-anonymous.yml").exists()
    if preset_id == "ajhg-oup":
        assert (dest / "manuscript" / "_quarto-report.yml").exists()
    if preset_id == "kidney-international":
        assert (dest / "manuscript" / "_quarto-kir.yml").exists()

    cfg = load_config(dest)
    assert cfg.preset == preset_id
    assert cfg.zotero.library_id == "1234567"

    # Full 4-gate `mskit check` MUST pass cleanly on every freshly scaffolded repo!
    rc = main(["--root", str(dest), "check"])
    assert rc == 0


def test_cli_presets_and_doctor(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert main(["presets"]) == 0
    out = capsys.readouterr().out
    assert "nature-methods" in out
    assert "ajhg-oup" in out

    # Doctor checks local toolchain cleanly
    rc = main(["--root", str(tmp_path), "doctor"])
    assert rc in (0, 1)
