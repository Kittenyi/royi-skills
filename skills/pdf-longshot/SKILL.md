---
name: pdf-longshot
description: 把多页 PDF 竖向拼接成一张长图（PNG/JPEG），支持 2 倍超采样、页间距、透明背景、指定页码与批量处理。当用户说「PDF 转长图」「合并成一整张图」「合同/报告/发票导出分享图」「别一页一页发」时使用。
version: 0.1.1
---

# PDF 长图

一份 PDF 发出去，对方要一页页点。这个 Skill 把它压成一张竖图，直接贴进聊天窗口。

## 什么时候用

- 「这个 PDF 转成一张长图」/「拼成长截图」/「一页都不许漏」
- 报价单、合同、周报、发票要发微信或小红书，图片比 PDF 更容易被点开
- 设计稿、长表格需要整页预览，判断跨页断行有没有断错
- 批量：一个目录几十份 PDF，需要统一出图

不适合：需要 OCR、需要保留文字可复制的场景（长图没有文本层）。

## 依赖

```bash
pip install pymupdf pillow
```

macOS、Linux、Windows 都能跑，不依赖 poppler 或 ImageMagick。

## 用法

```bash
# 最常用：默认 2 倍超采样，输出同目录同名 .png
python3 scripts/pdf_longshot.py report.pdf

# 页与页之间留 12px 白缝，透明底，只看第 2 页
python3 scripts/pdf_longshot.py report.pdf --gap 12 --bg transparent --pages 2 -o cover.png

# 批量：-o 指向目录，逐份生成
python3 scripts/pdf_longshot.py *.pdf -o out/

# 低倍率出小图，落成 JPEG
python3 scripts/pdf_longshot.py deck.pdf --scale 1.5 -o deck.jpg --quality 85
```

## 参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--scale` | `2.0` | 渲染倍率。1.5 尺寸减半，3 适合印刷级细节 |
| `--gap` | `0` | 页间距（像素）。长报告建议 12–24，视觉上能看出分页 |
| `--bg` | `white` | `white` / `black` / `transparent` |
| `--pages` | 全部 | 支持 `1-3,7`，重复页自动去重 |
| `--max-height` | `60000` | 超过就告警，提醒降倍率 |
| `--json` | 关 | 给上层脚本消费 |

## 检查清单

1. 输出尺寸 = 页宽 × 倍率，高度 = 各页高度之和 + 间距，自检一遍数字对不对；
2. 超过 30000px 高的图，部分 Mac 预览和微信会拒收，主动提示拆段；
3. 横向页与纵向页混排时，窄页会居中，先确认没有内容被裁；
4. 页数少但文件大，通常是扫描件本身分辨率高，`--scale 1.5` 就够。

## 实现要点

- 用 `page.get_pixmap(matrix=Matrix(scale, scale))` 一次出位图，比「先导出再拼」少一轮磁盘 IO；
- 先算出总画布尺寸再一次性 paste，避免逐页扩容；
- `alpha=True` 只在需要透明底时打开，RGB 路径省内存；
- 渲染前先按页尺寸估算总高，超过 `--max-height` 提前告警；
- 一份 20 页 A4 通常 1–2 秒，瓶颈在渲染而不在拼接。
