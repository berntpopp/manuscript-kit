"""Real Pandoc AST tests for the canonical Quarto Lua filters + asset parity check."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_FILTERS = REPO_ROOT / "_extensions" / "berntpopp" / "manuscript-kit" / "filters"
PKG_FILTERS = REPO_ROOT / "src" / "manuscript_kit" / "assets" / "quarto" / "filters"


def test_extension_and_package_lua_filters_are_byte_identical() -> None:
    ext_names = sorted(p.name for p in EXT_FILTERS.glob("*.lua"))
    pkg_names = sorted(p.name for p in PKG_FILTERS.glob("*.lua"))
    assert ext_names == pkg_names
    for name in ext_names:
        assert (EXT_FILTERS / name).read_bytes() == (PKG_FILTERS / name).read_bytes()


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc not installed")
def test_placeholder_highlight_preserves_single_word_cakut() -> None:
    md = "Patients with [CAKUT] and [[NEEDS VERIFICATION]] plus TODO.\n"
    res = subprocess.run(
        [
            "pandoc",
            "--from=markdown",
            "--to=html",
            f"--lua-filter={EXT_FILTERS / 'placeholder-highlight.lua'}",
        ],
        input=md,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[CAKUT]" in res.stdout
    assert 'background-color: #ffff00">[[NEEDS VERIFICATION]]' in res.stdout
    assert 'background-color: #ffff00">TODO' in res.stdout
    assert 'background-color: #ffff00">[CAKUT]' not in res.stdout


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc not installed")
def test_wordcount_lua_respects_custom_wordcount_sections() -> None:
    md = (
        "---\n"
        "wordcount-sections:\n"
        "  - introduction\n"
        "  - results\n"
        "---\n\n"
        "# Introduction\n\nOne two three.\n\n"
        "# Methods\n\nFour five six seven.\n\n"
        "# Results\n\nEight nine.\n"
    )
    res = subprocess.run(
        [
            "pandoc",
            "--from=markdown",
            "--to=markdown",
            f"--lua-filter={EXT_FILTERS / 'wordcount.lua'}",
        ],
        input=md,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Introduction (3 words)" in res.stdout
    assert "Results (2 words)" in res.stdout
    # Methods excluded by wordcount-sections -> must NOT get "(4 words)"!
    assert "Methods (4 words)" not in res.stdout
