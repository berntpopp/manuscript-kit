"""Tests for raw OOXML Word (.docx) review extraction (tracked changes + comments on insertions)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from manuscript_kit.review import extract_docx_review


def _make_synthetic_review_docx(path: Path) -> None:
    doc_xml = """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:r><w:t>We sequenced </w:t></w:r>
      <w:del w:author="Dr. Coauthor" w:date="2026-12-01T10:00:00Z">
        <w:r><w:delText>100</w:delText></w:r>
      </w:del>
      <w:commentRangeStart w:id="1"/>
      <w:ins w:author="Dr. Coauthor" w:date="2026-12-01T10:00:00Z">
        <w:r><w:t>250 adult</w:t></w:r>
      </w:ins>
      <w:commentRangeEnd w:id="1"/>
      <w:r><w:t> patients.</w:t></w:r>
    </w:p>
  </w:body>
</w:document>
"""
    comments_xml = """<?xml version="1.0" encoding="UTF-8"?>
<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:comment w:id="1" w:author="Dr. Coauthor" w:date="2026-12-01T10:05:00Z">
    <w:p><w:r><w:t>Please verify exclusion of pediatric cases.</w:t></w:r></w:p>
  </w:comment>
</w:comments>
"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/comments.xml", comments_xml)


def test_ooxml_extracts_comments_anchored_on_unaccepted_insertions(tmp_path: Path) -> None:
    docx = tmp_path / "coauthor_review.docx"
    _make_synthetic_review_docx(docx)

    report = extract_docx_review(docx)
    assert len(report.insertions) == 1
    assert report.insertions[0].text == "250 adult"
    assert len(report.deletions) == 1
    assert report.deletions[0].text == "100"
    assert len(report.comments) == 1
    assert report.comments[0].anchor_text == "250 adult"
    assert "pediatric" in report.comments[0].comment_text

    md = report.to_markdown()
    assert "Comment #1" in md
    assert "250 adult" in md
