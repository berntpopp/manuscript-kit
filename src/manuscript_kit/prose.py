"""Calibrated structural & cognitive prose linter + Vale runner (16-paper pre-2023 Zotero baseline)."""

from __future__ import annotations

import json
import re
import shutil
import statistics
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from manuscript_kit.config import ManuscriptConfig, ProseConfig

QUARTO_VAR_RE = re.compile(r"\{\{<\s*var\s+([A-Za-z0-9_.-]+)\s*>\}\}")
QUARTO_OTHER_SHORTCODE_RE = re.compile(r"\{\{<[^>]+>\}\}")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
CITE_BRACKET_RE = re.compile(r"\[(?:[^\[\]]*@[A-Za-z0-9_.:-]+[^\[\]]*)\]")
CITE_BARE_RE = re.compile(r"(?<![A-Za-z0-9_])@[A-Za-z0-9_:-]+")
ATTR_RE = re.compile(r"\{[#\.][^}]+\}")
INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)[^$\n]+\$(?!\$)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")

ABBREV_MULTI_RE = re.compile(r"\b(e\.g|i\.e|U\.S|U\.K)\.", re.I)
ABBREV_SINGLE_RE = re.compile(
    r"\b(Fig|Figs|Tab|Suppl|et\s+al|vs|etc|ca|approx|No|Nos|Dr|Prof|Mr|Mrs|Ms|St|Jr|Sr|"
    r"Vol|Eq|Eqs|chr|Ref|Refs|Inc|Ltd|Corp|Co|v)\.",
    re.I,
)
HGVS_DOT_RE = re.compile(r"\b([cgpmr])\.(?=[A-Z0-9(*_+-])")
REFSEQ_DOT_RE = re.compile(r"\b([A-Z]{2,3}_\d+)\.(\d+)")

FINITE_VERB_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|has|have|had|can|could|may|might|will|would|shall|should|must|do|does|did|"
    r"(?:show|reveal|remain|contain|perform|yield|exceed|fail|fulfill|fulfil|pass|detect|identify|find|found|"
    r"observe|report|suggest|indicate|demonstrate|confirm|support|explain|describe|present|provide|require|"
    r"include|represent|allow|enable|cause|lead|led|result|occur|appear|seem|become|became|differ|vary|"
    r"increase|decrease|reduce|improve|reach|achieve|affect|alter|disrupt|impair|abolish|encode|harbor|harbour|"
    r"carry|share|display|exhibit|develop|apply|use|utilize|utilise|analyse|analyze|compare|evaluate|assess|"
    r"measure|calculate|estimate|predict|classify|exclude|select|enroll|enrol|recruit|collect|obtain|"
    r"extract|generate|align|annotate|prioritize|prioritise|validate|verify|"
    r"replicate|correlate|associate|cluster|separate|distinguish|combine|integrate|link|cover|"
    r"comprise|consist|lack|miss|undergo|underwent|receive|propose|recommend|conclude|highlight|underscore|"
    r"note|establish|determine|define|characterize|characterise|investigate|examine|explore|address|solve|"
    r"resolve|recover|outperform|resemble|preclude|warrant|arise|arose|begin|"
    r"began|bring|brought|build|built|choose|chose|come|came|continue|contribute|depend|derive|emerge|exist|"
    r"extend|fall|fell|follow|give|gave|go|went|grow|grew|help|hold|held|imply|involve|keep|kept|know|"
    r"knew|lie|lay|limit|maintain|make|made|mean|meant|need|offer|possess|prevent|produce|prove|"
    r"put|raise|reflect|regulate|relate|rely|remove|replace|retain|return|rise|rose|run|ran|see|saw|seek|"
    r"sought|serve|stand|stood|stay|suffer|take|took|tend|trigger|turn|understand|"
    r"understood|focus|eliminate|export|import|parse|render|merge|sync|publish|submit|track|record|"
    r"handle|operate|scale|outnumber|persist|predominate|correspond|overlap|diverge|converge)(?:s|es|ed|d)?|"
    r"(?:capture|call|filter|rank|score|map|span|range|average|match|study|work|form|play|point|set|split|"
    r"start|state|test|sequence)(?:s|es|ed|d)|"
    r"[a-z]{4,}ed)\b",
    re.I,
)

