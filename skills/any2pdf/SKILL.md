---
name: any2pdf
description: 把 Markdown 排成出版级 PDF：Chrome 无头打印走 CSS 排版，PyMuPDF 二遍回填目录页码、加书签大纲和页脚页码。支持三套内置主题与自定义主题 JSON。
version: 0.1.0
license: MIT
---

# any2pdf — Markdown → 出版级 PDF

不依赖 pandoc、不依赖 LaTeX。排版全部交给 CSS（Chrome 打印引擎），Python 只做两遍加工：

1. **第一遍**：不带页码的目录先印出来，把版面定下来；
2. **PyMuPDF 扫描**第一遍 PDF，用隐形正文标记 `A2PDF-BODY-START` 定位每个标题的真实页码（避开目录页同名标题的坑）；
3. **第二遍**：目录回填页码再印一次；
4. **后加工**：写入 PDF 书签大纲、元数据、页脚居中页码（封面跳过）。

## 何时用

- 要一份「发得出去」的 PDF：研报、方案、周报、电子书
- 排版需求超过 Markdown 本身：分栏、主题色、页眉页脚、目录页码、PDF 大纲
- 想用一份 JSON 控制整套视觉（字体、行距、页边距、强调色）

## 用法

```bash
# 默认 editorial 主题（宋体正文，研报风）
python3 skills/any2pdf/scripts/any2pdf.py draft.md -o 复盘.pdf

# 方案风 / 一页纸 brief
python3 skills/any2pdf/scripts/any2pdf.py draft.md --theme report
python3 skills/any2pdf/scripts/any2pdf.py draft.md --theme brief

# 自定义主题：复制一份内置主题 JSON 改字段
python3 skills/any2pdf/scripts/any2pdf.py draft.md --theme my-theme.json

# 调试样式：保留中间 HTML，改完直接看
python3 skills/any2pdf/scripts/any2pdf.py draft.md --keep-html
```

## 主题 JSON 字段（节选）

```json
{
  "page": { "margin": "20mm 16mm", "fontSize": 10.5, "lineHeight": 1.8 },
  "fonts": { "body": "Georgia, 'Songti SC', serif", "heading": "'Helvetica Neue', 'PingFang SC', sans-serif" },
  "colors": { "accent": "A03A2E", "muted": "6B7280" },
  "toc": true,
  "footer": { "skipCover": true }
}
```

## 依赖

- Python 3.10+，`pymupdf`
- Chrome / Chromium / Edge（macOS 自动找默认路径，其他平台用 `--chrome-path` 指定）

## 注意

- 目录页码是真实回填的（两遍渲染），不是估的；书签跳转、页码与正文一致
- 没有 Chrome 时会明确报缺什么，不会静默降级
