#!/usr/bin/env python3
"""凭据管家：账本记元数据，密钥进 Keychain。

一条硬规则：密钥永远不进账本、不进 git、不进聊天记录。
账本（ledger.json）里只有指纹和哈希；真正的值交给系统钥匙串（macOS）保管；
没有钥匙串的环境退化为同目录的 secrets.json（0600 文件），并在每次输出时明确告警。
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

VAULT = Path(os.environ.get("KEYRING_HOME", Path.home() / ".royi-keys"))
LEDGER = VAULT / "ledger.json"
SECRETS = VAULT / "secrets.json"  # 文件模式专用：密钥值只放这里，绝不进 ledger.json
SERVICE = "royi-keys"
ENVS = ("dev", "staging", "prod")


def die(msg: str) -> NoReturn:
    print(f"keyring-ledger: {msg}", file=sys.stderr)
    raise SystemExit(1)


def today() -> dt.date:
    return dt.date.today()


def parse_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        die(f"日期格式要 YYYY-MM-DD：{value}")
    return None


# ------------------------------------------------------------ 存储层


def keychain_available() -> bool:
    if os.environ.get("KEYRING_STORE") == "file":
        return False  # 测试或 CI 里强制走文件后端
    return sys.platform == "darwin" and shutil.which("security") is not None


def keychain_set(entry_id: str, secret: str) -> None:
    # 密钥不走命令行参数：-w 会把值留在 security 进程的 argv 里，ps 能看到。
    # 不给 -w 时 security 从 stdin 读密码，这里用 input 传进去。
    subprocess.run(
        ["security", "add-generic-password", "-a", entry_id, "-s", SERVICE, "-U"],
        input=secret,
        text=True,
        check=True,
        capture_output=True,
    )


def keychain_get(entry_id: str) -> str | None:
    result = subprocess.run(
        ["security", "find-generic-password", "-a", entry_id, "-s", SERVICE, "-w"],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def keychain_delete(entry_id: str) -> None:
    subprocess.run(
        ["security", "delete-generic-password", "-a", entry_id, "-s", SERVICE],
        capture_output=True,
    )


def load_ledger() -> dict:
    if not LEDGER.exists():
        return {"version": 1, "entries": []}
    try:
        data = json.loads(LEDGER.read_text("utf-8"))
    except json.JSONDecodeError as exc:
        die(f"账本损坏（{LEDGER}）：{exc}")
    if not isinstance(data, dict):
        return {"version": 1, "entries": []}
    migrate_legacy_secrets(data)  # 0.1.0 残留的明文搬出账本
    return data


def save_ledger(data: dict) -> None:
    VAULT.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    tmp.chmod(0o600)
    tmp.replace(LEDGER)


def load_secrets() -> dict:
    """文件模式的密钥值表：{entry_id: secret}，与账本分开存放。"""
    if not SECRETS.exists():
        return {}
    try:
        data = json.loads(SECRETS.read_text("utf-8"))
    except json.JSONDecodeError as exc:
        die(f"密钥文件损坏（{SECRETS}）：{exc}")
    return data if isinstance(data, dict) else {}


def save_secrets(data: dict) -> None:
    VAULT.mkdir(parents=True, exist_ok=True)
    tmp = SECRETS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    tmp.chmod(0o600)
    tmp.replace(SECRETS)


def get_secret(entry: dict) -> str | None:
    """按条目的 store 取值：钥匙串走 security，文件模式读 secrets.json。"""
    if entry.get("store") == "keychain":
        return keychain_get(entry["id"])
    return load_secrets().get(entry["id"])


def put_secret(entry_id: str, secret: str) -> None:
    secrets = load_secrets()
    secrets[entry_id] = secret
    save_secrets(secrets)


def drop_secret(entry_id: str) -> None:
    secrets = load_secrets()
    if entry_id in secrets:
        del secrets[entry_id]
        save_secrets(secrets)


def migrate_legacy_secrets(data: dict) -> bool:
    """0.1.0 的文件模式把明文写进了 ledger.json 的 entry.secret。
    读到就搬到 secrets.json 并从账本里清掉，之后账本不再含明文。"""
    moved = False
    secrets = None
    for entry in data.get("entries", []):
        if "secret" in entry:
            if secrets is None:
                secrets = load_secrets()
            secrets[entry["id"]] = entry.pop("secret")
            moved = True
    if moved:
        save_secrets(secrets or {})
        save_ledger(data)
    return moved


def find(data: dict, entry_id: str) -> dict:
    for entry in data["entries"]:
        if entry["id"] == entry_id:
            return entry
    die(f"账本里没有 {entry_id}，用 list 看看有哪些")
    return {}


def fingerprint(secret: str) -> str:
    if len(secret) <= 8:
        return "…" + secret[-2:]
    return f"{secret[:3]}…{secret[-4:]}"


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:12]


def read_secret(args) -> str:
    if getattr(args, "secret_stdin", False):
        secret = sys.stdin.readline().strip()
        if not secret:
            die("从标准输入没读到内容")
        return secret
    if sys.stdin.isatty():
        secret = getpass.getpass("粘贴密钥（输入不回显）：").strip()
        if not secret:
            die("空密钥，已取消")
        return secret
    secret = sys.stdin.readline().strip()
    if not secret:
        die("没读到密钥，用 --secret-stdin 或交互式输入")
    return secret


# ------------------------------------------------------------ 命令


def cmd_add(args) -> int:
    data = load_ledger()
    if any(entry["id"] == args.id for entry in data["entries"]):
        die(f"{args.id} 已存在，换 id 或用 rotate 更新")
    if args.env not in ENVS:
        die(f"--env 只能是 {', '.join(ENVS)}")
    secret = read_secret(args)
    rotate_days = args.rotate_days
    expires = parse_date(args.expires) or (today() + dt.timedelta(days=rotate_days))

    entry = {
        "id": args.id,
        "platform": args.platform,
        "label": args.label or "",
        "env": args.env,
        "alias": args.alias,
        "created": today().isoformat(),
        "rotated": today().isoformat(),
        "rotateDays": rotate_days,
        "expires": expires.isoformat(),
        "fingerprint": fingerprint(secret),
        "hash": digest(secret),
        "store": "keychain" if keychain_available() else "file",
    }

    if keychain_available():
        keychain_set(args.id, secret)
    else:
        put_secret(args.id, secret)  # 值进 secrets.json，账本只留指纹与哈希
        print("keyring-ledger: 警告 未使用系统钥匙串，密钥存在 0600 文件里，请自行加密磁盘", file=sys.stderr)

    data["entries"].append(entry)
    save_ledger(data)
    print(f"已加入 {args.id}（{args.env} / {args.alias}），指纹 {entry['fingerprint']}，到期 {entry['expires']}")
    return 0


def _days_left(entry: dict) -> int | None:
    expires = parse_date(entry.get("expires"))
    return (expires - today()).days if expires else None


def cmd_list(args) -> int:
    data = load_ledger()
    entries = [e for e in data["entries"] if not args.env or e["env"] == args.env]
    if not entries:
        print("账本是空的，先 add 一条")
        return 0
    entries.sort(key=lambda e: (ENVS.index(e["env"]) if e["env"] in ENVS else 9, e["id"]))

    if args.json:
        safe = [{k: v for k, v in e.items() if k not in {"secret", "hash"}} for e in entries]
        print(json.dumps(safe, ensure_ascii=False, indent=2))
        return 0

    print(f"{'ID':<18}{'环境':<9}{'平台':<12}{'变量名':<22}{'指纹':<16}{'状态'}")
    for entry in entries:
        left = _days_left(entry)
        if left is None:
            status = "无到期"
        elif left < 0:
            status = f"已过期 {-left} 天"
        elif left <= 14:
            status = f"⚠ {left} 天后到期"
        else:
            status = f"{left} 天"
        print(
            f"{entry['id']:<18}{entry['env']:<9}{entry['platform']:<12}"
            f"{entry['alias']:<22}{entry['fingerprint']:<16}{status}"
        )
    print(f"\n账本：{LEDGER}（{len(entries)} 条）")
    return 0


def cmd_use(args) -> int:
    data = load_ledger()
    entry = find(data, args.id)
    entry["active"] = True
    for other in data["entries"]:
        if other is not entry and other["env"] == entry["env"]:
            other["active"] = False
    save_ledger(data)
    print(f"{entry['env']} 环境的生效 Key 切到 {args.id}（{entry['fingerprint']}）")
    return 0


def cmd_rotate(args) -> int:
    data = load_ledger()
    entry = find(data, args.id)
    secret = read_secret(args)
    if digest(secret) == entry.get("hash"):
        die("新密钥和旧的一样，没有更新")
    if entry.get("store") == "keychain":
        keychain_set(args.id, secret)
    else:
        put_secret(args.id, secret)
    rotate_days = args.rotate_days or entry.get("rotateDays", 90)
    entry.update(
        {
            "hash": digest(secret),
            "fingerprint": fingerprint(secret),
            "rotated": today().isoformat(),
            "rotateDays": rotate_days,
            "expires": (today() + dt.timedelta(days=rotate_days)).isoformat(),
        }
    )
    save_ledger(data)
    print(f"已轮换 {args.id}，新指纹 {entry['fingerprint']}，下次到期 {entry['expires']}")
    return 0


def cmd_check(args) -> int:
    data = load_ledger()
    problems: list[tuple[str, str]] = []
    hashes: dict[str, list[str]] = {}

    for entry in data["entries"]:
        left = _days_left(entry)
        if left is None:
            problems.append((entry["id"], "没有到期日，无法提醒轮换"))
        elif left < 0:
            problems.append((entry["id"], f"已过期 {-left} 天，必须立刻轮换"))
        elif left <= args.days:
            problems.append((entry["id"], f"{left} 天后到期"))
        if not entry.get("alias"):
            problems.append((entry["id"], "缺变量名（alias），导出 .env 时会被跳过"))
        hashes.setdefault(entry.get("hash", ""), []).append(entry["id"])

    for hash_value, ids in hashes.items():
        if hash_value and len(ids) > 1:
            problems.append((ids[0], f"与 {', '.join(ids[1:])} 是同一个密钥，跨环境复用要拆开"))

    for env in ENVS:
        actives = [e for e in data["entries"] if e["env"] == env and e.get("active")]
        if len(actives) > 1:
            problems.append((env, f"{env} 环境有 {len(actives)} 个生效 Key，用 use 指定一个"))

    if args.json:
        print(json.dumps({"ok": not problems, "problems": [{"id": i, "message": m} for i, m in problems]}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1

    if not problems:
        print(f"检查通过：{len(data['entries'])} 条记录，{args.days} 天内没有到期项")
        return 0
    for entry_id, message in problems:
        print(f"  {entry_id:<18}{message}")
    print(f"\n{len(problems)} 项待处理")
    return 1


def cmd_env(args) -> int:
    data = load_ledger()
    entries = [
        e for e in data["entries"] if e["env"] == args.env and e.get("alias") and (e.get("active") or args.all)
    ]
    if not entries:
        die(f"{args.env} 环境没有生效的 Key，先用 use 指定")

    pairs: dict[str, str] = {}
    for entry in entries:
        secret = get_secret(entry)
        if not secret:
            die(f"{entry['id']} 取不到密钥值，可能在钥匙串里被删了")
        pairs[entry["alias"]] = secret

    if args.format == "json":
        payload = json.dumps(pairs, ensure_ascii=False, indent=2)
    else:
        payload = "\n".join(f"{key}={value}" for key, value in sorted(pairs.items())) + "\n"

    if args.out:
        target = Path(args.out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, "utf-8")
        target.chmod(0o600)
        print(f"已写入 {target}（{len(pairs)} 个变量，权限 0600）")
        return 0
    if not args.stdout:
        die("拒绝把密钥打到终端：用 --out .env 落盘，或确认要打印时加 --stdout")
    print(payload)
    return 0


def cmd_show(args) -> int:
    data = load_ledger()
    entry = find(data, args.id)
    visible = {k: v for k, v in entry.items() if k != "secret"}
    print(json.dumps(visible, ensure_ascii=False, indent=2))
    if args.reveal:
        secret = get_secret(entry)
        print(f"\n密钥：{secret or '(取不到)'}")
    print("\n提示：默认只显示指纹，--reveal 才会打印完整值，别在录屏或共享终端里用。")
    return 0


def cmd_remove(args) -> int:
    data = load_ledger()
    entry = find(data, args.id)
    if not args.yes:
        die("删除前请加 --yes 明确确认")
    data["entries"] = [e for e in data["entries"] if e["id"] != args.id]
    if entry.get("store") == "keychain":
        keychain_delete(args.id)
    else:
        drop_secret(args.id)
    save_ledger(data)
    print(f"已删除 {args.id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="keyring-ledger", description="密钥账本：元数据本地、密钥进钥匙串")
    sub = parser.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("add", help="新增一条密钥")
    add.add_argument("--id", required=True, help="唯一标识，如 openai-prod")
    add.add_argument("--platform", required=True, help="平台名，如 openai / stripe")
    add.add_argument("--alias", required=True, help="环境变量名，如 OPENAI_API_KEY")
    add.add_argument("--env", default="prod", choices=ENVS)
    add.add_argument("--label", help="备注，如「主账号」")
    add.add_argument("--rotate-days", type=int, default=90, dest="rotate_days")
    add.add_argument("--expires", help="到期日 YYYY-MM-DD，默认按 rotate-days 推算")
    add.add_argument("--secret-stdin", action="store_true", dest="secret_stdin")
    add.set_defaults(func=cmd_add)

    listing = sub.add_parser("list", help="列出账本（只显示指纹）")
    listing.add_argument("--env", choices=ENVS)
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    use = sub.add_parser("use", help="指定某环境生效的 Key")
    use.add_argument("id")
    use.set_defaults(func=cmd_use)

    rotate = sub.add_parser("rotate", help="轮换密钥")
    rotate.add_argument("id")
    rotate.add_argument("--rotate-days", type=int, dest="rotate_days")
    rotate.add_argument("--secret-stdin", action="store_true", dest="secret_stdin")
    rotate.set_defaults(func=cmd_rotate)

    check = sub.add_parser("check", help="检查到期、复用与生效项")
    check.add_argument("--days", type=int, default=30, help="多少天内到期算风险，默认 30")
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=cmd_check)

    env = sub.add_parser("env", help="导出某环境的密钥")
    env.add_argument("env", choices=ENVS)
    env.add_argument("--format", choices=["dotenv", "json"], default="dotenv")
    env.add_argument("--out", help="写入文件（推荐），权限自动 0600")
    env.add_argument("--stdout", action="store_true", help="确认要打印到终端")
    env.add_argument("--all", action="store_true", help="导出该环境全部 Key，而不只是生效的那个")
    env.set_defaults(func=cmd_env)

    show = sub.add_parser("show", help="查看单条详情")
    show.add_argument("id")
    show.add_argument("--reveal", action="store_true", help="打印完整密钥")
    show.set_defaults(func=cmd_show)

    remove = sub.add_parser("remove", help="删除一条")
    remove.add_argument("id")
    remove.add_argument("--yes", action="store_true")
    remove.set_defaults(func=cmd_remove)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