NOM_WORD_RE = re.compile(r"\b[a-z]{4,}(?:tion|sion|ment|ance|ence|ity)\b", re.I)
NOM_CHAIN_RE = re.compile(
    r"\bthe\s+[a-z]{4,}(?:tion|sion|ment|ance|ence|ity)\s+of\s+(?:the\s+)?(?:[a-z-]+\s+){0,2}"
    r"[a-z]{4,}(?:tion|sion|ment|ance|ence|ity)\b",
    re.I,
)

PROMOTIONAL_ING_VERBS = frozenset(
    {
        "highlighting",
        "underscoring",
        "showcasing",
        "bolstering",
        "emphasizing",
        "emphasising",
        "illustrating",
        "paving",
        "fostering",
        "cementing",
        "unlocking",
        "facilitating",
        "enabling",
        "ensuring",
        "offering",
        "providing",
        "reinforcing",
        "enhancing",
        "strengthening",
        "bridging",
        "illuminating",
        "elevating",
        "transforming",
        "streamlining",
        "empowering",
    }
)
NON_PARTICIPIAL_ING = frozenset(
    {
        "sequencing",
        "testing",
        "screening",
        "counseling",
        "counselling",
        "imaging",
        "neuroimaging",
        "splicing",
        "coding",
        "mapping",
        "clustering",
        "calling",
        "modeling",
        "modelling",
        "sampling",
        "filtering",
        "ranking",
        "scoring",
        "typing",
        "blotting",
        "staining",
        "dosing",
        "aging",
        "ageing",
        "phenotyping",
        "genotyping",
        "haplotyping",
        "karyotyping",
        "subtyping",
        "signaling",
        "signalling",
        "remodeling",
        "remodelling",
        "folding",
        "binding",
        "training",
        "finding",
        "findings",
        "setting",
        "settings",
        "funding",
        "understanding",
        "meaning",
        "beginning",
        "ending",
        "opening",
        "closing",
        "following",
        "preceding",
        "remaining",
        "existing",
        "underlying",
        "during",
        "nothing",
        "something",
        "everything",
        "fingerprinting",
        "benchmarking",
        "troubleshooting",
        "monitoring",
        "reporting",
    }
)
PARTICIPIAL_TAIL_RE = re.compile(
    r",\s+(?:(?:thereby|thus|further|effectively|ultimately)\s+)?([a-z]{4,}ing)\b[^;!?]{2,}[.!?]$",
    re.I,
)
GRAYLIST_PATTERNS: dict[str, re.Pattern[str]] = {
    "furthermore": re.compile(r"\bfurthermore\b", re.I),
    "moreover": re.compile(r"\bmoreover\b", re.I),
    "robust*": re.compile(r"\brobust(?:ness|ly)?\b", re.I),
    "leverag*": re.compile(r"\bleverag(?:e|es|ed|ing)\b", re.I),
    "facilitat*": re.compile(r"\bfacilitat(?:e|es|ed|ing)\b", re.I),
    "utiliz*": re.compile(r"\butili[sz](?:e|es|ed|ing)\b", re.I),
    "elucidat*": re.compile(r"\belucidat(?:e|es|ed|ing)\b", re.I),
    "nuanced": re.compile(r"\bnuanced?\b", re.I),
    "comprehensive*": re.compile(r"\bcomprehensive(?:ly)?\b", re.I),
}
NOVEL_HYPE_RE = re.compile(
    r"\bnovel\s+(?:paradigm|framework|approach|methodology|era|avenue|frontier|insights?|perspective|lens|ecosystem)\b",
    re.I,
)
SKIP_SECTION_KEYWORDS = (
    "availability",
    "reference",
    "acknowledg",
    "author contribution",
    "competing interest",
    "conflict of interest",
    "declaration",
    "funding",
    "ethics",
    "supplemental information",
    "supplementary information",
    "web resources",
    "figure legend",
    "table",
    "keywords",
)


@dataclass(frozen=True)
class ProseIssue:
    severity: str
    file: str
    line: int
    section: str
    rule: str
    message: str

    def format(self) -> str:
        loc = f"{self.file}:{self.line}" if self.line > 0 else self.file
        sec = f" ({self.section})" if self.section else ""
        return f"[{self.severity}] {loc}{sec}: {self.message}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _resolve_var(dotted_key: str, variables: dict[str, Any]) -> str:
    cur: Any = variables
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return "42.0"
    return str(cur) if cur is not None else "42.0"


