---
name: keyring-ledger
description: 用平台、账号与 Key 三层账本管理密钥：元数据留本地、密钥值进系统钥匙串、列表全程脱敏，支持轮换到期提醒、每环境只留一个生效 Key、按环境导出 .env。当用户说「管理 API Key」「哪个 key 快过期了」「把 prod 的密钥导出来」「轮换密钥」时使用。
version: 0.1.1
---

# 凭据管家

散落在 `.env`、备忘录和聊天记录里的 Key，迟早会以两种方式出事：泄露，或者过期了没人知道。这里只做一件事——把「哪个 Key、用于什么环境、什么时候该换」管清楚，而密钥本身不落在文本文件里。

## 什么时候用

- 手上十几个平台的 Key，记不清哪个是 prod、哪个已经废了
- 换机器、交接项目，需要一份「有哪些凭据」的清单而不泄露值
- 定期轮换，需要到期提醒
- 给 CI 或本地开发导出某一环境的 `.env`

## 安全边界（先看这段）

1. 密钥只从 stdin 或交互式输入读取，**不接受写在命令行参数里**（`ps` 会看到）；写钥匙串时同样不走 `-w` 参数，密钥经 stdin 传给 `security`；
2. 账本 JSON 只存指纹（`sk-…cdef`）和哈希前缀，不存明文；文件模式的值存在同目录的 `secrets.json`（0600），不进账本；
3. 默认用 macOS 钥匙串（`security`）存值，其他环境退化为 0600 文件并明确告警；
4. `env` 命令拒绝往终端打印，只能落盘（0600）或显式加 `--stdout`；
5. 不要把账本目录提交进 git。

## 依赖

无。Python 标准库 + 系统 `security` 命令（macOS 自带）。

## 用法

```bash
# 新增：密钥从标准输入读，避免留在 shell history 里
printf '%s\n' "$OPENAI_KEY" | python3 scripts/ledger.py add \
  --id openai-prod --platform openai --alias OPENAI_API_KEY --env prod --label 主账号

# 或者交互式粘贴（不回显）
python3 scripts/ledger.py add --id stripe-prod --platform stripe --alias STRIPE_SECRET --env prod

python3 scripts/ledger.py list                 # 只显示指纹与剩余天数
python3 scripts/ledger.py use openai-prod      # 指定 prod 环境生效的 Key
python3 scripts/ledger.py check --days 30      # 到期、跨环境复用、生效项冲突
python3 scripts/ledger.py env prod --out .env  # 落盘，权限自动 0600
python3 scripts/ledger.py rotate openai-prod   # 轮换并重置到期日
python3 scripts/ledger.py show openai-prod     # 元数据；加 --reveal 才显示完整值
```

账本默认在 `~/.royi-keys/ledger.json`，可用 `KEYRING_HOME` 改位置；测试时用 `KEYRING_STORE=file` 强制文件后端。

## 命令

| 命令 | 作用 |
| --- | --- |
| `add` | 新增一条：平台、环境、变量名、轮换周期 |
| `list` | 列表，含剩余天数与到期告警 |
| `use` | 同环境内只保留一个生效 Key |
| `rotate` | 换值 + 重置 `rotated` / `expires` |
| `check` | 过期、即将到期、跨环境复用、生效项冲突 |
| `env` | 按环境导出 dotenv / json |
| `show` | 单条详情，脱敏；`--reveal` 才看值 |
| `remove` | 删除元数据与钥匙串条目（需 `--yes`） |

## 检查清单

1. `check` 里出现「跨环境复用」必须拆开，测试 Key 打到生产是真实事故；
2. 到期日不是装饰，`check --days 30` 应该进每周例行；
3. 导出 `.env` 后确认 `0600`，且 `.gitignore` 里有它；
4. 交接时给对方 `list` 的输出，不要给账本文件本身。

## 实现要点

- 值存 Keychain（`security add-generic-password -U`），账本只留指针；
- 用 `sha256` 前 12 位做去重，能发现「同一把 Key 贴了两个环境」；
- 导出走临时文件 + `chmod 600` + 原子替换，避免半截文件被读到；
- 所有写操作先写 `.tmp` 再 `replace`，中途崩溃不会毁账本。
