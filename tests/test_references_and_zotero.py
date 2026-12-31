"""Tests for citation/retraction auditing, verbatim summary validation, and Zotero helpers."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from manuscript_kit.config import load_config
from manuscript_kit.references import (
    audit_references,
    is_retracted_crossref,
    validate_literature_summaries,
)
from manuscript_kit.scaffold import scaffold_manuscript
from manuscript_kit.zotero import crossref_to_zotero_item, normalize_doi, redact_presigned_urls


def test_retraction_detection_and_online_audit_mocked(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "ref-demo", preset_id="clinical-cohort")
    fake_cr = {
        "title": ["Deterministic clinical genomics benchmarking"],
        "issued": {"date-parts": [[2023]]},  # ±1y slack vs 2022 in BibTeX -> allowed!
        "author": [{"family": "Popp", "given": "Bernt"}],
        "updated-by": [{"type": "retraction", "DOI": "10.1038/retract-1"}],
    }
    assert is_retracted_crossref(fake_cr) is not None

    with patch("manuscript_kit.references.fetch_crossref", return_value=fake_cr):
        total, cited, probs = audit_references(load_config(dest), online=True)
    assert total == 1
    assert cited == 1
    assert [p.kind for p in probs] == ["retracted"]


def test_verbatim_summary_quote_validation(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "sum-demo", preset_id="clinical-cohort")
    (dest / "data" / "fulltext").mkdir(parents=True, exist_ok=True)
    (dest / "data" / "fulltext" / "popp2022example.txt").write_text(
        "Significance held at p < 0.05 across loci with length > 50 bp. "
        "Pathogenic variants were present in 12.5% (34/271) of selected GCKD participants.\n"
        "Of equal concern is the difﬁculty in LR calcu-\nlation across Hardy–Weinberg strata.\n"
        "319 The antibodies did not cross-react by western\n320 blot analysis,7,8 and remained clean.\n",
        encoding="utf-8",
    )
    (dest / "data" / "summaries" / "popp2022example.json").write_text(
        json.dumps(
            {
                "citation_key": "popp2022example",
                "quotable_statements": [
                    {"quote": "Pathogenic variants were present in 12.5% (34/271)"},
                    {"quote": "Significance held at p < 0.05 across loci with length > 50 bp."},
                    {
                        "quote": "Of equal concern is the difficulty in LR calculation across Hardy-Weinberg strata."
                    },
                    {
                        "quote": "The antibodies did not cross-react by western blot analysis, and remained clean."
                    },
                    {"quote": "This hallucinated sentence never appeared anywhere in the paper"},
                ],
            }
        ),
        encoding="utf-8",
    )
    checked, probs = validate_literature_summaries(load_config(dest))
    assert checked == 5
    assert len(probs) == 1
    assert probs[0].kind == "quote_unverified"


def test_zotero_helpers_and_url_redaction() -> None:
    assert (
        normalize_doi("https://doi.org/10.1016/S2589-7500(24)00124-9")
        == "10.1016/S2589-7500(24)00124-9"
    )
    item = crossref_to_zotero_item(
        {
            "type": "journal-article",
            "title": ["Example Paper"],
            "author": [{"given": "Bernt", "family": "Popp"}],
            "container-title": ["EJHG"],
            "published-print": {"date-parts": [[2022]]},
            "issued": {"date-parts": [[2021]]},
            "DOI": "10.1038/test",
        }
    )
    assert item["date"] == "2022"
    assert item["itemType"] == "journalArticle"

    leaked = "Downloading https://zotero-s3.example.com/file.pdf?X-Amz-Signature=secret123&Expires=999 ok"
    redacted = redact_presigned_urls(leaked)
    assert "secret123" not in redacted
    assert "<REDACTED_PRESIGNED_URL>" in redacted
