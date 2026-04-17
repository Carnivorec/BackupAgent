# backup-agent

一个面向 Linux VPS 的本地目录备份守护进程：定时将目录打包为 `.tar.zst`，生成 manifest / sha256，并按保留策略清理旧备份。

## 特性

- TOML 配置驱动，多任务并行调度
- `tar + zstd` 流式打包，避免大文件全量落盘
- 排除规则支持 `glob / regex / prefix`
- 结构化 JSON 日志，同时输出文件与 systemd journal
- `systemd` 集成、热重载、状态查询、手动触发
- 预留 Storage / Notifier 扩展接口

## 快速开始

```bash
uv venv --python 3.11
uv pip install -e ".[dev]"
uv run backup-agent validate --config deploy/config.example.toml
uv run backup-agent run --config deploy/config.example.toml
```

## 常用命令

```bash
make format
make lint
make typecheck
make test
make all
```
