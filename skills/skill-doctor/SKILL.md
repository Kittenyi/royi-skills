---
name: skill-doctor
description: 一键体检并修复 Agent Skill：校验 frontmatter、名字与目录是否一致、描述长度、引用的脚本是否存在、脚本语法、版本号与 CHANGELOG 是否同步，并支持自动修复与 semver 升版本。当用户说「检查这个 skill」「skill 为什么不触发」「给 skill 升版本」「规范化 SKILL.md」时使用。
version: 0.1.1
---

# Skill 体检

Skill 不生效，九成不是模型笨，而是 frontmatter 写错了、引用的脚本不在、描述太短让模型判断不出什么时候该用。这个工具把这些隐性问题变成一份可读的报告。

## 什么时候用

- 新写的 Skill 装上去不触发，想定位原因
- 一批 Skill 要进仓库，先统一规范
- 改完内容要升版本、补 CHANGELOG，不想手动算 semver
- Code Review 时给对方一份体检报告，而不是凭感觉提意见

## 依赖

无。只用 Python 标准库。

## 用法

```bash
python3 scripts/doctor.py skills/                 # 递归体检
python3 scripts/doctor.py skills/my-skill          # 单个
python3 scripts/doctor.py skills/ --fix            # 能修的自动修
python3 scripts/doctor.py skills/ --bump patch --note "修掉引用错字"
python3 scripts/doctor.py skills/ --json           # 给 CI / 上层脚本消费
python3 scripts/doctor.py skills/ --strict         # 建议也算失败，适合放进 CI
```

## 检查项

| 代码 | 级别 | 含义 |
| --- | --- | --- |
| E000 | 错误 | 目录里没有 SKILL.md |
| E001 / E002 | 错误 | 缺 frontmatter / 没有闭合 |
| E003–E005 | 错误 | name 缺失、与目录名不一致、不是 kebab-case |
| E006 | 错误 | description 缺失 |
| E008 / E009 | 错误 | description 超过 1024 字、含尖括号 |
| E010 | 错误 | SKILL.md 正文为空 |
| E012 | 错误 | `scripts/` 里的 Python 有语法错误 |
| E013 | 错误 | version 不是 semver |
| I001 | 提示 | description 没写清触发场景（「当用户…时使用」） |
| I002 | 提示 | frontmatter 里有未知字段 |
| W001 | 建议 | 正文引用了不存在的文件 |
| W002 | 建议 | 残留 TODO / 待补充 |
| W003 | 建议 | frontmatter 缺 version |
| W004 | 建议 | 有 version 但没有 CHANGELOG.md |
| W006 | 建议 | SKILL.md 超过 500 行，挤占上下文 |
| W007 | 建议 | description 太短，模型难判断触发时机 |
| W008 | 建议 | 目录里有杂文件（__pycache__、.DS_Store 等），提交前清掉 |
| W009 | 建议 | 写死了本地绝对路径 |
| W011 | 建议 | 正文过短，缺少用法或验收说明 |

## 自动修复范围

`--fix` 只做无歧义的改动：把 name 对齐目录名、压平 description 换行、补 version 0.1.0、创建 CHANGELOG、清行尾空格、删多余空行。**不会**替你编 description，也不会删内容。

## 交付前检查

1. `--fix` 之后再跑一次，确认「通过」；
2. 描述里必须写清触发场景，否则装上去也不会被调用；
3. 升版本后看 CHANGELOG 的日期和条目是否对得上；
4. 进 CI 用 `--strict`，本地开发别用，噪声太大。

## 实现要点

- 自己写 YAML 子集解析（支持 `>` / `|` 折叠块），不为一个检查工具引入 PyYAML；
- 引用路径用正则抽取后逐个 `exists()`，比人眼可靠；
- 脚本用 `ast.parse` 检查语法，不执行代码，体检过程零副作用。
