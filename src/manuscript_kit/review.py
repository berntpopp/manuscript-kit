"""Raw OOXML Word (.docx) review extractor (bypasses Pandoc comment loss on tracked changes)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"


@dataclass(frozen=True)
class TrackedChange:
    kind: str  # "insertion" | "deletion"
    author: str
    date: str
    paragraph_index: int
    text: str
    context: str


@dataclass(frozen=True)
class MarginComment:
    comment_id: str
    author: str
    date: str
    paragraph_index: int
    anchor_text: str
    comment_text: str


@dataclass
class DocxReviewReport:
    source_file: str
    insertions: list[TrackedChange] = field(default_factory=list)
    deletions: list[TrackedChange] = field(default_factory=list)
    comments: list[MarginComment] = field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"# Co-Author Review Extraction: `{self.source_file}`",
            "",
            f"- **Comments:** {len(self.comments)}",
            f"- **Tracked Insertions:** {len(self.insertions)}",
            f"- **Tracked Deletions:** {len(self.deletions)}",
            "",
        ]
        if self.comments:
            lines.extend(["## Margin Comments", ""])
            for c in self.comments:
                lines.append(
                    f"### Comment #{c.comment_id} — {c.author} (¶{c.paragraph_index}, {c.date or 'undated'})"
                )
                if c.anchor_text:
                    lines.append(f'> Anchor: "{c.anchor_text}"')
                lines.append("")
                lines.append(c.comment_text)
                lines.append("")
        if self.insertions or self.deletions:
            lines.extend(["## Tracked Changes", ""])
            for tc in sorted([*self.insertions, *self.deletions], key=lambda x: x.paragraph_index):
                sym = "+" if tc.kind == "insertion" else "-"
                lines.append(
                    f"- **[{sym} {tc.kind}]** ¶{tc.paragraph_index} ({tc.author}): `{tc.text}`"
                )
                if tc.context:
                    lines.append(f"  - Context: {tc.context[:140]}")
            lines.append("")
        return "\n".join(lines)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


def _collect_text(elem: ET.Element, tag: str = f"{W}t") -> str:
    return "".join(t.text or "" for t in elem.iter(tag))


def extract_docx_review(docx_path: Path) -> DocxReviewReport:
    """Parse word/document.xml and word/comments.xml directly from a .docx zip archive."""
    report = DocxReviewReport(source_file=docx_path.name)
    with zipfile.ZipFile(docx_path, "r") as zf:
        doc_xml = zf.read("word/document.xml")
        comments_meta: dict[str, tuple[str, str, str]] = {}
        if "word/comments.xml" in zf.namelist():
            c_root = ET.fromstring(zf.read("word/comments.xml"))
            for c in c_root.findall(f".//{W}comment"):
                cid = c.attrib.get(f"{W}id", "")
                author = c.attrib.get(f"{W}author", "Unknown")
                date = c.attrib.get(f"{W}date", "")
                ctext = " ".join(
                    _collect_text(p).strip()
                    for p in c.findall(f".//{W}p")
                    if _collect_text(p).strip()
                )
                comments_meta[cid] = (author, date, ctext)

    root = ET.fromstring(doc_xml)
    active_comment_ranges: dict[str, tuple[int, list[str]]] = {}

    for p_idx, para in enumerate(root.findall(f".//{W}body/{W}p"), 1):
        full_para_text = _collect_text(para).strip()

        for ins in para.findall(f".//{W}ins"):
            txt = _collect_text(ins).strip()
            if txt:
                report.insertions.append(
                    TrackedChange(
                        kind="insertion",
                        author=ins.attrib.get(f"{W}author", "Unknown"),
                        date=ins.attrib.get(f"{W}date", ""),
                        paragraph_index=p_idx,
                        text=txt,
                        context=full_para_text,
                    )
                )

        for dlt in para.findall(f".//{W}del"):
            txt = _collect_text(dlt, tag=f"{W}delText").strip()
            if txt:
                report.deletions.append(
                    TrackedChange(
                        kind="deletion",
                        author=dlt.attrib.get(f"{W}author", "Unknown"),
                        date=dlt.attrib.get(f"{W}date", ""),
                        paragraph_index=p_idx,
                        text=txt,
                        context=full_para_text,
                    )
                )

        # Walk paragraph children sequentially to capture comment anchor spans (even across tracked insertions!)
        for elem in para.iter():
            if elem.tag == f"{W}commentRangeStart":
                cid = elem.attrib.get(f"{W}id", "")
                active_comment_ranges[cid] = (p_idx, [])
            elif elem.tag in (f"{W}t", f"{W}delText") and elem.text:
                for _, buf in active_comment_ranges.values():
                    buf.append(elem.text)
            elif elem.tag == f"{W}commentRangeEnd":
                cid = elem.attrib.get(f"{W}id", "")
                start_p, buf = active_comment_ranges.pop(cid, (p_idx, []))
                if cid in comments_meta:
                    author, date, ctext = comments_meta.pop(cid)
                    report.comments.append(
                        MarginComment(
                            comment_id=cid,
                            author=author,
                            date=date,
                            paragraph_index=start_p,
                            anchor_text="".join(buf).strip(),
                            comment_text=ctext,
                        )
                    )

    # Flush any comments anchored via commentReference without explicit rangeEnd
    for cid, (author, date, ctext) in comments_meta.items():
        report.comments.append(
            MarginComment(
                comment_id=cid,
                author=author,
                date=date,
                paragraph_index=0,
                anchor_text="",
                comment_text=ctext,
            )
        )

    return report
