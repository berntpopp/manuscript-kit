"""BioBlueprint: compiler-checked scientific claim ledger (`blueprint/claims.yaml`) & DAG renderer.

Unifies declarative claim checks, relational metric assertions, CSV row queries,
results-bundle/v1 gate verification, and MCP/literature grounding into ONE canonical YAML schema with safe AST evaluation.
"""

from __future__ import annotations

import ast
import csv
import hashlib
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from manuscript_kit.bundles import find_metrics_file, verify_single_bundle_dir
from manuscript_kit.config import ManuscriptConfig
from manuscript_kit.variables import resolve_dotted

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}
_CMP_OPS: dict[type[ast.cmpop], Any] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


def safe_eval_expr(expr: str, env: dict[str, Any]) -> Any:
    """Safely evaluate a quantitative/relational assertion expression over a nested YAML dict."""
    tree = ast.parse(expr, mode="eval")

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            raise KeyError(f"Unknown variable '{node.id}'")
        if isinstance(node, ast.Attribute):
            base = _eval(node.value)
            if isinstance(base, dict) and node.attr in base:
                return base[node.attr]
            raise KeyError(f"Missing attribute '{node.attr}'")
        if isinstance(node, ast.Subscript):
            base = _eval(node.value)
            key = _eval(node.slice)
            return base[key]
        if isinstance(node, ast.List):
            return [_eval(e) for e in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(_eval(e) for e in node.elts)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.USub):
                return -_eval(node.operand)
            if isinstance(node.op, ast.Not):
                return not _eval(node.operand)
            raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            op = _BIN_OPS.get(type(node.op))
            if op is None:
                raise ValueError(f"Unsupported binary op: {type(node.op).__name__}")
            return op(_eval(node.left), _eval(node.right))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(_eval(v) for v in node.values)
            if isinstance(node.op, ast.Or):
                return any(_eval(v) for v in node.values)
            raise ValueError(f"Unsupported bool op: {type(node.op).__name__}")
        if isinstance(node, ast.Compare):
            left = _eval(node.left)
            for op_node, comp in zip(node.ops, node.comparators, strict=True):
                right = _eval(comp)
                fn = _CMP_OPS.get(type(op_node))
                if fn is None:
                    raise ValueError(
                        f"Unsupported comparison: {type(node.op_node).__name__ if hasattr(node, 'op_node') else type(op_node).__name__}"
                    )
                if not fn(left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            allowed_fns: dict[str, Callable[..., Any]] = {
                "abs": abs,
                "len": len,
                "min": min,
                "max": max,
                "round": round,
            }
            if node.func.id in allowed_fns:
                args = [_eval(a) for a in node.args]
                return allowed_fns[node.func.id](*args)
            raise ValueError(f"Disallowed function call: {node.func.id}")
        raise ValueError(f"Disallowed AST node: {type(node).__name__}")

    return _eval(tree)


def _coerce_csv_value(raw: str) -> Any:
    s = raw.strip()
    if s == "" or s.lower() in ("na", "nan", "null", "none"):
        return None
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


@dataclass
class ClaimResult:
    claim_id: str
    section: str
    statement: str
    status: str  # "GREEN" | "BLUE" | "ORANGE" | "RED" | "SKIPPED"
    depends_on: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    checks_passed: int = 0


def _verify_code_symbol(root: Path, spec: dict[str, Any]) -> tuple[bool, str]:
    repo_rel = spec.get("repo", ".")
    repo_dir = (root / repo_rel).resolve()
    if not repo_dir.exists():
        return False, f"code repo missing: {repo_rel}"
    symbol = spec.get("test_symbol") or spec.get("cargo_test") or spec.get("pytest_test")
    if not symbol:
        return True, "no symbol specified"
    leaf = str(symbol).split("::")[-1]
    exts = (".rs", ".py", ".ts", ".js")
    for p in repo_dir.rglob("*"):
        if any(
            part in (".git", "target", ".venv", "node_modules", "__pycache__") for part in p.parts
        ):
            continue
        if p.is_file() and p.suffix in exts:
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if re.search(rf"\b(?:fn|def)\s+{re.escape(leaf)}\b", content):
                return True, f"found {leaf} in {p.relative_to(repo_dir)}"
    return False, f"test symbol '{symbol}' not found in {repo_rel}"


def verify_claims(cfg: ManuscriptConfig) -> list[ClaimResult]:
    """Verify every claim in blueprint/claims.yaml and compute DAG node colors (GREEN/BLUE/ORANGE/RED)."""
    claims_path = cfg.resolve(cfg.claims_yaml)
    if not claims_path.exists():
        return []

    doc = yaml.safe_load(claims_path.read_text(encoding="utf-8")) or {}
    claims_raw = doc.get("claims", [])
    if not isinstance(claims_raw, list):
        raise ValueError(f"Expected 'claims:' list in {claims_path}")

    vars_path = cfg.resolve(cfg.variables_yml)
    vars_data = yaml.safe_load(vars_path.read_text(encoding="utf-8")) if vars_path.exists() else {}
    if not isinstance(vars_data, dict):
        vars_data = {}

    bib_path = cfg.resolve(cfg.zotero.bib_path)
    bib_text = bib_path.read_text(encoding="utf-8", errors="ignore") if bib_path.exists() else ""

    results: list[ClaimResult] = []
    by_id: dict[str, ClaimResult] = {}

    for entry in claims_raw:
        cid = str(entry.get("id", "unnamed"))
        section = str(entry.get("section", "unspecified"))
        statement = str(entry.get("statement", ""))
        deps = [str(d) for d in entry.get("depends_on", [])]
        planned = bool(entry.get("planned", False))

        errors: list[str] = []
        passed = 0
        has_verifier = False

        # 1. verifies_metrics (YAML numeric/relational assertions + bundle support + variable binding check)
        vm = entry.get("verifies_metrics")
        if isinstance(vm, dict):
            has_verifier = True
            bundle_ns = vm.get("bundle")
            src = vm.get("source")
            if bundle_ns:
                bdir = cfg.resolve(cfg.bundles_dir) / str(bundle_ns)
                mpath = (bdir / str(src)) if src else find_metrics_file(bdir)
                metric_env = (
                    yaml.safe_load(mpath.read_text(encoding="utf-8"))
                    if (mpath is not None and mpath.exists())
                    else None
                )
                if not isinstance(metric_env, dict):
                    errors.append(f"bundle metrics missing or invalid for namespace '{bundle_ns}'")
                    metric_env = {}
            elif src:
                src_path = cfg.resolve(str(src))
                metric_env = (
                    yaml.safe_load(src_path.read_text(encoding="utf-8"))
                    if src_path.exists()
                    else None
                )
                if not isinstance(metric_env, dict):
                    errors.append(f"metrics source missing or invalid: {src}")
                    metric_env = {}
            else:
                metric_env = vars_data

            for expr in vm.get("assertions", []):
                try:
                    ok = bool(safe_eval_expr(str(expr), metric_env))
                    if ok:
                        passed += 1
                    else:
                        errors.append(f"assertion failed: {expr}")
                except Exception as exc:
                    errors.append(f"assertion error ({expr}): {exc}")

            for vkey in vm.get("binds_variables", []):
                ok_var, _ = resolve_dotted(vars_data, str(vkey))
                if ok_var:
                    passed += 1
                else:
                    errors.append(f"bound variable missing in _variables.yml: {vkey}")

        # 2. verifies_csv (zero-pandas CSV/TSV row filter assertion; supports bundle: <ns>)
        vcsv = entry.get("verifies_csv")
        if isinstance(vcsv, dict):
            has_verifier = True
            bundle_ns = vcsv.get("bundle")
            art = str(vcsv.get("artifact", ""))
            csv_path = (
                (cfg.resolve(cfg.bundles_dir) / str(bundle_ns) / art)
                if bundle_ns
                else cfg.resolve(art)
            )
            if not csv_path.exists():
                if vcsv.get("skip_if_missing", False):
                    pass
                else:
                    errors.append(f"CSV artifact missing: {art}")
            else:
                delim = "\t" if csv_path.suffix.lower() == ".tsv" else ","
                with csv_path.open(encoding="utf-8", newline="") as fh:
                    rows = [
                        {k: _coerce_csv_value(v) for k, v in row.items()}
                        for row in csv.DictReader(fh, delimiter=delim)
                    ]
                expr = str(vcsv.get("row_query", ""))
                min_rows = int(vcsv.get("min_rows", 1))
                matched = 0
                for row in rows:
                    try:
                        if safe_eval_expr(expr, row):
                            matched += 1
                    except Exception:
                        continue
                if matched >= min_rows:
                    passed += 1
                else:
                    errors.append(
                        f"CSV query matched {matched} rows (<{min_rows}) in {csv_path.name}: {expr}"
                    )

        # 3. verifies_bundle (cryptographic & gate-honesty verification of a mounted results-bundle/v1)
        vbun = entry.get("verifies_bundle")
        if isinstance(vbun, dict):
            has_verifier = True
            ns = str(vbun.get("namespace", ""))
            bdir = cfg.resolve(cfg.bundles_dir) / ns
            if not bdir.exists():
                errors.append(f"bundle namespace missing: {ns}")
            else:
                strict_b = bool(vbun.get("require_clean_tree", False))
                manifest, b_issues = verify_single_bundle_dir(
                    bdir,
                    pii_patterns=cfg.hygiene.pii_patterns,
                    min_cell_n=cfg.hygiene.min_cell_n,
                    forbidden_terms=cfg.hygiene.forbidden_terms,
                    allow_pseudonymised_columns=cfg.hygiene.allow_pseudonymised_columns,
                    strict=strict_b,
                )
                for bi in b_issues:
                    errors.append(f"bundle[{ns}] {bi.rule}: {bi.detail}")
                if vbun.get("require_gate_pass", True):
                    verdict = str(manifest.get("gates", {}).get("verdict", "MISSING")).upper()
                    if verdict != "PASS":
                        errors.append(f"bundle[{ns}] gate verdict is {verdict} (expected PASS)")
                if (
                    vbun.get("require_oracle_verified", False)
                    and manifest.get("gates", {}).get("external_oracle_verified") is not True
                ):
                    errors.append(f"bundle[{ns}] external_oracle_verified is not true")
                if not errors:
                    passed += 1

        # 4. verifies_citation (BibTeX key check)
        vcite = entry.get("verifies_citation")
        if isinstance(vcite, dict):
            has_verifier = True
            for key in vcite.get("keys", []):
                if re.search(rf"@\w+\{{\s*{re.escape(str(key))}\s*,", bib_text):
                    passed += 1
                else:
                    errors.append(f"citation key '{key}' missing from {cfg.zotero.bib_path}")

        # 5. verifies_code (test symbol existence check; supports skip_if_missing for standalone CI)
        vcode = entry.get("verifies_code")
        if isinstance(vcode, dict):
            has_verifier = True
            repo_dir = (cfg.root / str(vcode.get("repo", "."))).resolve()
            if not repo_dir.exists() and vcode.get("skip_if_missing", False):
                passed += 1
            else:
                ok_code, msg = _verify_code_symbol(cfg.root, vcode)
                if ok_code:
                    passed += 1
                else:
                    errors.append(msg)

        # 6. verifies_file_hash (cryptographic artifact pinning)
        vhash = entry.get("verifies_file_hash")
        if isinstance(vhash, dict):
            has_verifier = True
            fpath = cfg.resolve(str(vhash.get("path", "")))
            expected = str(vhash.get("sha256", "")).lower()
            if not fpath.exists():
                errors.append(f"pinned artifact missing: {vhash.get('path')}")
            else:
                actual = hashlib.sha256(fpath.read_bytes()).hexdigest().lower()
                if actual.startswith(expected) and len(expected) >= 8:
                    passed += 1
                else:
                    errors.append(
                        f"SHA-256 mismatch for {fpath.name}: expected {expected[:12]}, got {actual[:12]}"
                    )

        if errors:
            status = "RED"
        elif has_verifier and passed > 0 and not planned:
            status = "GREEN"
        else:
            status = "ORANGE"

        cr = ClaimResult(
            claim_id=cid,
            section=section,
            statement=statement,
            status=status,
            depends_on=deps,
            errors=errors,
            checks_passed=passed,
        )
        results.append(cr)
        by_id[cid] = cr

    # Second pass: promote ORANGE claims whose dependencies are all GREEN to BLUE
    for cr in results:
        if (
            cr.status == "ORANGE"
            and cr.depends_on
            and all(by_id.get(d) is not None and by_id[d].status == "GREEN" for d in cr.depends_on)
        ):
            cr.status = "BLUE"

    return results


def render_dag_mermaid(results: list[ClaimResult]) -> str:
    """Render LeanBlueprint-style color-coded Mermaid DAG for blueprint/claims.yaml."""
    lines = [
        "```mermaid",
        "flowchart TD",
        "  classDef green fill:#d4edda,stroke:#28a745,color:#155724;",
        "  classDef blue fill:#cce5ff,stroke:#004085,color:#004085;",
        "  classDef orange fill:#fff3cd,stroke:#856404,color:#856404;",
        "  classDef red fill:#f8d7da,stroke:#dc3545,color:#721c24;",
    ]
    cls_map = {"GREEN": "green", "BLUE": "blue", "ORANGE": "orange", "RED": "red"}
    for cr in results:
        safe_id = re.sub(r"[^A-Za-z0-9_]", "_", cr.claim_id)
        label = f"{cr.claim_id} [{cr.status}]".replace('"', "'")
        lines.append(f'  {safe_id}["{label}"]:::{cls_map.get(cr.status, "orange")}')
    for cr in results:
        safe_id = re.sub(r"[^A-Za-z0-9_]", "_", cr.claim_id)
        for dep in cr.depends_on:
            safe_dep = re.sub(r"[^A-Za-z0-9_]", "_", dep)
            lines.append(f"  {safe_dep} --> {safe_id}")
    lines.append("```")
    return "\n".join(lines)
