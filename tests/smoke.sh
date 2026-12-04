#!/usr/bin/env bash
# 六个 Skill 的端到端冒烟测试：每个都真跑一遍，检查交付物是否真的产出。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

pass=0
ok() { printf '  ✓ %s\n' "$1"; pass=$((pass + 1)); }
fail() { printf '  ✗ %s\n' "$1"; exit 1; }

echo "pdf-longshot"
"$PY" - "$TMP" <<'PY'
import sys, pathlib
import pymupdf as fitz
out = pathlib.Path(sys.argv[1]) / "sample.pdf"
doc = fitz.open()
for i in range(3):
    page = doc.new_page()
    page.insert_text((72, 120), f"page {i + 1}", fontsize=22)
doc.save(out)
PY
"$PY" "$ROOT/skills/pdf-longshot/scripts/pdf_longshot.py" "$TMP/sample.pdf" -o "$TMP/long.png" --json >/dev/null
[ -s "$TMP/long.png" ] || fail "没有产出长图"
ok "3 页 PDF 拼成长图"

echo "qr-studio"
export QR_STUDIO_HOME="$TMP/qr-config"
"$PY" "$ROOT/skills/qr-studio/scripts/qr_studio.py" make "https://example.com" -o "$TMP/qr.png" --json >/dev/null
[ -s "$TMP/qr.png" ] || fail "没有产出二维码"
"$PY" "$ROOT/skills/qr-studio/scripts/qr_studio.py" make "https://example.com/2" -o "$TMP/qr2.png" \
  --size 640 --save-preset smoke >/dev/null
"$PY" "$ROOT/skills/qr-studio/scripts/qr_studio.py" presets list | grep -q smoke || fail "预设没存下来"
ok "出码 + 预设复用"

echo "md2docx"
cat > "$TMP/draft.md" <<'MD'
---
title: 冒烟测试
author: Royi
date: 2026-12
---

# 一级标题

正文带 **粗体**、`行内代码` 和 [链接](https://example.com)。

| 列一 | 列二 |
| --- | --- |
| A | B |

```bash
echo hi
```
MD
for theme in editorial report brief; do
  "$PY" "$ROOT/skills/md2docx/scripts/md2docx.py" "$TMP/draft.md" --theme "$theme" -o "$TMP/out-$theme.docx" >/dev/null
  [ -s "$TMP/out-$theme.docx" ] || fail "主题 $theme 没产出 docx"
done
ok "三套主题都能出 docx"

echo "skill-doctor"
"$PY" "$ROOT/skills/skill-doctor/scripts/doctor.py" "$ROOT/skills" >/dev/null || fail "本仓库自身没通过体检"
mkdir -p "$TMP/bad/some-skill"
printf -- '---\nname: WrongName\ndescription: 短\n---\n# 标题\n' > "$TMP/bad/some-skill/SKILL.md"
if "$PY" "$ROOT/skills/skill-doctor/scripts/doctor.py" "$TMP/bad" >/dev/null 2>&1; then
  fail "破损样例应该报错"
fi
ok "自身通过 + 破损样例被拦下"

echo "keyring-ledger"
export KEYRING_HOME="$TMP/vault" KEYRING_STORE=file
printf 'sk-smoke-1234567890\n' | "$PY" "$ROOT/skills/keyring-ledger/scripts/ledger.py" add \
  --id smoke-prod --platform demo --alias DEMO_KEY --env prod >/dev/null
"$PY" "$ROOT/skills/keyring-ledger/scripts/ledger.py" use smoke-prod >/dev/null
"$PY" "$ROOT/skills/keyring-ledger/scripts/ledger.py" env prod --out "$TMP/.env" >/dev/null
grep -q 'DEMO_KEY=sk-smoke' "$TMP/.env" || fail "导出的 .env 内容不对"
# 权限检查要跨平台：macOS 用 BSD stat，Linux 用 GNU stat
if [ "$(uname)" = "Darwin" ]; then perm=$(stat -f '%Lp' "$TMP/.env"); else perm=$(stat -c '%a' "$TMP/.env"); fi
[ "$perm" = "600" ] || fail ".env 权限不是 600（实测 $perm）"
ok "入库 + 导出 .env（0600）"

echo "any2pdf"
cat > "$TMP/report.md" <<'MD'
---
title: 冒烟报告
author: Royi
date: 2026-12
---

# 一、结论

正文一段。

## 1.1 数据

| 指标 | 值 |
| --- | --- |
| PV | 1200 |

MD
"$PY" "$ROOT/skills/any2pdf/scripts/any2pdf.py" "$TMP/report.md" --theme brief -o "$TMP/report.pdf" --json > "$TMP/a2p.json"
"$PY" - "$TMP" <<'PY'
import json, pathlib, sys, pymupdf
tmp = pathlib.Path(sys.argv[1])
stats = json.loads((tmp / "a2p.json").read_text())
assert stats["ok"] and stats["pages"] >= 1, stats
doc = pymupdf.open(tmp / "report.pdf")
toc = doc.get_toc()
assert toc and toc[0][2] >= 1, "书签缺失或页码不对"
print("ok", stats["pages"], "pages,", len(toc), "bookmarks")
PY
[ -s "$TMP/report.pdf" ] || fail "any2pdf 没产出 PDF"
ok "出 PDF + 书签页码回填"

echo
echo "$pass 项通过"
