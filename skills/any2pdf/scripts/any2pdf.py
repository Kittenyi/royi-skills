#!/usr/bin/env python3
"""any2pdf：Markdown → 出版级 PDF，不依赖 pandoc / LaTeX / WeasyPrint。

管线分三步，每步都能独立验证：
  1. md_html.py 把 Markdown 变成语义 HTML，主题 JSON 变成内嵌 CSS；
  2. Chrome 无头模式打印成 PDF（排版、断页、可点击链接都交给排版引擎）；
  3. PyMuPDF 做打印引擎做不到的事：目录页码回填（二遍渲染）、书签大纲、页码盖戳。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import md_html  # noqa: E402

THEME_DIR = Path(__file__).resolve().parent.parent / "themes"


def die(msg: str) -> NoReturn:

    print(f"any2pdf: {msg}", file=sys.stderr)
    raise SystemExit(1)


# ------------------------------------------------------------ 主题 → CSS


def build_css(theme: dict) -> str:
    fonts = theme.get("fonts", {})
    sizes = theme.get("sizes", {})
    colors = theme.get("colors", {})
    page = theme.get("page", {})
    spacing = theme.get("spacing", {})

    body_font = fonts.get("body", "'Helvetica Neue','PingFang SC',sans-serif")
    heading_font = fonts.get("heading", body_font)
    mono_font = fonts.get("mono", "'Menlo',monospace")

    return f"""
@page {{
  size: {page.get("size", "A4")};
  margin: {page.get("margin", "22mm 20mm")};
}}
* {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; box-sizing: border-box; }}
body {{
  font-family: {body_font};
  font-size: {sizes.get("body", "10.5pt")};
  color: #{colors.get("text", "1A1A1A")};
  line-height: {spacing.get("lineHeight", "1.75")};
  margin: 0;
}}
p {{ margin: 0 0 {spacing.get("paraAfter", "7pt")} 0; text-align: justify; }}