def _strip_non_prose_preserving_lines(qmd_text: str) -> str:
    def keep_newlines(m: re.Match[str]) -> str:
        return "\n" * m.group(0).count("\n")

    text = re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", keep_newlines, qmd_text, flags=re.S)
    text = re.sub(r"```.*?```", keep_newlines, text, flags=re.S)
    text = re.sub(r"<!--.*?-->", keep_newlines, text, flags=re.S)
    text = re.sub(r"\$\$.*?\$\$", keep_newlines, text, flags=re.S)
    return text


def clean_quarto_prose(text: str, variables: dict[str, Any] | None = None) -> str:
    vars_map = variables or {}
    text = QUARTO_VAR_RE.sub(lambda m: _resolve_var(m.group(1), vars_map), text)
    text = QUARTO_OTHER_SHORTCODE_RE.sub("", text)
    text = MD_LINK_RE.sub(r"\1", text)
    text = CITE_BRACKET_RE.sub("", text)
    text = CITE_BARE_RE.sub("", text)
    text = ATTR_RE.sub("", text)
    text = INLINE_MATH_RE.sub("X", text)
    text = INLINE_CODE_RE.sub(r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"__([^_]+)__", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str) -> list[str]:
    t = HGVS_DOT_RE.sub(r"\1<DOT>", text)
    t = REFSEQ_DOT_RE.sub(r"\1<DOT>\2", t)
    t = ABBREV_MULTI_RE.sub(lambda m: m.group(1).replace(".", "<DOT>") + "<DOT>", t)
    t = ABBREV_SINGLE_RE.sub(lambda m: m.group(1) + "<DOT>", t)
    t = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", t)
    t = re.sub(r"\b([A-Z])\.(?=\s+[A-Z])", r"\1<DOT>", t)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'“]|[cgpmr]<DOT>|[a-z][A-Z])", t)
    out = []
    for p in parts:
        cleaned = p.replace("<DOT>", ".").strip()
        words = cleaned.split()
        if len(words) >= 2 and any(re.search(r"[A-Za-z]", w) for w in words):
            out.append(cleaned)
    return out


def parse_sections(
    qmd_text: str, variables: dict[str, Any] | None = None
) -> dict[str, list[tuple[int, str]]]:
    preserved = _strip_non_prose_preserving_lines(qmd_text)
    sections: dict[str, list[tuple[int, str]]] = {}
    cur_sec = "Preamble"
    buf: list[str] = []
    buf_line = 1

    def flush() -> None:
        if buf:
            joined = clean_quarto_prose(" ".join(buf), variables)
            if len(joined.split()) >= 5:
                sections.setdefault(cur_sec, []).append((buf_line, joined))
            buf.clear()

    for idx, raw in enumerate(preserved.splitlines(), 1):
        s = raw.strip()
        if s.startswith("#"):
            flush()
            heading = re.sub(r"\s*\{[^}]+\}\s*$", "", s.lstrip("#").strip()).strip()
            cur_sec = heading or "Untitled"
        elif (
            not s
            or s.startswith((":::", "|", "- ", "* ", "> ", "![", "<!--", "```"))
            or re.match(r"^\d+\.\s", s)
        ):
            flush()
        else:
            if not buf:
                buf_line = idx
            buf.append(s)
    flush()
    return sections


def _is_abstract(sec_name: str) -> bool:
    low = sec_name.lower()
    return low in ("abstract", "summary", "teaser", "teaser text", "lay summary") or low.startswith(
        "abstract"
    )


def _should_skip(sec_name: str) -> bool:
    if sec_name == "Preamble":
        return True
    low = sec_name.lower()
    return any(k in low for k in SKIP_SECTION_KEYWORDS)


