"""Markdown → HTML 片段渲染，供 any2pdf 使用。

与 md2docx 各自维护一份解析器是有意的：docx 的目标模型是「样式 + run」，
PDF 的目标模型是「语义标签 + CSS」，强行抽公共层会让两边都变拧巴。
"""

from __future__ import annotations

import html as html_mod
import re
from dataclasses import dataclass, field
from pathlib import Path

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


@dataclass
class Block:
    kind: str
    text: str = ""
    level: int = 0
    lang: str = ""
    rows: list[list[str]] = field(default_factory=list)
    indent: int = 0
    meta: dict = field(default_factory=dict)


def split_frontmatter(text: str) -> tuple[dict, str]:
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            meta: dict = {}
            for raw in lines[1:idx]:
                if ":" in raw:
                    key, _, value = raw.partition(":")
                    meta[key.strip().lower()] = value.strip().strip("\"'")
            return meta, "\n".join(lines[idx + 1 :])
    return {}, text


def parse(text: str) -> tuple[dict, list[Block]]:
    meta, text = split_frontmatter(text)
    lines = text.split("\n")
    blocks: list[Block] = []
    i, total = 0, len(lines)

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
            blocks.append(Block("code", "\n".join(body), lang=fence.group(1)))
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
            rows = [[c.strip() for c in line.strip().strip("|").split("|")]]
            i += 2
            while i < total and lines[i].lstrip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            blocks.append(Block("table", rows=rows))
            continue

        if line.lstrip().startswith(">"):
            buf = []
            while i < total and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append(Block("quote", "\n".join(buf).strip()))
            continue

        image = IMAGE_RE.match(line.strip()) if line.lstrip().startswith("![") else None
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

        buf = [line.strip()]
        i += 1
        while i < total:
            nxt = lines[i]
            if (
                not nxt.strip()
                or FENCE_RE.match(nxt)
                or HEADING_RE.match(nxt)
                or HR_RE.match(nxt)
                or BULLET_RE.match(nxt)
                or ORDERED_RE.match(nxt)
                or nxt.lstrip().startswith((">", "|", "!["))
            ):
                break
            buf.append(nxt.strip())
            i += 1
        blocks.append(Block("para", "\n".join(buf)))

    return meta, blocks


def esc(text: str) -> str:
    return html_mod.escape(text, quote=False)


def inline(text: str) -> str:
    out: list[str] = []
    pos = 0
    for match in INLINE_RE.finditer(text):
        if match.start() > pos:
            out.append(esc(text[pos : match.start()]))
        token = match.group(0)
        if match.group("code"):
            out.append(f"<code>{esc(token.strip(chr(96)))}</code>")
        elif match.group("bold"):
            out.append(f"<strong>{esc(token.strip('*_'))}</strong>")
        elif match.group("italic"):
            out.append(f"<em>{esc(token.strip('*_'))}</em>")
        else:
            label, _, url = token[1:-1].partition("](")
            out.append(f'<a href="{esc(url.strip())}">{esc(label)}</a>')
        pos = match.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def image_src(src: str, base_dir: Path) -> str:
    path = Path(src)
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    return path.as_uri() if path.exists() else src


def render_body(blocks: list[Block], base_dir: Path) -> str:
    parts: list[str] = []
    for block in blocks:
        if block.kind == "heading":
            level = min(block.level, 6)
            parts.append(f"<h{level}>{inline(block.text)}</h{level}>")
        elif block.kind == "para":
            parts.append(f"<p>{inline(block.text)}</p>")
        elif block.kind == "code":
            lang = f' data-lang="{esc(block.lang)}"' if block.lang else ""
            parts.append(f"<pre{lang}><code>{esc(block.text)}</code></pre>")
        elif block.kind == "quote":
            parts.append(f"<blockquote>{inline(block.text)}</blockquote>")
        elif block.kind == "bullet":
            marker = "•&nbsp; "
            parts.append(f'<p class="li" style="margin-left:{18 + block.indent * 16}px">{marker}{inline(block.text)}</p>')
        elif block.kind == "ordered":
            marker = f"{block.meta.get('n', 1)}.&nbsp; "
            parts.append(f'<p class="li" style="margin-left:{18 + block.indent * 16}px">{marker}{inline(block.text)}</p>')
        elif block.kind == "table":
            header = block.rows[0]
            cells = [
                "<tr>" + "".join(f"<th>{inline(c)}</th>" for c in header) + "</tr>"
            ]
            for row in block.rows[1:]:
                cells.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
            parts.append(f"<table>{''.join(cells)}</table>")
        elif block.kind == "image":
            src = image_src(block.text, base_dir)
            alt = esc(block.meta.get("alt", ""))
            parts.append(f'<figure><img src="{src}" alt="{alt}">{f"<figcaption>{alt}</figcaption>" if alt else ""}</figure>')
        elif block.kind == "hr":
            parts.append("<hr>")
    return "\n".join(parts)
