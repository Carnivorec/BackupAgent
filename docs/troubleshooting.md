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


