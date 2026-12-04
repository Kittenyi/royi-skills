---
name: qr-studio
description: 按已保存的配色与尺寸偏好生成可扫码二维码，支持中心 logo、海报卡片框和预设账本；默认只输出码本体。当用户要「生成二维码」「给链接做个码」「带 logo 的二维码」「活动海报二维码」时使用。
version: 0.1.1
---

# 二维码工坊

每次做码都要重打一遍颜色、尺寸、logo 路径，是纯粹的重复劳动。这里把偏好存成预设，第二次只写内容。

## 什么时候用

- 「把这个链接做张二维码」/「要能扫的」/「放到海报上」
- 需要带 logo 的码（会自动切到 H 级纠错）
- 同一套视觉反复出码：活动页、菜单、名片、包装
- 需要给码加一行说明文案（`--frame card --label`）

## 依赖

```bash
pip install qrcode pillow
```

## 用法

```bash
# 默认只出码本体，1024px，深灰码点 + 白底
python3 scripts/qr_studio.py make "https://example.com"

# 带 logo，并把这次的颜色尺寸存成预设
python3 scripts/qr_studio.py make "https://example.com" --logo logo.png --size 800 \
  --dark "#1A1A1A" --save-preset brand --set-default

# 之后直接复用
python3 scripts/qr_studio.py make "https://example.com/next" --preset brand

# 明确要海报时才加框和标题
python3 scripts/qr_studio.py make "2026 年终复盘" --preset brand --frame card --label "扫码看全年复盘"

# 看/改/删预设
python3 scripts/qr_studio.py presets list
python3 scripts/qr_studio.py presets show brand
python3 scripts/qr_studio.py presets default brand
```

## 参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--size` | `1024` | 输出边长（含静区） |
| `--dark` / `--light` | `#111111` / `#FFFFFF` | 码点色 / 底色 |
| `--logo` | 无 | 中心 logo，PNG 透明底最佳 |
| `--logo-ratio` | `0.22` | logo 占比，超过 0.25 会提示风险 |
| `--ec` | `auto` | 纠错等级；带 logo 自动 H，否则 M |
| `--frame` | `none` | `none` 只出码本体；`card` 加留白与标题 |
| `--label` | 无 | 卡片框下方的说明文案 |

预设存放在 `~/.config/royi-qr/presets.json`，可用 `QR_STUDIO_HOME` 改位置。

## 检查清单

1. 扫码验证：先用手机扫一遍再交付，别只看图好不好看；
2. 深色码点不要用纯黑压纯白太满，`#111` 在屏幕上更耐看，印刷仍能扫；
3. 带 logo 时纠错必须是 H，logo 占比不超过 25%，四周留白别被裁掉；
4. 印刷用途：`--size` 至少 1200，别用 `card` 框（印刷厂会自己排版）；
5. 内容超过 300 字符会升版本、模块变密，屏幕扫得动、远距离扫不动，需提示用户。

## 实现要点

- 先 `box_size=1` 拿到模块数，再取整数倍渲染，最后居中补齐到目标尺寸，全程不插值，模块边缘绝对锐利；
- 带 logo 时自动把纠错提到 H，并在 logo 下垫一层圆角白衬垫；
- `card` 框只在显式指定时叠一层，默认交付干净的码本体。
