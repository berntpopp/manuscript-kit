from __future__ import annotations

import json
import tarfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from manuscript_kit.analysis import scaffold_analysis
from manuscript_kit.bundles import (
    audit_bundle_directory,
    bundle_status,
    fetch_api_bundle,
    fetch_bundles,
    import_bundle,
    pack_bundle,
    verify_bundles,
)
from manuscript_kit.claims import verify_claims
from manuscript_kit.cli import main
from manuscript_kit.config import load_config
from manuscript_kit.hygiene import check_hygiene
from manuscript_kit.scaffold import scaffold_manuscript
from manuscript_kit.variables import (
    format_ci_range,
    format_metric_value,
    generate_variables_from_bundles,
)


def _make_clean_staging(tmp_path: Path, name: str = "staging") -> Path:
    d = tmp_path / name
    (d / "tables").mkdir(parents=True)
    (d / "figures" / "data").mkdir(parents=True)
    metrics = {
        "schema": "results-bundle/v1",
        "bundle_id": "demo-tool",
        "cohort": {"n_samples": 1243},
        "accuracy": {
            "f1": {
                "value": 0.9642,
                "ci_lo": 0.9510,
                "ci_hi": 0.9754,
                "unit": "proportion",
                "precision": 3,
            },
            "delta": {
                "value": -0.180,
                "ci_lo": -0.232,
                "ci_hi": -0.128,
                "precision": 3,
            },
            "p_value": 0.00018,
            "cost_usd": 12.4,
        },
    }
    (d / "manuscript_results.yml").write_text(yaml.safe_dump(metrics), encoding="utf-8")
    (d / "tables" / "summary.csv").write_text(
        "method,n_samples,f1\ndemo_caller,250,0.9642\nbaseline,250,0.8810\n",
        encoding="utf-8",
    )
    return d


