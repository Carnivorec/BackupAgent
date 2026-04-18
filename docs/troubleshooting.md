# 故障排查

## `validate` 失败

先执行：

```bash
uv run backup-agent validate --config /etc/backup-agent/config.toml
```

重点检查：

- 路径是否为绝对路径
- `source` 是否存在且可读
- `destination` 是否可写
- 排除规则 regex / glob 是否合法

## 任务持续失败

查看：

```bash
journalctl -u backup-agent -f
backup-agent status -c /etc/backup-agent/config.toml
```

常见原因：

- 目标磁盘空间不足
- `backup` 用户没有读取 `source` 的权限
- source 或 destination 挂载点暂时不可用

## 残留 `.part`

启动前预检会把历史 `.part` 文件移动到目标目录下的 `.delete/`，便于排查上次中断原因。

## GitHub Actions CI 中 `uv run` 找不到 `ruff` / `mypy`

- 更新时间：2026-04-18 12:15 +08:00
- 摘要：CI 工作流已改为对 `uv run` 显式传入 `--extra dev`，并设置 `fail-fast: false`，避免 dev 工具未被同步到运行环境时出现 `program not found`，同时避免矩阵中一条分支失败后其余分支被提前取消。

排查要点：

- `ruff`、`mypy`、`pytest` 位于 `pyproject.toml` 的 `dev` extra 中。
- 在全新环境里直接执行 `uv run ruff ...` 时，`uv` 不会默认带上 `dev` extra，可能重建环境后找不到命令。
- 如果日志先出现 `Success: no issues found ...`，随后又显示 `The operation was cancelled.`，通常是矩阵任务被 GitHub Actions 的 fail-fast 机制提前取消，而不是 `mypy` 本身失败。