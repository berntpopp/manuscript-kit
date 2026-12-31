"""Variable generation (single-source or multi-bundle), rich scientific formatting, {{< var >}} validation, and hardcoded-number auditing."""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import subprocess
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import yaml

from manuscript_kit.bundles import find_metrics_file, sha256_file
from manuscript_kit.config import FormatRule, ManuscriptConfig

VAR_RE = re.compile(r"\{\{<\s*var\s+([A-Za-z0-9_.\[\]-]+)\s*>\}\}")
MINUS = "−"

# Numbers allowed literally in prose (HGVS/chromosome/gene/unit/version/year/figure/table refs)
ALLOWED_NUMBER_CONTEXT = re.compile(
    r"(?:(?:Fig(?:ure)?|Table|Supplementary\s+(?:Fig(?:ure)?|Table)|Supplemental\s+(?:Fig(?:ure)?|Table)|"
    r"Section|Step|Phase|Wave|Tier|Class|Stage|Grade|Type|Batch|Cohort|Case|Individual|Patient|Family|Exon|Intron|"
    r"Chromosome|chr|GRCh|hg|v|version|release|ISO|IEEE|RFC|ACMG|SF|PanelApp|ClinVar|gnomAD|GTEx|STRING|OMIM|PMID|PMC|DOI|"
    r"HP:|MONDO:|ORPHA:|NM_|NP_|ENST|ENSG)\s*\.?\s*[0-9]+|"
    r"[cgpmr]\.[0-9]+|"
    r"\b(?:19|20)\d{2}\b|"
    r"\b[0-9]+(?:bp|kb|Mb|Gb|mm|cm|nm|dpi|pt|x|×|h|min|s|ms|GB|MB|KB|TB)\b|"
    r"(?<![\d.,])[1-9](?![\d.,%]))",
    re.I,
)
RAW_METRIC_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\d+\.\d+|\d{1,3}(?:,\d{3})+|\d{2,})(?:%)?(?![A-Za-z0-9_.-])"
)


@dataclass(frozen=True)
class VariableIssue:
    file: str
    kind: str  # "unresolved" | "small_float" | "hardcoded_number"
    detail: str


def resolve_dotted(data: Any, path: str) -> tuple[bool, Any]:
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def flatten_dict(data: Any, prefix: str = "") -> list[tuple[str, Any]]:
    rows: list[tuple[str, Any]] = []
    if isinstance(data, dict):
        for k, v in data.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                rows.extend(flatten_dict(v, key))
            else:
                rows.append((key, v))
    return rows


def _round_half_up(value: float, decimals: int) -> str:
    q = Decimal("1") if decimals <= 0 else Decimal("1." + "0" * decimals)
    d = Decimal(str(value)).quantize(q, rounding=ROUND_HALF_UP)
    s = f"{d:f}"
    if s.startswith("-"):
        return MINUS + s[1:]
    return s


def format_plain_decimal(value: float) -> str:
    """Format small floats cleanly without scientific notation (prevents Pandoc 8.0e-3 bugs)."""
    if value == 0.0:
        return "0"
    if abs(value) < 0.0001:
        raw = _round_half_up(value, 6).rstrip("0").rstrip(".")
    elif abs(value) < 0.01:
        raw = _round_half_up(value, 4).rstrip("0").rstrip(".")
    else:
        raw = _round_half_up(value, 3).rstrip("0").rstrip(".")
    return raw