def test_pack_import_verify_and_multibundle_vars(tmp_path: Path) -> None:
    staging = _make_clean_staging(tmp_path)
    tarball = tmp_path / "dist" / "demo-tool-0.7.0.tar.gz"
    manifest, issues = pack_bundle(
        staging,
        bundle_id="demo-tool",
        version="0.7.0",
        out_archive=tarball,
        min_cell_n=5,
        gate_verdict="PASS",
        external_oracle_verified=True,
        ro_crate=True,
    )
    assert issues == []
    assert manifest["schema"] == "results-bundle/v1"
    assert tarball.exists()
    assert (staging / "ro-crate-metadata.json").exists()
    assert (staging / "SHA256SUMS").exists()

    ms_dir = scaffold_manuscript(tmp_path / "demo-manuscript", preset_id="nature-methods")
    assert (ms_dir / ".env.tpl").exists()
    # Add literature overlay + format rules
    (ms_dir / "data" / "literature-values.yml").write_text("prior_yield: 12.5\n", encoding="utf-8")
    toml_path = ms_dir / "manuscript-kit.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + '\nliterature_values_yml = "data/literature-values.yml"\n'
        + '[[format_rules]]\npattern = "p_value$"\nstyle = "p_value"\n'
        + '[[format_rules]]\npattern = "cost_usd$"\nstyle = "usd"\ndecimals = 2\n',
        encoding="utf-8",
    )
    # Wait: literature_values_yml must be under [project]; insert cleanly before [prose]
    toml_text = (ms_dir / "manuscript-kit.toml").read_text(encoding="utf-8")
    toml_text = toml_text.replace(
        '\nliterature_values_yml = "data/literature-values.yml"\n', "\n"
    ).replace(
        "\n[prose]",
        '\nliterature_values_yml = "data/literature-values.yml"\n\n[prose]',
    )
    toml_path.write_text(toml_text, encoding="utf-8")

    cfg = load_config(ms_dir)
    dest, imp_issues = import_bundle(
        cfg,
        tarball,
        namespace="demo",
        source_uri="gh://acme-lab/demo-tool@results-v0.7.0/demo-tool-0.7.0.tar.gz",
    )
    assert imp_issues == []
    assert (dest / "manifest.json").exists()
    assert (ms_dir / "bundle.lock.json").exists()

    count, ver_issues = verify_bundles(cfg, strict=True)
    assert count == 1
    assert ver_issues == []

    # Multi-bundle variable generation + rich Decimal formatting
    merged = generate_variables_from_bundles(cfg)
    assert merged["demo"]["cohort"]["n_samples"] == 1243
    assert merged["lit"]["prior_yield"] == 12.5
    assert merged["fmt"]["demo"]["cohort"]["n_samples"] == "1,243"
    assert merged["fmt"]["demo"]["accuracy"]["f1"] == "0.964"
    assert merged["fmt"]["demo"]["accuracy"]["f1_ci"] == "0.951–0.975"
    assert merged["fmt"]["demo"]["accuracy"]["delta_ci"] == "−0.232 to −0.128"
    assert merged["fmt"]["demo"]["accuracy"]["p_value"] == "< 0.001"
    assert merged["fmt"]["demo"]["accuracy"]["cost_usd"] == "$12.40"

    # BioBlueprint verifies_bundle + bundle-scoped verifies_metrics & verifies_csv
    (ms_dir / "blueprint" / "claims.yaml").write_text(
        yaml.safe_dump(
            {
                "claims": [
                    {
                        "id": "bundle-integrity",
                        "section": "results",
                        "statement": "Sealed demo bundle passes all gates.",
                        "verifies_bundle": {
                            "namespace": "demo",
                            "require_gate_pass": True,
                            "require_oracle_verified": True,
                        },
                    },
                    {
                        "id": "metric-check",
                        "section": "results",
                        "depends_on": ["bundle-integrity"],
                        "statement": "F1 >= 0.95 across 1,243 samples.",
                        "verifies_metrics": {
                            "bundle": "demo",
                            "assertions": [
                                "cohort.n_samples == 1243",
                                "accuracy.f1.value >= 0.95",
                            ],
                        },
                    },
                    {
                        "id": "csv-check",
                        "section": "results",
                        "depends_on": ["bundle-integrity"],
                        "statement": "Summary table confirms demo_caller beats 0.95.",
                        "verifies_csv": {
                            "bundle": "demo",
                            "artifact": "tables/summary.csv",
                            "row_query": "method == 'demo_caller' and f1 >= 0.96",
                        },
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    claim_results = verify_claims(cfg)
    assert all(c.status == "GREEN" for c in claim_results)

    # Status report + tamper detection
    rows = bundle_status(cfg)
    assert len(rows) == 1 and rows[0]["locked"] is True

    # Tamper a file inside data/bundles/demo/ -> Gate 0 MUST fail!
    (dest / "tables" / "summary.csv").write_text(
        "method,n_samples,f1\ntampered,1,0.1\n", encoding="utf-8"
    )
    _, tamper_issues = verify_bundles(cfg)
    assert any(i.rule == "sha256_mismatch" for i in tamper_issues)


def test_bundle_defaults_fail_closed_in_claims(tmp_path: Path) -> None:
    staging = _make_clean_staging(tmp_path, "draft_stage")
    tarball = tmp_path / "dist" / "draft-0.1.0.tar.gz"
    manifest, issues = pack_bundle(staging, bundle_id="draft", version="0.1.0", out_archive=tarball)
    assert issues == []
    assert manifest["gates"]["verdict"] == "DRAFT"
    assert manifest["gates"]["external_oracle_verified"] is False

    ms_dir = scaffold_manuscript(tmp_path / "draft-ms", preset_id="nature-methods")
    cfg = load_config(ms_dir)
    _, imp_issues = import_bundle(
        cfg, tarball, namespace="draft", source_uri="gh://acme-lab/draft@v0.1.0/draft.tar.gz"
    )
    assert imp_issues == []
    (ms_dir / "blueprint" / "claims.yaml").write_text(
        yaml.safe_dump(
            {
                "claims": [
                    {
                        "id": "draft-gate",
                        "section": "results",
                        "statement": "Draft bundle must not silently pass.",
                        "verifies_bundle": {
                            "namespace": "draft",
                            "require_gate_pass": True,
                            "require_oracle_verified": True,
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    results = verify_claims(cfg)
    assert len(results) == 1
    assert results[0].status == "RED"


def test_bundle_firewall_blocks_paths_pii_banned_cols_min_cell_n_and_forbidden(
    tmp_path: Path,
) -> None:
    d = _make_clean_staging(tmp_path, "dirty")
    (d / "manuscript_results.yml").write_text(
        "note: '/home/alice/secret/run'\npatient: PAT_01234\nbrand: LegacyToolCorp\n",
        encoding="utf-8",
    )
    (d / "tables" / "bad.csv").write_text(
        "sample_id,n_cases\nS1,3\nS2,10\n",
        encoding="utf-8",
    )
    issues = audit_bundle_directory(
        d,
        min_cell_n=5,
        forbidden_terms=(r"\bLegacyToolCorp\b",),
    )
    rules = {i.rule for i in issues}
    assert "local_path_leak" in rules
    assert "pii_pattern" in rules
    assert "forbidden_term" in rules
    assert "banned_column" in rules
    assert "min_cell_n" in rules


def test_bundle_import_blocks_tar_traversal(tmp_path: Path) -> None:
    ms_dir = scaffold_manuscript(tmp_path / "ms", preset_id="clinical-cohort")
    cfg = load_config(ms_dir)
    bad_tar = tmp_path / "evil.tar.gz"
    payload = tmp_path / "evil.txt"
    payload.write_text("pwned", encoding="utf-8")
    with tarfile.open(bad_tar, "w:gz") as tf:
        tf.add(payload, arcname="../escape.txt")

    try:
        import_bundle(cfg, bad_tar, namespace="evil")
        raise AssertionError("Expected ValueError on tar traversal")
    except ValueError as exc:
        assert "traversal" in str(exc).lower()


def test_bundle_fetch_local_and_strict_reject(tmp_path: Path) -> None:
    staging = _make_clean_staging(tmp_path, "local_src")
    _, pack_issues = pack_bundle(staging, bundle_id="local_src", version="0.1.0")
    assert pack_issues == []

    ms_dir = scaffold_manuscript(tmp_path / "ms_fetch", preset_id="clinical-cohort")
    toml_path = ms_dir / "manuscript-kit.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + f'\n[[bundles]]\nnamespace = "local_src"\nsource = "local://{staging}"\n',
        encoding="utf-8",
    )
    cfg = load_config(ms_dir)

    imported, issues = fetch_bundles(cfg, strict=False)
    assert issues == []
    assert imported == ["local_src"]

    # Strict mode rejects local:// sources both on fetch and on verify
    _, strict_fetch_issues = fetch_bundles(cfg, strict=True)
    assert any(i.rule == "local_uri_forbidden" for i in strict_fetch_issues)
    _, strict_ver_issues = verify_bundles(cfg, strict=True)
    assert any(i.rule == "local_uri_forbidden" for i in strict_ver_issues)


def test_fetch_api_bundle_snapshot(tmp_path: Path) -> None:
    spec_yml = tmp_path / "api.yml"
    spec_yml.write_text(
        yaml.safe_dump(
            {
                "bundle_id": "demo-api",
                "base_url": "https://api.example.org/api/v2",
                "endpoints": [{"key": "stats", "path": "/stats"}],
            }
        ),
        encoding="utf-8",
    )
    mock_resp = MagicMock()
    mock_resp.url = "https://api.example.org/api/v2/stats"
    mock_resp.status_code = 200
    body = json.dumps({"total": 512, "version": "2.4.0"}).encode("utf-8")
    mock_resp.content = body
    mock_resp.json.return_value = {"total": 512, "version": "2.4.0"}

    out_dir = tmp_path / "demo_api_bundle"
    with patch("manuscript_kit.bundles.requests.get", return_value=mock_resp):
        manifest, issues = fetch_api_bundle(spec_yml, out_dir, version="2026-12-29")

    assert issues == []
    assert manifest["archetype"] == "web-database"
    assert (out_dir / "api_snapshots" / "stats.json").exists()
    assert (out_dir / "api_snapshots" / "stats.meta.json").exists()
    assert (out_dir / "ro-crate-metadata.json").exists()


def test_scientific_formatters_and_hygiene_overrides(tmp_path: Path) -> None:
    assert format_metric_value(1.23e-5, style="sci", decimals=1) == "1.2 × 10^−5^"
    assert format_metric_value(1e-6, style="pow10") == "10^−6^"
    assert format_metric_value(0.00004, style="p_value") == "< 0.0001"
    assert format_metric_value(12.345, style="tokens_k", decimals=1) == "12.3k"
    assert format_ci_range(0.869, 0.892, decimals=3) == "0.869–0.892"
    assert format_ci_range(-0.232, -0.128, decimals=3) == "−0.232 to −0.128"

    ms_dir = scaffold_manuscript(tmp_path / "ms_hyg", preset_id="nature-methods")
    toml_path = ms_dir / "manuscript-kit.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            "allow_placeholders = false",
            'allow_placeholders = false\nallowed_model_names = ["claude-haiku-4.5"]\nforbidden_terms = ["\\\\bProprietaryLegacyApp\\\\b"]',
        ),
        encoding="utf-8",
    )
    qmd = ms_dir / "manuscript" / "manuscript.qmd"
    qmd.write_text("Evaluated claude-haiku-4.5 alongside ProprietaryLegacyApp.\n", encoding="utf-8")
    issues = check_hygiene(load_config(ms_dir))
    assert not any(i.rule == "llm_model_slug" for i in issues)
    assert any(i.rule == "forbidden_term" for i in issues)


def test_analysis_scaffold_all_languages_and_cli(tmp_path: Path) -> None:
    for lang, expected_script in [
        ("python", "scripts/export_bundle.py"),
        ("rust", "scripts/export_bundle.sh"),
        ("r-snakemake", "scripts/export_bundle.R"),
        ("ts-node", "scripts/export_bundle.mjs"),
    ]:
        dest = scaffold_analysis(
            tmp_path / f"bench-{lang}",
            archetype="closed-source-ruo" if lang == "rust" else "software-benchmark",
            lang=lang,
            manuscript_repo="berntpopp/demo-manuscript",
        )
        assert (dest / expected_script).exists()
        assert (dest / ".env.tpl").exists()
        assert (dest / "AGENTS.md").exists()
        assert (dest / ".github" / "workflows" / "bundle-publish.yml").exists()

    # Exercise CLI end-to-end: analysis init + bundle pack + verify-dir
    cli_dir = tmp_path / "cli-bench"
    assert main(["analysis", "init", str(cli_dir), "--lang", "python"]) == 0
    staging = _make_clean_staging(tmp_path, "cli_stage")
    assert (
        main(["bundle", "pack", str(staging), "--id", "demo", "--version", "1.0.0", "--ro-crate"])
        == 0
    )
    assert main(["bundle", "verify-dir", str(staging)]) == 0
