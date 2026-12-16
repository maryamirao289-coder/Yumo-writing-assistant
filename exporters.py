from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from typing import Any, Dict, List, Tuple
from xml.sax.saxutils import escape

from services import decode_document


def ordered_parts(
    work: Dict[str, Any], documents: List[Dict[str, Any]]
) -> List[Tuple[str, str]]:
    parts: List[Tuple[str, str]] = [("title", work["title"])]
    if work.get("description"):
        parts.append(("description", work["description"]))
    volumes = sorted(
        (d for d in documents if d["type"] == "volume" and not d.get("deleted_at")),
        key=lambda d: d["sort_order"],
    )
    for volume in volumes:
        parts.append(("volume", volume["title"]))
        chapters = sorted(
            (
                d
                for d in documents
                if d["type"] == "chapter"
                and d.get("parent_id") == volume["id"]
                and not d.get("deleted_at")
            ),
            key=lambda d: d["sort_order"],
        )
        for chapter in chapters:
            parts.append(("chapter", chapter["title"]))
            for paragraph in re.split(
                r"\n+", decode_document(chapter.get("content", ""))["text"]
            ):
                if paragraph.strip():
                    parts.append(("paragraph", paragraph.strip()))
    roots = sorted(
        (
            d
            for d in documents
            if d["type"] == "chapter"
            and not d.get("parent_id")
            and not d.get("deleted_at")
        ),
        key=lambda d: d["sort_order"],
    )
    for chapter in roots:
        parts.append(("chapter", chapter["title"]))
        for paragraph in re.split(
            r"\n+", decode_document(chapter.get("content", ""))["text"]
        ):
            if paragraph.strip():
                parts.append(("paragraph", paragraph.strip()))
    return parts


def export_text(
    path: str,
    work: Dict[str, Any],
    documents: List[Dict[str, Any]],
    markdown: bool = False,
) -> None:
    lines: List[str] = []
    for kind, value in ordered_parts(work, documents):
        if markdown:
            prefix = {"title": "# ", "volume": "## ", "chapter": "### "}.get(kind, "")
            if kind == "description":
                value = "_" + value + "_"
            lines.extend([prefix + value, ""])
        else:
            lines.extend([value, ""])
    with open(path, "w", encoding="utf-8-sig") as handle:
        handle.write("\n".join(lines))


def export_docx(
    path: str, work: Dict[str, Any], documents: List[Dict[str, Any]]
) -> None:
    paragraphs: List[str] = []
    for kind, value in ordered_parts(work, documents):
        value_xml = escape(value)
        style = {"title": "Title", "volume": "Heading1", "chapter": "Heading2"}.get(
            kind
        )
        ppr = (
            f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
            if style
            else (
                '<w:pPr><w:ind w:firstLineChars="200"/><w:spacing w:line="420" w:lineRule="auto"/></w:pPr>'
                if kind == "paragraph"
                else ""
            )
        )
        italic = "<w:rPr><w:i/></w:rPr>" if kind == "description" else ""
        paragraphs.append(
            f'<w:p>{ppr}<w:r>{italic}<w:t xml:space="preserve">{value_xml}</w:t></w:r></w:p>'
        )
    document_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{''.join(paragraphs)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>"""
    styles_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:rPr><w:rFonts w:eastAsia="宋体"/><w:sz w:val="24"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:jc w:val="center"/></w:pPr><w:rPr><w:rFonts w:eastAsia="微软雅黑"/><w:b/><w:sz w:val="40"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style></w:styles>"""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>"""
    doc_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document_xml)
        archive.writestr("word/styles.xml", styles_xml)
        archive.writestr("word/_rels/document.xml.rels", doc_rels)


def export_pdf(
    path: str, work: Dict[str, Any], documents: List[Dict[str, Any]]
) -> None:
    candidates = [
        os.path.join(
            os.environ.get("PROGRAMFILES(X86)", ""),
            "Microsoft",
            "Edge",
            "Application",
            "msedge.exe",
        ),
        os.path.join(
            os.environ.get("PROGRAMFILES", ""),
            "Microsoft",
            "Edge",
            "Application",
            "msedge.exe",
        ),
    ]
    edge = next(
        (candidate for candidate in candidates if os.path.isfile(candidate)), None
    )
    if not edge:
        raise RuntimeError(
            "未找到 Microsoft Edge，无法生成 PDF。可以先导出 Word 或 Markdown。"
        )
    body: List[str] = []
    for kind, value in ordered_parts(work, documents):
        value_html = html.escape(value).replace("\n", "<br>")
        if kind == "title":
            body.append(f"<h1>{value_html}</h1>")
        elif kind == "description":
            body.append(f'<p class="description">{value_html}</p>')
        elif kind == "volume":
            body.append(f"<h2>{value_html}</h2>")
        elif kind == "chapter":
            body.append(f"<h3>{value_html}</h3>")
        else:
            body.append(f"<p>{value_html}</p>")
    page = f"""<!doctype html><meta charset="utf-8"><style>@page{{size:A4;margin:22mm 20mm}}body{{font-family:"Microsoft YaHei","SimSun",serif;color:#222;line-height:1.9}}h1{{text-align:center;margin:48px 0 24px}}h2{{page-break-before:always;margin-top:36px}}h3{{margin-top:28px}}p{{text-indent:2em;margin:.45em 0}}.description{{text-align:center;color:#666;text-indent:0}}</style>{''.join(body)}"""
    temp_dir = tempfile.mkdtemp(prefix="yumo_pdf_")
    try:
        source = os.path.join(temp_dir, "document.html")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(page)
        command = [
            edge,
            "--headless",
            "--user-data-dir=" + os.path.join(temp_dir, "profile"),
            "--no-first-run",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={os.path.abspath(path)}",
            "file:///" + source.replace("\\", "/"),
        ]
        result = subprocess.run(
            command, capture_output=True, timeout=90, creationflags=0x08000000
        )
        if result.returncode != 0 or not os.path.isfile(path):
            raise RuntimeError("PDF 生成失败，请改用 Word 导出。")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
