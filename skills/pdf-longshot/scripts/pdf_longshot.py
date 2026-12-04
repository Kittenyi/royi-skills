#!/usr/bin/env python3
"""把多页 PDF 竖向拼接成一张长图。

设计取舍：
  - 用 PyMuPDF 直接出位图（跨平台，不依赖 poppler / ImageMagick / 系统截图）；
  - 默认 2 倍超采样，屏幕上看文字边缘不发虚；
  - 先算总高度再开画布，避免逐页 paste 时的反复扩容。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import NoReturn

BG_CHOICES = ("white", "black", "transparent")


def die(msg: str) -> NoReturn:
    print(f"pdf-longshot: {msg}", file=sys.stderr)
    raise SystemExit(1)


def load_deps():
    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24 的正式包名
    except ImportError:
        try:
            import fitz  # 老版本兼容
        except ImportError:
            die("缺少 PyMuPDF，先执行 `pip install pymupdf`（或 uv add pymupdf）")
    try:
        from PIL import Image
    except ImportError:
        die("缺少 Pillow，先执行 `pip install pillow`")
    return fitz, Image


def parse_pages(spec: str | None, total: int) -> list[int]:
    """把 "1-3,5" 解析成 0 基下标；None 表示全部。"""
    if not spec:
        return list(range(total))
    picked: list[int] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            if "-" in chunk:
                lo, _, hi = chunk.partition("-")
                start = int(lo) if lo else 1
                end = int(hi) if hi else total
                if start < 1 or end > total or start > end:
                    die(f"页码 {chunk} 超出范围（共 {total} 页）")
                picked.extend(range(start - 1, end))
            else:
                idx = int(chunk)
                if not 1 <= idx <= total:
                    die(f"页码 {idx} 超出范围（共 {total} 页）")
                picked.append(idx - 1)
        except ValueError:
            die(f"页码写错了：{chunk}（示例 1-3,7）")
    seen: list[int] = []
    for i in picked:
        if i not in seen:
            seen.append(i)
    return seen


def stack(pixmaps, Image, gap: int, bg: str):
    width = max(p.width for p in pixmaps)
    height = sum(p.height for p in pixmaps) + gap * max(0, len(pixmaps) - 1)

    keep_alpha = bg == "transparent"
    if keep_alpha:
        canvas = Image.new("RGBA", (width, height), (255, 255, 255, 0))
        mode = "RGBA"
    else:
        fill = (255, 255, 255) if bg == "white" else (0, 0, 0)
        canvas = Image.new("RGB", (width, height), fill)
        mode = "RGB"

    y = 0
    for pix in pixmaps:
        page_mode = "RGBA" if pix.alpha else "RGB"
        img = Image.frombytes(page_mode, (pix.width, pix.height), pix.samples)
        if page_mode != mode:
            img = img.convert(mode)
        # 页宽不一致时（横向页混排）居中放，避免内容贴左
        canvas.paste(img, ((width - pix.width) // 2, y), img if mode == "RGBA" else None)
        y += pix.height + gap
    return canvas


def convert_one(src: Path, args, deps) -> dict:
    fitz, Image = deps
    started = time.time()
    with fitz.open(src) as doc:
        total = doc.page_count
        if total == 0:
            die(f"{src} 没有可渲染的页面")
        wanted = parse_pages(args.pages, total)
        pages = [doc.load_page(i) for i in wanted]
        # 先按页尺寸算总高，超限在渲染前就告警，别等整张大图吃掉内存才说
        est_height = sum(int(p.rect.height * args.scale) for p in pages) + args.gap * max(0, len(pages) - 1)
        if args.max_height and est_height > args.max_height:
            print(
                f"pdf-longshot: 警告 成图高约 {est_height}px 超过 --max-height {args.max_height}px，"
                f"部分看图器会拒绝加载，建议降 --scale 或分段导出",
                file=sys.stderr,
            )
        pixmaps = [p.get_pixmap(matrix=fitz.Matrix(args.scale, args.scale), alpha=args.bg == "transparent") for p in pages]

    long_img = stack(pixmaps, Image, args.gap, args.bg)

    out_path = Path(args.out) if args.out else src.with_suffix(".png")
    if args.out and len(args.inputs) > 1:
        # 批量模式 -o 是目录：带图片后缀时（如 out.jpg）以后缀定格式、去后缀当目录，
        # 别再建出一个叫 out.jpg 的目录往里塞 PNG
        out_dir = Path(args.out)
        ext = ".png"
        if out_dir.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            ext = ".jpg" if out_dir.suffix.lower() == ".jpeg" else out_dir.suffix.lower()
            out_dir = out_dir.with_suffix("")
        out_path = out_dir / f"{src.stem}{ext}"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if out_path.suffix.lower() in {".jpg", ".jpeg"}:
        long_img.convert("RGB").save(out_path, quality=args.quality, optimize=True)
    else:
        long_img.save(out_path, optimize=True)

    return {
        "input": str(src),
        "output": str(out_path),
        "pages": len(wanted),
        "pageTotal": total,
        "width": long_img.width,
        "height": long_img.height,
        "scale": args.scale,
        "bytes": out_path.stat().st_size,
        "ms": int((time.time() - started) * 1000),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pdf-longshot",
        description="把 PDF 竖向拼成一张长图（默认 2 倍超采样）",
    )
    parser.add_argument("inputs", nargs="+", help="一个或多个 PDF 路径")
    parser.add_argument("-o", "--out", help="输出文件；批量模式下视为输出目录")
    parser.add_argument("--scale", type=float, default=2.0, help="渲染倍率，默认 2.0")
    parser.add_argument("--gap", type=int, default=0, help="页与页之间的像素间距，默认 0")
    parser.add_argument("--bg", choices=BG_CHOICES, default="white", help="背景色，默认 white")
    parser.add_argument("--pages", help='只导出部分页，例如 "1-3,7"')
    parser.add_argument("--max-height", type=int, default=60000, help="成图高度告警阈值")
    parser.add_argument("--quality", type=int, default=90, help="输出 JPEG 时的质量")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(argv)

    if not args.scale > 0:
        die("--scale 必须是大于 0 的数，例如 1.5 或 2")
    if args.scale > 8:
        die("--scale 太大了（上限 8），再大内存先扛不住")
    if args.gap < 0:
        die("--gap 不能是负数")
    if not 1 <= args.quality <= 100:
        die("--quality 要在 1–100 之间")

    deps = load_deps()
    results = []
    for raw in args.inputs:
        src = Path(raw).expanduser()
        if not src.exists():
            die(f"找不到文件 {src}")
        if src.suffix.lower() != ".pdf":
            die(f"{src} 不是 PDF")
        results.append(convert_one(src, args, deps))

    if args.json:
        print(json.dumps({"ok": True, "results": results}, ensure_ascii=False, indent=2))
    else:
        for r in results:
            mb = r["bytes"] / 1024 / 1024
            print(
                f"{r['output']}  {r['pages']}/{r['pageTotal']} 页  "
                f"{r['width']}x{r['height']}px  {mb:.2f}MB  {r['ms']}ms"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
