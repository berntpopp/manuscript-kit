"""Unified `mskit` CLI entrypoint for manuscript-kit."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from manuscript_kit import __version__
from manuscript_kit.analysis import ARCHETYPES, LANGUAGES, scaffold_analysis
from manuscript_kit.bundles import (
    bundle_status,
    fetch_api_bundle,
    fetch_bundles,
    import_bundle,
    pack_bundle,
    verify_bundles,
    verify_single_bundle_dir,
)
from manuscript_kit.claims import render_dag_mermaid, verify_claims
from manuscript_kit.config import load_config
from manuscript_kit.doctor import run_doctor
from manuscript_kit.extract import extract_fulltexts
from manuscript_kit.hygiene import check_hygiene
from manuscript_kit.presets import PRESETS
from manuscript_kit.prose import lint_project, run_vale
from manuscript_kit.references import audit_references, validate_literature_summaries
from manuscript_kit.review import extract_docx_review
from manuscript_kit.scaffold import scaffold_manuscript
from manuscript_kit.variables import (
    audit_hardcoded_numbers,
    generate_variables,
    generate_variables_from_bundles,
    validate_variables,
)
from manuscript_kit.zotero import (
    add_items_to_zotero,
    attach_local_files,
    export_bibtex_from_zotero,
    push_summaries_to_zotero,
    sync_zotero_library,
    tag_zotero_from_ledger,
)


def _cmd_presets(_: argparse.Namespace) -> int:
    for p in PRESETS.values():
        lim = f"{p.main_word_limit}w" if p.main_word_limit else "no cap"
        print(
            f"{p.id:24s} | {p.title:42s} | abs<={p.abstract_limit}w | main:{lim} | profiles:{','.join(p.profiles)}"
        )
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    dest = scaffold_manuscript(
        Path(args.directory),
        preset_id=args.preset,
        title=args.title,
        zotero_id=args.zotero_id or "",
        tool_repo=args.tool_repo or "",
        force=args.force,
    )
    print(f"Scaffolded manuscript repository ({args.preset}) at: {dest}")
    print("Next steps:")
    print(f"  cd {dest}")
    print("  mskit doctor && mskit check")
    return 0


def _cmd_analysis(args: argparse.Namespace) -> int:
    if args.analysis_cmd == "init":
        dest = scaffold_analysis(
            Path(args.directory),
            archetype=args.archetype,
            lang=args.lang,
            manuscript_repo=args.manuscript_repo or "",
            min_cell_n=args.min_cell_n,
            force=args.force,
        )
        print(
            f"Scaffolded results-bundle/v1 analysis repository ({args.archetype}, {args.lang}) at: {dest}"
        )
        print("Next steps:")
        print(f"  cd {dest}")
        print("  make bundle && make verify")
        return 0
    return 2


def _cmd_bundle(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    subcmd = args.bundle_cmd

    if subcmd == "pack":
        manifest, issues = pack_bundle(
            Path(args.src_dir),
            bundle_id=args.id,
            version=args.version,
            namespace=args.namespace or args.id,
            archetype=args.archetype,
            out_archive=Path(args.out) if args.out else None,
            min_cell_n=args.min_cell_n,
            pii_patterns=cfg.hygiene.pii_patterns,
            forbidden_terms=tuple(args.forbid_term) or cfg.hygiene.forbidden_terms,
            allow_pseudonymised_columns=cfg.hygiene.allow_pseudonymised_columns,
            producer_repo=args.producer_repo or "",
            gate_verdict=args.gate_verdict,
            external_oracle_verified=bool(args.oracle_verified and not args.unverified_oracle),
            split=args.split,
            binary_sha256=args.binary_sha256 or "",
            config_sha256=args.config_sha256 or "",
            ro_crate=args.ro_crate,
            strict=args.strict,
        )
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.rule}): {iss.detail}", file=sys.stderr)
        if issues:
            return 1
        out_msg = f" -> {args.out}" if args.out else ""
        print(
            f"OK: Packed results-bundle/v1 '{manifest['bundle_id']}@{manifest['version']}' "
            f"({len(manifest['files'])} files, gate={manifest['gates']['verdict']}){out_msg}"
        )
        return 0

    if subcmd == "import":
        dest, issues = import_bundle(
            cfg,
            Path(args.source),
            namespace=args.namespace,
            source_uri=args.source_uri or "",
            min_cell_n=args.min_cell_n,
            strict=args.strict,
        )
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.rule}): {iss.detail}", file=sys.stderr)
        if issues:
            return 1
        print(f"OK: Imported & locked results-bundle/v1 -> {dest}")
        return 0

    if subcmd == "fetch":
        imported, issues = fetch_bundles(cfg, namespace=args.namespace, strict=args.strict)
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.rule}): {iss.detail}", file=sys.stderr)
        if issues:
            return 1
        print(f"OK: Fetched & verified {len(imported)} bundle(s): {', '.join(imported)}")
        return 0

    if subcmd == "verify":
        count, issues = verify_bundles(cfg, strict=args.strict)
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.rule}): {iss.detail}")
        if issues:
            return 1
        print(f"OK: Verified {count} mounted results-bundle/v1 bundle(s) (strict={args.strict}).")
        return 0

    if subcmd == "verify-dir":
        manifest, issues = verify_single_bundle_dir(
            Path(args.directory),
            pii_patterns=cfg.hygiene.pii_patterns,
            min_cell_n=max(args.min_cell_n, cfg.hygiene.min_cell_n),
            forbidden_terms=cfg.hygiene.forbidden_terms,
            allow_pseudonymised_columns=cfg.hygiene.allow_pseudonymised_columns,
            strict=args.strict,
        )
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.rule}): {iss.detail}")
        if issues:
            return 1
        print(
            f"OK: Verified standalone bundle '{manifest.get('bundle_id')}@{manifest.get('version')}'."
        )
        return 0

    if subcmd == "fetch-api":
        manifest, issues = fetch_api_bundle(
            Path(args.config),
            Path(args.out),
            bundle_id=args.id or "",
            version=args.version or "",
            ro_crate=not args.no_ro_crate,
        )
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.rule}): {iss.detail}", file=sys.stderr)
        if issues:
            return 1
        print(
            f"OK: Snapshotted REST API bundle '{manifest['bundle_id']}@{manifest['version']}' -> {args.out}"
        )
        return 0

    if subcmd == "status":
        rows = bundle_status(cfg)
        if not rows:
            print(f"No mounted results-bundle/v1 bundles in {cfg.bundles_dir}.")
            return 0
        for r in rows:
            lock_icon = "LOCKED" if r["locked"] else "DRIFT!"
            print(
                f"{r['namespace']:16s} | {r['bundle_id']}@{r['version']:14s} | {r['commit']:12s} "
                f"| gate={r['gate']:5s} | {lock_icon} | {r['source']}"
            )
        return 0

    return 2


def _cmd_doctor(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    checks = run_doctor(cfg)
    failed_req = False
    for c in checks:
        icon = "OK  " if c.ok else ("FAIL" if c.required else "WARN")
        print(f"[{icon}] {c.name:15s} {c.detail}")
        if not c.ok and c.required:
            failed_req = True
    return 1 if failed_req else 0


def _cmd_vars(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    if args.vars_cmd == "validate":
        count, issues = validate_variables(cfg)
        for iss in issues:
            print(f"[ERROR] {iss.file} ({iss.kind}): {iss.detail}")
        if issues:
            return 1
        print(f"OK: {count} distinct variable references resolved with zero small-float hazards.")
        return 0
    if args.vars_cmd == "generate":
        bundles_root = cfg.resolve(cfg.bundles_dir)
        has_bundles = bundles_root.exists() and any(
            (p / "manifest.json").exists() for p in bundles_root.iterdir() if p.is_dir()
        )
        if args.from_bundles or (not args.source and has_bundles):
            merged = generate_variables_from_bundles(cfg)
            ns_list = list(merged.get("meta", {}).get("bundles", {}).keys())
            print(
                f"Generated {cfg.variables_yml} and {cfg.variables_index_md} from {len(ns_list)} bundle(s): {', '.join(ns_list)}"
            )
            return 0
        src = Path(args.source) if args.source else cfg.resolve(cfg.results_source)
        if not src.exists():
            print(f"[ERROR] Results source not found: {src}", file=sys.stderr)
            return 1
        generate_variables(
            src,
            cfg.resolve(cfg.variables_yml),
            cfg.resolve(cfg.variables_index_md),
            format_rules=cfg.format_rules,
        )
        print(f"Generated {cfg.variables_yml} and {cfg.variables_index_md} from {src}")
        return 0
    if args.vars_cmd == "audit-numbers":
        issues = audit_hardcoded_numbers(cfg)
        for iss in issues:
            print(f"[WARN] {iss.file}: {iss.detail}")
        print(f"Audited hardcoded numbers: {len(issues)} finding(s).")
        return 1 if (issues and args.strict) else 0
    return 2


def _cmd_claims(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    results = verify_claims(cfg)
    if args.claims_cmd == "dag":
        print(render_dag_mermaid(results))
        return 0
    red = 0
    for r in results:
        print(f"[{r.status:6s}] {r.claim_id} ({r.section}): {r.statement}")
        for err in r.errors:
            print(f"         ERROR: {err}")
        if r.status == "RED":
            red += 1
    counts = {
        s: sum(1 for r in results if r.status == s) for s in ("GREEN", "BLUE", "ORANGE", "RED")
    }
    print(
        f"Summary: GREEN={counts['GREEN']} BLUE={counts['BLUE']} ORANGE={counts['ORANGE']} RED={counts['RED']}"
    )
    return 1 if red else 0


def _cmd_prose(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    files = [Path(f) for f in args.files] if args.files else None
    if args.prose_cmd == "vale":
        targets = files or cfg.qmd_files
        code, data = run_vale(targets, Path(args.config) if args.config else None)
        if args.as_json:
            print(json.dumps(data, indent=2))
        else:
            for fname, alerts in data.items():
                for a in alerts:
                    print(
                        f"[{a.get('Severity', '').upper()}] {fname}:{a.get('Line')} ({a.get('Check')}): {a.get('Message')}"
                    )
        return code

    issues = lint_project(cfg, files)
    if args.as_json:
        print(json.dumps([i.to_dict() for i in issues], indent=2))
    else:
        for iss in issues:
            print(iss.format())
    has_err = any(i.severity == "ERROR" for i in issues)
    has_warn = any(i.severity == "WARN" for i in issues)
    return 1 if (has_err or (args.strict and has_warn)) else 0


def _cmd_hygiene(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    issues = check_hygiene(
        cfg, check_placeholders=not args.allow_placeholders if args.allow_placeholders else None
    )
    for iss in issues:
        print(f"[ERROR] {iss.file}:{iss.line} ({iss.rule}): {iss.value}")
    if issues:
        return 1
    print("OK: Publication hygiene, private-repo, PII, and placeholder checks clean.")
    return 0


def _cmd_refs(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    if args.refs_cmd == "validate-summaries":
        checked, probs = validate_literature_summaries(cfg)
        for p in probs:
            print(f"[ERROR] {p.key} ({p.kind}): {p.detail}")
        if probs:
            return 1
        print(f"OK: Verified {checked} verbatim quote(s) against extracted fulltext.")
        return 0
    total, cited, probs = audit_references(cfg, online=args.online)
    for p in probs:
        print(f"[ERROR] {p.key} ({p.kind}): {p.detail}")
    if probs:
        return 1
    print(f"OK: {total} BibTeX entries, {cited} cited keys verified (online={args.online}).")
    return 0


def _cmd_zotero(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root) if args.root else None)
    subcmd = args.zotero_cmd
    if subcmd == "add":
        results = add_items_to_zotero(
            cfg,
            dois=args.doi,
            arxivs=args.arxiv,
            pmids=args.pmid,
            tags=args.tag,
            collection=args.collection or "",
            tag_existing=args.tag_existing,
            dry_run=args.dry_run,
        )
        for r in results:
            print(f"[{r.status:17s}] {r.identifier}: {r.title}")
        if args.as_json:
            print(json.dumps([r.item for r in results], indent=2, ensure_ascii=False))
        return 0
    if subcmd == "export":
        count, out_bib = export_bibtex_from_zotero(cfg)
        print(f"OK: Exported {count} BibTeX entries -> {out_bib}")
        return 0
    if subcmd == "sync":
        stats = sync_zotero_library(cfg, download_pdfs=not args.no_pdfs)
        print(
            f"OK: Saved {stats.references_saved} references, "
            f"{stats.pdfs_downloaded} PDFs, {stats.supplements_downloaded} supplements "
            f"(skipped {stats.skipped})."
        )
        for w in stats.warnings or []:
            print(f"[WARN] {w}")
        return 0
    if subcmd == "extract":
        estats = extract_fulltexts(cfg, force=args.force)
        print(
            f"OK: Extracted {estats.total} PDFs (good={estats.good}, poor={estats.poor}, "
            f"no_text={estats.failed_no_text}, errors={estats.errors}, skipped={estats.skipped}); "
            f"supplements={estats.supplements_extracted}."
        )
        return 1 if estats.errors else 0
    if subcmd == "attach":
        since = dt.datetime.fromisoformat(args.since) if args.since else None
        rows = attach_local_files(
            cfg,
            Path(args.dir),
            since=since,
            supplement=args.supplement,
            dry_run=args.dry_run,
        )
        for status, key, detail, fname in rows:
            print(f"{status:24s} {key:10s} {detail:40.40s} {fname}")
        return 0
    if subcmd == "push":
        pstats = push_summaries_to_zotero(cfg, dry_run=args.dry_run)
        print(
            f"OK: Summaries pushed={pstats.pushed}, skipped={pstats.skipped}, failed={pstats.failed}"
            f"{' (dry-run)' if args.dry_run else ''}."
        )
        return 1 if pstats.failed else 0
    if subcmd == "tag-sources":
        lpath = Path(args.ledger) if args.ledger else None
        changed, untagged = tag_zotero_from_ledger(cfg, ledger_path=lpath, dry_run=args.dry_run)
        print(
            f"OK: Items updated={changed}{' (dry-run)' if args.dry_run else ''}; "
            f"without ledger source={untagged}."
        )
        return 0
    return 2


def _cmd_review(args: argparse.Namespace) -> int:
    report = extract_docx_review(Path(args.docx))
    output = report.to_json() if args.as_json else report.to_markdown()
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
        print(
            f"Extracted {len(report.comments)} comments, {len(report.insertions)} insertions, {len(report.deletions)} deletions -> {out_path}"
        )
    else:
        print(output)
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    """Run all deterministic gates: Gate 0 (bundles) -> Gate 1 (vars+claims) -> Gate 2 (refs) -> Gate 3 (hygiene+prose)."""
    cfg = load_config(Path(args.root) if args.root else None)
    failed = False

    bundles_root = cfg.resolve(cfg.bundles_dir)
    if (
        cfg.bundles
        or cfg.resolve(cfg.bundle_lock).exists()
        or (
            bundles_root.exists()
            and any((p / "manifest.json").exists() for p in bundles_root.iterdir() if p.is_dir())
        )
    ):
        print("== Gate 0: Results Bundles (results-bundle/v1) ==")
        bcount, b_issues = verify_bundles(cfg, strict=args.strict_bundles)
        for bi in b_issues:
            print(f"  [ERROR] {bi.file} ({bi.rule}): {bi.detail}")
        if b_issues:
            failed = True
        else:
            print(
                f"  [OK] {bcount} sealed bundle(s) verified (SHA256SUMS + lock + privacy firewall)."
            )

    print("== Gate 1: Variables & BioBlueprint Claims ==")
    count, var_issues = validate_variables(cfg)
    for vi in var_issues:
        print(f"  [ERROR] {vi.file} ({vi.kind}): {vi.detail}")
    if var_issues:
        failed = True
    else:
        print(f"  [OK] {count} variable references resolved.")

    claim_results = verify_claims(cfg)
    red_claims = [c for c in claim_results if c.status == "RED"]
    for rc in red_claims:
        print(f"  [ERROR] claim {rc.claim_id}: {'; '.join(rc.errors)}")
    if red_claims:
        failed = True
    else:
        print(f"  [OK] Claims verified ({len(claim_results)} total, 0 RED).")

    print("== Gate 2: References & Verbatim Literature Summaries ==")
    total_bib, cited_bib, ref_probs = audit_references(cfg, online=args.online_refs)
    for rp in ref_probs:
        print(f"  [ERROR] {rp.key} ({rp.kind}): {rp.detail}")
    q_checked, q_probs = validate_literature_summaries(cfg)
    for qp in q_probs:
        print(f"  [ERROR] {qp.key} ({qp.kind}): {qp.detail}")
    if ref_probs or q_probs:
        failed = True
    else:
        print(
            f"  [OK] {cited_bib}/{total_bib} BibTeX keys verified; {q_checked} verbatim summary quotes checked."
        )

    print("== Gate 3: Publication Hygiene, PII & Calibrated Prose CI ==")
    hyg_issues = check_hygiene(cfg)
    for hi in hyg_issues:
        print(f"  [ERROR] {hi.file}:{hi.line} ({hi.rule}): {hi.value}")
    if hyg_issues:
        failed = True
    else:
        print("  [OK] Publication hygiene & PII clean.")

    prose_issues = lint_project(cfg)
    prose_errs = [i for i in prose_issues if i.severity == "ERROR"]
    for pi in prose_issues:
        print(f"  {pi.format()}")
    if prose_errs or (args.strict and prose_issues):
        failed = True
    else:
        print(f"  [OK] Prose CI passed (0 errors, {len(prose_issues)} warning(s)).")

    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mskit", description="manuscript-kit: Verifier-backed scientific manuscript CLI."
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--root", default=None, help="Manuscript project root directory (default: cwd).")
    sub = p.add_subparsers(dest="command", required=True)

    sp_presets = sub.add_parser("presets", help="List available journal & venue presets.")
    sp_presets.set_defaults(func=_cmd_presets)

    sp_init = sub.add_parser(
        "init", help="Scaffold a new agent-first, verifier-backed manuscript repo."
    )
    sp_init.add_argument("directory", help="Target directory for the new manuscript repository.")
    sp_init.add_argument(
        "--preset", default="clinical-cohort", choices=sorted(PRESETS), help="Journal preset."
    )
    sp_init.add_argument("--title", default=None, help="Manuscript working title.")
    sp_init.add_argument("--zotero-id", default="", help="Zotero group library ID.")
    sp_init.add_argument(
        "--tool-repo", default="", help="Optional paired sibling tool/benchmark repo name."
    )
    sp_init.add_argument(
        "--force", action="store_true", help="Allow scaffolding into non-empty directory."
    )
    sp_init.set_defaults(func=_cmd_init)

    sp_ana = sub.add_parser(
        "analysis", help="Scaffold & manage paired results-bundle/v1 analysis repositories."
    )
    ana_sub = sp_ana.add_subparsers(dest="analysis_cmd", required=True)
    ana_init = ana_sub.add_parser(
        "init", help="Scaffold a new results-bundle/v1 analysis/benchmark companion repo."
    )
    ana_init.add_argument("directory", help="Target directory for the analysis repository.")
    ana_init.add_argument("--archetype", default="software-benchmark", choices=ARCHETYPES)
    ana_init.add_argument("--lang", default="python", choices=LANGUAGES)
    ana_init.add_argument(
        "--manuscript-repo",
        default="",
        help="Optional paired manuscript repo (owner/repo) for repository_dispatch.",
    )
    ana_init.add_argument("--min-cell-n", type=int, default=0, help="Minimum cell count floor.")
    ana_init.add_argument("--force", action="store_true")
    sp_ana.set_defaults(func=_cmd_analysis)

    sp_bun = sub.add_parser(
        "bundle", help="Pack, import, fetch, snapshot, and verify results-bundle/v1 packages."
    )
    bun_sub = sp_bun.add_subparsers(dest="bundle_cmd", required=True)

    b_pack = bun_sub.add_parser(
        "pack",
        help="Validate, firewall-check, seal (manifest.json + SHA256SUMS), and tar.gz a bundle.",
    )
    b_pack.add_argument("src_dir", help="Staging directory containing manuscript_results.yml.")
    b_pack.add_argument("--id", required=True, help="Bundle identifier (e.g. demo-tool).")
    b_pack.add_argument("--version", required=True, help="Bundle version (e.g. 0.7.0-r1).")
    b_pack.add_argument("--namespace", default="", help="Default downstream namespace.")
    b_pack.add_argument("--archetype", default="software-benchmark", choices=ARCHETYPES)
    b_pack.add_argument("--out", default=None, help="Optional output .tar.gz archive path.")
    b_pack.add_argument("--min-cell-n", type=int, default=0, help="Minimum aggregate cell count.")
    b_pack.add_argument("--forbid-term", action="append", default=[], help="Forbidden term regex.")
    b_pack.add_argument("--producer-repo", default="", help="Override producer repository URL.")
    b_pack.add_argument(
        "--gate-verdict",
        default="DRAFT",
        choices=("PASS", "FAIL", "DRAFT", "PARTIAL"),
        help="Verification gate verdict (defaults to DRAFT; pass PASS only after checks succeed).",
    )
    b_pack.add_argument(
        "--oracle-verified",
        action="store_true",
        help="Mark bundle as verified against an external ground-truth oracle.",
    )
    b_pack.add_argument("--unverified-oracle", action="store_true", help=argparse.SUPPRESS)
    b_pack.add_argument("--split", default="mixed", choices=("dev", "heldout", "mixed"))
    b_pack.add_argument("--binary-sha256", default="")
    b_pack.add_argument("--config-sha256", default="")
    b_pack.add_argument("--ro-crate", action="store_true", help="Also emit ro-crate-metadata.json.")
    b_pack.add_argument(
        "--strict", action="store_true", help="Fail on dirty git tree or non-PASS gate."
    )

    b_imp = bun_sub.add_parser(
        "import",
        help="Verify & import a local bundle dir or collaborator .tar.gz into data/bundles/<ns>/.",
    )
    b_imp.add_argument("source", help="Path to bundle directory or .tar.gz archive.")
    b_imp.add_argument(
        "--namespace", required=True, help="Target namespace (e.g. cohort_a, cohort_b)."
    )
    b_imp.add_argument(
        "--source-uri", default="", help="Optional provenance URI to record in lockfile."
    )
    b_imp.add_argument("--min-cell-n", type=int, default=0)
    b_imp.add_argument("--strict", action="store_true")

    b_fet = bun_sub.add_parser(
        "fetch", help="Fetch declared [[bundles]] from manuscript-kit.toml, verify, and lock."
    )
    b_fet.add_argument("--namespace", default=None, help="Optional single namespace to fetch.")
    b_fet.add_argument("--strict", action="store_true")

    b_ver = bun_sub.add_parser(
        "verify", help="Gate 0 offline verification of mounted data/bundles/* and bundle.lock.json."
    )
    b_ver.add_argument("--strict", action="store_true")

    b_vdir = bun_sub.add_parser(
        "verify-dir",
        help="Verify a standalone staged bundle directory (used inside analysis repos).",
    )
    b_vdir.add_argument("directory", help="Path to staged bundle directory.")
    b_vdir.add_argument("--min-cell-n", type=int, default=0)
    b_vdir.add_argument("--strict", action="store_true")

    b_api = bun_sub.add_parser(
        "fetch-api", help="Snapshot REST API JSON endpoints into a sealed results-bundle/v1."
    )
    b_api.add_argument("--config", required=True, help="Path to API endpoints YAML spec.")
    b_api.add_argument("--out", required=True, help="Output bundle directory.")
    b_api.add_argument("--id", default="")
    b_api.add_argument("--version", default="")
    b_api.add_argument("--no-ro-crate", action="store_true")

    bun_sub.add_parser(
        "status", help="Show mounted bundles, versions, gate verdicts, and lock state."
    )
    sp_bun.set_defaults(func=_cmd_bundle)

    sp_doc = sub.add_parser("doctor", help="Check local toolchain and manuscript repo readiness.")
    sp_doc.set_defaults(func=_cmd_doctor)

    sp_chk = sub.add_parser(
        "check",
        help="Run all manuscript verification gates (bundles, vars, claims, refs, hygiene, prose).",
    )
    sp_chk.add_argument(
        "--online-refs",
        action="store_true",
        help="Also verify DOIs and retractions live via Crossref.",
    )
    sp_chk.add_argument(
        "--strict", action="store_true", help="Fail on prose warnings as well as errors."
    )
    sp_chk.add_argument(
        "--strict-bundles",
        action="store_true",
        help="Enforce strict release honesty on mounted bundles (no dirty_tree, no local://).",
    )
    sp_chk.set_defaults(func=_cmd_check)

    sp_vars = sub.add_parser("vars", help="Manage and validate Quarto _variables.yml.")
    vars_sub = sp_vars.add_subparsers(dest="vars_cmd", required=True)
    vars_sub.add_parser("validate", help="Validate {{< var >}} resolution and small-float safety.")
    v_gen = vars_sub.add_parser(
        "generate",
        help="Generate _variables.yml + docs/variables_index.md from bundles or results YAML.",
    )
    v_gen.add_argument("--source", default=None, help="Path to upstream manuscript_results.yml.")
    v_gen.add_argument(
        "--from-bundles",
        action="store_true",
        help="Explicitly merge mounted data/bundles/* (auto-selected when bundles exist).",
    )
    v_aud = vars_sub.add_parser("audit-numbers", help="Audit prose for hardcoded literal metrics.")
    v_aud.add_argument("--strict", action="store_true")
    sp_vars.set_defaults(func=_cmd_vars)

    sp_claims = sub.add_parser(
        "claims", help="Verify BioBlueprint blueprint/claims.yaml ledger or render DAG."
    )
    cl_sub = sp_claims.add_subparsers(dest="claims_cmd", required=True)
    cl_sub.add_parser(
        "check", help="Verify all claim assertions and report GREEN/BLUE/ORANGE/RED status."
    )
    cl_sub.add_parser("dag", help="Print Mermaid dependency DAG of claims.")
    sp_claims.set_defaults(func=_cmd_claims)

    sp_prose = sub.add_parser("prose", help="Run calibrated scientific prose linter or Vale.")
    pr_sub = sp_prose.add_subparsers(dest="prose_cmd", required=True)
    pr_lint = pr_sub.add_parser("lint", help="Run structural & cognitive prose linter.")
    pr_lint.add_argument("files", nargs="*")
    pr_lint.add_argument("--strict", action="store_true")
    pr_lint.add_argument("--json", action="store_true", dest="as_json")
    pr_vale = pr_sub.add_parser("vale", help="Run Vale using bundled BerntBioinfo rules.")
    pr_vale.add_argument("files", nargs="*")
    pr_vale.add_argument("--config", default=None)
    pr_vale.add_argument("--json", action="store_true", dest="as_json")
    sp_prose.set_defaults(func=_cmd_prose)

    sp_hyg = sub.add_parser(
        "hygiene", help="Check publication hygiene, private repo leaks, PII, and placeholders."
    )
    hy_sub = sp_hyg.add_subparsers(dest="hygiene_cmd", required=True)
    hy_chk = hy_sub.add_parser("check")
    hy_chk.add_argument("--allow-placeholders", action="store_true")
    sp_hyg.set_defaults(func=_cmd_hygiene)

    sp_refs = sub.add_parser(
        "refs", help="Audit citations/retractions and validate verbatim literature summaries."
    )
    rf_sub = sp_refs.add_subparsers(dest="refs_cmd", required=True)
    rf_aud = rf_sub.add_parser(
        "audit", help="Audit BibTeX keys (+ optional live Crossref/Retraction Watch check)."
    )
    rf_aud.add_argument("--online", action="store_true")
    rf_sub.add_parser("validate-summaries", help="Verify verbatim quotes in data/summaries/*.json.")
    sp_refs.set_defaults(func=_cmd_refs)

    sp_zot = sub.add_parser("zotero", help="Full 7-stage config-driven Zotero citation pipeline.")
    zt_sub = sp_zot.add_subparsers(dest="zotero_cmd", required=True)

    zt_add = zt_sub.add_parser(
        "add",
        help="Resolve DOI/arXiv/PMID via Crossref/DataCite/NCBI, deduplicate, and add to Zotero.",
    )
    zt_add.add_argument("--doi", action="append", default=[], help="DOI to resolve (repeatable).")
    zt_add.add_argument("--arxiv", action="append", default=[], help="arXiv ID (repeatable).")
    zt_add.add_argument("--pmid", action="append", default=[], help="PubMed ID (repeatable).")
    zt_add.add_argument("--tag", action="append", default=[], help="Tag to apply (repeatable).")
    zt_add.add_argument("--collection", default="", help="Optional Zotero collection name.")
    zt_add.add_argument(
        "--tag-existing", action="store_true", help="Apply tags to existing duplicate items."
    )
    zt_add.add_argument("--dry-run", action="store_true")
    zt_add.add_argument("--json", action="store_true", dest="as_json")

    zt_sub.add_parser(
        "export",
        help="Export BibTeX from Zotero with stable keys, PMIDs, and configured overrides.",
    )

    zt_sync = zt_sub.add_parser(
        "sync", help="Download Zotero item JSONs and PDF/supplement attachments into local cache."
    )
    zt_sync.add_argument("--no-pdfs", action="store_true", help="Sync metadata JSON only.")

    zt_ext = zt_sub.add_parser(
        "extract", help="Extract full text from cached PDFs & supplements with SHA-256 caching."
    )
    zt_ext.add_argument("--force", action="store_true", help="Re-extract even if SHA-256 matches.")

    zt_att = zt_sub.add_parser(
        "attach", help="Match and upload local PDFs or <doi>__<label> supplements to Zotero."
    )
    zt_att.add_argument("--dir", default=str(Path.home() / "Downloads"))
    zt_att.add_argument("--since", default=None, help="Only files modified at/after ISO timestamp.")
    zt_att.add_argument("--supplement", action="store_true", help="Attach <doi>__<label> files.")
    zt_att.add_argument("--dry-run", action="store_true")

    zt_push = zt_sub.add_parser(
        "push", help="Push data/summaries/*.json back to Zotero as idempotent HTML child notes."
    )
    zt_push.add_argument("--dry-run", action="store_true")

    zt_tag = zt_sub.add_parser(
        "tag-sources", help="Idempotently add provenance tags from docs/literature_ledger.tsv."
    )
    zt_tag.add_argument("--ledger", default=None, help="Path to TSV ledger (overrides config).")
    zt_tag.add_argument("--dry-run", action="store_true")

    sp_zot.set_defaults(func=_cmd_zotero)

    sp_rev = sub.add_parser(
        "review", help="Extract co-author tracked changes and margin comments from Word DOCX."
    )
    rv_sub = sp_rev.add_subparsers(dest="review_cmd", required=True)
    rv_ext = rv_sub.add_parser(
        "extract", help="Parse raw OOXML tracked changes and comments from a .docx file."
    )
    rv_ext.add_argument("docx", help="Path to reviewed .docx file.")
    rv_ext.add_argument("--out", default=None, help="Output file path (default: stdout).")
    rv_ext.add_argument("--json", action="store_true", dest="as_json")
    sp_rev.set_defaults(func=_cmd_review)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
