#!/usr/bin/env python3
"""skill-doctor：给 Agent Skill 做体检、修复、升版本。

只依赖标准库，因为体检工具自己不该成为新的依赖负担。
检查的是「别人能不能用起来」这件事：frontmatter 对不对、引用的文件在不在、
版本号和 CHANGELOG 有没有同步、正文有没有留下半成品。
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

KNOWN_KEYS = ["name", "description", "version", "license", "author", "allowed-tools", "metadata"]
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)([-+][0-9A-Za-z.-]+)?$")
PATH_RE = re.compile(r"(?:^|[\s`(（])((?:scripts|themes|assets|references|docs)/[A-Za-z0-9_./-]+)")
PLACEHOLDER_RE = re.compile(r"\b(TODO|FIXME|TBD|XXX)\b|待补充|待完善|占位符")
JUNK = {".DS_Store", "__pycache__", ".pytest_cache", "node_modules"}


@dataclass
class Issue:
    level: str  # error / warn / info
    code: str
    message: str


@dataclass
class Report:
    path: Path
    name: str = ""
    version: str = ""
    issues: list[Issue] = field(default_factory=list)
    fixes: list[str] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return sum(1 for i in self.issues if i.level == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for i in self.issues if i.level == "warn")


# ------------------------------------------------------------ frontmatter


def split_frontmatter(text: str) -> tuple[list[str] | None, str, int]:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None, text, 0
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return lines[1:idx], "\n".join(lines[idx + 1 :]), idx + 1
    return None, text, 0


def parse_frontmatter(raw: list[str]) -> dict:
    """够用的 YAML 子集：key: value、引号、以及 > / | 折叠块。"""
    data: dict[str, str] = {}
    i = 0
    while i < len(raw):
        line = raw[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            i += 1
            continue
        key, _, value = stripped.partition(":")
        key, value = key.strip(), value.strip()
        if value in {">", "|", ">-", "|-"}:
            folded = value.startswith(">")
            i += 1
            buf: list[str] = []
            while i < len(raw) and (raw[i].startswith((" ", "\t")) or not raw[i].strip()):
                buf.append(raw[i].strip())
                i += 1
            data[key] = (" ".join(b for b in buf if b) if folded else "\n".join(buf)).strip()
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        data[key] = value
        i += 1
    return data


def dump_frontmatter(data: dict) -> str:
    lines = ["---"]
    for key in [k for k in KNOWN_KEYS if k in data] + [k for k in data if k not in KNOWN_KEYS]:
        value = str(data[key]).replace("\n", " ").strip()
        needs_quote = any(ch in value for ch in ":#\"'") or value.strip() != value or value == ""
        lines.append(f'{key}: "{value}"' if needs_quote else f"{key}: {value}")
    lines.append("---")
    return "\n".join(lines)


# ---------------------------------------------------------------- 检查


def check_skill(skill_dir: Path) -> Report:
    report = Report(path=skill_dir)
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        report.issues.append(Issue("error", "E000", "缺少 SKILL.md"))
        return report

    text = skill_md.read_text("utf-8")
    raw, body, offset = split_frontmatter(text)

    if raw is None:
        if text.lstrip().startswith("---"):
            report.issues.append(Issue("error", "E002", "frontmatter 没有闭合的 ---"))
        else:
            report.issues.append(Issue("error", "E001", "缺少 YAML frontmatter（--- 开头）"))
        meta: dict = {}
    else:
        meta = parse_frontmatter(raw)

    name = meta.get("name", "")
    report.name = name
    report.version = meta.get("version", "")

    if not name:
        report.issues.append(Issue("error", "E003", "frontmatter 缺少 name"))
    elif name != skill_dir.name:
        report.issues.append(Issue("error", "E004", f"name「{name}」与目录名「{skill_dir.name}」不一致，安装后调用会找不到"))
    elif not NAME_RE.match(name):
        report.issues.append(Issue("error", "E005", f"name「{name}」不是 kebab-case（小写字母、数字、连字符）"))

    desc = meta.get("description", "")
    if not desc:
        report.issues.append(Issue("error", "E006", "frontmatter 缺少 description"))
    else:
        if len(desc) < 20:
            report.issues.append(Issue("warn", "W007", f"description 只有 {len(desc)} 字，太短，模型很难判断何时触发"))
        if len(desc) > 1024:
            report.issues.append(Issue("error", "E008", f"description {len(desc)} 字，超过 1024 上限"))
        if "<" in desc or ">" in desc:
            report.issues.append(Issue("error", "E009", "description 含尖括号，会被当成标签解析"))
        if not re.search(r"当|用于|使用|when|Use when", desc, re.I):
            report.issues.append(Issue("info", "I001", "description 建议写清触发场景（「当用户…时使用」）"))

    stripped_body = body.strip()
    if not stripped_body:
        report.issues.append(Issue("error", "E010", "SKILL.md 正文为空"))
    elif len(stripped_body) < 120:
        report.issues.append(Issue("warn", "W011", "正文过短，缺少用法或验收说明"))

    lines = text.split("\n")
    if len(lines) > 500:
        report.issues.append(Issue("warn", "W006", f"SKILL.md {len(lines)} 行，超过 500 行会挤占上下文预算"))

    # 引用的文件必须真实存在，否则模型照着文档跑一定报错
    for match in PATH_RE.finditer(body):
        rel = match.group(1).rstrip(".,;）)】]")
        if not (skill_dir / rel).exists():
            report.issues.append(Issue("warn", "W001", f"正文引用 {rel}，但文件不存在"))

    # 只查散文里的残留标记：代码块和表格里出现的 TODO 往往是文档本身在讲这个话题
    in_fence = False
    for idx, line in enumerate(stripped_body.split("\n"), start=offset + 1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or line.lstrip().startswith("|"):
            continue
        if PLACEHOLDER_RE.search(line):
            report.issues.append(Issue("warn", "W002", f"第 {idx} 行残留占位标记：{line.strip()[:40]}"))
            break

    if "/Users/" in body or "/home/" in body:
        report.issues.append(Issue("warn", "W009", "正文出现写死的本地绝对路径"))

    if report.version:
        if not SEMVER_RE.match(report.version):
            report.issues.append(Issue("error", "E013", f"version「{report.version}」不是 semver"))
        if not (skill_dir / "CHANGELOG.md").exists():
            report.issues.append(Issue("warn", "W004", "有 version 但没有 CHANGELOG.md"))
    else:
        report.issues.append(Issue("warn", "W003", "frontmatter 缺 version，难以追踪改动"))

    for key in meta:
        if key not in KNOWN_KEYS:
            report.issues.append(Issue("info", "I002", f"未知 frontmatter 字段 {key}"))

    # 脚本语法检查：能过 ast.parse 才算能被调用
    scripts = skill_dir / "scripts"
    if scripts.is_dir():
        for py in sorted(scripts.rglob("*.py")):
            try:
                ast.parse(py.read_text("utf-8"))
            except SyntaxError as exc:
                report.issues.append(Issue("error", "E012", f"{py.relative_to(skill_dir)} 语法错误：{exc.msg}（第 {exc.lineno} 行）"))

    for junk in JUNK:
        if (skill_dir / junk).exists():
            report.issues.append(Issue("warn", "W008", f"目录里有 {junk}，提交前清掉"))

    return report


# ---------------------------------------------------------------- 修复


def fix_skill(skill_dir: Path, report: Report) -> None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return
    text = skill_md.read_text("utf-8")
    raw, body, _ = split_frontmatter(text)
    meta = parse_frontmatter(raw or [])

    changed = False
    if not meta.get("name"):
        meta["name"] = skill_dir.name
        report.fixes.append("补上 name")
        changed = True
    elif meta["name"] != skill_dir.name:
        meta["name"] = skill_dir.name
        report.fixes.append(f"name 改为目录名 {skill_dir.name}")
        changed = True

    desc = re.sub(r"\s+", " ", meta.get("description", "")).strip()
    if desc != meta.get("description", ""):
        meta["description"] = desc
        report.fixes.append("压平 description 换行")
        changed = True

    if not meta.get("version"):
        meta["version"] = "0.1.0"
        report.fixes.append("补上 version 0.1.0")
        changed = True

    clean_body = re.sub(r"[ \t]+\n", "\n", body)
    clean_body = re.sub(r"\n{4,}", "\n\n\n", clean_body)
    if clean_body != body:
        changed = True
        report.fixes.append("清理行尾空格与多余空行")

    if changed:
        skill_md.write_text(dump_frontmatter(meta) + "\n" + clean_body, "utf-8")

    changelog = skill_dir / "CHANGELOG.md"
    if meta.get("version") and not changelog.exists():
        changelog.write_text(
            "# 更新记录\n\n格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 SemVer。\n\n"
            f"## [{meta['version']}] - {dt.date.today().isoformat()}\n\n- 首次发布。\n",
            "utf-8",
        )
        report.fixes.append("创建 CHANGELOG.md")

    for issue in list(report.issues):
        if issue.code in {"E001", "E002", "E003", "E004", "E006", "W003", "W004", "W007"}:
            report.issues.remove(issue)


def bump_skill(skill_dir: Path, part: str, note: str) -> str:
    skill_md = skill_dir / "SKILL.md"
    text = skill_md.read_text("utf-8")
    raw, body, _ = split_frontmatter(text)
    if raw is None:
        raise SystemExit("skill-doctor: 没有 frontmatter，先跑 --fix")
    meta = parse_frontmatter(raw)
    current = meta.get("version", "0.0.0")
    match = SEMVER_RE.match(current)
    if not match:
        raise SystemExit(f"skill-doctor: 当前版本 {current} 不是 semver")
    major, minor, patch = (int(match.group(i)) for i in range(1, 4))
    if part == "major":
        major, minor, patch = major + 1, 0, 0
    elif part == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    new_version = f"{major}.{minor}.{patch}"
    meta["version"] = new_version
    skill_md.write_text(dump_frontmatter(meta) + "\n" + body, "utf-8")

    changelog = skill_dir / "CHANGELOG.md"
    today = dt.date.today().isoformat()
    entry = f"## [{new_version}] - {today}\n\n- {note or '维护性更新。'}\n"
    if changelog.exists():
        existing = changelog.read_text("utf-8")
        marker = re.search(r"^## \[", existing, re.M)
        if marker:
            changelog.write_text(existing[: marker.start()] + entry + "\n" + existing[marker.start() :], "utf-8")
        else:
            changelog.write_text(existing.rstrip() + "\n\n" + entry, "utf-8")
    else:
        changelog.write_text("# 更新记录\n\n" + entry, "utf-8")
    return new_version


# ---------------------------------------------------------------- 入口


def discover(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser()
        if (path / "SKILL.md").exists():
            found.append(path)
        elif path.is_dir():
            found.extend(sorted(p.parent for p in path.rglob("SKILL.md") if ".venv" not in p.parts))
        else:
            print(f"skill-doctor: 跳过不存在的路径 {path}", file=sys.stderr)
    unique: list[Path] = []
    for path in found:
        if path.resolve() not in [p.resolve() for p in unique]:
            unique.append(path)
    return unique


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="skill-doctor", description="Agent Skill 体检与修复")
    parser.add_argument("paths", nargs="*", default=["."], help="Skill 目录，默认当前目录递归查找")
    parser.add_argument("--fix", action="store_true", help="自动修复能修的问题")
    parser.add_argument("--bump", choices=["major", "minor", "patch"], help="升版本号并追加 CHANGELOG")
    parser.add_argument("--note", default="", help="配合 --bump 写一条变更说明")
    parser.add_argument("--strict", action="store_true", help="把 warn 也当失败")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args(argv)

    skills = discover(args.paths or ["."])
    if not skills:
        print("skill-doctor: 没有找到含 SKILL.md 的目录", file=sys.stderr)
        return 2

    reports: list[Report] = []
    bumped: dict[str, str] = {}
    for skill_dir in skills:
        report = check_skill(skill_dir)
        if args.fix:
            fix_skill(skill_dir, report)
        if args.bump:
            bumped[str(skill_dir)] = bump_skill(skill_dir, args.bump, args.note)
            report = check_skill(skill_dir)
        reports.append(report)

    total_errors = sum(r.errors for r in reports)
    total_warns = sum(r.warnings for r in reports)

    if args.json:
        payload = {
            "ok": total_errors == 0 and not (args.strict and total_warns),
            "summary": {"skills": len(reports), "errors": total_errors, "warnings": total_warns},
            "bumped": bumped,
            "skills": [
                {
                    "path": str(r.path),
                    "name": r.name,
                    "version": r.version,
                    "errors": r.errors,
                    "warnings": r.warnings,
                    "fixes": r.fixes,
                    "issues": [{"level": i.level, "code": i.code, "message": i.message} for i in r.issues],
                }
                for r in reports
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        label = {"error": "错误", "warn": "建议", "info": "提示"}
        for report in reports:
            head = f"{report.path}"
            if report.version:
                head += f"  v{report.version}"
            status = "通过" if not report.errors and not report.warnings else f"{report.errors} 错误 / {report.warnings} 建议"
            print(f"\n{head}  —  {status}")
            for issue in report.issues:
                print(f"  [{label[issue.level]}] {issue.code}  {issue.message}")
            for fix in report.fixes:
                print(f"  [已修] {fix}")
        print(f"\n{len(reports)} 个 Skill，{total_errors} 个错误，{total_warns} 条建议")
        if bumped:
            for path, version in bumped.items():
                print(f"升版本：{path} → v{version}")

    if total_errors or (args.strict and total_warns):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
