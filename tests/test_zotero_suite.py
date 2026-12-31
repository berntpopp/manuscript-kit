"""Comprehensive unit tests for the 7-stage Zotero pipeline and full-text/supplement extractor."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

from manuscript_kit.config import load_config
from manuscript_kit.extract import extract_docx_plain_text, extract_supplements_dir
from manuscript_kit.references import validate_literature_summaries
from manuscript_kit.scaffold import scaffold_manuscript
from manuscript_kit.zotero import (
    add_items_to_zotero,
    apply_bibtex_overrides,
    attach_local_files,
    build_summary_html_note,
    compute_ledger_tags,
    default_citation_key,
    export_bibtex_from_zotero,
    match_pdf_to_item,
    normalize_arxiv_to_doi,
    order_for_citation_keys,
    push_summaries_to_zotero,
    split_attachments,
    supplement_target,
    sync_zotero_library,
    tag_zotero_from_ledger,
)


@dataclass
class FakeBibDB:
    entries: list[dict[str, Any]]


class FakeZotero:
    """In-memory mock of Pyzotero for deterministic offline testing of all 7 Zotero stages."""

    def __init__(
        self,
        items: list[dict[str, Any]],
        children: dict[str, list[dict[str, Any]]] | None = None,
        files: dict[str, bytes] | None = None,
    ) -> None:
        self._items = items
        self._children = children or {}
        self._files = files or {}
        self.links: dict[str, str] = {}
        self.created: list[tuple[list[dict[str, Any]], str | None]] = []
        self.updated: list[dict[str, Any]] = []
        self.deleted: list[dict[str, Any]] = []
        self.attached_simple: list[tuple[list[str], str]] = []
        self.attached_both: list[tuple[list[tuple[str, str]], str]] = []

    def top(self, limit: int = 100, format: str | None = None) -> Any:
        if format == "bibtex":
            entries = []
            for it in self._items:
                d = it["data"]
                if d.get("itemType") in ("attachment", "note"):
                    continue
                entries.append(
                    {
                        "ENTRYTYPE": "article",
                        "ID": "zotero_raw_key",
                        "title": d.get("title", ""),
                        "doi": d.get("DOI", ""),
                        "year": d.get("date", ""),
                    }
                )
            return FakeBibDB(entries=entries)
        return [
            it for it in self._items if it["data"].get("itemType") not in ("attachment", "note")
        ]

    def items(self) -> list[dict[str, Any]]:
        all_it = list(self._items)
        for chs in self._children.values():
            all_it.extend(chs)
        return all_it

    def everything(self, data: Any) -> Any:
        return data

    def collections(self) -> list[dict[str, Any]]:
        return [{"key": "COL1", "data": {"name": "Methods"}}]

    def children(self, parent_key: str) -> list[dict[str, Any]]:
        return list(self._children.get(parent_key, []))

    def file(self, att_key: str) -> bytes:
        return self._files[att_key]

    def create_items(
        self, items: list[dict[str, Any]], parentid: str | None = None
    ) -> dict[str, Any]:
        self.created.append((items, parentid))
        return {"success": {"0": "NEWKEY"}}

    def update_item(self, data: dict[str, Any]) -> None:
        self.updated.append(data)

    def delete_item(self, child: dict[str, Any]) -> None:
        self.deleted.append(child)

    def item_template(self, itype: str) -> dict[str, Any]:
        return {"itemType": itype, "note": "", "tags": []}

    def attachment_simple(self, paths: list[str], parentid: str) -> None:
        self.attached_simple.append((paths, parentid))

    def attachment_both(self, items: list[tuple[str, str]], parentid: str) -> None:
        self.attached_both.append((items, parentid))


def test_default_citation_key_stopwords_hyphens_and_unicode() -> None:
    key = default_citation_key(
        {
            "creators": [{"creatorType": "author", "lastName": "Müller"}],
            "title": "The LLMs-in-the-loop Benchmark for Clinical Genetics",
            "date": "2024-06-01",
        }
    )
    assert key == "muller_llms---loop_2024"
    assert normalize_arxiv_to_doi("arXiv:2411.00640v2") == "10.48550/arXiv.2411.00640"


def test_add_dedup_tag_existing_and_collection(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "zadd", preset_id="clinical-cohort")
    cfg = load_config(dest)
    zot = FakeZotero(
        [
            {
                "key": "EX1",
                "data": {
                    "key": "EX1",
                    "itemType": "journalArticle",
                    "title": "Existing Paper",
                    "DOI": "10.1000/existing",
                    "tags": [{"tag": "old"}],
                },
            }
        ]
    )

    def fake_fetch(doi: str) -> dict[str, Any]:
        return {
            "itemType": "journalArticle",
            "title": "Existing Paper" if "existing" in doi else "New Paper",
            "DOI": doi,
            "tags": [],
        }

    with patch("manuscript_kit.zotero.fetch_doi_metadata", side_effect=fake_fetch):
        res = add_items_to_zotero(
            cfg,
            dois=["10.1000/existing", "10.1000/newone"],
            tags=["methods"],
            collection="Methods",
            tag_existing=True,
            dry_run=False,
            zot=zot,
        )
    assert [r.status for r in res] == ["duplicate_tagged", "created"]
    assert len(zot.updated) == 1
    assert {"tag": "methods"} in zot.updated[0]["tags"]
    assert len(zot.created) == 1
    assert zot.created[0][0][0]["collections"] == ["COL1"]


def test_export_bibtex_pmids_and_overrides(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "zexp", preset_id="clinical-cohort")
    # Add overrides to manuscript-kit.toml
    toml_p = dest / "manuscript-kit.toml"
    toml_p.write_text(
        toml_p.read_text(encoding="utf-8")
        + '\n[zotero.citation_key_overrides]\n"popp_exome-first_2022" = "popp2022custom"\n'
        + '[zotero.field_overrides.popp2022custom]\nedition = "2nd"\n',
        encoding="utf-8",
    )
    cfg = load_config(dest)
    zot = FakeZotero(
        [
            {
                "key": "K1",
                "data": {
                    "key": "K1",
                    "itemType": "journalArticle",
                    "title": "The Exome\u2010First Pathway",
                    "creators": [{"creatorType": "author", "lastName": "Popp"}],
                    "date": "2022",
                    "DOI": "10.1038/s41431-022-00000-0",
                    "extra": "PMID: 34690354",
                },
            }
        ]
    )

    count, out_bib = export_bibtex_from_zotero(cfg, zot=zot)
    assert count == 1
    txt = out_bib.read_text(encoding="utf-8")
    assert "@article{popp2022custom," in txt
    assert "pmid = {34690354}," in txt
    assert "edition = {2nd}," in txt
    assert "\u2010" not in txt

    # Duplicate key disambiguation
    deduped = apply_bibtex_overrides([{"ID": "dup_2022"}, {"ID": "dup_2022"}])
    assert [e["ID"] for e in deduped] == ["dup_2022", "dup_2022a"]


def test_sync_oldest_first_and_attachment_split(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "zsync", preset_id="clinical-cohort")
    cfg = load_config(dest)
    items = [
        {
            "key": "B",
            "data": {
                "key": "B",
                "itemType": "journalArticle",
                "dateAdded": "2026-02-01",
                "date": "2022",
                "creators": [{"lastName": "Popp"}],
            },
        },
        {
            "key": "A",
            "data": {
                "key": "A",
                "itemType": "journalArticle",
                "dateAdded": "2026-01-01",
                "date": "2022",
                "creators": [{"lastName": "Popp"}],
            },
        },
    ]
    ordered = order_for_citation_keys(items)
    assert [x["key"] for x in ordered] == ["A", "B"]

    children = {
        "A": [
            {
                "key": "ATT1",
                "data": {
                    "key": "ATT1",
                    "itemType": "attachment",
                    "linkMode": "imported_file",
                    "contentType": "application/pdf",
                    "dateAdded": "2026-01-01",
                    "filename": "main.pdf",
                },
            },
            {
                "key": "ATT2",
                "data": {
                    "key": "ATT2",
                    "itemType": "attachment",
                    "linkMode": "imported_file",
                    "contentType": "text/csv",
                    "dateAdded": "2026-01-02",
                    "filename": "table_s1.csv",
                },
            },
        ]
    }
    main_att, supps = split_attachments(children["A"])
    assert main_att is not None and main_att["key"] == "ATT1"
    assert [s["key"] for s in supps] == ["ATT2"]

    zot = FakeZotero(
        items, children=children, files={"ATT1": b"%PDF-1.4 demo", "ATT2": b"col1,col2\n1,2\n"}
    )
    stats = sync_zotero_library(cfg, zot=zot)
    assert stats.references_saved == 2
    assert stats.pdfs_downloaded == 1
    assert stats.supplements_downloaded == 1
    assert (dest / "data" / "references" / "popp2022.json").exists()
    assert (dest / "data" / "references" / "popp2022a.json").exists()
    assert (dest / "data" / ".pdf_cache" / "popp2022.pdf").exists()
    assert (dest / "data" / ".pdf_cache" / "supplements" / "popp2022" / "table_s1.csv").exists()


def test_attach_matching_and_supplements(tmp_path: Path) -> None:
    by_doi = {"10.1111/j.x(92)y": "K1", "10.1038/ng1130": "K2"}
    titles = {"K3": "deterministic clinical genomics benchmarking across rare disease cohorts"}

    assert match_pdf_to_item("10.1111_j.x_92_y.pdf", "", by_doi, titles)[0] == "K1"
    assert match_pdf_to_item("ng1130.pdf", "", by_doi, titles)[0] == "K2"
    assert match_pdf_to_item(
        "unknown.pdf",
        "Deterministic clinical genomics benchmarking across rare disease cohorts!",
        by_doi,
        titles,
    ) == ("K3", "title")
    assert supplement_target("10.1038_ng1130__table_s1.csv", by_doi) == (
        "K2",
        "Supplement: table s1",
    )
    assert supplement_target("10.1038_ng1130__published.pdf", by_doi) == ("K2", "Published version")

    dest = scaffold_manuscript(tmp_path / "zatt", preset_id="clinical-cohort")
    dl = tmp_path / "downloads"
    dl.mkdir()
    (dl / "10.1038_ng1130__table_s1.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    zot = FakeZotero(
        [
            {
                "key": "K2",
                "data": {
                    "key": "K2",
                    "itemType": "journalArticle",
                    "DOI": "10.1038/ng1130",
                    "title": "NG",
                },
            }
        ]
    )
    rows = attach_local_files(load_config(dest), dl, supplement=True, dry_run=False, zot=zot)
    assert rows[0][0] == "attached"
    assert len(zot.attached_both) == 1


def test_push_summary_notes_item_key_guard_and_idempotency(tmp_path: Path) -> None:
    dest = scaffold_manuscript(tmp_path / "zpush", preset_id="clinical-cohort")
    cfg = load_config(dest)
    (dest / "data" / "references").mkdir(parents=True, exist_ok=True)
    (dest / "data" / "references" / "popp2022.json").write_text(
        json.dumps({"key": "K1"}), encoding="utf-8"
    )
    (dest / "data" / "references" / "shifted.json").write_text(
        json.dumps({"key": "K2"}), encoding="utf-8"
    )

    (dest / "data" / "summaries" / "popp2022.json").write_text(
        json.dumps(
            {
                "citation_key": "popp2022",
                "item_key": "K1",
                "paper_type": "cohort",
                "key_findings": ["Yield was 36%."],
                "quotable_statements": [{"quote": "Molecular diagnoses were established in 36%."}],
            }
        ),
        encoding="utf-8",
    )
    # Shifted key mismatch -> MUST be skipped!
    (dest / "data" / "summaries" / "shifted.json").write_text(
        json.dumps({"citation_key": "shifted", "item_key": "WRONG_KEY"}), encoding="utf-8"
    )

    old_note = {
        "key": "NOTE1",
        "data": {"itemType": "note", "tags": [{"tag": "summarized-2026-11"}]},
    }
    zot = FakeZotero([], children={"K1": [old_note]})
    stats = push_summaries_to_zotero(cfg, dry_run=False, zot=zot)
    assert stats.pushed == 1
    assert stats.skipped == 1
    assert stats.failed == 0
    assert zot.deleted == [old_note]
    assert len(zot.created) == 1
    html = build_summary_html_note({"paper_type": "x < y", "key_findings": ["a & b"]})
    assert "x &lt; y" in html and "a &amp; b" in html


def test_ledger_tag_sources_and_supplement_extract_and_json_summary_validation(
    tmp_path: Path,
) -> None:
    dest = scaffold_manuscript(tmp_path / "ztag", preset_id="clinical-cohort")
    cfg = load_config(dest)

    # 1. Ledger tagging
    ledger = dest / "docs" / "literature_ledger.tsv"
    ledger.write_text(
        "doi\tpmid\tsource\tstatus\n"
        "10.1000/a\t\tpack.json;note\tresolved\n"
        "\t123456\tstrchive\tresolved\n"
        "10.1000/bad\t\tpack.json\tunresolved\n",
        encoding="utf-8",
    )
    tags_map = compute_ledger_tags(
        [
            {"doi": "10.1000/a", "pmid": "", "source": "pack.json;note", "status": "resolved"},
            {"doi": "", "pmid": "123456", "source": "strchive", "status": "resolved"},
        ]
    )
    assert tags_map["doi:10.1000/a"] == {"cited:pack", "cited:curation"}
    assert tags_map["pmid:123456"] == {"cited:strchive", "strchive-only"}

    zot = FakeZotero(
        [
            {
                "key": "I1",
                "data": {"key": "I1", "itemType": "journalArticle", "DOI": "10.1000/a", "tags": []},
            },
            {
                "key": "I2",
                "data": {
                    "key": "I2",
                    "itemType": "journalArticle",
                    "extra": "PMID: 123456",
                    "tags": [],
                },
            },
            {
                "key": "I3",
                "data": {
                    "key": "I3",
                    "itemType": "journalArticle",
                    "DOI": "10.1000/other",
                    "tags": [],
                },
            },
        ]
    )
    changed, untagged = tag_zotero_from_ledger(cfg, dry_run=False, zot=zot)
    assert changed == 2
    assert untagged == 1

    # 2. Supplement DOCX + ZIP extraction + JSON summary quote validation
    supp_dir = dest / "data" / ".pdf_cache" / "supplements" / "popp2022"
    supp_dir.mkdir(parents=True)
    docx_p = supp_dir / "supp_methods.docx"
    with zipfile.ZipFile(docx_p, "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Supplemental cohort achieved 99.1% specificity.</w:t></w:r></w:p></w:body></w:document>",
        )
    assert "99.1% specificity" in extract_docx_plain_text(docx_p)

    zip_p = supp_dir / "bundle.zip"
    with zipfile.ZipFile(zip_p, "w") as zf:
        zf.writestr("nested/extra.csv", "gene,score\nMUC1,0.99\n")

    n_supp = extract_supplements_dir(dest / "data" / ".pdf_cache", dest / "data" / "fulltext")
    assert n_supp == 1

    (dest / "data" / "fulltext" / "popp2022.json").write_text(
        json.dumps(
            {"citation_key": "popp2022", "text": "Main text identified 34 pathogenic variants."}
        ),
        encoding="utf-8",
    )
    (dest / "data" / "summaries" / "popp2022.json").write_text(
        json.dumps(
            {
                "citation_key": "popp2022",
                "quotable_statements": [
                    {"quote": "Main text identified 34 pathogenic variants."},
                    {"quote": "Supplemental cohort achieved 99.1% specificity."},
                ],
            }
        ),
        encoding="utf-8",
    )
    checked, probs = validate_literature_summaries(cfg)
    assert checked == 2
    assert probs == []