def format_metric_value(
    value: int | float,
    *,
    style: str = "auto",
    decimals: int = 2,
    signed: bool = False,
    unit: str = "",
) -> str:
    """Format a scalar metric using Decimal ROUND_HALF_UP, Unicode minus, and Pandoc-safe notation."""
    eff_style = style
    if eff_style == "auto" and unit:
        unit_map = {
            "pct": "pct",
            "percent": "pct",
            "usd": "usd",
            "p_value": "p_value",
            "tokens_k": "tokens_k",
            "proportion": "fixed",
            "count": "int_comma",
        }
        eff_style = unit_map.get(unit.lower(), "auto")

    if eff_style == "p_value":
        f = float(value)
        if f < 0.0001:
            return "< 0.0001"
        if f < 0.001:
            return "< 0.001"
        return _round_half_up(f, 3)

    if eff_style == "int_comma":
        n = int(round(float(value)))
        prefix = "+" if (signed and n > 0) else (MINUS if n < 0 else "")
        return f"{prefix}{abs(n):,}"

    if eff_style == "usd":
        f = float(value)
        prefix = "+" if (signed and f > 0) else (MINUS if f < 0 else "")
        return f"{prefix}${_round_half_up(abs(f), decimals)}"

    if eff_style == "tokens_k":
        f = float(value)
        return f"{_round_half_up(f, decimals)}k"

    if eff_style == "pct":
        f = float(value)
        s = _round_half_up(f, decimals)
        if signed and f > 0:
            s = "+" + s
        return f"{s}%"

    if eff_style == "sci":
        f = float(value)
        if f == 0.0:
            return "0"
        exp = math.floor(math.log10(abs(f)))
        mant = f / (10**exp)
        exp_str = f"{MINUS}{abs(exp)}" if exp < 0 else str(exp)
        mant_str = _round_half_up(mant, decimals)
        if signed and f > 0:
            mant_str = "+" + mant_str
        return f"{mant_str} × 10^{exp_str}^"

    if eff_style == "pow10":
        f = float(value)
        if f <= 0:
            return "0"
        exp = round(math.log10(f))
        exp_str = f"{MINUS}{abs(exp)}" if exp < 0 else str(exp)
        return f"10^{exp_str}^"

    if eff_style == "fixed":
        f = float(value)
        s = _round_half_up(f, decimals)
        if signed and f > 0:
            s = "+" + s
        return s

    # Default "auto"
    if isinstance(value, int) and not isinstance(value, bool):
        prefix = "+" if (signed and value > 0) else (MINUS if value < 0 else "")
        return f"{prefix}{abs(value):,}"
    f = float(value)
    s = format_plain_decimal(f) if 0 < abs(f) < 0.1 else _round_half_up(f, decimals)
    if signed and f > 0 and not s.startswith("+"):
        s = "+" + s
    return s


def format_ci_range(
    lo: float, hi: float, *, style: str = "fixed", decimals: int = 3, unit: str = ""
) -> str:
    """Format a 95% CI range using en-dash for non-negative bounds and 'to' when either bound is negative."""
    s_lo = format_metric_value(lo, style=style, decimals=decimals, unit=unit)
    s_hi = format_metric_value(hi, style=style, decimals=decimals, unit=unit)
    sep = " to " if (lo < 0 or hi < 0) else "–"
    return f"{s_lo}{sep}{s_hi}"


def _match_format_rule(key_path: str, rules: tuple[FormatRule, ...]) -> FormatRule | None:
    for rule in rules:
        if re.search(rule.pattern, key_path):
            return rule
    return None


def _is_structured_metric(val: Any) -> bool:
    return (
        isinstance(val, dict)
        and "value" in val
        and isinstance(val["value"], (int, float))
        and not isinstance(val["value"], bool)
    )