def lint_text(
    qmd_text: str,
    filename: str = "<stdin>",
    *,
    variables: dict[str, Any] | None = None,
    prose_cfg: ProseConfig | None = None,
) -> list[ProseIssue]:
    pc = prose_cfg or ProseConfig()
    sections = parse_sections(qmd_text, variables)
    issues: list[ProseIssue] = []

    body_paras = [
        (sec, ln, p) for sec, paras in sections.items() if not _should_skip(sec) for ln, p in paras
    ]
    all_prose = " ".join(p for _, _, p in body_paras)

    for label, pat in GRAYLIST_PATTERNS.items():
        cnt = len(pat.findall(all_prose))
        if cnt > 1:
            issues.append(
                ProseIssue(
                    "WARN",
                    filename,
                    0,
                    "",
                    "graylist",
                    f"Graylist stem '{label}' used {cnt}x (max 1).",
                )
            )

    for sec, ln, p in body_paras:
        for m in NOVEL_HYPE_RE.finditer(p):
            issues.append(
                ProseIssue(
                    "WARN",
                    filename,
                    ln,
                    sec,
                    "novel-hype",
                    f"Marketing collocation '{m.group(0)}'.",
                )
            )

    # Cross-section 8-gram seam detector
    seen_grams: dict[str, tuple[str, int]] = {}
    reported_pairs: set[tuple[str, str]] = set()
    for sec, ln, p in body_paras:
        toks = re.findall(r"[a-z0-9]+", p.lower())
        for i in range(max(0, len(toks) - 7)):
            gram = " ".join(toks[i : i + 8])
            if gram in seen_grams:
                prev_sec, prev_ln = seen_grams[gram]
                if prev_sec != sec and (prev_sec, sec) not in reported_pairs:
                    reported_pairs.add((prev_sec, sec))
                    issues.append(
                        ProseIssue(
                            "WARN",
                            filename,
                            ln,
                            sec,
                            "seam-8gram",
                            f"Repeated 8-gram across sections ({prev_sec}:{prev_ln} -> {sec}:{ln}): '{gram}'.",
                        )
                    )
            else:
                seen_grams[gram] = (sec, ln)

    for sec, paras in sections.items():
        if _should_skip(sec):
            continue
        is_abs = _is_abstract(sec)
        sec_sents: list[tuple[int, str]] = []
        sec_words = 0

        for line_no, p in paras:
            pw = len(p.split())
            sec_words += pw
            if pw > pc.max_para_words:
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        line_no,
                        sec,
                        "para-length",
                        f"Long paragraph ({pw}w > {pc.max_para_words}w).",
                    )
                )
            sec_sents.extend((line_no, s) for s in split_sentences(p))
            for m in NOM_CHAIN_RE.finditer(p):
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        line_no,
                        sec,
                        "nom-chain",
                        f"Nominalization chain '{m.group(0)}'.",
                    )
                )

        if not is_abs and sec_words >= 100:
            sec_text = " ".join(p for _, p in paras)
            nom_d = 100.0 * len(NOM_WORD_RE.findall(sec_text)) / sec_words
            if nom_d > pc.max_nom_density:
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        paras[0][0],
                        sec,
                        "nom-density",
                        f"High nominalization density {nom_d:.1f}/100w (>{pc.max_nom_density:.1f}; Popp baseline=3.46).",
                    )
                )

        min_sents_cv = 15 if is_abs else 5
        if len(sec_sents) >= min_sents_cv:
            lens = [len(s.split()) for _, s in sec_sents]
            mu = statistics.mean(lens)
            sd = statistics.stdev(lens)
            cv = sd / mu if mu else 0.0
            adj = statistics.mean(abs(lens[i] - lens[i - 1]) for i in range(1, len(lens)))
            short_frac = sum(1 for x in lens if x <= 14) / len(lens)

            if cv < pc.min_cv:
                issues.append(
                    ProseIssue(
                        "ERROR",
                        filename,
                        sec_sents[0][0],
                        sec,
                        "burstiness-cv",
                        f"Low burstiness CV={cv:.2f} (mean={mu:.1f}w, SD={sd:.1f}w; floor={pc.min_cv:.2f}, Popp baseline=0.50-0.52).",
                    )
                )
            if adj < pc.min_adj:
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        sec_sents[0][0],
                        sec,
                        "flat-rhythm",
                        f"Flat adjacent rhythm |Delta_adj|={adj:.1f}w.",
                    )
                )
            if not is_abs and len(lens) >= 8 and short_frac < pc.min_short_pct:
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        sec_sents[0][0],
                        sec,
                        "short-anchors",
                        f"Short anchors (<=14w): {100 * short_frac:.0f}% (<{100 * pc.min_short_pct:.0f}%).",
                    )
                )
            for i in range(len(lens) - 3):
                win = lens[i : i + 4]
                if max(win) - min(win) <= 4:
                    issues.append(
                        ProseIssue(
                            "WARN",
                            filename,
                            sec_sents[i][0],
                            sec,
                            "uniform-run",
                            f"4 uniform-length sentences {win}w.",
                        )
                    )
                    break

        func_tails: list[tuple[int, str]] = []
        for ln, s in sec_sents:
            m_tail = PARTICIPIAL_TAIL_RE.search(s)
            if not m_tail:
                continue
            verb = m_tail.group(1).lower()
            if verb in NON_PARTICIPIAL_ING:
                continue
            if verb in PROMOTIONAL_ING_VERBS:
                issues.append(
                    ProseIssue(
                        "ERROR",
                        filename,
                        ln,
                        sec,
                        "promo-ing-tail",
                        f"Promotional '-ing' tail (',{verb} ...'; Popp first-author baseline=0.00%).",
                    )
                )
            else:
                func_tails.append((ln, verb))

        if len(sec_sents) >= min_sents_cv:
            rate = len(func_tails) / len(sec_sents)
            if len(func_tails) >= 2 and rate > pc.max_ing_rate:
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        func_tails[0][0],
                        sec,
                        "func-ing-density",
                        f"Functional '-ing' tails {100 * rate:.0f}% ({len(func_tails)}/{len(sec_sents)}).",
                    )
                )

        for ln, s in sec_sents:
            words = s.split()
            nw = len(words)
            if nw > pc.max_sent_len:
                issues.append(
                    ProseIssue(
                        "ERROR",
                        filename,
                        ln,
                        sec,
                        "max-sent-len",
                        f"Sentence too long ({nw}w > {pc.max_sent_len}w cap).",
                    )
                )
            elif nw > pc.warn_sent_len:
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        ln,
                        sec,
                        "long-sent",
                        f"Long sentence ({nw}w > {pc.warn_sent_len}w; Popp p95=49w).",
                    )
                )
            if (
                nw >= 20
                and not FINITE_VERB_RE.search(" ".join(words[:16]))
                and "," in " ".join(words[:15])
            ):
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        ln,
                        sec,
                        "gopen-swan-sv",
                        f"Gopen-Swan S-V separation (>16w): '{' '.join(words[:14])}...'",
                    )
                )
            if pc.no_semicolons and ";" in re.sub(r"\([^)]*\)", "", s):
                issues.append(
                    ProseIssue(
                        "WARN",
                        filename,
                        ln,
                        sec,
                        "no-semicolons",
                        f"Prose semicolon detected: '{' '.join(words[:14])}...'",
                    )
                )

    return issues


