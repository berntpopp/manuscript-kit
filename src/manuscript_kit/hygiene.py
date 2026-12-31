"""Publication-surface hygiene, private-repo leak guard, PII guard, forbidden-terms, and placeholder validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from manuscript_kit.config import ManuscriptConfig

INTERNAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "git_commit_hash": re.compile(r"\b[0-9a-f]{12,64}\b"),
    "llm_model_slug": re.compile(r"\b(?:claude|gemini|gpt|o[134])-[0-9a-z._-]{2,}\b", re.I),
    "internal_path": re.compile(
        r"(?<![\w/])(?:analysis|outputs|models|scripts|docs/research|data/processed|data/summaries)/[\w./-]+",
        re.I,
    ),
    "repo_narration": re.compile(
        r"\b(?:_variables\.yml|manuscript_results\.yml|AGENTS\.md|CLAUDE\.md|GEMINI\.md|"
        r"pinned submodules?|saved snapshot|recorded artifact|repository revision|audit inspection|artifact drift)\b",
        re.I,
    ),
}

PLACEHOLDER_PATTERNS: dict[str, re.Pattern[str]] = {
    "double_bracket": re.compile(r"\[\[[^\]]+\]\]"),
    "caps_note": re.compile(r"\[[A-Z]{2}[A-Z\-]*(?:\s+[A-Z0-9@;_./:-]+)+\]"),
    "todo_marker": re.compile(r"\b(?:TODO|FIXME|XXX|TBD)\b"),
    "mark_span": re.compile(r"\[[^\]]+\]\{\.mark\}"),
}


@dataclass(frozen=True)
class HygieneIssue:
    file: str
    line: int
    rule: str
    value: str


def _strip_frontmatter_and_comments(text: str) -> str:
    def _sp(m: re.Match[str]) -> str:
        return "\n" * m.group(0).count("\n")

    out = re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", _sp, text, flags=re.S)
    out = re.sub(r"<!--.*?-->", _sp, out, flags=re.S)
    return out


def check_hygiene(
    cfg: ManuscriptConfig, *, check_placeholders: bool | None = None
) -> list[HygieneIssue]:
    """Scan publication sources (.qmd, .svg) for internal leaks, PII, private repos, forbidden terms, and placeholders."""
    enforce_placeholders = (
        not cfg.hygiene.allow_placeholders if check_placeholders is None else check_placeholders
    )
    ms_dir = cfg.resolve(cfg.manuscript_dir)
    if not ms_dir.exists():
        return []

    sources = sorted([*ms_dir.rglob("*.qmd"), *ms_dir.rglob("*.svg")])
    issues: list[HygieneIssue] = []

    priv_res = [re.compile(p, re.I) for p in cfg.hygiene.private_repo_patterns]
    pii_res = [re.compile(p) for p in cfg.hygiene.pii_patterns]
    forbidden_res = [re.compile(p, re.I) for p in cfg.hygiene.forbidden_terms]
    allowed_models = {m.lower() for m in cfg.hygiene.allowed_model_names}

    for path in sources:
        rel = str(path.relative_to(cfg.root))
        raw = path.read_text(encoding="utf-8", errors="ignore")
        cleaned = _strip_frontmatter_and_comments(raw) if path.suffix == ".qmd" else raw

        for line_no, line in enumerate(cleaned.splitlines(), 1):
            visible = re.sub(r"(!?\[[^\]]*\])\([^)]*\)", r"\1", line)
            visible = re.sub(r"\{\{<.*?>\}\}", "", visible)

            for rule, pat in INTERNAL_PATTERNS.items():
                for m in pat.finditer(visible):
                    if rule == "git_commit_hash" and path.suffix == ".svg":
                        continue
                    if rule == "llm_model_slug" and m.group(0).lower() in allowed_models:
                        continue
                    issues.append(HygieneIssue(rel, line_no, rule, m.group(0)))

            for pat in priv_res:
                for m in pat.finditer(line):
                    issues.append(HygieneIssue(rel, line_no, "private_repo_ref", m.group(0)))

            for pat in pii_res:
                for m in pat.finditer(line):
                    issues.append(HygieneIssue(rel, line_no, "pii_pattern", m.group(0)))

            for pat in forbidden_res:
                for m in pat.finditer(visible):
                    issues.append(HygieneIssue(rel, line_no, "forbidden_term", m.group(0)))

            if cfg.hygiene.forbid_supplementary_word and path.suffix == ".qmd":
                for m in re.finditer(r"\bSupplementary\b", visible):
                    issues.append(HygieneIssue(rel, line_no, "forbid_supplementary", m.group(0)))

            if enforce_placeholders and path.suffix == ".qmd":
                for rule, pat in PLACEHOLDER_PATTERNS.items():
                    for m in pat.finditer(visible):
                        issues.append(HygieneIssue(rel, line_no, f"placeholder:{rule}", m.group(0)))

    return issues
