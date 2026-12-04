---
name: md2docx
description: 把 Markdown 排成可以直接发给甲方的 Word：三套内置主题、中英文字体分别设置、真正的 Heading 样式（目录可更新）、表格列宽按内容分配。当用户要「写成 Word」「导出 docx」「把这份 md 转成文档发给客户」时使用。
version: 0.1.0
---

# Word 排版

Markdown 转 Word 的工具很多，但交出去能直接用的少。差别全在细节：中文字体有没有单独设、标题是不是真样式、表格会不会挤成一团。

## 什么时候用

- 「把这份 md 导成 Word 发给客户 / 甲方 / 领导」
- 需要目录、页码、可编辑标题层级
- 中英混排的研报、方案、周报、白皮书
- 内容已经写好，只差排版

不适合：需要保留复杂 Word 模板的（那是 `docx` 编辑的活）；需要批量套红头文件的。

## 依赖

```bash
pip install python-docx
```

## 用法

```bash
python3 scripts/md2docx.py draft.md                      # 默认 editorial 主题
python3 scripts/md2docx.py draft.md --theme report       # 方案/周报风格
python3 scripts/md2docx.py draft.md --theme brief --no-toc -o 一页纸.docx
python3 scripts/md2docx.py draft.md --theme my-theme.json
```

## 三套主题

| 主题 | 气质 | 适合 |
| --- | --- | --- |
| `editorial` | 宋体正文 + 黑体标题，1.75 行距，暖色分隔线 | 研报、白皮书、长文 |
| `report` | 全黑体，深蓝强调，1.6 行距 | 方案、周报、交付文档 |
| `brief` | 窄边距、小字号、无目录无页脚 | 一页纸说明、备忘 |

主题是一份 JSON，改颜色字号不用碰代码。字段见 `themes/report.json`，常用项：`fonts.eastAsia`（中文）、`fonts.latin`（西文）、`spacing.lineHeight`、`colors.accent`。

## 支持的 Markdown

标题 1–4 级、段落、粗体/斜体/行内代码/链接、有序与无序列表（多级）、表格（含对齐与表头跨页重复）、围栏代码块、引用块、分割线、图片（居中 + 图注）、YAML frontmatter（title / subtitle / author / date / version）。

## 交付前检查

1. 打开 Word 后按 F9 更新目录，确认页码不是占位文字；
2. 检查标题字号层级有没有跳级（H1 之后直接 H3 会被看穿）；
3. 表格超过 5 列时优先考虑拆表，不要在 A4 上硬挤；
4. 图片宽度按正文宽度自动缩放，但分辨率不够时要在原图侧解决；
5. 中文字体名必须是系统已安装的（`Songti SC`、`PingFang SC`），换到 Windows 要改成 `宋体`、`微软雅黑`。

## 实现要点

- 自己写 Markdown 解析，不依赖 pandoc，也不需要本机装转换器；
- 每个 run 同时设 `w:ascii` / `w:hAnsi` / `w:eastAsia`，中文才不会掉回默认字体；
- 标题用内置 Heading 1–4 样式，目录域（`TOC \o "1-3"`）才能被 Word 识别并更新；
- 表格列宽按每列最长内容的视觉宽度（中文算 2）分配，并设固定布局；
- 手动插入的 OOXML 元素按 schema 顺序插位，避免 Word 打开时报「内容有问题」。
