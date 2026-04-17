# 配置说明

## 全局 agent 配置

- `state_file`：状态文件路径
- `lock_dir`：任务锁目录
- `log_file`：JSON 日志文件路径
- `timezone`：调度时区
- `scheduler_max_workers`：APScheduler 线程池大小

## defaults

为所有任务提供默认压缩、保留和磁盘阈值配置。

## jobs

每个 `[[jobs]]` 至少包含：

- `name`
- `source`
- `destination`
- `schedule.interval_seconds` 或 `schedule.cron`

## 排除规则

- `file_globs`
- `dir_globs`
- `regexes`
- `path_prefixes`

匹配路径统一按相对 `source` 根的 POSIX 路径处理。
