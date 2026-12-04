# Royi Skills

[![CI](https://github.com/Kittenyi/royi-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/Kittenyi/royi-skills/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

六个每天真的会用到的 Agent Skill。目录即 Skill：一份 `SKILL.md` 说清什么时候用、怎么跑、交付前检查什么，配套脚本只用标准库或单一主流依赖。

装进 Claude Code、Codex、WorkBuddy 都能用；不绑定某一家模型。

[English](README.md)

## 为什么是这几个

挑的标准很实际：

- **一次命令跑完**，不需要人中途接手点确认；
- **交付物可验证**：能扫、能打开、能过体检，而不是「看起来还行」；
- **不依赖外部服务**，离线也能跑；
- **解决的是重复劳动**，不是炫技。

## 目录

| Skill | 一句话 | 依赖 |
| --- | --- | --- |
| [pdf-longshot](skills/pdf-longshot) | 多页 PDF 竖向拼成一张长图 | pymupdf, pillow |
| [qr-studio](skills/qr-studio) | 按偏好预设出二维码，支持 logo 与卡片框 | qrcode, pillow |
| [md2docx](skills/md2docx) | Markdown 排成能直接发甲方的 Word | python-docx |
| [skill-doctor](skills/skill-doctor) | Skill 体检、修复、semver 升版本 | 无 |
| [keyring-ledger](skills/keyring-ledger) | 密钥账本：元数据本地、值进钥匙串 | 无 |
| [any2pdf](skills/any2pdf) | Markdown 排成出版级 PDF：目录页码回填、书签、页码 | pymupdf + Chrome |

## 安装

```bash
npx skills add Kittenyi/royi-skills --skill pdf-longshot
```

或者把 `skills/<名字>/` 整个目录拷到你的技能目录（例如 `~/.claude/skills/`），再在新会话里调用。

## 六个 Skill

### pdf-longshot — PDF 长图

20 页 A4 通常 1–2 秒出图，默认 2 倍超采样，屏幕上看文字不发虚。

```bash
python3 skills/pdf-longshot/scripts/pdf_longshot.py report.pdf --gap 12 -o cover.png
```

<img src="assets/pdf-longshot-demo.png" width="320" alt="PDF 拼成的长图">

### qr-studio — 二维码工坊

第一次把颜色、尺寸、logo 存成预设，之后只写内容。默认只出码本体，明确要海报才加框。

```bash
python3 skills/qr-studio/scripts/qr_studio.py make "https://example.com" --logo logo.png --save-preset brand
python3 skills/qr-studio/scripts/qr_studio.py make "https://example.com/next" --preset brand
```

<img src="assets/qr-studio-demo.png" width="300" alt="带 logo 与标题的二维码">

### md2docx — Word 排版

自己写 Markdown 解析，不依赖 pandoc。中英文分别设字体，标题用真正的 Heading 样式（目录可更新），表格列宽按内容分配。

```bash
python3 skills/md2docx/scripts/md2docx.py draft.md --theme report -o 方案.docx
```

三套内置主题：`editorial`（宋体正文，研报）、`report`（全黑体，方案）、`brief`（窄边距，一页纸）。

<img src="assets/md2docx-demo.png" width="440" alt="editorial 主题排出的方案首页">

### skill-doctor — Skill 体检

Skill 不触发，多半是 frontmatter 写错了或引用的脚本不在。这个工具把隐性问题上桌。

```bash
python3 skills/skill-doctor/scripts/doctor.py skills/ --fix
python3 skills/skill-doctor/scripts/doctor.py skills/ --bump patch --note "修掉引用错字"
```

<img src="assets/skill-doctor-demo.png" width="620" alt="skill-doctor 对破损样例的体检报告">

### keyring-ledger — 凭据管家

一条硬规则：密钥不进 JSON、不进 git、不进聊天记录。账本只留指纹，值交给系统钥匙串。

```bash
python3 skills/keyring-ledger/scripts/ledger.py list
python3 skills/keyring-ledger/scripts/ledger.py check --days 30
python3 skills/keyring-ledger/scripts/ledger.py env prod --out .env
```

<img src="assets/keyring-ledger-demo.png" width="620" alt="凭据账本的脱敏列表与到期检查">

### any2pdf — Markdown → 出版级 PDF

不依赖 pandoc / LaTeX。排版交给 Chrome 打印引擎，Python 做二遍加工：目录页码是真实回填的（先印一遍定位标题页码，再印一遍填回去），PDF 书签大纲和页脚页码一并写入。

```bash
python3 skills/any2pdf/scripts/any2pdf.py draft.md --theme editorial -o 复盘.pdf
```

<img src="assets/any2pdf-demo.png" width="560" alt="目录页码回填 + 正文排版">

## 约定

- `description` 必须写清触发场景，否则模型判断不出什么时候该用；
- 脚本只用标准库或一个主流依赖，装不上的依赖等于没有；
- 每个 Skill 交付前跑一遍自己的检查清单，别把「看起来对」当交付；
- 目录里放 `CHANGELOG.md`，版本号走 semver。

## 开发

```bash
bash tests/smoke.sh                                       # 六个 Skill 端到端跑一遍
python3 skills/skill-doctor/scripts/doctor.py skills/     # 自身也要过体检
```

## 许可

MIT
