"""Typed configuration contract loaded from manuscript-kit.toml or pyproject.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProseConfig:
    max_sent_len: int = 55
    warn_sent_len: int = 50
    max_para_words: int = 250
    min_cv: float = 0.30
    min_adj: float = 6.0
    min_short_pct: float = 0.08
    max_ing_rate: float = 0.12
    max_nom_density: float = 5.5
    no_semicolons: bool = False


@dataclass(frozen=True)
class HygieneConfig:
    private_repo_patterns: tuple[str, ...] = ()
    pii_patterns: tuple[str, ...] = (
        r"\bPAT[_-]?\d{4,}\b",
        r"\bSUBJ[_-]?\d{4,}\b",
    )
    forbidden_terms: tuple[str, ...] = ()
    allowed_model_names: tuple[str, ...] = ()
    allow_pseudonymised_columns: tuple[str, ...] = ()
    min_cell_n: int = 0
    forbid_supplementary_word: bool = False
    allow_placeholders: bool = False


@dataclass(frozen=True)
class BundleSpec:
    namespace: str
    source: str
    mode: str = "committed-light"  # "committed-light" | "remote-cached"
    min_cell_n: int = 0
    required: bool = True


@dataclass(frozen=True)
class FormatRule:
    pattern: str
    style: str = "auto"  # "auto"|"int_comma"|"pct"|"usd"|"sci"|"pow10"|"fixed"|"p_value"|"tokens_k"
    decimals: int = 2
    signed: bool = False


@dataclass(frozen=True)
class ZoteroConfig:
    library_id: str = ""
    library_type: str = "group"
    bib_path: str = "bibliography/references.bib"
    references_dir: str = "data/references"
    summaries_dir: str = "data/summaries"
    fulltext_dir: str = "data/fulltext"
    pdf_cache_dir: str = "data/.pdf_cache"
    citation_keys_file: str = "bibliography/citation-keys.json"
    ledger_tsv: str = "docs/literature_ledger.tsv"
    citation_key_overrides: dict[str, str] = field(default_factory=dict)
    field_overrides: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class ManuscriptConfig:
    root: Path
    name: str = "manuscript"
    preset: str = "clinical-cohort"
    manuscript_dir: str = "manuscript"
    main_qmd: str = "manuscript/manuscript.qmd"
    supp_qmd: str = "manuscript/supplementary.qmd"
    variables_yml: str = "manuscript/_variables.yml"
    variables_index_md: str = "docs/variables_index.md"
    claims_yaml: str = "blueprint/claims.yaml"
    results_source: str = ""
    bundles_dir: str = "data/bundles"
    bundle_lock: str = "bundle.lock.json"
    literature_values_yml: str = ""
    config_values_yml: str = ""
    bundles: tuple[BundleSpec, ...] = ()
    format_rules: tuple[FormatRule, ...] = ()
    prose: ProseConfig = field(default_factory=ProseConfig)
    hygiene: HygieneConfig = field(default_factory=HygieneConfig)
    zotero: ZoteroConfig = field(default_factory=ZoteroConfig)

    def resolve(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else (self.root / p)

    @property
    def qmd_files(self) -> list[Path]:
        ms_dir = self.resolve(self.manuscript_dir)
        if not ms_dir.exists():
            return []
        return sorted(ms_dir.rglob("*.qmd"))


def _sub_dict(raw: dict[str, Any], key: str) -> dict[str, Any]:
    val = raw.get(key, {})
    return val if isinstance(val, dict) else {}


def load_config(project_root: Path | None = None) -> ManuscriptConfig:
    """Load configuration from manuscript-kit.toml, pyproject.toml [tool.manuscript-kit], or defaults."""
    root = (project_root or Path.cwd()).resolve()
    raw: dict[str, Any] = {}

    toml_path = root / "manuscript-kit.toml"
    pyproject_path = root / "pyproject.toml"
    if toml_path.exists():
        raw = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    elif pyproject_path.exists():
        parsed = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        tool = parsed.get("tool", {})
        if isinstance(tool, dict) and isinstance(tool.get("manuscript-kit"), dict):
            raw = tool["manuscript-kit"]

    proj = _sub_dict(raw, "project") if "project" in raw else raw
    prose_raw = _sub_dict(raw, "prose")
    hyg_raw = _sub_dict(raw, "hygiene")
    zot_raw = _sub_dict(raw, "zotero")

    prose = ProseConfig(
        max_sent_len=int(prose_raw.get("max_sent_len", 55)),
        warn_sent_len=int(prose_raw.get("warn_sent_len", 50)),
        max_para_words=int(prose_raw.get("max_para_words", 250)),
        min_cv=float(prose_raw.get("min_cv", 0.30)),
        min_adj=float(prose_raw.get("min_adj", 6.0)),
        min_short_pct=float(prose_raw.get("min_short_pct", 0.08)),
        max_ing_rate=float(prose_raw.get("max_ing_rate", 0.12)),
        max_nom_density=float(prose_raw.get("max_nom_density", 5.5)),
        no_semicolons=bool(prose_raw.get("no_semicolons", False)),
    )

    default_pii = HygieneConfig().pii_patterns
    hygiene = HygieneConfig(
        private_repo_patterns=tuple(str(x) for x in hyg_raw.get("private_repo_patterns", ())),
        pii_patterns=tuple(str(x) for x in hyg_raw.get("pii_patterns", default_pii)),
        forbidden_terms=tuple(str(x) for x in hyg_raw.get("forbidden_terms", ())),
        allowed_model_names=tuple(str(x) for x in hyg_raw.get("allowed_model_names", ())),
        allow_pseudonymised_columns=tuple(
            str(x) for x in hyg_raw.get("allow_pseudonymised_columns", ())
        ),
        min_cell_n=int(hyg_raw.get("min_cell_n", 0)),
        forbid_supplementary_word=bool(hyg_raw.get("forbid_supplementary_word", False)),
        allow_placeholders=bool(hyg_raw.get("allow_placeholders", False)),
    )

    bundles_raw = raw.get("bundles", [])
    bundles: list[BundleSpec] = []
    if isinstance(bundles_raw, list):
        for item in bundles_raw:
            if isinstance(item, dict) and item.get("namespace"):
                bundles.append(
                    BundleSpec(
                        namespace=str(item["namespace"]),
                        source=str(item.get("source", "")),
                        mode=str(item.get("mode", "committed-light")),
                        min_cell_n=int(item.get("min_cell_n", hygiene.min_cell_n)),
                        required=bool(item.get("required", True)),
                    )
                )

    fmt_raw = raw.get("format_rules", [])
    format_rules: list[FormatRule] = []
    if isinstance(fmt_raw, list):
        for item in fmt_raw:
            if isinstance(item, dict) and item.get("pattern"):
                format_rules.append(
                    FormatRule(
                        pattern=str(item["pattern"]),
                        style=str(item.get("style", "auto")),
                        decimals=int(item.get("decimals", 2)),
                        signed=bool(item.get("signed", False)),
                    )
                )

    raw_key_overrides = zot_raw.get("citation_key_overrides", {})
    key_overrides = (
        {str(k): str(v) for k, v in raw_key_overrides.items()}
        if isinstance(raw_key_overrides, dict)
        else {}
    )
    raw_field_overrides = zot_raw.get("field_overrides", {})
    field_overrides: dict[str, dict[str, str]] = {}
    if isinstance(raw_field_overrides, dict):
        for k, v in raw_field_overrides.items():
            if isinstance(v, dict):
                field_overrides[str(k)] = {str(fk): str(fv) for fk, fv in v.items()}

    zotero = ZoteroConfig(
        library_id=str(zot_raw.get("library_id", "")),
        library_type=str(zot_raw.get("library_type", "group")),
        bib_path=str(zot_raw.get("bib_path", "bibliography/references.bib")),
        references_dir=str(zot_raw.get("references_dir", "data/references")),
        summaries_dir=str(zot_raw.get("summaries_dir", "data/summaries")),
        fulltext_dir=str(zot_raw.get("fulltext_dir", "data/fulltext")),
        pdf_cache_dir=str(zot_raw.get("pdf_cache_dir", "data/.pdf_cache")),
        citation_keys_file=str(
            zot_raw.get("citation_keys_file", "bibliography/citation-keys.json")
        ),
        ledger_tsv=str(zot_raw.get("ledger_tsv", "docs/literature_ledger.tsv")),
        citation_key_overrides=key_overrides,
        field_overrides=field_overrides,
    )

    return ManuscriptConfig(
        root=root,
        name=str(proj.get("name", root.name)),
        preset=str(proj.get("preset", "clinical-cohort")),
        manuscript_dir=str(proj.get("manuscript_dir", "manuscript")),
        main_qmd=str(proj.get("main_qmd", "manuscript/manuscript.qmd")),
        supp_qmd=str(proj.get("supp_qmd", "manuscript/supplementary.qmd")),
        variables_yml=str(proj.get("variables_yml", "manuscript/_variables.yml")),
        variables_index_md=str(proj.get("variables_index_md", "docs/variables_index.md")),
        claims_yaml=str(proj.get("claims_yaml", "blueprint/claims.yaml")),
        results_source=str(proj.get("results_source", "")),
        bundles_dir=str(proj.get("bundles_dir", "data/bundles")),
        bundle_lock=str(proj.get("bundle_lock", "bundle.lock.json")),
        literature_values_yml=str(proj.get("literature_values_yml", "")),
        config_values_yml=str(proj.get("config_values_yml", "")),
        bundles=tuple(bundles),
        format_rules=tuple(format_rules),
        prose=prose,
        hygiene=hygiene,
        zotero=zotero,
    )
