#!/usr/bin/env python3
"""md2docx：把 Markdown 排成可以直接发给甲方的 Word。

自己写解析器而不是套 pandoc，原因很实际：
  - 中英混排要分别设字体（latin 一套、eastAsia 一套），pandoc 的 reference.docx 很难管住；
  - 甲方会打开文档改字，所以标题必须是真正的 Heading 样式，目录才能更新；
  - 主题要能一行 JSON 换掉，不依赖本机装了什么转换器。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

THEME_DIR = Path(__file__).resolve().parent.parent / "themes"

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
FENCE_RE = re.compile(r"^```(\w*)\s*$")
BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
ORDERED_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
HR_RE = re.compile(r"^\s{0,3}(-{3,}|\*{3,}|_{3,})\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$")
IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$")
INLINE_RE = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|(?P<bold>\*\*[^*]+\*\*|__[^_]+__)"
    r"|(?P<italic>\*[^*]+\*|_[^_]+_)"
    r"|(?P<link>\[[^\]]+\]\([^)]+\))"
)


def die(msg: str) -> NoReturn:
    print(f"md2docx: {msg}", file=sys.stderr)
    raise SystemExit(1)


# OOXML 对子元素顺序是强校验的：顺序错了 Word 会弹「内容有问题」。
# python-docx 只在它自己认识的属性上做了顺序处理，这里补上我们手动插入的元素。
_ORDER = {
    "pPr": [
        "w:pStyle", "w:keepNext", "w:keepLines", "w:pageBreakBefore", "w:framePr", "w:widowControl",
        "w:numPr", "w:suppressLineNumbers", "w:pBdr", "w:shd", "w:tabs", "w:suppressAutoHyphens",
        "w:kinsoku", "w:wordWrap", "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN",
        "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing",
        "w:mirrorIndents", "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
        "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
    ],
    "rPr": [
        "w:rStyle", "w:rFonts", "w:b", "w:bCs", "w:i", "w:iCs", "w:caps", "w:smallCaps", "w:strike",
        "w:dstrike", "w:outline", "w:shadow", "w:emboss", "w:imprint", "w:noProof", "w:snapToGrid",
        "w:vanish", "w:webHidden", "w:color", "w:spacing", "w:w", "w:kern", "w:position", "w:sz",
        "w:szCs", "w:highlight", "w:u", "w:effect", "w:bdr", "w:shd", "w:fitText", "w:vertAlign",
        "w:rtl", "w:cs", "w:em", "w:lang", "w:eastAsianLayout", "w:specVanish", "w:oMath",
    ],
    "tcPr": [
        "w:cnfStyle", "w:tcW", "w:gridSpan", "w:hMerge", "w:vMerge", "w:tcBorders", "w:shd",
        "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark",
    ],
    "tblPr": [
        "w:tblStyle", "w:tblpPr", "w:tblOverlap", "w:bidiVisual", "w:tblStyleRowBandSize",
        "w:tblStyleColBandSize", "w:tblW", "w:jc", "w:tblCellSpacing", "w:tblInd", "w:tblBorders",
        "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook", "w:tblCaption", "w:tblDescription",
    ],
}


def insert_ordered(parent, element, tag: str, group: str) -> None:
    from docx.oxml.ns import qn

    order = _ORDER[group]
    idx = order.index(tag)
    for existing in parent:
        if existing.tag in [qn(t) for t in order[idx + 1 :]]:
            existing.addprevious(element)
            return
    parent.append(element)


# ------------------------------------------------------------------ 解析


@dataclass
class Block:
    kind: str
    text: str = ""
    level: int = 0
    lang: str = ""
    rows: list[list[str]] = field(default_factory=list)
    indent: int = 0
    meta: dict = field(default_factory=dict)


def split_frontmatter(lines: list[str]) -> tuple[dict, list[str]]:
    if not lines or lines[0].strip() != "---":
        return {}, lines
    meta: dict = {}
    for idx in range(1, len(lines)):
        line = lines[idx]
        if line.strip() == "---":
            return meta, lines[idx + 1 :]
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return {}, lines


def parse_markdown(text: str) -> tuple[dict, list[Block]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    meta, lines = split_frontmatter(lines)
    blocks: list[Block] = []
    i = 0
    total = len(lines)

    while i < total:
        line = lines[i]

        if not line.strip():
            i += 1
            continue

        fence = FENCE_RE.match(line)
        if fence:
            i += 1
            body: list[str] = []
            while i < total and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append(Block("code", "\n".join(body), lang=fence.group(1) or ""))
            continue

        heading = HEADING_RE.match(line)
        if heading:
            blocks.append(Block("heading", heading.group(2).strip(), level=len(heading.group(1))))
            i += 1
            continue

        if HR_RE.match(line):
            blocks.append(Block("hr"))
            i += 1
            continue

        if line.lstrip().startswith("|") and i + 1 < total and TABLE_SEP_RE.match(lines[i + 1]):
            rows: list[list[str]] = []
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            while i < total and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append(cells)
                i += 1
            blocks.append(Block("table", rows=[header] + rows))
            continue

        if line.lstrip().startswith(">"):
            buf: list[str] = []
            while i < total and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append(Block("quote", "\n".join(buf).strip()))
            continue

        if line.lstrip().startswith("!["):
            image = IMAGE_RE.match(line.strip())
            if image:
                blocks.append(Block("image", image.group(2), meta={"alt": image.group(1)}))
                i += 1
                continue

        bullet = BULLET_RE.match(line)
        if bullet:
            indent = len(bullet.group(1).replace("\t", "    ")) // 2
            blocks.append(Block("bullet", bullet.group(2).strip(), indent=indent))
            i += 1
            continue

        ordered = ORDERED_RE.match(line)
        if ordered:
            indent = len(ordered.group(1).replace("\t", "    ")) // 2
            blocks.append(Block("ordered", ordered.group(3).strip(), indent=indent, meta={"n": int(ordered.group(2))}))
            i += 1
            continue

        # 普通段落：吃到空行或下一个块级标记
        buf = [line.strip()]
        i += 1
        while i < total:
            nxt = lines[i]
            if not nxt.strip():
                break
            if (
                FENCE_RE.match(nxt)
                or HEADING_RE.match(nxt)
                or HR_RE.match(nxt)
                or BULLET_RE.match(nxt)
                or ORDERED_RE.match(nxt)
                or nxt.lstrip().startswith(">")
                or nxt.lstrip().startswith("|")
            ):
                break
            buf.append(nxt.strip())
            i += 1
        blocks.append(Block("para", "\n".join(buf)))

    return meta, blocks


def parse_inline(text: str) -> list[tuple[str, dict]]:
    """切成 (片段, 样式) 序列，样式包含 bold / italic / code / link。"""
    runs: list[tuple[str, dict]] = []
    pos = 0
    for match in INLINE_RE.finditer(text):
        if match.start() > pos:
            runs.append((text[pos : match.start()], {}))
        token = match.group(0)
        if match.group("code"):
            runs.append((token.strip("`"), {"code": True}))
        elif match.group("bold"):
            runs.append((token.strip("*_"), {"bold": True}))
        elif match.group("italic"):
            runs.append((token.strip("*_"), {"italic": True}))
        elif match.group("link"):
            label, _, url = token[1:-1].partition("](")
            runs.append((label, {"link": url}))
        pos = match.end()
    if pos < len(text):
        runs.append((text[pos:], {}))
    return runs or [(text, {})]


# ------------------------------------------------------------------ 渲染


class Builder:
    def __init__(self, theme: dict):
        from docx import Document
        from docx.shared import Cm

        self.theme = theme
        self.doc = Document()
        self.fonts = theme.get("fonts", {})
        self.colors = theme.get("colors", {})
        self.spacing = theme.get("spacing", {})
        page = theme.get("page", {})

        section = self.doc.sections[0]
        width, height = page.get("size", [21.0, 29.7])
        section.page_width = Cm(width)
        section.page_height = Cm(height)
        top, right, bottom, left = page.get("margin", [2.4, 2.4, 2.4, 2.4])
        section.top_margin = Cm(top)
        section.right_margin = Cm(right)
        section.bottom_margin = Cm(bottom)
        section.left_margin = Cm(left)
        self.content_width = Cm(width - left - right)

        self._setup_base_style()
        self._setup_heading_styles()
        self._setup_footer()

    # -- 基础样式 --------------------------------------------------

    def _set_east_asian(self, style_or_run, latin: str, east: str) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        style_or_run.font.name = latin
        element = style_or_run.element if hasattr(style_or_run, "element") else style_or_run._element
        rpr = element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            insert_ordered(rpr, rfonts, "w:rFonts", "rPr")
        rfonts.set(qn("w:ascii"), latin)
        rfonts.set(qn("w:hAnsi"), latin)
        rfonts.set(qn("w:eastAsia"), east)

    def _setup_base_style(self) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        normal = self.doc.styles["Normal"]
        self._set_east_asian(normal, self.fonts.get("latin", "Helvetica Neue"), self.fonts.get("eastAsia", "PingFang SC"))
        normal.font.size = Pt(self.fonts.get("bodySize", 10.5))
        normal.font.color.rgb = _rgb(self.colors.get("text", "1A1A1A"))
        pf = normal.paragraph_format
        pf.line_spacing = self.spacing.get("lineHeight", 1.65)
        pf.space_after = Pt(self.spacing.get("paraAfter", 8))
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if self.theme.get("body", {}).get("justify", True) else WD_ALIGN_PARAGRAPH.LEFT

    def _setup_heading_styles(self) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        sizes = [
            self.fonts.get("h1Size", 22),
            self.fonts.get("h2Size", 15),
            self.fonts.get("h3Size", 12.5),
            self.fonts.get("h4Size", 11),
        ]
        before = [self.spacing.get("h1Before", 6), 18, 14, 10]
        after = [self.spacing.get("h1After", 16), 8, 6, 4]
        for idx in range(1, 5):
            style = self.doc.styles[f"Heading {idx}"]
            self._set_east_asian(
                style,
                self.fonts.get("headingLatin", self.fonts.get("latin", "Helvetica Neue")),
                self.fonts.get("headingEastAsia", self.fonts.get("eastAsia", "PingFang SC")),
            )
            style.font.size = Pt(sizes[idx - 1])
            style.font.bold = True
            style.font.color.rgb = _rgb(self.colors.get("text", "1A1A1A"))
            style.paragraph_format.space_before = Pt(before[idx - 1])
            style.paragraph_format.space_after = Pt(after[idx - 1])
            style.paragraph_format.line_spacing = 1.3
            style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

        # H1 加一条下划分隔线，视觉上把章节切开
        if self.theme.get("decor", {}).get("h1Rule", True):
            self._add_paragraph_border(self.doc.styles["Heading 1"], bottom=True)

    def _setup_footer(self) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt

        footer_cfg = self.theme.get("footer", {}) or {}
        if not footer_cfg.get("pageNumber", True) and not footer_cfg.get("text"):
            return
        paragraph = self.doc.sections[0].footer.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if footer_cfg.get("text"):
            run = paragraph.add_run(footer_cfg["text"] + "    ")
            run.font.size = Pt(8)
            run.font.color.rgb = _rgb(self.colors.get("muted", "888888"))
        if footer_cfg.get("pageNumber", True):
            run = paragraph.add_run()
            run.font.size = Pt(8)
            run.font.color.rgb = _rgb(self.colors.get("muted", "888888"))
            begin = OxmlElement("w:fldChar")
            begin.set(qn("w:fldCharType"), "begin")
            instr = OxmlElement("w:instrText")
            instr.set(qn("xml:space"), "preserve")
            instr.text = " PAGE "
            separate = OxmlElement("w:fldChar")
            separate.set(qn("w:fldCharType"), "separate")
            number = OxmlElement("w:t")
            number.text = "1"
            end = OxmlElement("w:fldChar")
            end.set(qn("w:fldCharType"), "end")
            for element in (begin, instr, separate, number, end):
                run._r.append(element)

    # -- 小工具 ----------------------------------------------------

    def _add_paragraph_border(self, target, bottom: bool = False, left: bool = False, color: str | None = None) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        element = target.element if hasattr(target, "element") else target._p
        ppr = element.get_or_add_pPr() if hasattr(element, "get_or_add_pPr") else element
        pbdr = ppr.find(qn("w:pBdr"))
        if pbdr is None:
            pbdr = OxmlElement("w:pBdr")
            insert_ordered(ppr, pbdr, "w:pBdr", "pPr")
        edge = "bottom" if bottom else "left"
        border = OxmlElement(f"w:{edge}")
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), "4" if bottom else "18")
        border.set(qn("w:space"), "6" if bottom else "12")
        border.set(qn("w:color"), color or self.colors.get("rule", "D8D8D8"))
        pbdr.append(border)

    def _shade(self, paragraph, fill: str) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        ppr = paragraph._p.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), fill)
        insert_ordered(ppr, shd, "w:shd", "pPr")

    def _write_inline(self, paragraph, text: str, size=None, color: str | None = None, inherit: bool = False) -> None:
        from docx.shared import Pt

        latin = self.fonts.get("latin", "Helvetica Neue")
        east = self.fonts.get("eastAsia", "PingFang SC")
        mono = self.fonts.get("mono", "Menlo")
        body_size = size or self.fonts.get("bodySize", 10.5)

        for chunk, style in parse_inline(text):
            run = paragraph.add_run(chunk)
            if style.get("code"):
                self._set_east_asian(run, mono, mono)
                run.font.size = Pt(self.fonts.get("codeSize", 9) if inherit else body_size - 0.5)
                run.font.color.rgb = _rgb(self.colors.get("accent", "B03A2E"))
            elif inherit:
                # 交给段落样式（例如 Heading 2）决定字号和颜色
                pass
            else:
                self._set_east_asian(run, latin, east)
                run.font.size = Pt(body_size)
                run.font.color.rgb = _rgb(color or self.colors.get("text", "1A1A1A"))
            if style.get("bold"):
                run.font.bold = True
            if style.get("italic"):
                run.font.italic = True
            if style.get("link"):
                run.font.underline = True
                run.font.color.rgb = _rgb(self.colors.get("link", "1155CC"))

    # -- 块级渲染 --------------------------------------------------

    def cover(self, meta: dict) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        if not meta.get("title"):
            return
        title = self.doc.add_paragraph()
        title.alignment = WD_ALIGN_PARAGRAPH.LEFT
        title.paragraph_format.space_before = Pt(self.spacing.get("titleBefore", 24))
        title.paragraph_format.space_after = Pt(6)
        run = title.add_run(meta["title"])
        self._set_east_asian(
            run,
            self.fonts.get("headingLatin", "Helvetica Neue"),
            self.fonts.get("headingEastAsia", self.fonts.get("eastAsia", "PingFang SC")),
        )
        run.font.size = Pt(self.fonts.get("titleSize", 26))
        run.font.bold = True
        run.font.color.rgb = _rgb(self.colors.get("text", "1A1A1A"))

        if meta.get("subtitle"):
            sub = self.doc.add_paragraph()
            sub.paragraph_format.space_after = Pt(4)
            run = sub.add_run(meta["subtitle"])
            self._set_east_asian(run, self.fonts.get("latin", "Helvetica Neue"), self.fonts.get("eastAsia", "PingFang SC"))
            run.font.size = Pt(self.fonts.get("h3Size", 12.5))
            run.font.color.rgb = _rgb(self.colors.get("muted", "6B7280"))

        lead = " · ".join(v for v in (meta.get("author"), meta.get("date"), meta.get("version")) if v)
        if lead:
            line = self.doc.add_paragraph()
            line.paragraph_format.space_after = Pt(18)
            run = line.add_run(lead)
            self._set_east_asian(run, self.fonts.get("latin", "Helvetica Neue"), self.fonts.get("eastAsia", "PingFang SC"))
            run.font.size = Pt(self.fonts.get("captionSize", 9))
            run.font.color.rgb = _rgb(self.colors.get("muted", "6B7280"))
            self._add_paragraph_border(line, bottom=True)

    def add_toc(self) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt

        heading = self.doc.add_paragraph()
        run = heading.add_run("目录")
        self._set_east_asian(run, self.fonts.get("headingLatin", "Helvetica Neue"), self.fonts.get("eastAsia", "PingFang SC"))
        run.font.size = Pt(self.fonts.get("h3Size", 12.5))
        run.font.bold = True

        paragraph = self.doc.add_paragraph()
        run = paragraph.add_run()
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = r'TOC \o "1-3" \h \z \u'
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        placeholder = OxmlElement("w:t")
        placeholder.text = "打开后按 F9 更新目录"
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        for element in (begin, instr, separate, placeholder, end):
            run._r.append(element)

        # 让 Word 打开时主动提示更新域，目录不是空的
        settings = self.doc.settings.element
        update = settings.find(qn("w:updateFields"))
        if update is None:
            update = OxmlElement("w:updateFields")
            settings.append(update)
        update.set(qn("w:val"), "true")

    def heading(self, block: Block) -> None:
        level = min(block.level, 4)
        paragraph = self.doc.add_paragraph(style=f"Heading {level}")
        self._write_inline(paragraph, block.text, inherit=True)

    def para(self, block: Block) -> None:
        paragraph = self.doc.add_paragraph()
        self._write_inline(paragraph, block.text.replace("\n", ""))
        indent = self.theme.get("body", {}).get("firstLineIndent", 0)
        if indent:
            from docx.shared import Cm

            paragraph.paragraph_format.first_line_indent = Cm(indent)

    def code(self, block: Block) -> None:
        from docx.shared import Cm, Pt

        paragraph = self.doc.add_paragraph()
        fmt = paragraph.paragraph_format
        fmt.left_indent = Cm(0.3)
        fmt.space_before = Pt(6)
        fmt.space_after = Pt(10)
        fmt.line_spacing = 1.25
        self._shade(paragraph, self.colors.get("codeBg", "F5F5F3"))
        run = paragraph.add_run(block.text)
        mono = self.fonts.get("mono", "Menlo")
        self._set_east_asian(run, mono, mono)
        run.font.size = Pt(self.fonts.get("codeSize", 9))
        run.font.color.rgb = _rgb(self.colors.get("text", "1A1A1A"))

    def quote(self, block: Block) -> None:
        from docx.shared import Cm, Pt

        paragraph = self.doc.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.5)
        paragraph.paragraph_format.space_before = Pt(4)
        paragraph.paragraph_format.space_after = Pt(10)
        self._add_paragraph_border(paragraph, left=True, color=self.colors.get("accent", "B03A2E"))
        self._write_inline(paragraph, block.text.replace("\n", " "), color=self.colors.get("muted", "555555"))

    def list_item(self, block: Block, marker: str) -> None:
        from docx.shared import Cm

        paragraph = self.doc.add_paragraph()
        fmt = paragraph.paragraph_format
        base = 0.75 + block.indent * 0.7
        fmt.left_indent = Cm(base)
        fmt.first_line_indent = Cm(-0.5)
        fmt.space_after = _pt(self.spacing.get("paraAfter", 8) * 0.4)
        run = paragraph.add_run(f"{marker} ")
        self._set_east_asian(run, self.fonts.get("latin", "Helvetica Neue"), self.fonts.get("eastAsia", "PingFang SC"))
        run.font.size = _pt(self.fonts.get("bodySize", 10.5))
        self._write_inline(paragraph, block.text)

    def table(self, block: Block) -> None:
        from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt

        rows = block.rows
        if not rows or not rows[0]:
            return
        cols = max(len(r) for r in rows)
        table = self.doc.add_table(rows=1, cols=cols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        widths = _column_widths(rows, cols, self.content_width.twips)
        for idx, width in enumerate(widths):
            table.columns[idx].width = width

        # 单元格内边距：默认太挤，中文尤其明显
        tblpr = table._tbl.tblPr
        tblw = tblpr.find(qn("w:tblW"))
        if tblw is not None:
            tblw.set(qn("w:type"), "dxa")
            tblw.set(qn("w:w"), str(sum(width.twips for width in widths)))

        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            node = OxmlElement(f"w:{edge}")
            node.set(qn("w:val"), "single")
            node.set(qn("w:sz"), "4")
            node.set(qn("w:space"), "0")
            node.set(qn("w:color"), self.colors.get("rule", "D9D9D9"))
            borders.append(node)
        insert_ordered(tblpr, borders, "w:tblBorders", "tblPr")

        margins = OxmlElement("w:tblCellMar")
        for side, value in (("top", "60"), ("left", "120"), ("bottom", "60"), ("right", "120")):
            node = OxmlElement(f"w:{side}")
            node.set(qn("w:w"), value)
            node.set(qn("w:type"), "dxa")
            margins.append(node)
        insert_ordered(tblpr, margins, "w:tblCellMar", "tblPr")

        header = rows[0] + [""] * (cols - len(rows[0]))
        for idx, cell_text in enumerate(header):
            cell = table.rows[0].cells[idx]
            cell.width = widths[idx]
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.2
            self._write_inline(paragraph, cell_text, size=self.fonts.get("tableSize", 9))
            for run in paragraph.runs:
                run.font.bold = True
            _shade_cell(cell, self.colors.get("tableHeaderBg", "EFEFEC"))

        # 表头跨页重复，长表格翻页不会丢列名
        trpr = table.rows[0]._tr.get_or_add_trPr()
        header_flag = OxmlElement("w:tblHeader")
        header_flag.set(qn("w:val"), "true")
        trpr.append(header_flag)

        for row in rows[1:]:
            cells = table.add_row().cells
            values = row + [""] * (cols - len(row))
            for idx, cell_text in enumerate(values):
                cells[idx].width = widths[idx]
                paragraph = cells[idx].paragraphs[0]
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.2
                self._write_inline(paragraph, cell_text, size=self.fonts.get("tableSize", 9))

        for row in table.rows:
            for cell in row.cells:
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(2)
        spacer.paragraph_format.line_spacing = 1.0

    def image(self, block: Block) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        path = Path(block.text)
        if not path.is_absolute():
            path = Path.cwd() / path
        paragraph = self.doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if not path.exists():
            run = paragraph.add_run(f"[缺图：{block.text}]")
            run.font.color.rgb = _rgb(self.colors.get("accent", "B03A2E"))
            print(f"md2docx: 提示 图片不存在 {block.text}，已插入占位文字", file=sys.stderr)
            return
        paragraph.add_run().add_picture(str(path), width=self.content_width)
        if block.meta.get("alt"):
            caption = self.doc.add_paragraph()
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = caption.add_run(block.meta["alt"])
            self._set_east_asian(run, self.fonts.get("latin", "Helvetica Neue"), self.fonts.get("eastAsia", "PingFang SC"))
            run.font.size = _pt(self.fonts.get("captionSize", 9))
            run.font.color.rgb = _rgb(self.colors.get("muted", "6B7280"))

    def hr(self) -> None:
        from docx.shared import Pt

        paragraph = self.doc.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(4)
        paragraph.paragraph_format.space_after = Pt(10)
        self._add_paragraph_border(paragraph, bottom=True)


# ---------------------------------------------------------------- 辅助


def _rgb(value: str):
    from docx.shared import RGBColor

    return RGBColor.from_string(value.replace("#", "").upper())


def _pt(value):
    from docx.shared import Pt

    return Pt(value)


def _column_widths(rows: list[list[str]], cols: int, total_twips: int):
    """按各列最长内容的视觉宽度分配列宽，避免四列均分把中文挤成豆腐块。"""
    from docx.shared import Twips

    def visual(text: str) -> int:
        return sum(2 if ord(char) > 0x2E80 else 1 for char in text)

    weights: list[float] = []
    for col in range(cols):
        longest = max((visual(row[col]) for row in rows if len(row) > col), default=4)
        weights.append(max(5.0, min(float(longest), 42.0)))

    total = sum(weights)
    raw = [total_twips * weight / total for weight in weights]
    floor = 1100  # 约 1.9cm，再窄标题就要换行了
    deficit = sum(max(0, floor - width) for width in raw)
    if deficit:
        widest = raw.index(max(raw))
        raw[widest] = max(floor, raw[widest] - deficit)
        raw = [max(floor, width) for width in raw]
    return [Twips(int(width)) for width in raw]


def _rgb(value: str):
    from docx.shared import RGBColor

    return RGBColor.from_string(value.replace("#", "").upper())


def _shade_cell(cell, fill: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    insert_ordered(tcpr, shd, "w:shd", "tcPr")


def load_theme(name_or_path: str) -> dict:
    candidate = Path(name_or_path)
    if candidate.exists():
        return json.loads(candidate.read_text("utf-8"))
    builtin = THEME_DIR / f"{name_or_path}.json"
    if not builtin.exists():
        available = ", ".join(sorted(p.stem for p in THEME_DIR.glob("*.json"))) or "(空)"
        die(f"没有主题 {name_or_path}，内置主题：{available}")
    return json.loads(builtin.read_text("utf-8"))


def check_heading_levels(blocks: list[Block]) -> None:
    """标题层级跳级（如 H1 后直接 H3）会在 Word 里被一眼看穿，提前告警。"""
    prev = 0
    for block in blocks:
        if block.kind != "heading":
            continue
        level = block.level or 1
        if prev and level > prev + 1:
            print(
                f"md2docx: 提示 标题跳级：H{prev} 之后直接 H{level}「{block.text[:20]}」，"
                f"中间缺 H{prev + 1}，目录层级会断",
                file=sys.stderr,
            )
        prev = level


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="md2docx", description="Markdown → 排版规范的 Word")
    parser.add_argument("input", help="Markdown 文件")
    parser.add_argument("-o", "--out", help="输出 .docx，默认同名")
    parser.add_argument("--theme", default="editorial", help="内置主题名或主题 JSON 路径")
    parser.add_argument("--no-toc", action="store_true", help="不加目录页")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        from docx import Document  # noqa: F401
    except ImportError:
        die("缺少 python-docx，先执行 `pip install python-docx`")

    source = Path(args.input).expanduser()
    if not source.exists():
        die(f"找不到文件 {source}")

    theme = load_theme(args.theme)
    meta, blocks = parse_markdown(source.read_text("utf-8"))
    if not blocks:
        die("文件里没有可渲染的内容")
    check_heading_levels(blocks)

    builder = Builder(theme)
    builder.cover(meta)
    if not args.no_toc and theme.get("toc", True) and any(b.kind == "heading" for b in blocks):
        builder.add_toc()
        builder.doc.add_page_break()

    for block in blocks:
        if block.kind == "heading":
            builder.heading(block)
        elif block.kind == "para":
            builder.para(block)
        elif block.kind == "code":
            builder.code(block)
        elif block.kind == "quote":
            builder.quote(block)
        elif block.kind == "bullet":
            builder.list_item(block, "•")
        elif block.kind == "ordered":
            builder.list_item(block, f"{block.meta.get('n', 1)}.")
        elif block.kind == "table":
            builder.table(block)
        elif block.kind == "image":
            builder.image(block)
        elif block.kind == "hr":
            builder.hr()

    out = Path(args.out) if args.out else source.with_suffix(".docx")
    out.parent.mkdir(parents=True, exist_ok=True)
    builder.doc.save(out)

    stats = {
        "ok": True,
        "output": str(out),
        "theme": theme.get("name", args.theme),
        "headings": sum(1 for b in blocks if b.kind == "heading"),
        "paragraphs": sum(1 for b in blocks if b.kind == "para"),
        "lists": sum(1 for b in blocks if b.kind in {"bullet", "ordered"}),
        "tables": sum(1 for b in blocks if b.kind == "table"),
        "codeBlocks": sum(1 for b in blocks if b.kind == "code"),
        "images": sum(1 for b in blocks if b.kind == "image"),
        "bytes": out.stat().st_size,
    }
    if args.json:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    else:
        print(
            f"{out}  {stats['bytes'] / 1024:.0f}KB  "
            f"{stats['headings']} 标题 / {stats['paragraphs']} 段 / "
            f"{stats['tables']} 表 / {stats['codeBlocks']} 代码块 / {stats['images']} 图"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
