# 配置说明

## 全局 agent 配置

- `state_file`：状态文件路径
- `lock_dir`：任务锁目录
- `log_file`：JSON 日志文件路径
- `timezone`：调度时区
- `scheduler_max_workers`：APScheduler 线程池大小
- `manifest_include_entries`：是否额外生成 `<archive>.manifest.ndjson.zst` 文件级清单
- `shutdown_timeout_sec`：守护进程优雅退出等待上限（当前主要供部署参数统一）

## defaults

为所有任务提供默认压缩、保留和磁盘阈值配置。

## jobs

每个 `[[jobs]]` 至少包含：

- `name`
- `source`
- `destination`
- `schedule.interval_seconds` 或 `schedule.cron`

## 状态查询

`backup-agent status` 当前会输出每个 job 的：

- `last_run`
- `archive`
- `size`
- `duration`
- `last_status`

## 排除规则

- `file_globs`
- `dir_globs`
- `regexes`
- `path_prefixes`

匹配路径统一按相对 `source` 根的 POSIX 路径处理。

---

更新：2026-04-18 17:25
