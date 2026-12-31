"""Journal & manuscript venue presets grounded in 2025-2026 publisher rules and Bernt Popp's fleet."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VenuePreset:
    id: str
    title: str
    publisher: str
    article_type: str
    abstract_limit: int
    abstract_structured: bool
    abstract_no_abbreviations: bool
    main_word_limit: int | None
    display_item_limit: int | None
    reference_limit: int | None
    wordcount_sections: tuple[str, ...]
    profiles: tuple[str, ...]
    ai_disclosure_heading: str
    ai_disclosure_location: str
    forbid_supplementary_word: bool
    supports_anonymous: bool
    requires_highlights: bool
    requires_teaser: bool
    requires_alt_text: bool
    english_variant: str
    reporting_checklists: tuple[str, ...]
    section_outline: tuple[str, ...]
    notes: str


PRESETS: dict[str, VenuePreset] = {
    "nature-methods": VenuePreset(
        id="nature-methods",
        title="Nature Methods",
        publisher="Springer Nature",
        article_type="Article",
        abstract_limit=150,
        abstract_structured=False,
        abstract_no_abbreviations=False,
        main_word_limit=5000,
        display_item_limit=6,
        reference_limit=50,
        wordcount_sections=("introduction", "results", "discussion"),
        profiles=("preprint",),
        ai_disclosure_heading="Acknowledgments",
        ai_disclosure_location="Methods or Acknowledgments + Cover Letter (Springer Nature policy; zero AI-generated pixels)",
        forbid_supplementary_word=False,
        supports_anonymous=False,
        requires_highlights=False,
        requires_teaser=False,
        requires_alt_text=False,
        english_variant="US English",
        reporting_checklists=("Nature Reporting Summary", "TRIPOD+AI / CHART (if ML/LLM)"),
        section_outline=(
            "Abstract (<=150w, unreferenced)",
            "Introduction (no heading in final Nature layout)",
            "Results (method overview + adversarial benchmarks)",
            "Discussion",
            "Online Methods",
            "Data Availability",
            "Code Availability",
            "References",
        ),
        notes="Main text word count excludes Abstract, Online Methods, References, and Figure Legends (target 3,000-5,000w).",
    ),
    "ajhg-oup": VenuePreset(
        id="ajhg-oup",
        title="American Journal of Human Genetics (OUP)",
        publisher="Oxford University Press / ASHG",
        article_type="Article / Report (dual Quarto profile)",
        abstract_limit=250,
        abstract_structured=False,
        abstract_no_abbreviations=True,
        main_word_limit=None,
        display_item_limit=8,
        reference_limit=None,
        wordcount_sections=("introduction", "methods", "results", "discussion"),
        profiles=("article", "report", "preprint"),
        ai_disclosure_heading="Declaration of generative AI and AI-assisted technologies",
        ai_disclosure_location="Dedicated section before References + Cover Letter (OUP / ICMJE Section V)",
        forbid_supplementary_word=True,
        supports_anonymous=False,
        requires_highlights=False,
        requires_teaser=True,
        requires_alt_text=True,
        english_variant="US English",
        reporting_checklists=("STROBE", "TRIPOD+AI (if predictor)", "GAMER (if LLM)"),
        section_outline=(
            "Abstract (<=250w, zero citations, zero abbreviations)",
            "Teaser text (<=50w)",
            "Introduction",
            "Material and Methods",
            "Results",
            "Discussion",
            "Data and Code Availability",
            "Supplemental Information",
            "Funding",
            "Author Contributions",
            "Conflicts of Interest",
            "Declaration of generative AI and AI-assisted technologies",
            "Web Resources",
            "References",
        ),
        notes="AJHG uses 'Supplemental' (never 'Supplementary'), requires figure Alt text paragraphs, and supports Report profile <=4,000w.",
    ),
    "kidney-international": VenuePreset(
        id="kidney-international",
        title="Kidney International / KI Reports",
        publisher="Elsevier / ISN",
        article_type="Original Article (with KI Reports transfer & medRxiv preprint profiles)",
        abstract_limit=250,
        abstract_structured=True,
        abstract_no_abbreviations=True,
        main_word_limit=4000,
        display_item_limit=6,
        reference_limit=50,
        wordcount_sections=("introduction", "methods", "results", "discussion"),
        profiles=("ki", "kir", "preprint"),
        ai_disclosure_heading="Declaration of generative AI and AI-assisted technologies in the manuscript preparation process",
        ai_disclosure_location="Mandatory Elsevier section immediately before References",
        forbid_supplementary_word=False,
        supports_anonymous=False,
        requires_highlights=False,
        requires_teaser=False,
        requires_alt_text=False,
        english_variant="US English",
        reporting_checklists=("STROBE (inside supplementary PDF for KIR)", "ICMJE COI forms"),
        section_outline=(
            "Abstract (<=250w, structured: Introduction/Methods/Results/Conclusion; zero abbreviations for KIR)",
            "Lay Summary (KI only; hidden in KIR profile)",
            "Introduction",
            "Methods",
            "Results",
            "Discussion",
            "Disclosure",
            "Funding",
            "Data Sharing Statement",
            "Supplementary Material",
            "Declaration of generative AI and AI-assisted technologies in the manuscript preparation process",
            "References",
        ),
        notes="Includes KI vs KI Reports transfer profile (title <=10w, highest degrees on title page, phone/fax, space thousands separators).",
    ),
    "bioinformatics-appnote": VenuePreset(
        id="bioinformatics-appnote",
        title="Bioinformatics (Application Note)",
        publisher="Oxford University Press",
        article_type="Application Note (max 4 journal pages)",
        abstract_limit=150,
        abstract_structured=True,
        abstract_no_abbreviations=False,
        main_word_limit=2000,
        display_item_limit=1,
        reference_limit=30,
        wordcount_sections=("introduction", "implementation", "methods", "results", "discussion"),
        profiles=("preprint",),
        ai_disclosure_heading="Acknowledgements",
        ai_disclosure_location="Methods / Acknowledgements + Cover Letter (OUP policy)",
        forbid_supplementary_word=False,
        supports_anonymous=False,
        requires_highlights=False,
        requires_teaser=False,
        requires_alt_text=False,
        english_variant="US or British English (consistent)",
        reporting_checklists=("OSI license + >=2-year login-free URL guarantee",),
        section_outline=(
            "Abstract (<=150w, structured: Summary / Availability and Implementation / Contact / Supplementary Information)",
            "Introduction",
            "Implementation",
            "Results",
            "Discussion",
            "Acknowledgements",
            "Funding",
            "Conflict of Interest",
            "References",
        ),
        notes="Ultra-compact ~2,000w with 1 display item (~2,600w with 0 figures). Zero marketing fluff.",
    ),
    "fsig-forensic": VenuePreset(
        id="fsig-forensic",
        title="Forensic Science International: Genetics",
        publisher="Elsevier",
        article_type="Original Research Paper (double-anonymised review + Highlights)",
        abstract_limit=250,
        abstract_structured=False,
        abstract_no_abbreviations=False,
        main_word_limit=6000,
        display_item_limit=6,
        reference_limit=None,
        wordcount_sections=(
            "introduction",
            "materials and methods",
            "results",
            "discussion",
            "conclusion",
        ),
        profiles=("anonymous", "preprint"),
        ai_disclosure_heading="Declaration of generative AI and AI-assisted technologies in the writing process",
        ai_disclosure_location="Mandatory Elsevier section immediately before References",
        forbid_supplementary_word=False,
        supports_anonymous=True,
        requires_highlights=True,
        requires_teaser=False,
        requires_alt_text=False,
        english_variant="British English",
        reporting_checklists=(
            "ISFG / SWGDAM / ENFSI validation",
            "Holdout Leakage Log (docs/LEAKAGE_LOG.md)",
        ),
        section_outline=(
            "Abstract (<=250w)",
            "Introduction",
            "Materials and methods",
            "Results",
            "Discussion",
            "Conclusion",
            "CRediT authorship contribution statement",
            "Declaration of competing interest",
            "Funding",
            "Data and code availability",
            "Declaration of generative AI and AI-assisted technologies in the writing process",
            "References",
        ),
        notes="Includes double-anonymised `anonymous` Quarto profile, separate `highlights.qmd` (3-5 bullets <=85 chars), and `docs/LEAKAGE_LOG.md`.",
    ),
    "clinical-cohort": VenuePreset(
        id="clinical-cohort",
        title="Clinical Genomics Cohort (General / NEJM / EJHG / Genet Med)",
        publisher="General Biomedical / ICMJE",
        article_type="Original Research Article",
        abstract_limit=250,
        abstract_structured=True,
        abstract_no_abbreviations=False,
        main_word_limit=3500,
        display_item_limit=5,
        reference_limit=40,
        wordcount_sections=("introduction", "methods", "results", "discussion"),
        profiles=("preprint",),
        ai_disclosure_heading="Declaration of AI-Assisted Technologies",
        ai_disclosure_location="Methods / Declarations + Cover Letter (ICMJE Jan 2026 Section V + GAIDeT)",
        forbid_supplementary_word=False,
        supports_anonymous=False,
        requires_highlights=False,
        requires_teaser=False,
        requires_alt_text=False,
        english_variant="US English",
        reporting_checklists=("STROBE", "ACMG/AMP curation", "GAIDeT + GAMER"),
        section_outline=(
            "Abstract (<=250w, structured: Background/Methods/Results/Conclusions)",
            "Introduction",
            "Methods",
            "Results",
            "Discussion",
            "Funding",
            "Disclosures",
            "Data Sharing",
            "Declaration of AI-Assisted Technologies",
            "References",
        ),
        notes="General-purpose clinical genomics cohort template with PII guard, OOXML Word review folder, and strict zero-hardcoded-numbers CI.",
    ),
}


def get_preset(preset_id: str) -> VenuePreset:
    if preset_id not in PRESETS:
        valid = ", ".join(sorted(PRESETS))
        raise KeyError(f"Unknown preset {preset_id!r}. Valid presets: {valid}")
    return PRESETS[preset_id]
