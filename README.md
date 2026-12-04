# Royi Skills

[![CI](https://github.com/Kittenyi/royi-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/Kittenyi/royi-skills/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

Six agent skills you will actually use every day. Each skill is a directory: one `SKILL.md` that states when to use it, how to run it, and what to check before delivery. The scripts depend only on the standard library or a single mainstream dependency.

Works with Claude Code, Codex, WorkBuddy — not tied to any one model.

[中文文档](README.zh-CN.md)

## Why these six

The bar was practical:

- **One command, done** — no mid-run confirmations;
- **Verifiable output** — can be scanned, opened, and linted, not just "looks fine";
- **No external services** — runs offline;
- **Solves repeated drudgery** — not tech flexing.

## Catalog

| Skill | One-liner | Deps |
| --- | --- | --- |
| [pdf-longshot](skills/pdf-longshot) | Stack multi-page PDFs into one long image | pymupdf, pillow |
| [qr-studio](skills/qr-studio) | QR codes from saved presets, with logo and card frames | qrcode, pillow |
| [md2docx](skills/md2docx) | Markdown typeset into a Word doc you can send to a client | python-docx |
| [skill-doctor](skills/skill-doctor) | Skill health check, auto-fix, semver bump | none |
| [keyring-ledger](skills/keyring-ledger) | Credential ledger: metadata local, secrets in the keychain | none |
| [any2pdf](skills/any2pdf) | Markdown to publication-grade PDF: real TOC page numbers, bookmarks | pymupdf + Chrome |

## Install

```bash
npx skills add Kittenyi/royi-skills --skill pdf-longshot
```

Or copy a `skills/<name>/` directory into your skills folder (e.g. `~/.claude/skills/`) and invoke it in a new session.

## The six skills

### pdf-longshot — PDF to long image

20 A4 pages in ~0.3 s, 2× supersampled by default so text stays crisp on screen.

```bash
python3 skills/pdf-longshot/scripts/pdf_longshot.py report.pdf --gap 12 -o cover.png
```

<img src="assets/pdf-longshot-demo.png" width="320" alt="Long image stitched from a PDF">

### qr-studio — QR workshop

Save colors, size and logo as a preset once; after that you only supply the content. Plain code by default, poster frame only when asked.

```bash
python3 skills/qr-studio/scripts/qr_studio.py make "https://example.com" --logo logo.png --save-preset brand
python3 skills/qr-studio/scripts/qr_studio.py make "https://example.com/next" --preset brand
```

<img src="assets/qr-studio-demo.png" width="300" alt="QR code with logo and caption">

### md2docx — Word typesetting

Hand-written Markdown parser, no pandoc. Separate fonts for Latin and CJK runs, real Heading styles (the TOC updates in Word), table column widths sized by content.

```bash
python3 skills/md2docx/scripts/md2docx.py draft.md --theme report -o proposal.docx
```

Three built-in themes: `editorial` (serif body, research-report look), `report` (all sans, proposals), `brief` (tight margins, one-pagers).

<img src="assets/md2docx-demo.png" width="440" alt="First page of a proposal typeset with the editorial theme">

### skill-doctor — Skill health check

A skill that doesn't trigger is usually a broken frontmatter or a missing referenced script. This puts the hidden problems on the table.

```bash
python3 skills/skill-doctor/scripts/doctor.py skills/ --fix
python3 skills/skill-doctor/scripts/doctor.py skills/ --bump patch --note "fix a typo in a reference"
```

<img src="assets/skill-doctor-demo.png" width="620" alt="skill-doctor report on a deliberately broken sample">

### keyring-ledger — Credential keeper

One hard rule: secrets never go into JSON, git, or chat logs. The ledger keeps fingerprints only; the values live in the system keychain.

```bash
python3 skills/keyring-ledger/scripts/ledger.py list
python3 skills/keyring-ledger/scripts/ledger.py check --days 30
python3 skills/keyring-ledger/scripts/ledger.py env prod --out .env
```

<img src="assets/keyring-ledger-demo.png" width="620" alt="Masked credential listing and expiry check">

### any2pdf — Markdown to publication-grade PDF

No pandoc, no LaTeX. Layout goes through the Chrome print engine; Python does the second pass: TOC page numbers are back-filled for real (print once to locate every heading, print again with the numbers), and PDF bookmarks, metadata and footer page numbers are written in.

```bash
python3 skills/any2pdf/scripts/any2pdf.py draft.md --theme editorial -o report.pdf
```

<img src="assets/any2pdf-demo.png" width="560" alt="Back-filled TOC page numbers and typeset body">

## Conventions

- A `description` must state the trigger scenario, or the model can't tell when to use the skill;
- Scripts use the standard library or one mainstream dependency — a dep that won't install is as good as none;
- Every skill runs its own checklist before delivery; "looks right" is not delivery;
- Each skill keeps a `CHANGELOG.md` and follows semver.

## Development

```bash
bash tests/smoke.sh                                       # end-to-end for all six skills
python3 skills/skill-doctor/scripts/doctor.py skills/     # the repo lints itself
```

CI runs lint + smoke on every push (Ubuntu, Chrome headless, Noto CJK fonts).

## License

MIT
