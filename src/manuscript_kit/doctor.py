"""Environment and repository health diagnostics (`mskit doctor`)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from manuscript_kit.config import ManuscriptConfig


@dataclass(frozen=True)
class CheckItem:
    name: str
    ok: bool
    detail: str
    required: bool = True


def _tool_version(cmd: list[str]) -> tuple[bool, str]:
    exe = shutil.which(cmd[0])
    if exe is None:
        return False, "not found in PATH"
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
        first = (res.stdout or res.stderr).strip().splitlines()
        return res.returncode == 0, (first[0] if first else exe)
    except Exception as exc:
        return False, str(exc)


def _find_lualatex() -> tuple[bool, str]:
    if shutil.which("lualatex"):
        return _tool_version(["lualatex", "--version"])
    tinytex = Path.home() / ".TinyTeX" / "bin" / "x86_64-linux" / "lualatex"
    if tinytex.exists():
        return True, f"installed via TinyTeX ({tinytex})"
    return False, "not found (install via `quarto install tinytex`)"


def run_doctor(cfg: ManuscriptConfig) -> list[CheckItem]:
    checks: list[CheckItem] = []

    for label, cmd, req in [
        ("quarto", ["quarto", "--version"], True),
        ("pandoc", ["pandoc", "--version"], True),
        ("uv", ["uv", "--version"], True),
        ("vale", ["vale", "--version"], False),
        ("ruff", ["ruff", "--version"], False),
        ("pytest", ["pytest", "--version"], False),
        ("op", ["op", "--version"], False),
        ("gh", ["gh", "--version"], False),
        ("gitleaks", ["gitleaks", "version"], False),
    ]:
        ok, detail = _tool_version(cmd)
        checks.append(CheckItem(label, ok, detail, required=req))

    lua_ok, lua_detail = _find_lualatex()
    checks.append(CheckItem("lualatex", lua_ok, lua_detail, required=False))

    has_cfg = (cfg.root / "manuscript-kit.toml").exists() or (cfg.root / "pyproject.toml").exists()
    checks.append(
        CheckItem(
            "config",
            has_cfg,
            "manuscript-kit.toml / pyproject.toml found"
            if has_cfg
            else "no config file (using defaults)",
            required=False,
        )
    )
    checks.append(
        CheckItem("main_qmd", cfg.resolve(cfg.main_qmd).exists(), cfg.main_qmd, required=False)
    )
    checks.append(
        CheckItem(
            "variables_yml",
            cfg.resolve(cfg.variables_yml).exists(),
            cfg.variables_yml,
            required=False,
        )
    )
    checks.append(
        CheckItem(
            "claims_yaml",
            cfg.resolve(cfg.claims_yaml).exists(),
            cfg.claims_yaml,
            required=False,
        )
    )
    lock_exists = cfg.resolve(cfg.bundle_lock).exists()
    checks.append(
        CheckItem(
            "bundle_lock",
            lock_exists,
            cfg.bundle_lock if lock_exists else "no bundles mounted yet",
            required=False,
        )
    )

    return checks
