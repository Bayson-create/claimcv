"""Export a draft as Markdown, HTML (for printing to PDF) or DOCX."""

from __future__ import annotations

import html
import io
import re
from typing import Literal

from docx import Document
from docx.shared import Pt

from .core.evidence import strip_refs

Format = Literal["md", "html", "docx"]
MEDIA = {
    "md": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_CSS = """@page{size:A4;margin:20mm}body{font:11pt/1.5 Georgia,'Songti SC','SimSun',serif;color:#111;
max-width:170mm;margin:20mm auto}h1{font-size:18pt;margin:0}h2{font-size:12pt;margin:14pt 0 4pt;
border-bottom:1px solid #999}h3{font-size:11pt;margin:8pt 0 0}p{margin:0 0 9pt;white-space:pre-line}
ul{margin:2pt 0 6pt;padding-left:16pt}@media print{body{margin:0;max-width:none}}"""


def render(text: str, fmt: Format, lang: str = "en") -> bytes:
    text = strip_refs(text)
    if fmt == "md":
        return text.encode()
    if fmt == "html":
        return _html(text, lang).encode()
    return _docx(text)


def _blocks(text: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(("p", "\n".join(paragraph)))
            paragraph.clear()

    for line in text.splitlines():
        heading = re.match(r"^(#{1,3})\s+(.*)$", line)
        if heading:
            flush()
            blocks.append((f"h{len(heading.group(1))}", heading.group(2)))
        elif line.startswith("- "):
            flush()
            blocks.append(("li", line[2:]))
        elif line.strip():
            paragraph.append(line.strip())
        else:
            flush()
    flush()
    return blocks


def _html(text: str, lang: str) -> str:
    out: list[str] = []
    in_list = False
    for tag, body in _blocks(text):
        if (tag == "li") != in_list:
            out.append("<ul>" if tag == "li" else "</ul>")
            in_list = tag == "li"
        out.append(f"<{tag}>{html.escape(body)}</{tag}>")
    if in_list:
        out.append("</ul>")
    code = "zh-CN" if lang == "zh" else "en"
    return (
        f'<!doctype html><html lang="{code}"><head><meta charset="utf-8"><title>ClaimCV</title>'
        f"<style>{_CSS}</style></head><body>{''.join(out)}</body></html>"
    )


def _docx(text: str) -> bytes:
    document = Document()
    document.styles["Normal"].font.name = "Calibri"
    document.styles["Normal"].font.size = Pt(11)
    for tag, body in _blocks(text):
        if tag.startswith("h"):
            document.add_heading(body, level=int(tag[1]))
        else:
            document.add_paragraph(body, style="List Bullet" if tag == "li" else None)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
