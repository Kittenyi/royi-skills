# 更新记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 SemVer。

## [0.1.1] - 2026-12-04

- 文件模式的密钥值改存同目录 secrets.json（0600），账本 ledger.json 只留指纹与哈希，不再含明文；旧账本里残留的 entry.secret 首次读取时自动迁移；写 macOS 钥匙串改 stdin 传密钥，不再经 -w 命令行参数（ps 可见）。

## [0.1.0] - 2026-12-04

- 首次发布。
