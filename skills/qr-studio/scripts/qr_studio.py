#!/usr/bin/env python3
"""二维码工坊：按已保存的偏好出码，默认只出码本体。

三个刻意的设计：
  1. 模块对齐 —— 先算整数 box_size 再渲染，缩放到目标尺寸时用最近邻，保证每个模块边缘锐利；
  2. 偏好复用 —— 颜色、尺寸、logo 比例存成预设，第二次就不用手打一堆参数；
  3. 默认克制 —— 不加框、不加价签、不加水印，只有明确要海报时才画卡片。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import NoReturn

CONFIG_DIR = Path(os.environ.get("QR_STUDIO_HOME", Path.home() / ".config" / "royi-qr"))
CONFIG_PATH = CONFIG_DIR / "presets.json"

DEFAULT_PRESET = {
    "size": 1024,
    "dark": "#111111",
    "light": "#FFFFFF",
    "logo": None,
    "logoRatio": 0.22,
    "frame": "none",
    "label": None,
    "errorCorrection": "auto",
}


def die(msg: str) -> NoReturn:
    print(f"qr-studio: {msg}", file=sys.stderr)
    raise SystemExit(1)


def load_deps():
    try:
        import qrcode
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        die("缺少依赖，先执行 `pip install qrcode pillow`")
    return qrcode, Image, ImageDraw, ImageFont


# ---------------------------------------------------------------- 预设账本


def read_store() -> dict:
    if not CONFIG_PATH.exists():
        return {"version": 1, "default": "default", "presets": {"default": dict(DEFAULT_PRESET)}}
    try:
        data = json.loads(CONFIG_PATH.read_text("utf-8"))
    except json.JSONDecodeError as exc:
        die(f"预设文件损坏（{CONFIG_PATH}）：{exc}")
    data.setdefault("presets", {})
    data.setdefault("default", "default")
    data["presets"].setdefault("default", dict(DEFAULT_PRESET))
    return data


def write_store(store: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(CONFIG_PATH)


def resolve(args) -> tuple[dict, str]:
    store = read_store()
    name = args.preset or store.get("default", "default")
    if name not in store["presets"]:
        die(f"没有叫 {name} 的预设，现有：{', '.join(sorted(store['presets']))}")
    cfg = {**DEFAULT_PRESET, **store["presets"][name]}
    # 命令行只覆盖显式给过的参数
    for key, attr in (
        ("size", "size"),
        ("dark", "dark"),
        ("light", "light"),
        ("logo", "logo"),
        ("logoRatio", "logo_ratio"),
        ("frame", "frame"),
        ("label", "label"),
        ("errorCorrection", "ec"),
    ):
        value = getattr(args, attr, None)
        if value is not None:
            cfg[key] = value
    return cfg, name


# ---------------------------------------------------------------- 渲染


def hex_rgb(value: str, Image):
    value = value.strip()
    if not value.startswith("#"):
        value = "#" + value
    if len(value) == 4:  # #abc
        value = "#" + "".join(c * 2 for c in value[1:])
    try:
        return Image.new("RGB", (1, 1), value).getpixel((0, 0))
    except ValueError:
        die(f"颜色写法不对：{value}")


def find_font(size: int, ImageFont):
    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def build_qr(content: str, cfg: dict, deps) -> object:
    qrcode, Image, ImageDraw, ImageFont = deps
    target = int(cfg["size"])
    want_logo = cfg.get("logo")
    ec_name = cfg.get("errorCorrection") or "auto"
    if ec_name == "auto":
        ec_name = "H" if want_logo else "M"
    ec = getattr(qrcode.constants, f"ERROR_CORRECT_{ec_name}")

    qr = qrcode.QRCode(version=None, error_correction=ec, box_size=1, border=4)
    qr.add_data(content)
    qr.make(fit=True)
    modules = qr.modules_count + 8  # 含静区

    box = max(1, target // modules)
    qr.box_size = box
    img = qr.make_image(fill_color=hex_rgb(cfg["dark"], Image), back_color=hex_rgb(cfg["light"], Image)).convert("RGB")

    # 整数倍渲染后可能略小于目标尺寸，居中补齐，绝不做插值缩放
    if img.size[0] != target:
        pad = Image.new("RGB", (target, target), hex_rgb(cfg["light"], Image))
        offset = ((target - img.size[0]) // 2, (target - img.size[1]) // 2)
        pad.paste(img, offset)
        img = pad

    if want_logo:
        img = paste_logo(img, Path(cfg["logo"]), float(cfg.get("logoRatio") or 0.22), Image, ImageDraw)
    return img, ec_name, modules, box


def paste_logo(img, logo_path: Path, ratio: float, Image, ImageDraw):
    if not logo_path.exists():
        die(f"找不到 logo：{logo_path}")
    if ratio > 0.25:
        print("qr-studio: 提示 logo 占比已超过 25%，扫码成功率会下降", file=sys.stderr)
    logo = Image.open(logo_path).convert("RGBA")
    side = int(img.size[0] * ratio)
    logo.thumbnail((side, side), Image.LANCZOS)

    # 白底圆角衬垫，保证深色 logo 也不会和码点糊在一起
    pad = max(8, int(side * 0.12))
    plate_side = max(logo.size) + pad * 2
    plate = Image.new("RGBA", (plate_side, plate_side), (255, 255, 255, 0))
    draw = ImageDraw.Draw(plate)
    draw.rounded_rectangle([0, 0, plate_side - 1, plate_side - 1], radius=int(plate_side * 0.22), fill=(255, 255, 255, 255))
    plate.paste(logo, ((plate_side - logo.size[0]) // 2, (plate_side - logo.size[1]) // 2), logo)

    ox = (img.size[0] - plate_side) // 2
    oy = (img.size[1] - plate_side) // 2
    img.paste(plate, (ox, oy), plate)
    return img


def wrap_frame(qr_img, label: str | None, cfg: dict, deps):
    """海报框：只在用户明确要 --frame card 时调用。"""
    qrcode, Image, ImageDraw, ImageFont = deps
    qr_side = qr_img.size[0]
    margin = int(qr_side * 0.14)
    label_h = int(qr_side * 0.16) if label else 0
    width = qr_side + margin * 2
    height = qr_side + margin * 2 + label_h

    card = Image.new("RGB", (width, height), hex_rgb(cfg["light"], Image))
    card.paste(qr_img, (margin, margin))

    if label:
        draw = ImageDraw.Draw(card)
        font = find_font(int(label_h * 0.52), ImageFont)
        if _has_cjk(label) and not hasattr(font, "path"):
            # 没找到中文字体时 PIL 默认位图字体画不出中文，只会出方框
            print("qr-studio: 警告 本机没找到中文字体，中文标题会显示成方框；装一个 Noto Sans CJK 或苹方后再出卡片框",
                  file=sys.stderr)
        bbox = draw.textbbox((0, 0), label, font=font)
        draw.text(
            ((width - (bbox[2] - bbox[0])) // 2, margin + qr_side + int(label_h * 0.2)),
            label,
            font=font,
            fill=hex_rgb(cfg["dark"], Image),
        )
    return card


# ---------------------------------------------------------------- 命令


def cmd_make(args) -> int:
    deps = load_deps()
    cfg, preset_name = resolve(args)
    img, ec, modules, box = build_qr(args.content, cfg, deps)

    if cfg.get("frame") == "card":
        card = wrap_frame(img, cfg.get("label"), cfg, deps)
        # 圆角裁切，避免方角海报贴进白底页面显得硬；
        # 圆角外露出的底色用配置的浅色，别写死纯白
        radius = int(card.size[0] * 0.04)
        mask = deps[1].new("L", card.size, 0)
        deps[2].Draw(mask).rounded_rectangle([0, 0, card.size[0] - 1, card.size[1] - 1], radius=radius, fill=255)
        rounded = deps[1].new("RGB", card.size, hex_rgb(cfg["light"], deps[1]))
        rounded.paste(card, (0, 0), mask)
        img = rounded

    out = Path(args.out) if args.out else Path.cwd() / "qrcode.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)

    if args.save_preset:
        store = read_store()
        # 预设里的 logo 记绝对路径：相对路径换个目录就找不到了
        if cfg.get("logo"):
            cfg["logo"] = str(Path(cfg["logo"]).expanduser().resolve())
        store["presets"][args.save_preset] = cfg
        if args.set_default:
            store["default"] = args.save_preset
        write_store(store)

    summary = {
        "ok": True,
        "output": str(out),
        "preset": preset_name,
        "size": list(img.size),
        "modules": modules,
        "boxSize": box,
        "errorCorrection": ec,
        "frame": cfg.get("frame"),
        "logo": bool(cfg.get("logo")),
        "contentPreview": args.content if len(args.content) <= 60 else args.content[:57] + "...",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2) if args.json else
          f"{out}  {img.size[0]}x{img.size[1]}px  EC={ec}  preset={preset_name}  frame={cfg.get('frame')}")
    return 0


def cmd_presets(args) -> int:
    store = read_store()
    if args.action == "list":
        for name in sorted(store["presets"]):
            mark = "*" if name == store["default"] else " "
            cfg = store["presets"][name]
            print(f"{mark} {name:<12} size={cfg.get('size')} dark={cfg.get('dark')} light={cfg.get('light')} "
                  f"frame={cfg.get('frame')} logo={'yes' if cfg.get('logo') else 'no'}")
        print(f"\n配置文件：{CONFIG_PATH}")
        return 0
    if args.action == "show":
        name = args.name or store["default"]
        if name not in store["presets"]:
            die(f"没有预设 {name}")
        print(json.dumps(store["presets"][name], ensure_ascii=False, indent=2))
        return 0
    if args.action == "delete":
        if not args.name or args.name == "default":
            die("不能删除 default 预设")
        store["presets"].pop(args.name, None)
        if store["default"] == args.name:
            store["default"] = "default"
        write_store(store)
        print(f"已删除预设 {args.name}")
        return 0
    if args.action == "default":
        if args.name not in store["presets"]:
            die(f"没有预设 {args.name}")
        store["default"] = args.name
        write_store(store)
        print(f"默认预设改为 {args.name}")
        return 0
    die(f"未知操作 {args.action}")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qr-studio", description="按偏好出二维码")
    sub = parser.add_subparsers(dest="cmd", required=True)

    make = sub.add_parser("make", help="生成二维码")
    make.add_argument("content", help="链接或文本")
    make.add_argument("-o", "--out", help="输出路径，默认 ./qrcode.png")
    make.add_argument("--preset", help="使用哪个预设")
    make.add_argument("--size", type=int, help="边长像素，默认 1024")
    make.add_argument("--dark", help="码点颜色，如 #111111")
    make.add_argument("--light", help="底色，如 #FFFFFF")
    make.add_argument("--logo", help="中心 logo 图片路径")
    make.add_argument("--logo-ratio", dest="logo_ratio", type=float, help="logo 占比，默认 0.22")
    make.add_argument("--frame", choices=["none", "card"], help="none 只出码本体，card 加海报框")
    make.add_argument("--label", help="海报框下方的标题")
    make.add_argument("--ec", choices=["L", "M", "Q", "H", "auto"], help="纠错等级，默认 auto")
    make.add_argument("--save-preset", dest="save_preset", help="把本次参数存成预设")
    make.add_argument("--set-default", dest="set_default", action="store_true", help="同时设为默认预设")
    make.add_argument("--json", action="store_true")
    make.set_defaults(func=cmd_make)

    presets = sub.add_parser("presets", help="管理预设")
    presets.add_argument("action", choices=["list", "show", "delete", "default"])
    presets.add_argument("name", nargs="?")
    presets.set_defaults(func=cmd_presets)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
