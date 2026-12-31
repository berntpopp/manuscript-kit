"""results-bundle/v1: Immutable, PII/IP-scrubbed handoff contract between analysis and manuscript repos.

Eliminates git submodules across all four archetypes (open-source tool + benchmark, closed-source RUO,
single/multi-site clinical cohorts, and live web databases) while keeping manuscript CI 100% offline.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
import yaml

from manuscript_kit.config import BundleSpec, HygieneConfig, ManuscriptConfig

BUNDLE_SCHEMA = "results-bundle/v1"
LOCK_SCHEMA = "bundle-lock/v1"

LOCAL_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<![A-Za-z0-9_])/home/[A-Za-z0-9._-]+/"),
    re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9._-]+/"),
    re.compile(r"(?<![A-Za-z0-9_])/tmp/[A-Za-z0-9._-]+"),
    re.compile(r"(?<![A-Za-z0-9_])/data/cephfs"),
    re.compile(r"(?<![A-Za-z0-9_])/mnt/nas-[A-Za-z0-9._-]+"),
    re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\"),
)

DEFAULT_BANNED_COLUMNS: frozenset[str] = frozenset(
    {
        "sample_id",
        "patient_id",
        "case_id",
        "donor_id",
        "lab_id",
        "dob",
        "date_of_birth",
        "first_name",
        "last_name",
        "full_name",
        "ssn",
        "mrn",
    }
)

DEFAULT_COUNT_COLUMNS: frozenset[str] = frozenset(
    {
        "n",
        "count",
        "n_cases",
        "n_carriers",
        "n_samples",
        "n_patients",
        "cell_n",
        "total_n",
        "cases",
        "carriers",
    }
)

TEXT_SCAN_EXTS: frozenset[str] = frozenset(
    {".yml", ".yaml", ".json", ".csv", ".tsv", ".md", ".txt"}
)


@dataclass(frozen=True)
class BundleIssue:
    file: str
    rule: str
    detail: str


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_info(directory: Path) -> tuple[str, bool, str]:
    """Return (commit_sha, dirty_tree, remote_url) for a git directory."""
    try:
        rev = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if rev.returncode != 0:
            return "unknown", False, ""
        commit = rev.stdout.strip()
        st = subprocess.run(
            ["git", "-C", str(directory), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
        dirty = bool(st.stdout.strip())
        rem = subprocess.run(
            ["git", "-C", str(directory), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
        url = rem.stdout.strip() if rem.returncode == 0 else ""
        # Strip embedded tokens if a remote URL ever had one
        url = re.sub(r"://[^/@]+@", "://", url)
        return commit, dirty, url
    except OSError:
        return "unknown", False, ""


def _infer_file_role(rel: str) -> str:
    if rel in ("manuscript_results.yml", "metrics.yml"):
        return "metrics"
    if rel == "manifest.json":
        return "manifest"
    if rel == "ro-crate-metadata.json":
        return "ro_crate"
    if rel.startswith("tables/"):
        return "table"
    if rel.startswith("figures/data/"):
        return "figure_data"
    if rel.startswith("figures/"):
        return "figure_asset"
    if rel.startswith("provenance/"):
        return "provenance"
    if rel.startswith("api_snapshots/"):
        return "api_snapshot"
    return "artifact"


def find_metrics_file(bundle_dir: Path) -> Path | None:
    for name in ("manuscript_results.yml", "metrics.yml"):
        cand = bundle_dir / name
        if cand.exists():
            return cand
    return None


def audit_bundle_directory(
    bundle_dir: Path,
    *,
    pii_patterns: tuple[str, ...] = HygieneConfig().pii_patterns,
    min_cell_n: int = 0,
    forbidden_terms: tuple[str, ...] = (),
    allow_pseudonymised_columns: tuple[str, ...] = (),
) -> list[BundleIssue]:
    """Run fail-closed privacy, path-scrubbing, min_cell_n, banned-column, and forbidden-term gates."""
    issues: list[BundleIssue] = []
    pii_res = [re.compile(p) for p in pii_patterns]
    forb_res = [re.compile(p, re.I) for p in forbidden_terms]
    allowed_cols = {c.lower() for c in allow_pseudonymised_columns}

    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(bundle_dir).as_posix()
        if rel in ("SHA256SUMS",):
            continue

        if path.suffix.lower() in TEXT_SCAN_EXTS:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat in LOCAL_PATH_PATTERNS:
                m = pat.search(text)
                if m:
                    issues.append(
                        BundleIssue(rel, "local_path_leak", f"Unsanitized host path '{m.group(0)}'")
                    )
                    break

            for pat in pii_res:
                m = pat.search(text)
                if m:
                    issues.append(
                        BundleIssue(rel, "pii_pattern", f"Matched PII pattern '{m.group(0)}'")
                    )

            for pat in forb_res:
                m = pat.search(text)
                if m:
                    issues.append(
                        BundleIssue(rel, "forbidden_term", f"Forbidden term '{m.group(0)}'")
                    )

        # Tabular column & min_cell_n governance on tables/ and figures/data/
        if path.suffix.lower() in (".csv", ".tsv") and (
            rel.startswith("tables/") or rel.startswith("figures/data/")
        ):
            delim = "\t" if path.suffix.lower() == ".tsv" else ","
            try:
                with path.open(encoding="utf-8", newline="") as fh:
                    reader = csv.DictReader(fh, delimiter=delim)
                    headers = [h.strip() for h in (reader.fieldnames or []) if h]
                    for h in headers:
                        hl = h.lower()
                        if hl in DEFAULT_BANNED_COLUMNS and hl not in allowed_cols:
                            issues.append(
                                BundleIssue(
                                    rel,
                                    "banned_column",
                                    f"Raw identifier column '{h}' not allowed in aggregate bundle",
                                )
                            )
                    if min_cell_n > 0:
                        count_headers = [h for h in headers if h.lower() in DEFAULT_COUNT_COLUMNS]
                        for row_idx, row in enumerate(reader, 2):
                            for ch in count_headers:
                                raw_val = (row.get(ch) or "").strip()
                                if re.fullmatch(r"\d+", raw_val):
                                    ival = int(raw_val)
                                    if 0 < ival < min_cell_n:
                                        issues.append(
                                            BundleIssue(
                                                f"{rel}:{row_idx}",
                                                "min_cell_n",
                                                f"Column '{ch}'={ival} violates min_cell_n={min_cell_n}",
                                            )
                                        )
            except OSError as exc:
                issues.append(BundleIssue(rel, "read_error", str(exc)))

    return issues


def _build_ro_crate(manifest: dict[str, Any]) -> dict[str, Any]:
    """Emit a W3C RO-Crate 1.1 JSON-LD metadata document from a results-bundle/v1 manifest."""
    has_part = [{"@id": f["path"]} for f in manifest.get("files", [])]
    graph: list[dict[str, Any]] = [
        {
            "@type": "CreativeWork",
            "@id": "ro-crate-metadata.json",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": f"{manifest['bundle_id']} ({manifest['version']})",
            "datePublished": manifest["created_at"],
            "license": manifest.get("governance", {}).get("license", "CC-BY-4.0"),
            "hasPart": has_part,
        },
    ]
    for f in manifest.get("files", []):
        graph.append(
            {
                "@id": f["path"],
                "@type": "File",
                "encodingFormat": "text/csv"
                if f["path"].endswith(".csv")
                else "application/octet-stream",
                "contentSize": str(f["bytes"]),
                "sha256": f["sha256"],
            }
        )
    return {"@context": "https://w3id.org/ro/crate/1.1/context", "@graph": graph}


def _write_sha256sums(bundle_dir: Path) -> list[dict[str, Any]]:
    """Compute SHA256SUMS for every file in bundle_dir (excluding SHA256SUMS itself)."""
    entries: list[dict[str, Any]] = []
    lines: list[str] = []
    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(bundle_dir).as_posix()
        if rel == "SHA256SUMS":
            continue
        digest = sha256_file(path)
        size = path.stat().st_size
        entries.append(
            {"path": rel, "role": _infer_file_role(rel), "sha256": digest, "bytes": size}
        )
        lines.append(f"{digest}  {rel}")
    (bundle_dir / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return entries


def pack_bundle(
    src_dir: Path,
    *,
    bundle_id: str,
    version: str,
    namespace: str = "",
    archetype: str = "software-benchmark",
    out_archive: Path | None = None,
    min_cell_n: int = 0,
    pii_patterns: tuple[str, ...] = HygieneConfig().pii_patterns,
    forbidden_terms: tuple[str, ...] = (),
    allow_pseudonymised_columns: tuple[str, ...] = (),
    producer_repo: str = "",
    gate_verdict: str = "DRAFT",
    external_oracle_verified: bool = False,
    split: str = "mixed",
    binary_sha256: str = "",
    config_sha256: str = "",
    ro_crate: bool = False,
    strict: bool = False,
) -> tuple[dict[str, Any], list[BundleIssue]]:
    """Validate, firewall-check, seal (manifest.json + SHA256SUMS), and optionally tar.gz a bundle."""
    src = src_dir.resolve()
    issues: list[BundleIssue] = []

    metrics_file = find_metrics_file(src)
    if metrics_file is None:
        return {}, [
            BundleIssue(
                str(src),
                "missing_metrics",
                "Bundle directory must contain manuscript_results.yml or metrics.yml",
            )
        ]

    parsed_metrics = yaml.safe_load(metrics_file.read_text(encoding="utf-8"))
    if not isinstance(parsed_metrics, dict):
        return {}, [
            BundleIssue(metrics_file.name, "invalid_metrics", "Metrics YAML must be a mapping")
        ]

    commit, dirty, detected_repo = _git_info(src)
    if strict and dirty:
        issues.append(BundleIssue("manifest.json", "dirty_tree", "Producer git tree is dirty"))
    if strict and gate_verdict.upper() != "PASS":
        issues.append(
            BundleIssue(
                "manifest.json",
                "gate_not_pass",
                f"Bundle gate verdict is {gate_verdict.upper()} (strict mode requires PASS)",
            )
        )

    issues.extend(
        audit_bundle_directory(
            src,
            pii_patterns=pii_patterns,
            min_cell_n=min_cell_n,
            forbidden_terms=forbidden_terms,
            allow_pseudonymised_columns=allow_pseudonymised_columns,
        )
    )
    if issues:
        return {}, issues

    # First pass file inventory (excluding manifest.json, SHA256SUMS, ro-crate-metadata.json)
    content_files: list[dict[str, Any]] = []
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(src).as_posix()
        if rel in ("manifest.json", "SHA256SUMS", "ro-crate-metadata.json"):
            continue
        content_files.append(
            {
                "path": rel,
                "role": _infer_file_role(rel),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )

    manifest: dict[str, Any] = {
        "schema": BUNDLE_SCHEMA,
        "bundle_id": bundle_id,
        "namespace": namespace or bundle_id,
        "version": version,
        "created_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "archetype": archetype,
        "producer": {
            "repo": producer_repo or detected_repo,
            "commit": commit,
            "dirty_tree": dirty,
            "binary_sha256": binary_sha256,
            "config_sha256": config_sha256,
        },
        "gates": {
            "verdict": gate_verdict.upper(),
            "external_oracle_verified": external_oracle_verified,
            "split": split,
        },
        "governance": {
            "classification": "aggregate_safe",
            "pii_scanned": True,
            "pii_patterns_checked": list(pii_patterns),
            "min_cell_n": min_cell_n,
            "scrubbed_paths": True,
            "forbidden_terms_checked": list(forbidden_terms),
            "license": "CC-BY-4.0",
        },
        "files": content_files,
    }

    (src / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if ro_crate:
        crate = _build_ro_crate(manifest)
        (src / "ro-crate-metadata.json").write_text(
            json.dumps(crate, indent=2) + "\n", encoding="utf-8"
        )
    _write_sha256sums(src)

    if out_archive is not None:
        out_archive = out_archive.resolve()
        out_archive.parent.mkdir(parents=True, exist_ok=True)
        prefix = f"{bundle_id}-{version}"
        with tarfile.open(out_archive, "w:gz") as tf:
            for path in sorted(src.rglob("*")):
                if path.is_file():
                    rel = path.relative_to(src).as_posix()
                    tf.add(path, arcname=f"{prefix}/{rel}")

    return manifest, []


def verify_single_bundle_dir(
    bundle_dir: Path,
    *,
    pii_patterns: tuple[str, ...] = HygieneConfig().pii_patterns,
    min_cell_n: int = 0,
    forbidden_terms: tuple[str, ...] = (),
    allow_pseudonymised_columns: tuple[str, ...] = (),
    strict: bool = False,
) -> tuple[dict[str, Any], list[BundleIssue]]:
    """Verify manifest.json, SHA256SUMS integrity (no tampered or unhashed files), and privacy gates."""
    issues: list[BundleIssue] = []
    manifest_path = bundle_dir / "manifest.json"
    sums_path = bundle_dir / "SHA256SUMS"

    if not manifest_path.exists():
        return {}, [BundleIssue(str(bundle_dir), "missing_manifest", "Missing manifest.json")]
    if not sums_path.exists():
        return {}, [BundleIssue(str(bundle_dir), "missing_sha256sums", "Missing SHA256SUMS")]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, [BundleIssue("manifest.json", "invalid_json", str(exc))]

    if not isinstance(manifest, dict) or manifest.get("schema") != BUNDLE_SCHEMA:
        return {}, [
            BundleIssue(
                "manifest.json",
                "invalid_schema",
                f"Expected schema '{BUNDLE_SCHEMA}', got {manifest.get('schema') if isinstance(manifest, dict) else type(manifest).__name__}",
            )
        ]

    # Parse SHA256SUMS and compare against actual files on disk
    recorded: dict[str, str] = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        parts = s.split(None, 1)
        if len(parts) != 2:
            issues.append(BundleIssue("SHA256SUMS", "malformed_line", s))
            continue
        recorded[parts[1].lstrip("*")] = parts[0].lower()

    actual_files: set[str] = set()
    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(bundle_dir).as_posix()
        if rel == "SHA256SUMS":
            continue
        actual_files.add(rel)
        if rel not in recorded:
            issues.append(
                BundleIssue(rel, "unhashed_file", "File present on disk but absent from SHA256SUMS")
            )
        else:
            actual_hash = sha256_file(path).lower()
            if actual_hash != recorded[rel]:
                issues.append(
                    BundleIssue(
                        rel,
                        "sha256_mismatch",
                        f"Expected {recorded[rel][:12]}, got {actual_hash[:12]}",
                    )
                )

    for rel in sorted(set(recorded) - actual_files):
        issues.append(BundleIssue(rel, "missing_file", "Listed in SHA256SUMS but missing on disk"))

    eff_min_cell_n = max(min_cell_n, int(manifest.get("governance", {}).get("min_cell_n", 0) or 0))
    issues.extend(
        audit_bundle_directory(
            bundle_dir,
            pii_patterns=pii_patterns,
            min_cell_n=eff_min_cell_n,
            forbidden_terms=forbidden_terms,
            allow_pseudonymised_columns=allow_pseudonymised_columns,
        )
    )

    if strict:
        prod = manifest.get("producer", {})
        gates = manifest.get("gates", {})
        gov = manifest.get("governance", {})
        if prod.get("dirty_tree") is True:
            issues.append(
                BundleIssue("manifest.json", "dirty_tree", "strict: producer git tree was dirty")
            )
        if str(gates.get("verdict", "PASS")).upper() == "FAIL":
            issues.append(
                BundleIssue("manifest.json", "gate_failed", "strict: bundle gate verdict is FAIL")
            )
        if gov.get("pii_scanned") is not True:
            issues.append(
                BundleIssue(
                    "manifest.json", "pii_unscanned", "strict: governance.pii_scanned is not true"
                )
            )

    return manifest, issues


def _safe_extract_tar(archive: Path, dest: Path) -> Path:
    """Safely extract tar.gz preventing path traversal, returning root bundle dir inside dest."""
    dest_resolved = dest.resolve()
    with tarfile.open(archive, "r:*") as tf:
        for member in tf.getmembers():
            member_path = (dest_resolved / member.name).resolve()
            if not str(member_path).startswith(str(dest_resolved)):
                raise ValueError(f"Unsafe tar path traversal blocked: {member.name}")
            if member.issym() or member.islnk():
                raise ValueError(f"Symlink/hardlink blocked in bundle archive: {member.name}")
        tf.extractall(dest_resolved, filter="data")

    if (dest_resolved / "manifest.json").exists():
        return dest_resolved
    subdirs = [p for p in dest_resolved.iterdir() if p.is_dir()]
    if len(subdirs) == 1 and (subdirs[0] / "manifest.json").exists():
        return subdirs[0]
    raise ValueError(f"No manifest.json found inside archive {archive.name}")


def _load_lock(lock_path: Path) -> dict[str, Any]:
    if lock_path.exists():
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("bundles"), dict):
            return data
    return {"schema": LOCK_SCHEMA, "bundles": {}}


def _save_lock(lock_path: Path, lock_data: dict[str, Any]) -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(json.dumps(lock_data, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def import_bundle(
    cfg: ManuscriptConfig,
    source_path: Path,
    *,
    namespace: str,
    source_uri: str = "",
    min_cell_n: int = 0,
    strict: bool = False,
) -> tuple[Path, list[BundleIssue]]:
    """Verify and import a local directory or .tar.gz results-bundle/v1 into data/bundles/<namespace>/."""
    src = source_path.resolve()
    eff_min_n = max(min_cell_n, cfg.hygiene.min_cell_n)
    archive_sha256 = sha256_file(src) if src.is_file() else ""

    with tempfile.TemporaryDirectory(prefix="mskit-bundle-") as tmp:
        tmp_path = Path(tmp)
        if src.is_file():
            extracted = _safe_extract_tar(src, tmp_path)
        elif src.is_dir():
            extracted = src
        else:
            return Path(), [BundleIssue(str(src), "not_found", f"Bundle source not found: {src}")]

        manifest, issues = verify_single_bundle_dir(
            extracted,
            pii_patterns=cfg.hygiene.pii_patterns,
            min_cell_n=eff_min_n,
            forbidden_terms=cfg.hygiene.forbidden_terms,
            allow_pseudonymised_columns=cfg.hygiene.allow_pseudonymised_columns,
            strict=strict,
        )
        if issues:
            return Path(), issues

        dest_dir = cfg.resolve(cfg.bundles_dir) / namespace
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(extracted, dest_dir)

    manifest_sha = sha256_file(dest_dir / "manifest.json")
    sums_sha = sha256_file(dest_dir / "SHA256SUMS")
    lock_path = cfg.resolve(cfg.bundle_lock)
    lock_data = _load_lock(lock_path)
    lock_data["bundles"][namespace] = {
        "source": source_uri or f"local://{src.name}",
        "bundle_id": manifest.get("bundle_id", namespace),
        "version": manifest.get("version", "unknown"),
        "producer_commit": manifest.get("producer", {}).get("commit", "unknown"),
        "archive_sha256": archive_sha256,
        "manifest_sha256": manifest_sha,
        "sha256sums_sha256": sums_sha,
        "fetched_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _save_lock(lock_path, lock_data)
    return dest_dir, []


def _download_bundle_uri(cfg: ManuscriptConfig, spec: BundleSpec, workdir: Path) -> Path:
    uri = spec.source.strip()
    if uri.startswith("local://"):
        rel = uri[len("local://") :]
        return cfg.resolve(rel)
    if uri.startswith("gh://"):
        # gh://<owner>/<repo>@<tag>/<asset>
        m = re.fullmatch(r"gh://([^/@]+/[^/@]+)@([^/]+)/(.+)", uri)
        if not m:
            raise ValueError(f"Invalid gh:// URI '{uri}' (expected gh://owner/repo@tag/asset)")
        repo, tag, asset = m.groups()
        res = subprocess.run(
            [
                "gh",
                "release",
                "download",
                tag,
                "--repo",
                repo,
                "--pattern",
                asset,
                "--dir",
                str(workdir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(f"gh release download failed: {res.stderr.strip()}")
        matches = list(workdir.glob(asset))
        if not matches:
            raise FileNotFoundError(f"Downloaded asset not found matching {asset}")
        return matches[0]
    if uri.startswith("gs://"):
        out_file = workdir / Path(uri).name
        cmd = ["gcloud", "storage", "cp", uri, str(out_file)]
        if shutil.which("gcloud") is None:
            cmd = ["gsutil", "cp", uri, str(out_file)]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"GCS download failed: {res.stderr.strip()}")
        return out_file
    if uri.startswith(("https://", "http://")):
        out_file = workdir / (Path(uri.split("?")[0]).name or f"{spec.namespace}.tar.gz")
        resp = requests.get(uri, timeout=60)
        resp.raise_for_status()
        out_file.write_bytes(resp.content)
        return out_file
    raise ValueError(f"Unsupported bundle URI scheme: {uri}")


def fetch_bundles(
    cfg: ManuscriptConfig, *, namespace: str | None = None, strict: bool = False
) -> tuple[list[str], list[BundleIssue]]:
    """Fetch all declared [[bundles]] from manuscript-kit.toml, verify, and lock."""
    selected = [b for b in cfg.bundles if namespace is None or b.namespace == namespace]
    if not selected:
        return [], [
            BundleIssue("manuscript-kit.toml", "no_bundles", "No matching [[bundles]] configured")
        ]

    imported: list[str] = []
    all_issues: list[BundleIssue] = []

    for spec in selected:
        if strict and spec.source.startswith("local://"):
            all_issues.append(
                BundleIssue(
                    spec.namespace,
                    "local_uri_forbidden",
                    f"strict: local:// bundle URI not allowed ({spec.source})",
                )
            )
            continue
        with tempfile.TemporaryDirectory(prefix="mskit-fetch-") as tmp:
            try:
                local_src = _download_bundle_uri(cfg, spec, Path(tmp))
            except Exception as exc:
                all_issues.append(BundleIssue(spec.namespace, "fetch_error", str(exc)))
                continue
            _, issues = import_bundle(
                cfg,
                local_src,
                namespace=spec.namespace,
                source_uri=spec.source,
                min_cell_n=spec.min_cell_n,
                strict=strict,
            )
            if issues:
                all_issues.extend(issues)
            else:
                imported.append(spec.namespace)

    return imported, all_issues


def verify_bundles(cfg: ManuscriptConfig, *, strict: bool = False) -> tuple[int, list[BundleIssue]]:
    """Offline CI Gate 0: verify all mounted bundles against SHA256SUMS, bundle.lock.json, and governance."""
    bundles_root = cfg.resolve(cfg.bundles_dir)
    lock_path = cfg.resolve(cfg.bundle_lock)
    issues: list[BundleIssue] = []

    lock_bundles = _load_lock(lock_path).get("bundles", {}) if lock_path.exists() else {}
    mounted_dirs = (
        sorted(p for p in bundles_root.iterdir() if p.is_dir() and (p / "manifest.json").exists())
        if bundles_root.exists()
        else []
    )
    mounted_map = {p.name: p for p in mounted_dirs}

    # Check every required configured bundle is present
    spec_map = {b.namespace: b for b in cfg.bundles}
    for spec in cfg.bundles:
        if spec.required and spec.namespace not in mounted_map:
            issues.append(
                BundleIssue(
                    spec.namespace,
                    "missing_bundle",
                    f"Required bundle '{spec.namespace}' not found in {cfg.bundles_dir}",
                )
            )

    for ns, bdir in mounted_map.items():
        spec_min = spec_map[ns].min_cell_n if ns in spec_map else 0
        manifest, b_issues = verify_single_bundle_dir(
            bdir,
            pii_patterns=cfg.hygiene.pii_patterns,
            min_cell_n=max(spec_min, cfg.hygiene.min_cell_n),
            forbidden_terms=cfg.hygiene.forbidden_terms,
            allow_pseudonymised_columns=cfg.hygiene.allow_pseudonymised_columns,
            strict=strict,
        )
        issues.extend(b_issues)

        if lock_path.exists():
            lock_entry = lock_bundles.get(ns)
            if not isinstance(lock_entry, dict):
                issues.append(
                    BundleIssue(
                        ns, "unlocked_bundle", f"Bundle '{ns}' missing from {cfg.bundle_lock}"
                    )
                )
            else:
                actual_msha = sha256_file(bdir / "manifest.json")
                if lock_entry.get("manifest_sha256") != actual_msha:
                    issues.append(
                        BundleIssue(
                            ns,
                            "lock_mismatch",
                            f"manifest.json SHA-256 drifted from {cfg.bundle_lock}",
                        )
                    )
                if strict and str(lock_entry.get("source", "")).startswith("local://"):
                    issues.append(
                        BundleIssue(
                            ns,
                            "local_uri_forbidden",
                            f"strict: bundle '{ns}' was locked from a local:// source",
                        )
                    )
        elif strict and mounted_dirs:
            issues.append(
                BundleIssue(
                    cfg.bundle_lock, "missing_lockfile", f"strict: missing {cfg.bundle_lock}"
                )
            )

    return len(mounted_dirs), issues


def bundle_status(cfg: ManuscriptConfig) -> list[dict[str, Any]]:
    """Return concise status records for every mounted bundle."""
    bundles_root = cfg.resolve(cfg.bundles_dir)
    lock_path = cfg.resolve(cfg.bundle_lock)
    lock_bundles = _load_lock(lock_path).get("bundles", {}) if lock_path.exists() else {}
    rows: list[dict[str, Any]] = []
    if not bundles_root.exists():
        return rows
    for bdir in sorted(
        p for p in bundles_root.iterdir() if p.is_dir() and (p / "manifest.json").exists()
    ):
        ns = bdir.name
        manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
        lock_entry = lock_bundles.get(ns, {})
        actual_sha = sha256_file(bdir / "manifest.json")
        rows.append(
            {
                "namespace": ns,
                "bundle_id": manifest.get("bundle_id", ns),
                "version": manifest.get("version", "?"),
                "commit": str(manifest.get("producer", {}).get("commit", "?"))[:12],
                "dirty": bool(manifest.get("producer", {}).get("dirty_tree", False)),
                "gate": manifest.get("gates", {}).get("verdict", "?"),
                "locked": bool(lock_entry) and lock_entry.get("manifest_sha256") == actual_sha,
                "source": lock_entry.get("source", "untracked"),
            }
        )
    return rows


def fetch_api_bundle(
    api_spec_yml: Path,
    out_dir: Path,
    *,
    bundle_id: str = "",
    version: str = "",
    ro_crate: bool = True,
) -> tuple[dict[str, Any], list[BundleIssue]]:
    """Snapshot REST API JSON endpoints into a sealed results-bundle/v1 (for live web DB manuscripts)."""
    spec = yaml.safe_load(api_spec_yml.read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or not isinstance(spec.get("endpoints"), list):
        raise ValueError(f"Invalid API spec YAML: {api_spec_yml}")

    base_url = str(spec.get("base_url", "")).rstrip("/")
    bid = bundle_id or str(spec.get("bundle_id", api_spec_yml.stem))
    ver = version or dt.date.today().isoformat()
    headers = {str(k): str(v) for k, v in (spec.get("headers") or {}).items()}

    out_dir.mkdir(parents=True, exist_ok=True)
    snap_dir = out_dir / "api_snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)

    summary_metrics: dict[str, Any] = {
        "api": {
            "base_url": base_url,
            "snapshot_date": dt.date.today().isoformat(),
            "endpoint_count": len(spec["endpoints"]),
        },
        "endpoints": {},
    }

    for ep in spec["endpoints"]:
        key = str(ep["key"])
        ep_path = str(ep["path"])
        url = (
            ep_path
            if ep_path.startswith(("http://", "https://"))
            else f"{base_url}/{ep_path.lstrip('/')}"
        )
        params = ep.get("params") or {}
        resp = requests.get(url, params=params, headers=headers, timeout=60)
        resp.raise_for_status()
        payload_bytes = resp.content
        payload_sha = hashlib.sha256(payload_bytes).hexdigest()

        (snap_dir / f"{key}.json").write_bytes(payload_bytes)
        meta = {
            "key": key,
            "url": resp.url,
            "status_code": resp.status_code,
            "retrieved_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sha256": payload_sha,
            "bytes": len(payload_bytes),
        }
        (snap_dir / f"{key}.meta.json").write_text(
            json.dumps(meta, indent=2) + "\n", encoding="utf-8"
        )

        parsed = resp.json()
        ep_summary: dict[str, Any] = {"sha256_short": payload_sha[:12]}
        if isinstance(parsed, list):
            ep_summary["record_count"] = len(parsed)
        elif isinstance(parsed, dict):
            for count_key in ("total", "count", "n", "version"):
                if count_key in parsed and isinstance(parsed[count_key], (int, float, str)):
                    ep_summary[count_key] = parsed[count_key]
        summary_metrics["endpoints"][key] = ep_summary

    (out_dir / "manuscript_results.yml").write_text(
        yaml.safe_dump(summary_metrics, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return pack_bundle(
        out_dir,
        bundle_id=bid,
        version=ver,
        archetype="web-database",
        ro_crate=ro_crate,
    )