def lint_project(cfg: ManuscriptConfig, files: list[Path] | None = None) -> list[ProseIssue]:
    vars_path = cfg.resolve(cfg.variables_yml)
    variables = yaml.safe_load(vars_path.read_text(encoding="utf-8")) if vars_path.exists() else {}
    if not isinstance(variables, dict):
        variables = {}
    targets = files if files is not None else cfg.qmd_files
    issues: list[ProseIssue] = []
    for f in targets:
        issues.extend(
            lint_text(
                f.read_text(encoding="utf-8"),
                filename=f.name,
                variables=variables,
                prose_cfg=cfg.prose,
            )
        )
    return issues


def bundled_vale_ini() -> Path:
    return Path(__file__).resolve().parent / "assets" / "vale" / ".vale.ini"


def run_vale(files: list[Path], vale_ini: Path | None = None) -> tuple[int, dict[str, Any]]:
    """Run Vale with the bundled BerntBioinfo config (or custom .vale.ini) and return (exit_code, json_output)."""
    if shutil.which("vale") is None:
        raise FileNotFoundError("vale binary not found in PATH. Install vale >= 3.32 first.")
    ini = vale_ini or bundled_vale_ini()
    res = subprocess.run(
        ["vale", "--config", str(ini), "--output=JSON", *[str(f) for f in files]],
        capture_output=True,
        text=True,
        check=False,
    )
    data = json.loads(res.stdout) if res.stdout.strip().startswith("{") else {}
    return res.returncode, data