def build_fmt_mirrors(
    data: dict[str, Any],
    *,
    rules: tuple[FormatRule, ...] = (),
    prefix: str = "",
) -> dict[str, Any]:
    """Create plain-string fmt.* mirrors for numeric values and structured metric objects."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if k in ("meta", "fmt") and not prefix:
            continue
        full_key = f"{prefix}.{k}" if prefix else str(k)
        if _is_structured_metric(v):
            rule = _match_format_rule(full_key, rules)
            unit = str(v.get("unit", ""))
            prec = int(
                v.get("precision", rule.decimals if rule else (3 if unit == "proportion" else 2))
            )
            style = rule.style if rule else "auto"
            signed = rule.signed if rule else False
            out[k] = format_metric_value(
                v["value"], style=style, decimals=prec, signed=signed, unit=unit
            )
            if (
                "ci_lo" in v
                and "ci_hi" in v
                and isinstance(v["ci_lo"], (int, float))
                and isinstance(v["ci_hi"], (int, float))
            ):
                ci_style = style if style != "auto" else "fixed"
                out[f"{k}_ci"] = format_ci_range(
                    float(v["ci_lo"]), float(v["ci_hi"]), style=ci_style, decimals=prec, unit=unit
                )
        elif isinstance(v, dict):
            sub = build_fmt_mirrors(v, rules=rules, prefix=full_key)
            if sub:
                out[k] = sub
        elif isinstance(v, bool):
            continue
        elif isinstance(v, (int, float)):
            rule = _match_format_rule(full_key, rules)
            if rule is not None:
                out[k] = format_metric_value(
                    v, style=rule.style, decimals=rule.decimals, signed=rule.signed
                )
            else:
                out[k] = format_metric_value(v)
    return out


def _git_head(directory: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else "unknown"
    except OSError:
        return "unknown"


def _write_vars_and_index(
    result: dict[str, Any],
    dest_vars_yml: Path,
    dest_index_md: Path | None,
    source_label: str,
) -> None:
    dest_vars_yml.parent.mkdir(parents=True, exist_ok=True)
    header = "# AUTO-GENERATED by `mskit vars generate` — NEVER hand-edit.\n"
    dest_vars_yml.write_text(
        header + yaml.safe_dump(result, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    if dest_index_md is not None:
        dest_index_md.parent.mkdir(parents=True, exist_ok=True)
        meta = result.get("meta", {})
        lines = [
            "# Manuscript Variables Index",
            "",
            f"*Auto-generated from `{source_label}` on {meta.get('generated', '')}.*",
            "",
            "| Shortcode | Rendered Value |",
            "| :--- | :--- |",
        ]
        for key, val in flatten_dict(result):
            if key.startswith("meta."):
                continue
            lines.append(f"| `{{{{< var {key} >}}}}` | `{val}` |")
        dest_index_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_variables(
    source_yml: Path,
    dest_vars_yml: Path,
    dest_index_md: Path | None = None,
    *,
    format_rules: tuple[FormatRule, ...] = (),
) -> dict[str, Any]:
    """Read upstream manuscript_results.yml, inject provenance + fmt.* mirrors, write _variables.yml + index."""
    raw = yaml.safe_load(source_yml.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {source_yml}")

    result: dict[str, Any] = dict(raw)
    meta = dict(result.get("meta", {})) if isinstance(result.get("meta"), dict) else {}
    meta.setdefault("generated", dt.date.today().isoformat())
    meta["source_file"] = source_yml.name
    meta["source_commit"] = _git_head(source_yml.parent)
    result["meta"] = meta
    result["fmt"] = build_fmt_mirrors(result, rules=format_rules)

    _write_vars_and_index(
        result,
        dest_vars_yml,
        dest_index_md,
        f"{source_yml.name} ({meta['source_commit'][:12]})",
    )
    return result


def generate_variables_from_bundles(cfg: ManuscriptConfig) -> dict[str, Any]:
    """Merge all mounted results-bundle/v1 namespaces (+ optional lit/config overlays) into _variables.yml."""
    bundles_root = cfg.resolve(cfg.bundles_dir)
    if not bundles_root.exists():
        raise FileNotFoundError(f"Bundles directory not found: {bundles_root}")

    bdirs = sorted(
        p for p in bundles_root.iterdir() if p.is_dir() and (p / "manifest.json").exists()
    )
    if not bdirs:
        raise FileNotFoundError(f"No results-bundle/v1 bundles found under {bundles_root}")

    merged: dict[str, Any] = {}
    bundles_meta: dict[str, Any] = {}

    for bdir in bdirs:
        ns = bdir.name
        manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
        metrics_path = find_metrics_file(bdir)
        if metrics_path is None:
            raise FileNotFoundError(f"Bundle '{ns}' missing manuscript_results.yml / metrics.yml")
        raw = yaml.safe_load(metrics_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Bundle '{ns}' metrics YAML must be a mapping")
        # Strip envelope header keys so namespace contains clean metrics
        ns_data = {
            k: v for k, v in raw.items() if k not in ("schema", "bundle_id", "version", "meta")
        }
        merged[ns] = ns_data
        bundles_meta[ns] = {
            "bundle_id": manifest.get("bundle_id", ns),
            "version": manifest.get("version", "unknown"),
            "producer_commit": manifest.get("producer", {}).get("commit", "unknown"),
            "manifest_sha256": sha256_file(bdir / "manifest.json"),
        }

    if cfg.literature_values_yml:
        lit_path = cfg.resolve(cfg.literature_values_yml)
        if lit_path.exists():
            lit_data = yaml.safe_load(lit_path.read_text(encoding="utf-8"))
            if isinstance(lit_data, dict):
                merged["lit"] = lit_data

    if cfg.config_values_yml:
        cfg_path = cfg.resolve(cfg.config_values_yml)
        if cfg_path.exists():
            cfg_data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
            if isinstance(cfg_data, dict):
                merged["config"] = cfg_data

    merged["meta"] = {
        "generated": dt.date.today().isoformat(),
        "mode": "results-bundle/v1",
        "bundles": bundles_meta,
    }
    merged["fmt"] = build_fmt_mirrors(merged, rules=cfg.format_rules)

    dest_vars = cfg.resolve(cfg.variables_yml)
    dest_idx = cfg.resolve(cfg.variables_index_md)
    _write_vars_and_index(
        merged, dest_vars, dest_idx, f"{len(bdirs)} bundle(s): {', '.join(bundles_meta)}"
    )
    return merged


def validate_variables(cfg: ManuscriptConfig) -> tuple[int, list[VariableIssue]]:
    """Validate every {{< var path >}} resolves in _variables.yml and no raw small float is used."""
    vars_path = cfg.resolve(cfg.variables_yml)
    if not vars_path.exists():
        return 0, [VariableIssue(cfg.variables_yml, "unresolved", f"Missing {cfg.variables_yml}")]

    data = yaml.safe_load(vars_path.read_text(encoding="utf-8")) or {}
    used: set[str] = set()
    issues: list[VariableIssue] = []

    for qmd in cfg.qmd_files:
        text = qmd.read_text(encoding="utf-8")
        rel = str(qmd.relative_to(cfg.root))
        for m in VAR_RE.finditer(text):
            key = m.group(1)
            used.add(key)
            ok, val = resolve_dotted(data, key)
            if not ok:
                issues.append(VariableIssue(rel, "unresolved", f"{{{{< var {key} >}}}}"))
            elif isinstance(val, float) and not isinstance(val, bool) and 0 < abs(val) < 0.1:
                issues.append(
                    VariableIssue(
                        rel,
                        "small_float",
                        f"{{{{< var {key} >}}}}={val} renders as e-notation in Pandoc; use {{{{< var fmt.{key} >}}}}",
                    )
                )
    return len(used), issues


def audit_hardcoded_numbers(
    cfg: ManuscriptConfig, allowlist: set[str] | None = None
) -> list[VariableIssue]:
    """Flag un-parameterized multi-digit/decimal metrics in .qmd prose (outside frontmatter/code/tables/vars)."""
    allowed = allowlist or set()
    issues: list[VariableIssue] = []

    for qmd in cfg.qmd_files:
        raw = qmd.read_text(encoding="utf-8")
        rel = str(qmd.relative_to(cfg.root))

        def _sp(m: re.Match[str]) -> str:
            return "\n" * m.group(0).count("\n")

        body = re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", _sp, raw, flags=re.S)
        body = re.sub(r"```.*?```", _sp, body, flags=re.S)
        body = re.sub(r"<!--.*?-->", _sp, body, flags=re.S)

        for idx, line in enumerate(body.splitlines(), 1):
            s = line.strip()
            if not s or s.startswith(("#", "|", ":::", "![")):
                continue
            cleaned = VAR_RE.sub("", s)
            cleaned = re.sub(r"\[(?:[^\[\]]*@[A-Za-z0-9_.:-]+[^\[\]]*)\]", "", cleaned)
            cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
            cleaned = ALLOWED_NUMBER_CONTEXT.sub("", cleaned)
            for m in RAW_METRIC_RE.finditer(cleaned):
                token = m.group(0)
                if token in allowed:
                    continue
                issues.append(
                    VariableIssue(
                        f"{rel}:{idx}",
                        "hardcoded_number",
                        f"Literal metric '{token}' in prose — inject via {{{{< var ... >}}}} or document in allowlist",
                    )
                )
    return issues