.cover-title {{
  font-family: {heading_font};
  font-size: {sizes.get("title", "24pt")};
  font-weight: 700;
  line-height: 1.3;
  margin: 6pt 0 8pt 0;
}}
.cover-sub {{ font-size: {sizes.get("h3", "11.5pt")}; color: #{colors.get("muted", "6B7280")}; margin: 0 0 6pt 0; }}
.cover-meta {{
  font-size: {sizes.get("caption", "8.5pt")};
  color: #{colors.get("muted", "6B7280")};
  margin: 0 0 20pt 0;
  padding-bottom: 10pt;
  border-bottom: 1px solid #{colors.get("rule", "D8D8D8")};
}}

h1, h2, h3, h4 {{
  font-family: {heading_font};
  font-weight: 700;
  line-height: 1.35;
  break-after: avoid;
}}
h1 {{
  font-size: {sizes.get("h1", "18pt")};
  margin: 16pt 0 10pt 0;
  padding-bottom: 7pt;
  border-bottom: 1px solid #{colors.get("rule", "D8D8D8")};
}}
h2 {{ font-size: {sizes.get("h2", "13.5pt")}; margin: 13pt 0 7pt 0; }}
h3 {{ font-size: {sizes.get("h3", "11.5pt")}; margin: 10pt 0 5pt 0; }}
h4 {{ font-size: {sizes.get("h4", "10.5pt")}; margin: 8pt 0 4pt 0; }}

a {{ color: #{colors.get("link", "1B4E7A")}; text-decoration: none; }}
code {{ font-family: {mono_font}; font-size: 0.92em; color: #{colors.get("accent", "B03A2E")}; }}
pre {{
  font-family: {mono_font};
  font-size: {sizes.get("code", "8.5pt")};
  line-height: 1.45;
  background: #{colors.get("codeBg", "F5F5F3")};
  padding: 8pt 10pt;
  border-radius: 4pt;
  white-space: pre-wrap;
  break-inside: avoid;
  margin: 4pt 0 10pt 0;
}}
pre code {{ color: #{colors.get("text", "1A1A1A")}; font-size: inherit; }}

blockquote {{
  margin: 4pt 0 10pt 0;
  padding: 2pt 0 2pt 12pt;
  border-left: 3px solid #{colors.get("accent", "B03A2E")};
  color: #{colors.get("muted", "555555")};
  break-inside: avoid;
}}

p.li {{ text-align: left; }}

table {{
  width: 100%;
  border-collapse: collapse;
  font-size: {sizes.get("table", "9pt")};
  margin: 4pt 0 10pt 0;
  break-inside: auto;
}}
thead {{ display: table-header-group; }}
tr {{ break-inside: avoid; }}
th, td {{
  border: 1px solid #{colors.get("rule", "D9D9D9")};
  padding: 4pt 7pt;
  text-align: left;
  vertical-align: top;
}}
th {{ background: #{colors.get("tableHeaderBg", "EFEFEC")}; font-weight: 700; }}

figure {{ margin: 8pt 0 10pt 0; text-align: center; break-inside: avoid; }}
figure img {{ max-width: 100%; }}
figcaption {{ font-size: {sizes.get("caption", "8.5pt")}; color: #{colors.get("muted", "6B7280")}; margin-top: 4pt; }}

hr {{ border: none; border-top: 1px solid #{colors.get("rule", "D8D8D8")}; margin: 12pt 0; }}

.toc {{ margin: 10pt 0 6pt 0; }}
.toc-row {{ display: flex; align-items: baseline; margin: 0 0 5pt 0; }}
.toc-row.lvl2 {{ margin-left: 14pt; }}
.toc-row.lvl3 {{ margin-left: 28pt; }}
.toc-text {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 78%; }}
.toc-dots {{ flex: 1; border-bottom: 1px dotted #{colors.get("rule", "B8B8B8")}; margin: 0 6px 3px 8px; }}
.toc-page {{ color: #{colors.get("muted", "6B7280")}; }}
.toc-title {{
  font-family: {heading_font};
  font-size: {sizes.get("h3", "11.5pt")};
  font-weight: 700;
  margin: 0 0 8pt 0;
}}
"""


def render_full(theme: dict, meta: dict, body_html: str, toc_rows: list[tuple[int, str, int | None]] | None) -> str:
    pieces = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'><style>",
        build_css(theme),
        ".a2pdf-body-start { position: absolute; color: transparent; font-size: 1pt; }",
        "</style></head><body>",
    ]
    if meta.get("title"):
        pieces.append(f"<div class='cover-title'>{md_html.esc(meta['title'])}</div>")
    if meta.get("subtitle"):
        pieces.append(f"<div class='cover-sub'>{md_html.esc(meta['subtitle'])}</div>")
    lead = " · ".join(v for v in (meta.get("author"), meta.get("date"), meta.get("version")) if v)
    if lead:
        pieces.append(f"<div class='cover-meta'>{md_html.esc(lead)}</div>")

    if toc_rows:
        pieces.append("<div class='toc'><div class='toc-title'>目录</div>")
        for level, text, page_no in toc_rows:
            page_html = f"<span class='toc-page'>{page_no}</span>" if page_no else "<span class='toc-page'></span>"
            pieces.append(
                f"<div class='toc-row lvl{level}'><span class='toc-text'>{md_html.esc(text)}</span>"
                f"<span class='toc-dots'></span>{page_html}</div>"
            )
        pieces.append("</div><div style='break-after: page;'></div>")

    # 隐形标记：正文起点。二遍定位靠它跳过封面和目录页，
    # 否则目录行里的同名标题会把每个章节都"找到"第 1 页。
    pieces.append("<span class='a2pdf-body-start'>A2PDF-BODY-START</span>")
    pieces.append(body_html)
    pieces.append("</body></html>")
    return "\n".join(pieces)


# ------------------------------------------------------------ Chrome


def find_chrome(explicit: str | None) -> str:
    if explicit:
        if Path(explicit).exists():
            return explicit
        die(f"--chrome-path 指定的文件不存在：{explicit}")
    if env := __import__("os").environ.get("CHROME_PATH"):
        if Path(env).exists():
            return env
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Arc.app/Contents/MacOS/Arc",
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chrome"),
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    die("找不到 Chrome/Chromium。装一个，或用 --chrome-path / 环境变量 CHROME_PATH 指定")


def chrome_print(chrome: str, html_path: Path, pdf_path: Path) -> None:
    result = subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--no-pdf-header-footer",
            "--virtual-time-budget=3000",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        tail = (result.stderr or "").strip().splitlines()[-3:]
        die("Chrome 打印失败：" + " / ".join(tail) if tail else "Chrome 打印失败（无输出）")


# ------------------------------------------------------------ 二遍加工


def heading_pages(pdf_path: Path, headings: list[tuple[int, str]]) -> dict[int, int]:
    """在第一遍的 PDF 里找每个标题落在哪一页（1 基）。

    两个坑都得绕开：
    1. 目录页/封面里就有同名标题文本，纯文本搜索会全命中第 1 页；
    2. 正文里引用"见 1.1 节"这类交叉引用也可能撞车。
    所以先定位隐形正文标记 A2PDF⸱BODY⸱START 所在页，从那页开始，
    再按文档顺序单调推进（后面的标题不会出现在更前面的页上）。
    """
    import pymupdf

    marker = "A2PDF-BODY-START"
    pages: dict[int, int] = {}
    with pymupdf.open(pdf_path) as doc:
        texts = [doc.load_page(i).get_text("text").replace("\n", "") for i in range(doc.page_count)]

    body_start = 0
    for i, page_text in enumerate(texts):
        if marker in page_text:
            body_start = i
            break

    cursor = body_start
    for idx, (_, text) in enumerate(headings):
        needle = text.strip()
        probe = needle if len(needle) <= 16 else needle[:16]
        for page_no in range(cursor, len(texts)):
            if probe in texts[page_no]:
                pages[idx] = page_no + 1
                cursor = page_no  # 同页可以有多个标题，游标不前进
                break
    return pages


def stamp_and_outline(src: Path, out: Path, meta: dict, headings: list[tuple[int, str]], pages: dict[int, int], theme: dict) -> dict:
    import pymupdf

    doc = pymupdf.open(src)
    footer = theme.get("footer", {}) or {}
    muted = theme.get("colors", {}).get("muted", "6B7280")
    # 页脚灰度跟着主题走：muted 越深数字越醒目
    level = int(muted.lstrip("#")[:2], 16) / 255
    rgb = (level, level, level)

    total = doc.page_count
    start = 1 if (footer.get("skipCover", True) and meta.get("title")) else 0
    for idx in range(start, total):
        page = doc.load_page(idx)
        label = f"{idx + 1}"
        width = fitz_text_width(label, 8.5)
        point = ((page.rect.width - width) / 2, page.rect.height - 24)
        page.insert_text(point, label, fontsize=8.5, fontname="helv", color=rgb)

    outline = [[min(level, 3), text, pages[idx]] for idx, (level, text) in enumerate(headings) if idx in pages]
    if outline:
        doc.set_toc(outline)
    doc.set_metadata(
        {
            "title": meta.get("title", ""),
            "author": meta.get("author", ""),
            "subject": meta.get("subtitle", ""),
            "creator": "any2pdf",
            "producer": "any2pdf",
        }
    )
    doc.save(out, garbage=3, deflate=True)
    doc.close()
    return {"pages": total, "bookmarks": len(outline)}


def fitz_text_width(text: str, size: float) -> float:
    import pymupdf

    return pymupdf.get_text_length(text, fontname="helv", fontsize=size)


# ------------------------------------------------------------ 主题加载


def load_theme(name_or_path: str) -> dict:
    candidate = Path(name_or_path)
    if candidate.exists():
        return json.loads(candidate.read_text("utf-8"))
    builtin = THEME_DIR / f"{name_or_path}.json"
    if not builtin.exists():
        available = ", ".join(sorted(p.stem for p in THEME_DIR.glob("*.json"))) or "(空)"
        die(f"没有主题 {name_or_path}，内置主题：{available}")
    return json.loads(builtin.read_text("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="any2pdf", description="Markdown → 出版级 PDF（Chrome 无头打印 + PyMuPDF 后加工）")
    parser.add_argument("input", help="Markdown 文件")
    parser.add_argument("-o", "--out", help="输出 .pdf，默认同名")
    parser.add_argument("--theme", default="editorial", help="内置主题名或主题 JSON 路径")
    parser.add_argument("--no-toc", action="store_true", help="不加目录页")
    parser.add_argument("--chrome-path", help="Chrome/Chromium 可执行文件路径")
    parser.add_argument("--keep-html", action="store_true", help="保留中间 HTML（调试样式用）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    source = Path(args.input).expanduser()
    if not source.exists():
        die(f"找不到文件 {source}")
    theme = load_theme(args.theme)
    meta, blocks = md_html.parse(source.read_text("utf-8"))
    if not blocks:
        die("文件里没有可渲染的内容")

    out = Path(args.out).expanduser() if args.out else source.with_suffix(".pdf")
    out.parent.mkdir(parents=True, exist_ok=True)
    chrome = find_chrome(args.chrome_path)

    body = md_html.render_body(blocks, source.parent)
    headings = [(b.level, b.text) for b in blocks if b.kind == "heading" and b.level <= 3]
    want_toc = not args.no_toc and theme.get("toc", True) and bool(headings)

    with tempfile.TemporaryDirectory(prefix="any2pdf-") as tmp:
        tmp_dir = Path(tmp)
        work_html = source.parent / f".any2pdf-{source.stem}.html" if args.keep_html else tmp_dir / "doc.html"

        # 第一遍：目录不带页码，先把版面定下来
        first_html = render_full(theme, meta, body, [(lv, tx, None) for lv, tx in headings] if want_toc else None)
        work_html.write_text(first_html, "utf-8")
        pass1 = tmp_dir / "pass1.pdf"
        chrome_print(chrome, work_html, pass1)

        if want_toc:
            pages = heading_pages(pass1, headings)
            second_html = render_full(theme, meta, body, [(lv, tx, pages.get(i)) for i, (lv, tx) in enumerate(headings)])
            work_html.write_text(second_html, "utf-8")
            pass2 = tmp_dir / "pass2.pdf"
            chrome_print(chrome, work_html, pass2)
        else:
            pass2 = pass1
            # 没有目录页也照样出书签：定位一次标题页码即可
            pages = heading_pages(pass1, headings) if headings else {}

        stats = stamp_and_outline(pass2, out, meta, headings, pages, theme)
        if not args.keep_html and work_html.parent != tmp_dir:
            work_html.unlink(missing_ok=True)

    result = {
        "ok": True,
        "output": str(out),
        "theme": theme.get("name", args.theme),
        "pages": stats["pages"],
        "bookmarks": stats["bookmarks"],
        "headings": len(headings),
        "bytes": out.stat().st_size,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{out}  {result['bytes'] / 1024:.0f}KB  {result['pages']} 页  {result['bookmarks']} 条书签  主题 {result['theme']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
