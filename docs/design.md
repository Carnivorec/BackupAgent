# backup-agent 设计计划书

| 项 | 值 |
|---|---|
| 项目代号 | `backup-agent` |
| 目标平台 | Linux (Debian 11/12) VPS |
| 语言 | Python 3.11+ |
| 包管理 | `uv` |
| 文档日期 | 2026-04-17 |
| 文档版本 | v1.0 |
| 文件编码 | 全部源码 / 配置 / 文档 UTF-8 无 BOM |
| 换行 | 全部文件 LF (`\n`) |

---

## 0. 实施进度

- [x] 1. 初始化项目骨架、版本控制工作区、`uv` 虚拟环境与基础工具链
- [x] 2. 按 TDD 实现配置加载、排除规则、遍历/manifest/存储/状态等基础模块
- [x] 3. 按 TDD 实现备份引擎、保留清理、任务运行器、调度器、CLI 与守护进程主流程
- [x] 4. 补齐集成测试、部署脚本、systemd unit、示例配置、运行脚本与 Makefile 收尾
- [x] 5. 执行格式化、静态检查、测试验证并完成最终交付

## 0.1 实施日志

- 2026-04-17 00:05: 已初始化 git 仓库、隔离 worktree、项目骨架、`pyproject.toml`、基础目录结构与 `uv` 虚拟环境。
- 2026-04-17 00:18: 已完成配置模型/加载器、排除规则核心与目录遍历器的 TDD 首轮实现，并通过对应单元测试。
- 2026-04-17 00:29: 已补齐本地存储、manifest / sha256、状态存储与文件锁基础实现，并通过相应单元测试。
- 2026-04-17 00:48: 已完成备份打包主流程、保留清理、任务运行器、调度器、CLI 与守护进程主入口，并通过对应单元/集成测试。
- 2026-04-17 00:58: 已补齐 systemd / 安装脚本 / 示例配置 / CI / 运行脚本 / 额外恢复与磁盘阈值集成测试，并生成 `uv.lock`。
- 2026-04-17 01:12: 已完成最终收尾，`ruff format --check`、`ruff check`、`mypy --strict` 与 `pytest` 全部通过（36/36）。
- 2026-04-18 17:25: 已完成设计文档对照审计，修复共享目标目录下 retention 误删、SIGHUP 重载沿用旧配置、归档阶段单文件读取失败放大为整任务失败、状态输出信息不足、`manifest_include_entries` 未落地与日志事件未结构化等问题，并补充对应回归测试。

## 1. 背景与目标

在一台长期运行的 Debian VPS 上，周期性地把若干个本地目录压缩打包到本地备份目录，并按保留策略自动清理过期备份。

需满足：

- **稳定性**：单次任务失败不影响其他任务；进程崩溃后由 systemd 自动恢复。
- **鲁棒性**：对大文件、极多小文件、错误文件名（非 UTF-8 编码）、坏文件（不可读/权限拒）、软链接循环、磁盘爆满、意外中断等各种边界情形有明确应对策略。
- **可观测性**：结构化日志、systemd journal 双通道；可随时查询"上次备份是什么时候、成功还是失败、产物多大、耗时多少"。
- **可配置性**：所有业务参数（源目录、目的目录、周期、保留期、排除规则等）均由配置文件驱动，无需改代码。
- **可扩展性**：存储后端 (Storage) 和通知后端 (Notifier) 为抽象接口，MVP 只实现"本地目录 + 本地日志"，但保留接口以便后续加 SSH/S3/rclone/Webhook/邮件。
- **可部署性**：提供一键安装脚本与 systemd unit，部署到新 VPS 10 分钟内跑起来。

## 2. 非目标 (out of scope, v1.0)

- 不做增量备份（全量打包为主；`snapshot` 接口预留）。
- 不做远程备份（SSH/S3/rclone 仅留 ABC 接口）。
- 不做加密（打包产物本身不加密；如有需要，通过文件系统层或后期加密后端实现）。
- 不做 Web UI / Web API（CLI + 配置文件即可）。
- 不做数据库一致性快照（假设源目录是普通文件，数据库请用自带的 dump 工具先落到磁盘，再让本工具打包）。
- 不做跨主机去重 / chunking（非 borg/restic 级方案）。

## 3. 术语约定

| 术语 | 含义 |
|---|---|
| **job** | 配置文件中的一个备份任务，一组 `(source, destination, schedule, retention, exclude)` |
| **source** | 被备份的源目录（绝对路径） |
| **destination** | 备份产物存放目录（绝对路径） |
| **archive** | 单次备份生成的压缩包文件（`.tar.zst`） |
| **manifest** | 与 archive 同名的 `.manifest.json`，记录文件清单、校验值、元数据 |
| **retention** | 保留策略（按时间 / 按数量） |
| **agent** | 守护进程本身，由 systemd 拉起的长驻 Python 进程 |

## 4. 技术栈与依赖

| 依赖 | 版本约束 | 用途 |
|---|---|---|
| Python | `>=3.11,<3.13` | 运行时；3.11 引入 `tomllib`，可原生读 TOML |
| `uv` | 最新稳定版 | 虚拟环境与依赖锁管理 |
| `pydantic` | `>=2.5,<3` | 配置文件 schema 校验 |
| `apscheduler` | `>=3.10,<4` | 周期调度（`BlockingScheduler` 或 `BackgroundScheduler`） |
| `zstandard` | `>=0.22` | zstd 流式压缩（Python 绑定） |
| `tomllib` | 内置 | 读 TOML |
| `structlog` | `>=24` | 结构化 JSON 日志 |
| `filelock` | `>=3.13` | 跨进程文件锁（fallback，实际优先 `fcntl.flock`） |
| `click` | `>=8.1` | CLI 入口（`backup-agent run/dryrun/validate/status`） |

**测试依赖**（dev group）：

| 依赖 | 用途 |
|---|---|
| `pytest`, `pytest-cov` | 单元测试 |
| `hypothesis` | 属性测试（用于排除规则） |
| `ruff` | lint + format |
| `mypy` | 类型检查 |

完整 `pyproject.toml` 见 **附录 A**。

## 5. 整体架构

### 5.1 组件图

```
                         ┌──────────────────────┐
                         │  systemd              │
                         │  backup-agent.service │
                         └──────────┬───────────┘
                                    │ ExecStart
                                    ▼
┌─────────────────────────────────────────────────────────────┐
│                       backup-agent (daemon)                 │
│                                                             │
│   main.py                                                   │
│     │                                                       │
│     ▼                                                       │
│   ┌──────────────┐    SIGHUP    ┌───────────────────────┐  │
│   │ ConfigLoader │◀─────────────│ signal handler         │  │
│   │  (pydantic)  │              │ (SIGHUP/SIGTERM/SIGINT)│  │
│   └──────┬───────┘              └───────────────────────┘  │
│          │ AppConfig                                        │
│          ▼                                                  │
│   ┌──────────────────┐                                      │
│   │ SchedulerManager │                                      │
│   │  (APScheduler)   │                                      │
│   └──────┬───────────┘                                      │
│          │ trigger                                          │
│          ▼                                                  │
│   ┌──────────────────────────────────────────────────┐     │
│   │ JobRunner                                        │     │
│   │ ─ acquire flock (per-job)                       │     │
│   │ ─ preflight (disk space / paths)                │     │
│   │ ─ BackupEngine.run(job)                         │     │
│   │ ─ RetentionCleaner.run(job)                     │     │
│   │ ─ Notifier.on_success / on_failure              │     │
│   │ ─ StateStore.update(job)                        │     │
│   └──────┬──────────────────────┬────────────────────┘    │
│          ▼                      ▼                           │
│   ┌──────────────┐      ┌──────────────┐                   │
│   │BackupEngine  │      │Retention     │                   │
│   │  Walker      │      │  Cleaner     │                   │
│   │  Excluder    │      └──────────────┘                   │
│   │  Archiver    │                                         │
│   │  Manifest    │                                         │
│   └──────┬───────┘                                         │
│          │ stream bytes                                    │
│          ▼                                                 │
│   ┌────────────────────────────────────────┐              │
│   │ StorageBackend (abstract)              │              │
│   │   ├─ LocalStorage (MVP)                │              │
│   │   ├─ SSHStorage   (TODO, v1.1)         │              │
│   │   └─ S3Storage    (TODO, v1.2)         │              │
│   └────────────────────────────────────────┘              │
│                                                            │
│   ┌────────────────────────────────────────┐              │
│   │ Notifier (abstract)                    │              │
│   │   ├─ LogNotifier (MVP)                 │              │
│   │   └─ WebhookNotifier (TODO)            │              │
│   └────────────────────────────────────────┘              │
│                                                            │
│   StateStore: JSON file at /var/lib/backup-agent/state.json│
│   Logger:     /var/log/backup-agent/agent.log (rotating)   │
└─────────────────────────────────────────────────────────────┘
```

### 5.2 数据流

1. systemd 启动 `backup-agent run --config /etc/backup-agent/config.toml`
2. main 读取并校验配置 → 注册 APScheduler 任务 → 进入 blocking loop
3. 到时 APScheduler 调起 `JobRunner.run(job)` —— **每个 job 用独立线程，互不阻塞**
4. JobRunner：
   - 拿到 `/var/lib/backup-agent/locks/<job_name>.lock` 的 flock；拿不到说明上次还没跑完，直接跳过本次
   - 预检磁盘空间（见 §12）
   - 调用 `BackupEngine.run(job)` 产出 `archive_tmp`（`.part` 文件）
   - 成功后原子 rename 为正式名；写 manifest + sha256
   - 调用 `RetentionCleaner.run(job)` 清理过期
   - 更新 StateStore
   - 触发 Notifier
5. Logger 全程记录 JSON lines

### 5.3 进程模型

- **单进程、多线程**：APScheduler 默认用 `ThreadPoolExecutor`，`max_workers` 按配置的 job 数 + 2 设置
- **主线程**阻塞在 scheduler，负责信号处理 (`SIGTERM`/`SIGHUP`/`SIGINT`)
- **子线程**跑 JobRunner，内部是 IO 密集（tar 打包 + zstd 压缩）
- **绝不用 multiprocessing**：复杂度不值得；IO 密集场景 GIL 影响有限

## 6. 项目目录结构

```
backup-agent/
├── pyproject.toml                    # uv + PEP 621
├── uv.lock                           # 依赖锁文件，提交到 git
├── README.md
├── LICENSE
├── .gitignore
├── .gitattributes
├── .python-version                   # 3.11
├── Makefile                          # 常用命令封装
│
├── src/
│   └── backup_agent/
│       ├── __init__.py
│       ├── __main__.py               # python -m backup_agent 入口
│       ├── cli.py                    # click 命令
│       ├── main.py                   # daemon 主循环
│       ├── signals.py                # SIGHUP/SIGTERM 处理
│       │
│       ├── config/
│       │   ├── __init__.py
│       │   ├── loader.py             # 读 TOML，构建 AppConfig
│       │   ├── schema.py             # pydantic 模型
│       │   └── defaults.py           # 默认值常量
│       │
│       ├── scheduler/
│       │   ├── __init__.py
│       │   └── manager.py            # APScheduler 封装
│       │
│       ├── jobs/
│       │   ├── __init__.py
│       │   └── runner.py             # JobRunner
│       │
│       ├── engine/
│       │   ├── __init__.py
│       │   ├── backup.py             # BackupEngine 编排
│       │   ├── walker.py             # os.scandir 递归 + 排除
│       │   ├── exclusion.py          # 排除规则匹配（核心！）
│       │   ├── archive.py            # tar + zstd 流式
│       │   └── manifest.py           # 清单与 checksum
│       │
│       ├── retention/
│       │   ├── __init__.py
│       │   └── cleaner.py
│       │
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── base.py               # abstract StorageBackend
│       │   └── local.py              # LocalStorage 实现
│       │
│       ├── notify/
│       │   ├── __init__.py
│       │   ├── base.py               # abstract Notifier
│       │   └── log.py                # LogNotifier
│       │
│       ├── state/
│       │   ├── __init__.py
│       │   ├── store.py              # JSON 状态文件
│       │   └── lock.py               # flock 封装
│       │
│       ├── logging/
│       │   ├── __init__.py
│       │   └── setup.py              # structlog 配置
│       │
│       ├── errors.py                 # 自定义异常类型
│       └── utils/
│           ├── __init__.py
│           ├── fs.py                 # 磁盘空间、bytes 路径工具
│           ├── time.py               # 时间戳格式化
│           └── humanize.py           # 人类可读大小
│
├── tests/
│   ├── conftest.py
│   ├── unit/
│   │   ├── test_config.py
│   │   ├── test_exclusion.py         # 重点，覆盖极端 case
│   │   ├── test_walker.py
│   │   ├── test_manifest.py
│   │   ├── test_retention.py
│   │   └── test_state.py
│   ├── integration/
│   │   ├── test_full_backup.py
│   │   ├── test_restart_recovery.py
│   │   └── test_disk_full.py
│   └── fixtures/
│       └── sample_tree/              # 构造测试数据
│
├── deploy/
│   ├── backup-agent.service          # systemd unit 模板
│   ├── config.example.toml           # 配置文件样例
│   ├── install.sh                    # 一键安装脚本
│   └── uninstall.sh
│
├── docs/
│   ├── design.md                     # 本文档
│   ├── configuration.md              # 配置详解（可选）
│   └── troubleshooting.md            # 故障排查（可选）
│
└── scripts/
    ├── run-dev.sh                    # 本地开发启动
    └── build-release.sh              # 打 tar.gz release
```

运行时目录（由 install.sh 创建，不在 git 中）：

```
/etc/backup-agent/
  └── config.toml                       # 真实配置（mode 0640, root:backup）
/var/lib/backup-agent/
  ├── state.json                        # 运行状态
  └── locks/
      └── <job_name>.lock               # 每个 job 一个 flock 文件
/var/log/backup-agent/
  ├── agent.log                         # 主日志
  ├── agent.log.1 ... agent.log.9       # 轮转
  └── agent.log.10.gz
/usr/local/lib/backup-agent/            # 代码与 venv 部署位置
  ├── .venv/
  └── src/
/etc/systemd/system/
  └── backup-agent.service
```

## 7. 配置文件设计

### 7.1 格式

TOML v1.0，文件路径：`/etc/backup-agent/config.toml`

### 7.2 完整字段表

**顶层 `[agent]`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `state_file` | string | `/var/lib/backup-agent/state.json` | 状态文件路径 |
| `lock_dir` | string | `/var/lib/backup-agent/locks` | flock 目录 |
| `log_file` | string | `/var/log/backup-agent/agent.log` | 日志文件 |
| `log_level` | string | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR` |
| `log_max_bytes` | int | `52428800` (50 MiB) | 单个日志文件上限 |
| `log_backup_count` | int | `10` | 轮转保留份数 |
| `timezone` | string | `Asia/Shanghai` | 任务调度所用时区 |
| `scheduler_max_workers` | int | `4` | APScheduler 线程池大小 |
| `scheduler_misfire_grace_sec` | int | `3600` | 错过触发的宽限时间 |

**`[defaults]`（可选，所有 job 的默认值）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `compression_level` | int | zstd 压缩等级 1–22，默认 `3`（速度/压缩率折中） |
| `compression_threads` | int | zstd 使用线程数，默认 `0`=auto（按 CPU） |
| `retention_keep_days` | int | 默认保留天数，默认 `30` |
| `retention_keep_count` | int | 默认保留份数，默认 `0`=不限数量 |
| `min_free_bytes` | int | 目标目录最小剩余字节数，默认 `1073741824` (1 GiB) |
| `min_free_percent` | float | 目标目录最小剩余百分比，默认 `5.0` |
| `follow_symlinks` | bool | 遇到符号链接是否 follow，默认 `false`（记录链接本身） |
| `one_file_system` | bool | 类 tar `--one-file-system`，默认 `true` |
| `archive_name_template` | string | `{job}-{timestamp}.tar.zst`，支持 `{job}`, `{timestamp}`, `{host}`, `{date}`, `{time}` |
| `timestamp_format` | string | `%Y%m%dT%H%M%S`（strftime，UTC） |

**`[[jobs]]`（数组，每个元素一个任务）**

| 字段 | 类型 | 必需 | 说明 |
|---|---|---|---|
| `name` | string | ✓ | 任务标识，必须匹配 `^[a-zA-Z0-9_-]{1,64}$` |
| `source` | string | ✓ | 源目录绝对路径 |
| `destination` | string | ✓ | 目标目录绝对路径（可与其他 job 相同） |
| `schedule` | 表 | ✓ | 调度配置，见下 |
| `retention` | 表 | | 保留策略，继承 defaults |
| `exclude` | 表 | | 排除规则，见 §7.4 |
| `enabled` | bool | | 默认 `true`，`false` 则跳过 |
| `archive_name_template` | string | | 覆盖 defaults |
| `compression_level` | int | | 覆盖 defaults |
| `min_free_bytes` | int | | 覆盖 defaults |
| `min_free_percent` | float | | 覆盖 defaults |
| `follow_symlinks` | bool | | 覆盖 defaults |
| `one_file_system` | bool | | 覆盖 defaults |
| `run_on_start` | bool | | 启动时是否立刻跑一次，默认 `false` |

**`jobs.schedule`（二选一，必须恰好一种）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `interval_seconds` | int | 每 N 秒触发一次 |
| `cron` | string | cron 表达式，如 `"0 3 * * *"` |

**`jobs.retention`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `keep_days` | int | 删除 mtime 早于 N 天前的 archive。`0` 表示不按时间删 |
| `keep_count` | int | 最多保留 N 份（按 mtime 倒序）。`0` 表示不限数量 |
| `cleanup_interval_seconds` | int | 清理任务独立调度周期，默认 `86400`（每天） |

两个维度**同时生效**，任一触发即删除。

### 7.3 排除规则（重点）

`jobs.exclude` 是**表（table）**，而不是数组，内部四个子字段：

```toml
[jobs.exclude]
# 1. glob 模式匹配文件路径（相对 source 根的 POSIX 路径，不以 / 开头）
file_globs   = ["**/*.log", "**/*.tmp", "**/.DS_Store"]

# 2. glob 模式匹配目录；命中则整棵子树被剪枝
dir_globs    = ["**/__pycache__", "**/node_modules", "**/.git/objects/pack"]

# 3. 正则，作用于完整相对路径；同时对文件和目录都检查
regexes      = ['^\.cache/', '^var/lib/mysql-backup/tmp/']

# 4. 路径前缀（相对 source 根），最快路径；同样既剪枝目录又匹配文件
path_prefixes = ["logs/", "tmp/", "cache/"]
```

**规则语义（必须严格遵守）**：

1. **匹配路径一律为相对 source 根的 POSIX 格式**（即 `/` 分隔，不以 `/` 开头，不含 `./`）。例如源 `/var/www/site`，文件 `/var/www/site/logs/a.log` 的匹配键是 `logs/a.log`。
2. **路径保留原始字节**（见 §8.6），不做 UTF-8 强解码；glob/regex 均按字节匹配。
3. **目录命中 = 剪枝**：`dir_globs` 命中的目录**不再递归进入**（关键性能优化，也关乎正确性）。
4. **文件命中 = 跳过该文件**。
5. **四类规则之间是"或"关系**：任一命中即排除。
6. **规则启动时编译**（glob → 正则，prefix → 按长度排序的元组），匹配期间零分配。
7. **规则失败即拒绝启动**：如 regex 编译失败、glob 含非法字符，配置校验阶段就报错，**绝不让守护进程带病启动**。
8. **软链接**：`follow_symlinks = false`（默认）时，符号链接节点自身作为文件条目存入 tar，不会 follow 进目标；对排除规则而言，链接的匹配路径就是链接自身在源目录中的相对路径。

### 7.4 Pydantic Schema（骨架）

```python
# src/backup_agent/config/schema.py
from __future__ import annotations
import re
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

JOB_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class ExcludeRules(BaseModel):
    file_globs: list[str] = Field(default_factory=list)
    dir_globs: list[str] = Field(default_factory=list)
    regexes: list[str] = Field(default_factory=list)
    path_prefixes: list[str] = Field(default_factory=list)

    @field_validator("regexes")
    @classmethod
    def _validate_regex(cls, v: list[str]) -> list[str]:
        for r in v:
            re.compile(r)  # 编译即校验
        return v

    @field_validator("path_prefixes")
    @classmethod
    def _normalize_prefix(cls, v: list[str]) -> list[str]:
        out = []
        for p in v:
            if p.startswith("/"):
                raise ValueError(f"path_prefix must be relative: {p!r}")
            if not p.endswith("/"):
                p += "/"
            out.append(p)
        return out


class Retention(BaseModel):
    keep_days: int = Field(default=30, ge=0)
    keep_count: int = Field(default=0, ge=0)
    cleanup_interval_seconds: int = Field(default=86400, ge=60)


class Schedule(BaseModel):
    interval_seconds: int | None = Field(default=None, ge=60)
    cron: str | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "Schedule":
        if (self.interval_seconds is None) == (self.cron is None):
            raise ValueError("schedule must set exactly one of interval_seconds / cron")
        return self


class JobConfig(BaseModel):
    name: str
    source: Path
    destination: Path
    schedule: Schedule
    retention: Retention = Field(default_factory=Retention)
    exclude: ExcludeRules = Field(default_factory=ExcludeRules)
    enabled: bool = True
    archive_name_template: str = "{job}-{timestamp}.tar.zst"
    compression_level: int = Field(default=3, ge=1, le=22)
    compression_threads: int = Field(default=0, ge=0)
    min_free_bytes: int = Field(default=1 << 30, ge=0)
    min_free_percent: float = Field(default=5.0, ge=0.0, le=100.0)
    follow_symlinks: bool = False
    one_file_system: bool = True
    run_on_start: bool = False

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        if not JOB_NAME_RE.match(v):
            raise ValueError(f"invalid job name: {v!r}")
        return v

    @field_validator("source", "destination")
    @classmethod
    def _abs_path(cls, v: Path) -> Path:
        if not v.is_absolute():
            raise ValueError(f"path must be absolute: {v}")
        return v

    @model_validator(mode="after")
    def _src_dst_different(self) -> "JobConfig":
        if self.source == self.destination:
            raise ValueError("source == destination")
        try:
            self.destination.relative_to(self.source)
            raise ValueError("destination must not be inside source (infinite recursion)")
        except ValueError:
            pass
        return self


class AgentConfig(BaseModel):
    state_file: Path = Path("/var/lib/backup-agent/state.json")
    lock_dir: Path = Path("/var/lib/backup-agent/locks")
    log_file: Path = Path("/var/log/backup-agent/agent.log")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_max_bytes: int = Field(default=50 << 20, ge=1 << 20)
    log_backup_count: int = Field(default=10, ge=1)
    timezone: str = "Asia/Shanghai"
    scheduler_max_workers: int = Field(default=4, ge=1)
    scheduler_misfire_grace_sec: int = Field(default=3600, ge=0)


class AppConfig(BaseModel):
    agent: AgentConfig = Field(default_factory=AgentConfig)
    jobs: list[JobConfig]

    @field_validator("jobs")
    @classmethod
    def _unique_names(cls, v: list[JobConfig]) -> list[JobConfig]:
        names = [j.name for j in v]
        if len(set(names)) != len(names):
            raise ValueError("duplicate job names")
        if not v:
            raise ValueError("at least one job required")
        return v
```

### 7.5 示例配置（`config.example.toml`，完整可直接复制）

见 **附录 C**（本文档末尾）。

---

## 8. 核心模块详细设计

每个模块都给出：职责、对外接口（函数签名）、关键实现要点、失败模式。

### 8.1 `cli.py` 入口

```python
import click

@click.group()
@click.option("--config", "-c", default="/etc/backup-agent/config.toml",
              type=click.Path(exists=True, dir_okay=False, resolve_path=True))
@click.pass_context
def cli(ctx, config): ...

@cli.command()
@click.pass_context
def run(ctx): ...
    """前台运行守护进程（供 systemd 调用）"""

@cli.command()
@click.pass_context
def validate(ctx): ...
    """只校验配置文件，退出码 0/1"""

@cli.command()
@click.option("--job", required=True)
@click.option("--limit", type=int, default=200)
@click.pass_context
def dryrun(ctx, job, limit): ...
    """干跑：列出会打包的前 N 个文件和会被排除的前 N 个文件，不真写任何东西"""

@cli.command()
@click.pass_context
def status(ctx): ...
    """打印 state.json 摘要：每个 job 上次运行时间、状态、产物大小、耗时"""

@cli.command()
@click.option("--job", required=True)
@click.pass_context
def run_once(ctx, job): ...
    """立即运行一次指定 job，用于排错；跑完就退出"""
```

**退出码约定**：`0` 正常；`1` 配置或参数错；`2` 运行时错；`130` 被 SIGINT 终止。

### 8.2 `config/loader.py`

```python
def load_config(path: Path) -> AppConfig:
    """读 TOML → 通过 pydantic 构造 AppConfig；失败抛 ConfigError（详细上下文）"""

def reload_config(path: Path, old: AppConfig) -> AppConfig:
    """SIGHUP 时调用：若新配置非法，记录错误并返回 old（绝不让守护进程因配置错误而挂）"""
```

校验顺序：
1. TOML 解析失败 → `ConfigError` 含行号
2. Pydantic 校验失败 → 逐字段汇总成一条错误
3. 业务校验：
   - `source` 目录必须存在且可读（启动时 check，但 reload 时只警告，因为目录可能临时 umount）
   - `destination` 目录不存在则 `mkdir -p`；无写权限 → 报错
   - `destination` 不能是 `source` 的子目录（pydantic 已校验）
   - 同一个 `destination` 下多个 job 的 `archive_name_template` 不能产生冲突（静态分析：若模板相同且 `{job}` 未出现，拒绝）

### 8.3 `scheduler/manager.py`

```python
class SchedulerManager:
    def __init__(self, cfg: AppConfig, runner: JobRunner) -> None:
        self._scheduler = BlockingScheduler(
            executors={"default": ThreadPoolExecutor(cfg.agent.scheduler_max_workers)},
            job_defaults={
                "misfire_grace_time": cfg.agent.scheduler_misfire_grace_sec,
                "coalesce": True,        # 积压多次触发合并为一次
                "max_instances": 1,      # 同一 job 同时最多一个实例
            },
            timezone=cfg.agent.timezone,
        )

    def register_all(self, jobs: list[JobConfig]) -> None:
        for job in jobs:
            if not job.enabled:
                continue
            trigger = self._build_trigger(job.schedule)
            self._scheduler.add_job(
                self._runner.run, trigger=trigger,
                args=[job], id=f"backup:{job.name}",
                replace_existing=True,
            )
            # 清理任务（独立 id）
            self._scheduler.add_job(
                self._runner.cleanup, trigger="interval",
                seconds=job.retention.cleanup_interval_seconds,
                args=[job], id=f"cleanup:{job.name}",
                replace_existing=True,
            )
            if job.run_on_start:
                self._scheduler.add_job(
                    self._runner.run, trigger="date",
                    run_date=datetime.now(tz=ZoneInfo(cfg.agent.timezone)) + timedelta(seconds=10),
                    args=[job], id=f"startup:{job.name}",
                )

    def start(self) -> None: self._scheduler.start()
    def shutdown(self, wait: bool) -> None: self._scheduler.shutdown(wait=wait)
    def reschedule_all(self, jobs: list[JobConfig]) -> None:
        """SIGHUP 时重建 job 列表：移除所有、重新注册"""
```

**设计要点**：
- `max_instances=1` 保证同一 job 不会并发跑（即使周期很短）；结合 flock 双保险
- `coalesce=True` 保证长时间中断恢复后不会补跑一大堆
- `misfire_grace_time` 避免因为偶发 CPU 繁忙而错过触发

### 8.4 `jobs/runner.py`

```python
@dataclass
class JobResult:
    job_name: str
    started_at: datetime
    finished_at: datetime
    status: Literal["success", "failed", "skipped"]
    archive_path: Path | None
    archive_size_bytes: int
    file_count: int
    excluded_count: int
    error_type: str | None
    error_message: str | None


class JobRunner:
    def __init__(self, cfg: AppConfig,
                 state: StateStore,
                 notifier: Notifier,
                 storage_factory: Callable[[JobConfig], StorageBackend]) -> None: ...

    def run(self, job: JobConfig) -> JobResult:
        """一次备份任务的完整生命周期"""
        started = utcnow()
        lock_path = self._cfg.agent.lock_dir / f"{job.name}.lock"
        try:
            with FileLock(lock_path, blocking=False):
                self._preflight(job)
                engine = BackupEngine(job)
                archive_path, stats = engine.run(
                    storage=self._storage_factory(job),
                )
                result = JobResult(
                    job_name=job.name, started_at=started, finished_at=utcnow(),
                    status="success", archive_path=archive_path,
                    archive_size_bytes=stats.archive_size,
                    file_count=stats.file_count,
                    excluded_count=stats.excluded_count,
                    error_type=None, error_message=None,
                )
        except AlreadyRunning:
            result = JobResult(..., status="skipped", error_type="AlreadyRunning", ...)
        except Exception as e:
            logger.exception("job failed", job=job.name)
            result = JobResult(..., status="failed", error_type=type(e).__name__, error_message=str(e))

        self._state.update(result)
        if result.status == "success":
            self._notifier.on_success(job, result)
        elif result.status == "failed":
            self._notifier.on_failure(job, result)
        return result

    def cleanup(self, job: JobConfig) -> None:
        """保留策略清理；独立 flock (cleanup-<job>.lock) 防止与 backup 并发"""
```

**preflight 检查**：
1. `source` 存在、是目录、可读
2. `destination` 存在且可写
3. `shutil.disk_usage(destination).free` 满足 `min_free_bytes` 且百分比满足 `min_free_percent`
4. `destination` 目录中无残留 `.part` 文件；有则清理（说明上次崩溃）

### 8.5 `engine/backup.py`

```python
@dataclass
class BackupStats:
    file_count: int
    dir_count: int
    symlink_count: int
    excluded_count: int
    skipped_error_count: int
    total_source_bytes: int
    archive_size: int
    duration_seconds: float


class BackupEngine:
    def __init__(self, job: JobConfig) -> None: ...

    def run(self, storage: StorageBackend) -> tuple[Path, BackupStats]:
        """
        1. 生成 archive 名字 (render template)
        2. storage.open_write(name) → (file, tmp_path)
        3. 流式：Walker → Archiver → zstd → storage 提供的 file-like
        4. close 时：flush → fsync → rename .part → 正式名
        5. 写同名 .sha256 和 .manifest.json
        6. 返回正式 archive 路径和 stats
        """
```

关键：**流式不落地**。Walker 产出 entry，Archiver 立刻写 tar 头+数据到 zstd 压缩流，压缩流写到 storage 给的 file-like。**任何时候内存只持有一个文件的正在传输 buffer（16 KiB）**，不累积文件列表在内存。

### 8.6 `engine/walker.py`（递归 + 排除 + 错误容忍）

```python
@dataclass
class FSEntry:
    rel_path: bytes            # 相对 source 根的 POSIX bytes 路径
    abs_path: bytes            # 绝对 bytes 路径
    kind: Literal["file", "dir", "symlink", "other"]
    stat_result: os.stat_result | None


def walk(source: bytes,
         excluder: Excluder,
         follow_symlinks: bool,
         one_file_system: bool,
         on_error: Callable[[bytes, BaseException], None]) -> Iterator[FSEntry]:
    """
    基于 os.scandir(bytes) 实现的手工递归：
      - 全程 bytes 路径，避开 UTF-8 解码失败
      - 对每个条目先构造 rel_path（bytes），再问 excluder 是否剪枝
      - 目录命中剪枝：不 yield 该目录、不进入
      - 文件命中：不 yield
      - 软链接：follow_symlinks=False 时 yield kind="symlink"；True 时按目标类型处理，但有循环检测
      - one_file_system：记录 source 所在的 st_dev，跨越 dev 的子目录不进入
      - 单文件 stat/scandir 失败 (PermissionError/FileNotFoundError/OSError) → on_error 回调 + 跳过，不抛
    """
```

**循环检测**：用 `(st_dev, st_ino)` 集合追踪已访问目录；命中则警告并跳过。

**特殊文件**：socket/fifo/block/char device → `kind="other"`，默认**跳过**并计数（源目录通常不含这些；若 `one_file_system=True` 则几乎不会出现）。

**bytes 路径的必要性**：Linux 文件名是字节序列，不保证合法 UTF-8。很多实战数据（用户上传、异常写入）带有非法字节。若用 `str` 路径，`os.scandir(str)` 在遇到非 UTF-8 文件名时会抛 `UnicodeDecodeError`。用 `bytes` 路径则完全规避此类问题。

### 8.7 `engine/exclusion.py`（排除规则核心）

```python
class Excluder:
    """编译后的排除规则；线程安全（只读）"""

    def __init__(self, rules: ExcludeRules) -> None:
        # 编译 glob → fnmatch 正则
        self._file_glob_re: list[re.Pattern[bytes]] = ...
        self._dir_glob_re:  list[re.Pattern[bytes]] = ...
        self._regexes:      list[re.Pattern[bytes]] = ...
        # 前缀按长度倒序排（长的先匹配更具体）
        self._prefixes: tuple[bytes, ...] = ...

    def match_dir(self, rel_path: bytes) -> bool:
        """目录是否应被剪枝"""

    def match_file(self, rel_path: bytes) -> bool:
        """文件是否应被排除"""

    def stats(self) -> dict[str, int]: ...
```

**实现细节**：

- **所有规则编译到 `bytes` 正则**：用 `fnmatch.translate(pattern)` 转 glob 为正则，再 `.encode("utf-8")` + `re.compile(..., flags=re.DOTALL)`。若原 pattern 含非 UTF-8 字节，用 `re.compile(pattern_bytes, re.DOTALL)` 直接处理。
- **glob `**` 语义**：`**/*.log` 匹配任意深度的 `.log` 文件。实现上，fnmatch 不支持 `**`，因此自写一个 `glob_to_regex_bytes(pattern: bytes) -> bytes`（翻译表见下）。
- **prefix 快速路径**：`match_file` / `match_dir` 先做 prefix 命中 check（`bytes.startswith`），O(len(prefixes))；命中立刻返回 True，避开正则。
- **禁止回溯爆炸**：对 glob/regex 编译出的正则都用 `re.compile` 原生（re2 不用，避免额外依赖；测试阶段加 timeout hypothesis 检查）。
- **匹配路径约束**：rel_path 以 `/` 分隔，不以 `/` 开头。目录匹配时也不加尾 `/`（规则侧负责自行处理语义，`dir_globs` 如 `**/node_modules` 不带尾斜杠即可）。

**glob → regex 翻译规则**（`glob_to_regex_bytes`）：

| glob 片段 | regex 片段 |
|---|---|
| `**/` | `(?:.*/)?` |
| `/**` | `(?:/.*)?` |
| `**` | `.*` |
| `*` | `[^/]*` |
| `?` | `[^/]` |
| `[abc]` | `[abc]` |
| 其他字符 | `re.escape` |

完整翻译需要考虑 `\` 转义、字符类取反 `[!...]` → `[^...]` 等，测试用例覆盖见 §20。

**单元测试最低覆盖清单**（tests/unit/test_exclusion.py）：

1. 空规则 → 什么都不排除
2. 单个 `path_prefixes = ["logs/"]`：`logs/a.txt` / `logs/sub/b.txt` 被排；`log` / `logs2/a` 不被排
3. `**/*.log` 排除任意深度 `.log` 文件
4. `**/node_modules` 作为 dir_glob 剪枝整棵子树
5. regex `^\.cache/` 命中 `.cache/x`，不命中 `foo/.cache/x`（锚点正确性）
6. 非 UTF-8 文件名（`b"foo/\xff\xfe.bin"`）不因解码崩溃
7. 大小写敏感（Linux 默认）
8. 规则含非法 glob（`[未闭合`）→ 构造时抛 `ConfigError`
9. 规则含无效 regex → 构造时抛
10. Unicode 中文文件名正确匹配
11. prefix 不以 `/` 结尾自动补（由 schema 验证器完成）
12. prefix 以 `/` 开头（绝对路径）→ schema 验证器拒绝
13. 深度 20 级路径性能测试（不超过 1ms）
14. `dir_globs` 和 `file_globs` 独立作用：dir 规则不应排文件，反之亦然
15. 同一路径被 prefix 和 glob 同时命中时不重复计数
16. 符号链接的 rel_path 按链接自身计算，不解引用

### 8.8 `engine/archive.py`（tar + zstd 流式）

```python
class Archiver:
    """
    写 PAX 格式 tar（支持长文件名和非 UTF-8 字节）
    通过 tarfile.open(fileobj=zstd_stream, mode="w|", format=tarfile.PAX_FORMAT)
    """

    def __init__(self, output: IO[bytes], level: int, threads: int) -> None:
        cctx = zstandard.ZstdCompressor(level=level, threads=threads)
        self._zstd_stream = cctx.stream_writer(output, closefd=False)
        self._tar = tarfile.open(
            fileobj=self._zstd_stream, mode="w|",
            format=tarfile.PAX_FORMAT,
            encoding="utf-8", errors="surrogateescape",
        )

    def add(self, entry: FSEntry, hasher: hashlib._Hash) -> int:
        """返回本条目的原始字节数；hasher 用于 manifest 的单文件 sha256（可选，默认不开启以省 CPU）"""

    def close(self) -> None:
        self._tar.close()
        self._zstd_stream.flush(zstandard.FLUSH_FRAME)
        self._zstd_stream.close()
```

**关键点**：

- **PAX 格式**：支持超长路径（>100 字节）和任意字节文件名。`tarfile` 的 PAX 实现对 bytes 路径的支持通过 `errors="surrogateescape"` 间接完成——用 `os.fsencode` 把 bytes 变 str（代理对），tar 写入时再还原。
- **流式 `mode="w|"`**：tarfile 的"无 seek 流模式"，不能随机写，但正是我们要的——可以套在 zstd 之上。
- **zstd 多线程**：`threads=0` 让 zstd 自动选 CPU 核数；避免线程过多拖慢整机（可配置）。
- **单文件读**：16 KiB 块，`copyfileobj` 自带实现。
- **大文件**：tarfile 会自动按真实大小写 header，无需特殊处理；唯一要保证的是 **读文件过程中源文件大小不变**（若变小，tar 会在读到 EOF 时报错；若变大，多出来的数据被忽略但 tar 依然有效，只是内容不是"原子时刻"的 —— 我们接受这个语义，在日志里记录 warning）。
- **单文件读取失败**：在 `add()` 内 `try/except`，失败则跳过该文件、计数、发 warning，绝不让整个 archive 报废。

### 8.9 `engine/manifest.py`

```python
@dataclass
class ManifestEntry:
    rel_path: str          # 为便于阅读，这里用 UTF-8 with surrogateescape
    size: int
    mtime: float
    kind: str

def write_manifest(path: Path, job: JobConfig, stats: BackupStats,
                   entries: Iterable[ManifestEntry]) -> None: ...

def write_sha256(archive_path: Path) -> Path:
    """边读边算，写 <archive>.sha256（一行：<hex>  <filename>，GNU sha256sum 兼容）"""
```

**Manifest JSON 结构**：

```json
{
  "version": 1,
  "job": "etc-backup",
  "host": "vps-tokyo-1",
  "started_at": "2026-04-17T03:00:00+08:00",
  "finished_at": "2026-04-17T03:04:12+08:00",
  "source": "/etc",
  "archive": "etc-backup-20260417T190000.tar.zst",
  "archive_size": 12345678,
  "archive_sha256": "abcd...",
  "stats": {
    "file_count": 1234,
    "dir_count": 56,
    "symlink_count": 2,
    "excluded_count": 10,
    "skipped_error_count": 0,
    "total_source_bytes": 45678901
  },
  "config_digest": "sha256:..."
}
```

**entries 是否写入**：默认**不写入**完整文件清单（数量大时 manifest 体积会爆炸）；可通过 `agent.manifest_include_entries = true` 打开（写入到 `<archive>.manifest.ndjson.zst`，独立文件）。

### 8.10 `retention/cleaner.py`

```python
class RetentionCleaner:
    def __init__(self, job: JobConfig, storage: StorageBackend) -> None: ...

    def run(self) -> list[Path]:
        """
        1. storage.list_archives(job) → [(path, mtime, size)]
        2. 过滤 .part 和非本 job 前缀的文件，绝不误删
        3. 按两维度合并删除集：
           - keep_days>0: mtime 早于 now - keep_days*86400
           - keep_count>0: 按 mtime 倒序，留前 keep_count 份
           合集 = 两个条件的并集
        4. 对每个待删 archive：同时删 .sha256 .manifest.json
        5. 用 os.rename 到 destination/.trash-<timestamp>/ 而非直接 unlink（可选回滚），
           然后异步批量 unlink（或启动时清空 .trash-*）
        6. 返回已删路径列表
        """
```

**安全栅栏**：
- 清理目标**必须**以 `job.destination` 为前缀（realpath 校验）
- 清理目标文件名**必须**匹配本 job 的 `archive_name_template` 生成的 regex（反推模板得到）
- 任何不满足上述条件的文件一律**不动**（视为异物，记录 warning）
- `.part` 文件只由 BackupEngine 创建或 preflight 清理，Cleaner **不碰** `.part`
- 单次最多删除 `max_delete_per_run = 1000` 份（防止配置错误下一次性清空目录，可配置）

### 8.11 `storage/base.py` + `storage/local.py`

```python
# base.py
class StorageBackend(abc.ABC):
    @abc.abstractmethod
    def open_write(self, archive_name: str) -> tuple[IO[bytes], Path]:
        """返回一个 file-like（写完 close）和最终目标路径（正式名，不是 .part）"""

    @abc.abstractmethod
    def finalize(self, tmp_path: Path, final_path: Path) -> None:
        """原子把 .part → 正式名；同时 fsync 父目录"""

    @abc.abstractmethod
    def list_archives(self, name_pattern: re.Pattern[str]) -> list[ArchiveInfo]:
        """列出匹配的 archive 产物（不含 .part）"""

    @abc.abstractmethod
    def delete_archive(self, info: ArchiveInfo) -> None: ...

    @abc.abstractmethod
    def free_space(self) -> tuple[int, int]:
        """(free_bytes, total_bytes)"""

    @abc.abstractmethod
    def write_sidecar(self, path: Path, content: bytes) -> None:
        """写 .sha256, .manifest.json 等"""
```

```python
# local.py
class LocalStorage(StorageBackend):
    def __init__(self, destination: Path) -> None: ...

    def open_write(self, archive_name):
        final = self.destination / archive_name
        tmp = final.with_suffix(final.suffix + ".part")
        f = open(tmp, "wb", buffering=0)
        return f, final

    def finalize(self, tmp_path, final_path):
        os.fsync(tmp_path.open("rb").fileno())  # 保险：写完数据后再 fsync（更佳做法：写流程中用 O_SYNC 或 tmpfile.flush+fsync；见实现注意）
        os.rename(tmp_path, final_path)
        # fsync 父目录，保证 rename 持久化
        dir_fd = os.open(final_path.parent, os.O_DIRECTORY)
        try: os.fsync(dir_fd)
        finally: os.close(dir_fd)
```

**实现注意**：

1. `open_write` 返回的 IO 应该是**原生 file**，调用方 `close()` 后再 `finalize()`；
2. 真正的 fsync 应在压缩流 close 后立即进行（由 Archiver 流程内部调用），避免拿已关闭的 file 重开；
3. `os.rename` 在同一 filesystem 内是原子操作；Linux/ext4 上带 `renameat2(RENAME_EXCHANGE)` 不需要，但不依赖它；
4. `open_write` 前若 `final_path` 已存在（极罕见，同一秒触发两次），加一个数字后缀 `-1`、`-2` 防冲突。

### 8.12 `notify/base.py` + `notify/log.py`

```python
# base.py
class Notifier(abc.ABC):
    @abc.abstractmethod
    def on_success(self, job: JobConfig, result: JobResult) -> None: ...
    @abc.abstractmethod
    def on_failure(self, job: JobConfig, result: JobResult) -> None: ...
    @abc.abstractmethod
    def on_skipped(self, job: JobConfig, result: JobResult) -> None: ...
```

```python
# log.py
class LogNotifier(Notifier):
    """仅打日志；所有 Notifier 实现都应**不抛异常**（catch all → log），避免通知故障影响备份主流程"""
```

### 8.13 `state/store.py`

```python
class StateStore:
    def __init__(self, path: Path) -> None: ...

    def load(self) -> dict[str, JobState]: ...

    def update(self, result: JobResult) -> None:
        """
        原子写：写 tmp → fsync → rename；带 flock 防止与其他进程并发写
        """

    def get(self, job_name: str) -> JobState | None: ...
```

状态文件结构：

```json
{
  "version": 1,
  "updated_at": "2026-04-17T03:04:12+08:00",
  "jobs": {
    "etc-backup": {
      "last_run_at": "2026-04-17T03:00:00+08:00",
      "last_status": "success",
      "last_archive": "etc-backup-20260417T190000.tar.zst",
      "last_duration_seconds": 252,
      "last_error": null,
      "consecutive_failures": 0,
      "total_runs": 142,
      "total_success": 140
    }
  }
}
```

### 8.14 `state/lock.py`

```python
class FileLock:
    """基于 fcntl.flock 的上下文管理器，LOCK_EX | LOCK_NB（不阻塞）"""
    def __init__(self, path: Path, blocking: bool = False) -> None: ...
    def __enter__(self): ...
    def __exit__(self, exc_type, exc, tb): ...
```

- 启动时不清理 lock 文件本身（另一进程可能持有）
- 但 JobRunner 开始时会**先尝试非阻塞 flock**；失败直接 `AlreadyRunning`，不等

### 8.15 `logging/setup.py`

```python
def setup_logging(cfg: AgentConfig) -> None:
    """
    配置 structlog：
      - 输出：TimestampedJSONRenderer
      - 目的地：
        * stderr（systemd journal 会抓）
        * RotatingFileHandler(log_file, maxBytes, backupCount)
      - 字段：time, level, event, job, archive, duration, file_count, error
    """
```

日志一行样例：

```json
{"time": "2026-04-17T03:04:12.123+08:00", "level": "info",
 "event": "backup.success", "job": "etc-backup",
 "archive": "etc-backup-20260417T190000.tar.zst",
 "duration_sec": 252.1, "size_bytes": 12345678, "file_count": 1234}
```

### 8.16 `signals.py`

```python
def install_handlers(scheduler: SchedulerManager,
                     reload_cb: Callable[[], None]) -> None:
    signal.signal(signal.SIGTERM, _graceful_shutdown)
    signal.signal(signal.SIGINT,  _graceful_shutdown)
    signal.signal(signal.SIGHUP,  _reload)
```

- **SIGTERM / SIGINT**：停止接收新任务；等待当前 job 完成（带硬上限，如 600s），再退出；超时则强制退出
- **SIGHUP**：调用 `reload_config()`；成功则 `scheduler.reschedule_all()`；失败保留旧配置

### 8.17 `utils/fs.py`

```python
def get_disk_usage(path: Path) -> tuple[int, int]:
    """(free_bytes, total_bytes)，用 os.statvfs"""

def ensure_dir(path: Path, mode: int = 0o750) -> None: ...

def atomic_write_bytes(path: Path, data: bytes, mode: int = 0o640) -> None:
    """tmp + fsync + rename + fsync(dir)"""

def is_within(child: Path, parent: Path) -> bool:
    """realpath 比较；用于清理时的安全栅栏"""
```

### 8.18 `errors.py`

```python
class BackupError(Exception): ...
class ConfigError(BackupError): ...
class PreflightError(BackupError): ...
class DiskFullError(PreflightError): ...
class SourceUnavailableError(PreflightError): ...
class AlreadyRunning(BackupError): ...
class ArchiveError(BackupError): ...
class StorageError(BackupError): ...
```

每个异常携带 `context: dict[str, Any]`，便于日志结构化输出。

---

## 9. 备份流程（单次 job 的时序）

```
JobRunner.run(job)
 │
 ├─ 1. 获取 flock:/var/lib/backup-agent/locks/<job>.lock  (非阻塞)
 │       ├─ 失败 → 记录 skipped (AlreadyRunning) → 返回
 │       └─ 成功 → 继续
 │
 ├─ 2. preflight(job)
 │       ├─ source.exists && is_dir && readable
 │       ├─ destination.exists: ensure_dir(destination, 0o750)
 │       ├─ shutil.disk_usage(destination) 满足 min_free_bytes / min_free_percent
 │       ├─ 扫描 destination 下所有 .part 残留 → 删除并 warning
 │       └─ 任一失败 → 抛 PreflightError
 │
 ├─ 3. BackupEngine.run(job)
 │       │
 │       ├─ archive_name = render(template, job, now_utc)
 │       ├─ if LocalStorage 且冲突 → 数字后缀兜底
 │       │
 │       ├─ storage.open_write(archive_name) → (file, final_path); tmp_path = final_path.with_suffix(".part")
 │       │
 │       ├─ sha256 = hashlib.sha256()
 │       ├─ archive = Archiver(file.wrap_hash(sha256), level, threads)
 │       ├─ excluder = Excluder(job.exclude)
 │       ├─ walker = walk(source_bytes, excluder, follow_symlinks, one_file_system, on_error=log_warning)
 │       │
 │       ├─ for entry in walker:
 │       │      try:
 │       │          archive.add(entry)  # 内部可能 skip 读失败
 │       │          stats.count(entry)
 │       │      except OSError as e:
 │       │          stats.skipped_error_count += 1
 │       │          logger.warning("entry.skip", path=..., error=str(e))
 │       │
 │       ├─ archive.close()  # flush zstd frame
 │       ├─ file.close()
 │       │
 │       ├─ 写 .sha256 (atomic)
 │       ├─ 写 .manifest.json (atomic)
 │       │
 │       ├─ storage.finalize(tmp_path, final_path)   # rename + fsync(dir)
 │       │
 │       └─ 捕获 IOError(ENOSPC): 删除 .part，抛 DiskFullError
 │
 ├─ 4. 返回 JobResult(status=success, ...)
 │
 ├─ 5. state.update(result)          # 原子写
 ├─ 6. notifier.on_success(result)   # 失败不影响主流程
 │
 └─ 7. 释放 flock
```

**异常路径分支**：

| 阶段 | 异常 | 处理 |
|---|---|---|
| 1 | 拿不到 flock | `status=skipped`, `error_type=AlreadyRunning`，正常返回 |
| 2 | `SourceUnavailableError` | `status=failed`；不尝试后续 |
| 2 | `DiskFullError`（预检） | `status=failed`；**不删除**旧 archive；日志 ERROR |
| 3 | `OSError` 单文件（读失败等） | 跳过该文件，计数，继续 |
| 3 | `ENOSPC` 中途写满 | 抛 `DiskFullError`；finally 块删除 `.part`；上报失败 |
| 3 | 其他 `Exception` | 抛；finally 块删除 `.part`；`status=failed` |
| 5 | state.update 失败 | ERROR 级日志；**不回滚 archive**（archive 本身已持久化） |
| 6 | notifier 抛 | catch all + WARNING |
| 任何时候 | SIGTERM | Archiver 收到 `shutdown_event`；停止读新文件；写入 tar 的当前文件完成后关闭；tmp 保留到下次启动清理 |

---

## 10. 清理流程（独立调度）

```
JobRunner.cleanup(job)
 │
 ├─ 获取 flock:/var/lib/backup-agent/locks/cleanup-<job>.lock
 │     └─ 失败 → 跳过本次
 │
 ├─ storage.list_archives(pattern=regex_from_template(job.archive_name_template))
 │     过滤规则（并集排除）:
 │        - 名字不匹配 pattern → 跳过
 │        - 以 .part 结尾 → 跳过
 │        - 非 destination 直接子文件 → 跳过
 │
 ├─ victims = set()
 │   if keep_days > 0:
 │       cutoff = now - keep_days*86400
 │       victims |= {a for a in archives if a.mtime < cutoff}
 │   if keep_count > 0:
 │       sorted_desc = sorted(archives, key=mtime desc)
 │       victims |= set(sorted_desc[keep_count:])
 │
 ├─ victims = sorted(victims, key=mtime asc)[:max_delete_per_run]
 │
 ├─ for v in victims:
 │     storage.delete_archive(v)  # 删 .tar.zst + .sha256 + .manifest.json
 │     logger.info("retention.delete", archive=v.name, mtime=...)
 │
 └─ 释放 flock
```

**保留策略示例**：

| 配置 | 行为 |
|---|---|
| `keep_days=30, keep_count=0` | 删除 30 天前的，份数无上限 |
| `keep_days=0, keep_count=10` | 只留最新 10 份 |
| `keep_days=30, keep_count=10` | 30 天内的且最新 10 份以内才保留（两个条件同时满足才留） |
| `keep_days=0, keep_count=0` | 永不清理（日志 WARNING 提示磁盘占用会无限增长） |

---

## 11. 异常分类与处理矩阵

所有异常分为 5 级，每级有明确的默认动作：

### 11.1 异常级别定义

| 级别 | 名称 | 含义 |
|---|---|---|
| L1 | 条目级 | 单个文件/目录读取失败；不影响其他条目 |
| L2 | 阶段级 | 备份或清理流程某一步失败；该 job 本次运行中止 |
| L3 | 任务级 | 整个 job 失败；其他 job 不受影响 |
| L4 | 进程级 | 守护进程本身出现致命错误需重启 |
| L5 | 系统级 | 操作系统 / 硬件故障（磁盘损坏、OOM killer） |

### 11.2 完整异常映射表

| 异常场景 | 触发位置 | 级别 | 处理动作 | 日志级别 |
|---|---|---|---|---|
| 单文件 `PermissionError` | walker / archiver | L1 | 跳过该文件，`skipped_error_count += 1` | WARNING |
| 单文件 `FileNotFoundError` | archiver.add | L1 | 跳过（文件在 scan 和 add 间被删） | WARNING |
| 单文件 `OSError(EIO)` | archiver.add（读取） | L1 | 跳过（磁盘坏块） | ERROR |
| 单文件 `IsADirectoryError` | archiver.add | L1 | 跳过（race condition，文件变成了目录） | WARNING |
| 符号链接循环 | walker | L1 | 跳过（`(dev,ino)` 已在集合中） | WARNING |
| 非 UTF-8 文件名 | walker | N/A | 正常处理（bytes 路径，不解码） | 无 |
| `scandir` 返回空（权限拒绝目录） | walker | L1 | 记录目录路径，继续 | WARNING |
| 文件在读取中大小变化 | archiver.add | L1 | tar 写入当时读到的数据量（截断/短读），记录 WARNING | WARNING |
| tar header 写入失败 | archiver | L2 | 关闭流，删 `.part`，抛 `ArchiveError` | ERROR |
| zstd 压缩失败（内存不足等） | archiver | L2 | 关闭流，删 `.part`，抛 `ArchiveError` | ERROR |
| `ENOSPC` (磁盘满) | archiver / storage | L2 | 关闭流，删 `.part`，抛 `DiskFullError` | ERROR |
| `EROFS` (只读文件系统) | storage.open_write | L2 | 抛 `StorageError` | ERROR |
| `EDQUOT` (配额超限) | archiver / storage | L2 | 等同 `ENOSPC` | ERROR |
| source 目录不存在 | preflight | L3 | 本 job 跳过，`SourceUnavailableError` | ERROR |
| source 目录不可读 | preflight | L3 | 同上 | ERROR |
| destination 目录不可写 | preflight | L3 | 同上 | ERROR |
| 磁盘预检不过 | preflight | L3 | 同上 | ERROR |
| flock 被占 | runner.run | L3 | `AlreadyRunning`, `status=skipped` | INFO |
| state.json 写入失败 | state.update | L3 | archive 已完成故不回滚；记录错误 | ERROR |
| 配置 reload 失败 | SIGHUP handler | L3 | 保留旧配置，不中断运行 | ERROR |
| TOML 解析失败（启动时） | config.loader | L4 | 进程退出 `exit(1)` | CRITICAL |
| Pydantic 校验失败（启动时） | config.loader | L4 | 进程退出 `exit(1)`，打印字段级错误 | CRITICAL |
| APScheduler 内部错误 | scheduler | L4 | `sys.excepthook` 兜底 + systemd 重启 | CRITICAL |
| 未捕获异常 | main | L4 | `sys.excepthook` 记录 + `exit(2)` + systemd 重启 | CRITICAL |
| OOM killed | OS | L5 | 进程消失，systemd `Restart=on-failure` 拉起 | journal |
| 磁盘硬件故障 | OS | L5 | IO 异常触发 L2，持续失败触发 journal / 管理员介入 | journal |
| 电源中断 | OS | L5 | systemd on-boot 拉起；`.part` 清理；状态恢复 | journal |

### 11.3 连续失败保护

StateStore 维护 `consecutive_failures` 计数器。当连续失败达到阈值（默认 `5` 次）：

- 日志输出 CRITICAL 级别告警
- 该 job 的 APScheduler 任务**不被暂停**（仍会重试），但告警频率降低为首次、第 5 次、第 10 次...，避免日志爆炸
- 若所有 job 都连续失败超阈值 → 进程级别 CRITICAL 日志（暗示系统层面出了问题）

---

## 12. 磁盘空间管理

### 12.1 预检流程

```python
def preflight_disk(job: JobConfig) -> None:
    stat = os.statvfs(job.destination)
    free_bytes = stat.f_bavail * stat.f_frsize
    total_bytes = stat.f_blocks * stat.f_frsize
    free_pct = (free_bytes / total_bytes) * 100 if total_bytes > 0 else 0

    if free_bytes < job.min_free_bytes:
        raise DiskFullError(
            f"free={humanize(free_bytes)} < min={humanize(job.min_free_bytes)}",
            context={"free": free_bytes, "min": job.min_free_bytes, "dest": str(job.destination)},
        )
    if free_pct < job.min_free_percent:
        raise DiskFullError(
            f"free={free_pct:.1f}% < min={job.min_free_percent}%",
            context={"free_pct": free_pct, "min_pct": job.min_free_percent},
        )
```

### 12.2 写入中途磁盘满

1. `open().write()` / `zstd_stream.write()` 抛 `OSError(errno.ENOSPC)`
2. BackupEngine **在 finally 块**中执行：
   ```python
   finally:
       try:
           if tmp_path and tmp_path.exists():
               os.unlink(tmp_path)
               logger.warning("cleanup.part", path=str(tmp_path))
       except OSError:
           logger.error("cleanup.part.failed", path=str(tmp_path))
   ```
3. **不自动删除旧备份**（用户决策）
4. 失败结果写入 state（若 state 写入也因 ENOSPC 失败 → 只能靠日志/journal）

### 12.3 磁盘空间与估算

不尝试"预估 archive 大小"（压缩率不可预知），仅做最低可用空间阈值检查。如果想更精确，可以在配置中设置 `min_free_bytes` 为大于预期最大 archive 的值。

### 12.4 日志 / state 文件写不了

日志通过 `RotatingFileHandler`，如果磁盘满了：
- 标准库的 handler 会在 `emit()` 中捕获异常并调 `handleError()`，不会让主线程崩溃
- stderr 输出仍然可用（systemd journal 不受磁盘满影响，因为 journal 有独立的空间管理）
- state.json 原子写失败（rename 前 write 失败） → `.tmp` 文件不会覆盖旧 state → 旧 state 保完好

---

## 13. 中断与恢复

### 13.1 SIGTERM (systemctl stop)

```
SIGTERM 收到
 → signal handler 设置 shutdown_event (threading.Event)
 → scheduler.shutdown(wait=True)
 → 各 job 线程内：
      BackupEngine 检查 shutdown_event:
        - 在 walker 每产出一个 entry 后检查
        - 命中后停止读新文件
        - 当前文件写完 tar entry
        - 关闭 archiver（写入有效的 tar + zstd 尾标记）
        - BUT: 这个"截断" archive 内容不完整
        - 所以：不 finalize（不 rename .part → 正式名）
        - 让 .part 留在磁盘上，下次启动 preflight 清理
 → 所有 job 线程结束
 → main 退出
```

超时保护：`scheduler.shutdown(wait=True)` + 额外超时线程（600s 后强制 `os._exit(1)`）；systemd `TimeoutStopSec=630` 略大于这个值。

### 13.2 SIGINT (Ctrl+C, debug 场景)

行为与 SIGTERM 完全一致。退出码 `130`。

### 13.3 SIGKILL (kill -9) / OOM / 掉电

进程不可能做任何清理。后果和恢复：

| 残留 | 恢复方式 |
|---|---|
| `.part` 文件 | 下次启动 preflight 扫描 destination 下所有 `.part`，逐一删除，记录 WARNING |
| flock 文件 | flock 是进程级的，进程死后内核自动释放；lock 文件本身是空文件，不需要清理 |
| state.json | 原子写保证：要么是上一次成功的完整 state，要么是写了一半的 `.tmp`（不影响主文件）；`.tmp` 同理在 preflight 清理 |
| 日志 | 最多丢失最后一次 write 的 buffer（Python `logging` 的 `flush()` 不保证 fsync） |

### 13.4 启动时恢复流程

```
main.py 启动
 → load_config
 → setup_logging
 → StateStore.load()
 │    └─ state.json 解析失败？→ WARNING，用空 state 重建
 → preflight_global():
 │    └─ 扫描所有 job.destination 下的 .part → 删除 + WARNING
 │    └─ 扫描 lock_dir 下的陈旧 .tmp 文件 → 删除
 → SchedulerManager.register_all()
 → install_signal_handlers()
 → scheduler.start()
```

### 13.5 archive 完整性保证

最终用户能看到的 `.tar.zst` 文件**一定**是完整有效的：

1. 写入期间用 `.part` 后缀
2. 只有 Archiver 正常 close（tar end-of-archive marker + zstd frame end）之后，才 `finalize()` 做 rename
3. rename 在同一文件系统上是原子操作
4. rename 后 fsync 父目录保证持久化
5. 因此：**看到正式名的 archive = 完整的 archive**

---

## 14. Systemd 集成

### 14.1 Service Unit 文件

```ini
# /etc/systemd/system/backup-agent.service
[Unit]
Description=Backup Agent - Automated Local Backup Daemon
Documentation=https://github.com/<user>/backup-agent
After=local-fs.target
Wants=local-fs.target

[Service]
Type=simple
User=backup
Group=backup

ExecStart=/usr/local/lib/backup-agent/.venv/bin/python -m backup_agent run --config /etc/backup-agent/config.toml
ExecReload=/bin/kill -HUP $MAINPID

Restart=on-failure
RestartSec=30
StartLimitIntervalSec=600
StartLimitBurst=5

TimeoutStopSec=630

# 安全加固
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
MemoryDenyWriteExecute=yes
# ReadWritePaths 需要按实际配置填写
ReadWritePaths=/var/lib/backup-agent /var/log/backup-agent
# 每个 job 的 source 需要 ReadOnlyPaths、destination 需要 ReadWritePaths
# 动态生成或在安装时配置

# 资源限制（可选，按实际调整）
# MemoryMax=2G
# CPUQuota=50%
# IOWeight=100

# 环境
Environment=PYTHONUNBUFFERED=1
Environment=LANG=en_US.UTF-8

# 日志
StandardOutput=journal
StandardError=journal
SyslogIdentifier=backup-agent

[Install]
WantedBy=multi-user.target
```

### 14.2 ReadWritePaths 动态管理

`ProtectSystem=strict` 会让大部分目录只读。需要对每个 job 的 `destination` 加 `ReadWritePaths`，对 `source` 加 `ReadOnlyPaths`。

方案：`install.sh` 从 `config.toml` 中提取所有路径，生成一个 override 文件：

```ini
# /etc/systemd/system/backup-agent.service.d/paths.conf
[Service]
ReadOnlyPaths=/etc /var/www /home/app/data
ReadWritePaths=/mnt/backup /var/lib/backup-agent /var/log/backup-agent
```

`install.sh` 中：

```bash
# 自动生成 paths.conf
python3 -c "
import tomllib, pathlib, sys
cfg = tomllib.loads(pathlib.Path(sys.argv[1]).read_text())
srcs = set(); dsts = set()
for j in cfg.get('jobs', []):
    srcs.add(j['source'])
    dsts.add(j['destination'])
print('[Service]')
print('ReadOnlyPaths=' + ' '.join(sorted(srcs)))
dsts.update(['/var/lib/backup-agent', '/var/log/backup-agent'])
print('ReadWritePaths=' + ' '.join(sorted(dsts)))
" /etc/backup-agent/config.toml > /etc/systemd/system/backup-agent.service.d/paths.conf
systemctl daemon-reload
```

### 14.3 系统命令

| 命令 | 说明 |
|---|---|
| `systemctl start backup-agent` | 启动 |
| `systemctl stop backup-agent` | 停止（SIGTERM → 等待 → clean exit） |
| `systemctl restart backup-agent` | 重启 |
| `systemctl reload backup-agent` | 热更新配置（SIGHUP） |
| `systemctl status backup-agent` | 查看状态 |
| `journalctl -u backup-agent -f` | 实时日志 |
| `journalctl -u backup-agent --since "1 hour ago"` | 查最近日志 |
| `backup-agent status -c /etc/backup-agent/config.toml` | 查看各 job 的上次运行摘要 |
| `backup-agent validate -c /etc/backup-agent/config.toml` | 校验配置 |
| `backup-agent dryrun --job xxx -c ...` | 干跑排除规则 |
| `backup-agent run-once --job xxx -c ...` | 手动触发单 job |

---

## 15. 日志与可观测性

### 15.1 日志格式

所有日志输出为**单行 JSON**（JSON lines），字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `time` | string | ISO 8601 含时区 |
| `level` | string | `debug / info / warning / error / critical` |
| `event` | string | 事件名，点分风格 |
| `job` | string | job name（若有） |
| `logger` | string | Python logger 名 |
| 其余 | any | 事件相关的 kv 对 |

### 15.2 事件名清单

| event | 级别 | 含义 |
|---|---|---|
| `agent.start` | info | 守护进程启动 |
| `agent.stop` | info | 收到终止信号 |
| `agent.config.loaded` | info | 配置加载成功 |
| `agent.config.reload.ok` | info | SIGHUP reload 成功 |
| `agent.config.reload.fail` | error | SIGHUP reload 失败，保留旧配置 |
| `backup.start` | info | 某 job 开始备份 |
| `backup.success` | info | 备份完成 |
| `backup.failed` | error | 备份失败 |
| `backup.skipped` | info | flock 被占，跳过 |
| `backup.entry.skip` | warning | 单条目跳过（不可读等） |
| `backup.file.size_changed` | warning | 文件在读取中大小变化 |
| `backup.disk.preflight_fail` | error | 磁盘预检不通过 |
| `backup.part.cleanup` | warning | 启动时清理了 .part 残留 |
| `retention.start` | info | 开始清理 |
| `retention.delete` | info | 删除了一个旧 archive |
| `retention.done` | info | 清理完成 |
| `retention.skipped` | info | 清理 flock 被占 |

### 15.3 日志轮转

```python
handler = logging.handlers.RotatingFileHandler(
    filename=cfg.log_file,
    maxBytes=cfg.log_max_bytes,   # 默认 50 MiB
    backupCount=cfg.log_backup_count,  # 默认 10
    encoding="utf-8",
)
```

最多占用 `50 MiB * 11 = 550 MiB`。轮转后的文件不压缩（文件本身是单行 JSON，gzip 后效果有限，且增加读取复杂度）。

### 15.4 日志输出通道

| 通道 | 内容 | 用途 |
|---|---|---|
| `/var/log/backup-agent/agent.log` | 全量 JSON lines | 详细分析、脚本处理 |
| stderr | 同上（JSON lines） | systemd journal 自动抓 |
| stdout | 不写 | — |

**为什么不用 syslog？** structlog + JSON lines 已足够结构化，journal 自动抓 stderr。如果未来需接入日志收集（ELK、Loki），直接读 JSON lines 文件即可。

---

## 16. 文件命名与时间戳

### 16.1 archive 命名

模板：`{job}-{timestamp}.tar.zst`（默认）

可用占位符：

| 占位符 | 说明 | 示例 |
|---|---|---|
| `{job}` | job name | `etc-backup` |
| `{timestamp}` | `timestamp_format` 格式化的 UTC 时间 | `20260417T190000` |
| `{date}` | `%Y%m%d` | `20260417` |
| `{time}` | `%H%M%S` | `190000` |
| `{host}` | `socket.gethostname()` | `vps-tokyo-1` |

最终名字示例：`etc-backup-20260417T190000.tar.zst`

附带文件：
- `etc-backup-20260417T190000.tar.zst.sha256`
- `etc-backup-20260417T190000.tar.zst.manifest.json`

### 16.2 时间基准

- 所有内部时间戳用 **UTC**
- 日志中输出带时区（`+08:00`）
- archive 命名中 `{timestamp}` 默认用 UTC（配置 `timestamp_format` 含 `%Z` 则按时区）
- retention 计算全部用 UTC（`datetime.now(tz=timezone.utc)`）

### 16.3 冲突处理

如果 `destination` 中已存在同名 archive（极罕见，同一秒触发两次）：

```python
base, ext = "etc-backup-20260417T190000", ".tar.zst"
for i in range(1, 1000):
    candidate = f"{base}-{i}{ext}"
    if not (destination / candidate).exists():
        break
else:
    raise ArchiveError("cannot find unique name after 999 attempts")
```

---

## 17. 权限与安全

### 17.1 专用用户

```bash
useradd --system --shell /usr/sbin/nologin --home-dir /var/lib/backup-agent backup
```

### 17.2 目录权限

| 路径 | owner | mode | 说明 |
|---|---|---|---|
| `/etc/backup-agent/` | `root:backup` | `0750` | 配置目录 |
| `/etc/backup-agent/config.toml` | `root:backup` | `0640` | 配置文件（可能含敏感路径） |
| `/var/lib/backup-agent/` | `backup:backup` | `0750` | 状态与锁 |
| `/var/log/backup-agent/` | `backup:backup` | `0750` | 日志 |
| `/usr/local/lib/backup-agent/` | `root:backup` | `0755` | 代码 |
| 每个 `destination` | `backup:backup` | `0750` | 备份产物 |
| 每个 `source` | 原 owner | 需对 `backup` 有 **r + x** | 只读访问 |

### 17.3 源目录权限

`backup` 用户需要对 source 有读权限。两种方案：

1. **ACL（推荐）**：`setfacl -R -m u:backup:rX /path/to/source`
2. **组**：把 `backup` 加入 source 所属组（如 `www-data`）

安装脚本会检查权限并给出提示，但**不自动改**（避免越权）。

### 17.4 Systemd 安全加固

见 §14.1 中的 `NoNewPrivileges`、`ProtectSystem=strict` 等。这些设置确保即使 backup-agent 进程被注入恶意代码，也无法：

- 提权
- 写入系统目录（只能写白名单路径）
- 访问 /home
- 加载内核模块
- 执行内存中的代码

---

## 18. 部署

### 18.1 前置依赖

```bash
apt update && apt install -y python3.11 python3.11-venv curl acl
# 安装 uv
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 18.2 一键安装脚本 (`deploy/install.sh`)

```bash
#!/usr/bin/env bash
set -euo pipefail

APP_NAME="backup-agent"
APP_DIR="/usr/local/lib/${APP_NAME}"
CONFIG_DIR="/etc/${APP_NAME}"
STATE_DIR="/var/lib/${APP_NAME}"
LOG_DIR="/var/log/${APP_NAME}"
SERVICE_FILE="/etc/systemd/system/${APP_NAME}.service"

echo "=== Installing ${APP_NAME} ==="

# 1. 创建专用用户
if ! id -u backup &>/dev/null; then
    useradd --system --shell /usr/sbin/nologin --home-dir "${STATE_DIR}" backup
    echo "[ok] user 'backup' created"
fi

# 2. 创建目录
install -d -o root  -g backup -m 0750 "${CONFIG_DIR}"
install -d -o backup -g backup -m 0750 "${STATE_DIR}"
install -d -o backup -g backup -m 0750 "${STATE_DIR}/locks"
install -d -o backup -g backup -m 0750 "${LOG_DIR}"
install -d -o root  -g backup -m 0755 "${APP_DIR}"
echo "[ok] directories created"

# 3. 部署代码
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
rsync -a --delete \
    --exclude='.git' \
    --exclude='__pycache__' \
    --exclude='.mypy_cache' \
    --exclude='.pytest_cache' \
    --exclude='.ruff_cache' \
    "${SCRIPT_DIR}/" "${APP_DIR}/src/"
echo "[ok] source deployed"

# 4. 虚拟环境 + 依赖
cd "${APP_DIR}"
if [ ! -d ".venv" ]; then
    uv venv --python python3.11 .venv
fi
uv pip install --python .venv/bin/python -e "${APP_DIR}/src/"
echo "[ok] venv + deps installed"

# 5. 配置文件
if [ ! -f "${CONFIG_DIR}/config.toml" ]; then
    install -o root -g backup -m 0640 \
        "${APP_DIR}/src/deploy/config.example.toml" \
        "${CONFIG_DIR}/config.toml"
    echo "[!!] config.toml installed from example — edit before starting!"
else
    echo "[ok] config.toml already exists, not overwriting"
fi

# 6. 校验配置
"${APP_DIR}/.venv/bin/python" -m backup_agent validate \
    --config "${CONFIG_DIR}/config.toml" || {
    echo "[!!] config validation failed — fix before starting"
}

# 7. systemd unit
install -o root -g root -m 0644 \
    "${APP_DIR}/src/deploy/backup-agent.service" \
    "${SERVICE_FILE}"

# 8. 生成 ReadWritePaths / ReadOnlyPaths override
mkdir -p /etc/systemd/system/${APP_NAME}.service.d
"${APP_DIR}/.venv/bin/python" -c "
import tomllib, pathlib, sys
cfg = tomllib.loads(pathlib.Path(sys.argv[1]).read_text())
srcs = set(); dsts = set()
for j in cfg.get('jobs', []):
    srcs.add(j['source'])
    dsts.add(j['destination'])
print('[Service]')
if srcs:
    print('ReadOnlyPaths=' + ' '.join(sorted(srcs)))
dsts.update(['${STATE_DIR}', '${LOG_DIR}'])
print('ReadWritePaths=' + ' '.join(sorted(dsts)))
" "${CONFIG_DIR}/config.toml" > "/etc/systemd/system/${APP_NAME}.service.d/paths.conf"

systemctl daemon-reload
echo "[ok] systemd configured"

# 9. 权限提示
echo ""
echo "=== Post-install checklist ==="
echo "1. Edit ${CONFIG_DIR}/config.toml"
echo "2. Ensure 'backup' user can read source directories:"
for src in $("${APP_DIR}/.venv/bin/python" -c "
import tomllib, pathlib, sys
cfg = tomllib.loads(pathlib.Path(sys.argv[1]).read_text())
for j in cfg.get('jobs', []):
    print(j['source'])
" "${CONFIG_DIR}/config.toml"); do
    echo "   setfacl -R -m u:backup:rX ${src}"
done
echo "3. systemctl enable --now ${APP_NAME}"
echo "4. journalctl -u ${APP_NAME} -f"
echo ""
echo "=== Done ==="
```

### 18.3 卸载脚本 (`deploy/uninstall.sh`)

```bash
#!/usr/bin/env bash
set -euo pipefail

APP_NAME="backup-agent"

echo "=== Uninstalling ${APP_NAME} ==="

systemctl stop "${APP_NAME}" 2>/dev/null || true
systemctl disable "${APP_NAME}" 2>/dev/null || true
rm -f "/etc/systemd/system/${APP_NAME}.service"
rm -rf "/etc/systemd/system/${APP_NAME}.service.d"
systemctl daemon-reload

echo "[!!] The following are NOT removed (manual cleanup if needed):"
echo "  /etc/${APP_NAME}/        (config)"
echo "  /var/lib/${APP_NAME}/    (state)"
echo "  /var/log/${APP_NAME}/    (logs)"
echo "  /usr/local/lib/${APP_NAME}/  (code + venv)"
echo "  user 'backup'"
echo ""
echo "To fully purge:"
echo "  rm -rf /etc/${APP_NAME} /var/lib/${APP_NAME} /var/log/${APP_NAME} /usr/local/lib/${APP_NAME}"
echo "  userdel backup"
```

### 18.4 升级流程

```bash
cd /path/to/backup-agent-repo
git pull
sudo bash deploy/install.sh
# install.sh 会更新代码和 venv，但不覆盖 config.toml
sudo systemctl restart backup-agent
```

---

## 19. 开发规范

### 19.1 本地开发环境

```bash
git clone <repo>
cd backup-agent
uv venv --python python3.11
source .venv/bin/activate  # 或 uv run 自动激活
uv pip install -e ".[dev]"
```

### 19.2 代码风格

| 项 | 规范 |
|---|---|
| Formatter | `ruff format` |
| Linter | `ruff check` |
| Type check | `mypy --strict src/` |
| 行长 | 120 |
| 引号 | 双引号 |
| docstring | 不写，除非公开 API（一行） |
| 类型注解 | 全量（strict mode） |

### 19.3 Git 工作流

- `main` 分支：稳定版
- 功能分支：`feat/<name>` → PR → merge
- commit message 格式：`<type>: <summary>`，type ∈ `{feat, fix, refactor, test, docs, ci, chore}`

### 19.4 Makefile

```makefile
.PHONY: lint test typecheck format dev clean

lint:
	uv run ruff check src/ tests/

format:
	uv run ruff format src/ tests/

typecheck:
	uv run mypy --strict src/

test:
	uv run pytest tests/ -v --tb=short

test-cov:
	uv run pytest tests/ -v --cov=backup_agent --cov-report=term-missing --cov-report=html

dev:
	uv run python -m backup_agent run --config deploy/config.example.toml

validate:
	uv run python -m backup_agent validate --config deploy/config.example.toml

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	rm -rf .mypy_cache .pytest_cache .ruff_cache htmlcov .coverage

all: format lint typecheck test
```

---

## 20. 测试计划

### 20.1 测试金字塔

| 层 | 数量 | 覆盖 |
|---|---|---|
| 单元测试 | ~80 | 排除规则 30+, 配置校验 15+, manifest 5+, retention 10+, walker 10+, 命名 5+, utils 5+ |
| 集成测试 | ~15 | 完整备份流程、恢复流程、中断恢复、磁盘满 |
| 属性测试 | ~5 | exclusion 的 hypothesis 测试（随机路径 + 随机规则） |

### 20.2 重点测试：排除规则 (`test_exclusion.py`)

每个 case 独立、可用名字描述：

```python
class TestExcluder:
    def test_empty_rules_exclude_nothing(self): ...
    def test_prefix_logs_slash(self): ...
    def test_prefix_without_trailing_slash_auto_appended(self): ...
    def test_prefix_absolute_rejected_at_schema(self): ...
    def test_glob_star_log(self): ...
    def test_glob_doublestar_log(self): ...
    def test_dir_glob_node_modules_prunes_subtree(self): ...
    def test_dir_glob_does_not_affect_files(self): ...
    def test_file_glob_does_not_affect_dirs(self): ...
    def test_regex_anchored_at_start(self): ...
    def test_regex_unanchored_matches_anywhere(self): ...
    def test_non_utf8_filename_no_crash(self): ...
    def test_chinese_filename(self): ...
    def test_case_sensitive(self): ...
    def test_invalid_glob_rejected(self): ...
    def test_invalid_regex_rejected(self): ...
    def test_deep_nested_path_performance(self): ...
    def test_symlink_uses_link_path_not_target(self): ...
    def test_multiple_rules_or_union(self): ...
    def test_prefix_and_glob_no_double_count(self): ...

    # hypothesis
    @given(st.binary(min_size=1, max_size=255).filter(lambda b: b"\0" not in b and b"/" not in b))
    def test_random_filename_no_crash(self, name: bytes): ...
```

### 20.3 集成测试：完整备份 (`test_full_backup.py`)

```python
def test_full_backup_and_restore(tmp_path):
    """
    1. 在 tmp_path/source 下构建包含以下内容的目录树:
       - 普通文件（各种大小: 0B, 1B, 1MB, 100MB）
       - 深层嵌套 (20 级)
       - 中文/日文文件名
       - bytes 非 UTF-8 文件名（os.makedirs(bytes)）
       - 符号链接（正常、指向不存在、循环）
       - 权限拒绝文件 (chmod 000)
       - 空目录
       - .log 文件（应被排除）
    2. 配置 job 排除 **/*.log
    3. 运行 BackupEngine
    4. 验证:
       - archive 是有效的 tar.zst
       - 解压后文件内容、权限、mtime 一致
       - .log 文件未被打包
       - 权限拒绝文件被跳过（stats.skipped_error_count > 0）
       - manifest.json 内容与实际一致
       - .sha256 校验通过
    """

def test_disk_full_during_backup(tmp_path):
    """
    使用 fallocate 创建小 tmpfs 挂载，让写入中途 ENOSPC
    验证: .part 被清理，状态为 failed，不影响其他 job
    """

def test_restart_cleans_part_files(tmp_path):
    """
    手动创建 .part 文件，然后启动 preflight
    验证: .part 被删除，有 WARNING 日志
    """
```

### 20.4 CI

```yaml
# .github/workflows/ci.yml (或 Gitea/GitLab 等)
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv venv --python python${{ matrix.python }}
      - run: uv pip install -e ".[dev]"
      - run: uv run ruff check src/ tests/
      - run: uv run ruff format --check src/ tests/
      - run: uv run mypy --strict src/
      - run: uv run pytest tests/ -v --tb=short --cov=backup_agent
```

---

## 21. Git 相关文件

### 21.1 `.gitignore`

```gitignore
# Python
__pycache__/
*.py[cod]
*$py.class
*.so
*.egg-info/
dist/
build/
*.egg

# Virtual environments
.venv/
venv/
ENV/

# uv
# uv.lock 应该提交，不忽略

# IDE
.idea/
.vscode/
*.swp
*.swo
*~

# Type checking / lint cache
.mypy_cache/
.ruff_cache/
.pytest_cache/
.coverage
htmlcov/

# OS
.DS_Store
Thumbs.db

# Backup agent runtime (不应出现在开发目录，双保险)
*.part
state.json
*.lock

# 真实配置（不提交，只提交 example）
config.toml
!deploy/config.example.toml
```

### 21.2 `.gitattributes`

```gitattributes
# 强制 LF
* text=auto eol=lf

# 确保 Python 和配置文件用 LF
*.py text eol=lf
*.toml text eol=lf
*.md text eol=lf
*.sh text eol=lf
*.yml text eol=lf
*.yaml text eol=lf
*.json text eol=lf
*.ini text eol=lf
*.cfg text eol=lf
*.txt text eol=lf
Makefile text eol=lf

# 二进制
*.tar.zst binary
*.gz binary
*.zip binary
*.png binary
```

---

## 22. 未来扩展（路线图）

| 版本 | 功能 | 估计工作量 |
|---|---|---|
| v1.0 | 本文档全部内容（本地备份 + 清理 + systemd + 日志） | ~2 周 |
| v1.1 | SSHStorage（rsync over ssh） | 3 天 |
| v1.2 | S3Storage（boto3） | 3 天 |
| v1.3 | WebhookNotifier（POST JSON） | 1 天 |
| v1.4 | 增量备份（rsync --link-dest 或自实现 snapshot） | 1 周 |
| v1.5 | 加密后端（age/gpg 对称加密管道） | 2 天 |
| v2.0 | Web Dashboard（Flask/FastAPI + htmx，查看状态和日志） | 1 周 |

扩展时只需实现新的 `StorageBackend` / `Notifier` 子类，注册到工厂函数，配置文件加一个 `type` 字段。无需改主流程。

---

## 附录 A: `pyproject.toml` 模板

```toml
[project]
name = "backup-agent"
version = "1.0.0"
description = "Automated local backup daemon with retention management"
requires-python = ">=3.11,<3.13"
license = {text = "MIT"}

dependencies = [
    "pydantic>=2.5,<3",
    "apscheduler>=3.10,<4",
    "zstandard>=0.22",
    "structlog>=24",
    "click>=8.1",
]

[project.optional-dependencies]
dev = [
    "pytest>=8",
    "pytest-cov>=5",
    "hypothesis>=6.100",
    "ruff>=0.6",
    "mypy>=1.11",
]

[project.scripts]
backup-agent = "backup_agent.cli:cli"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/backup_agent"]

[tool.ruff]
line-length = 120
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "W", "I", "UP", "B", "SIM", "RUF"]

[tool.ruff.format]
quote-style = "double"

[tool.mypy]
strict = true
python_version = "3.11"

[tool.pytest.ini_options]
testpaths = ["tests"]
```

---

## 附录 B: systemd unit 模板

（完整内容见 §14.1，此处不重复）

---

## 附录 C: 完整配置示例 (`deploy/config.example.toml`)

```toml
# ============================================================================
# backup-agent 配置文件
# 复制此文件到 /etc/backup-agent/config.toml 并按需修改
# ============================================================================

# ---------- 全局 Agent 配置 ----------

[agent]
state_file              = "/var/lib/backup-agent/state.json"
lock_dir                = "/var/lib/backup-agent/locks"
log_file                = "/var/log/backup-agent/agent.log"
log_level               = "INFO"           # DEBUG / INFO / WARNING / ERROR
log_max_bytes           = 52428800         # 50 MiB
log_backup_count        = 10
timezone                = "Asia/Shanghai"
scheduler_max_workers   = 4
scheduler_misfire_grace_sec = 3600


# ---------- 所有 Job 的默认值（可被 job 级别覆盖） ----------

[defaults]
compression_level       = 3               # zstd 1-22, 推荐 3
compression_threads     = 0               # 0 = auto
retention_keep_days     = 30
retention_keep_count    = 0               # 0 = 不限数量
min_free_bytes          = 1073741824      # 1 GiB
min_free_percent        = 5.0
follow_symlinks         = false
one_file_system         = true
archive_name_template   = "{job}-{timestamp}.tar.zst"
timestamp_format        = "%Y%m%dT%H%M%S"


# ============================================================================
# Job 定义（可定义多个 [[jobs]]）
# ============================================================================

# ---------- 示例 1: 备份 /etc ----------

[[jobs]]
name        = "etc-backup"
source      = "/etc"
destination = "/mnt/backup/etc"
enabled     = true
run_on_start = false

[jobs.schedule]
cron = "0 3 * * *"                        # 每天凌晨 3 点

[jobs.retention]
keep_days  = 30
keep_count = 10
cleanup_interval_seconds = 86400          # 每天清理一次

[jobs.exclude]
file_globs    = ["**/*.swp", "**/*~"]
dir_globs     = []
regexes       = []
path_prefixes = []


# ---------- 示例 2: 备份网站数据 ----------

[[jobs]]
name        = "website-data"
source      = "/var/www/mysite"
destination = "/mnt/backup/website"
enabled     = true
compression_level = 5                     # 网站数据压缩率更高

[jobs.schedule]
interval_seconds = 21600                  # 每 6 小时

[jobs.retention]
keep_days  = 60
keep_count = 20
cleanup_interval_seconds = 43200          # 每 12 小时清理

[jobs.exclude]
file_globs    = [
    "**/*.log",
    "**/*.tmp",
    "**/*.cache",
    "**/.DS_Store",
    "**/Thumbs.db",
]
dir_globs     = [
    "**/node_modules",
    "**/__pycache__",
    "**/.git",
    "**/vendor",
]
regexes       = [
    "^uploads/tmp/",
]
path_prefixes = [
    "cache/",
    "logs/",
    "tmp/",
]


# ---------- 示例 3: 备份用户数据（大目录，低频） ----------

[[jobs]]
name        = "user-data"
source      = "/home/app/data"
destination = "/mnt/backup/userdata"
enabled     = true
compression_level = 1                     # 大文件用最快压缩
min_free_bytes = 5368709120               # 5 GiB
min_free_percent = 10.0

[jobs.schedule]
cron = "0 4 * * 0"                        # 每周日凌晨 4 点

[jobs.retention]
keep_days  = 90
keep_count = 5
cleanup_interval_seconds = 86400

[jobs.exclude]
file_globs    = ["**/*.log", "**/*.pid"]
dir_globs     = ["**/.cache", "**/tmp"]
regexes       = []
path_prefixes = []
```

---

## 附录 D: 异常→动作速查表

供开发时快速查阅，每行对应一个 `try/except` 块的处理逻辑：

| 位置 | 捕获的异常 | 动作 | 备注 |
|---|---|---|---|
| `walker` → `os.scandir(dir)` | `PermissionError` | `on_error(path, e)` → skip dir | 不进入，不 yield |
| `walker` → `entry.stat()` | `OSError` | `on_error(path, e)` → skip entry | |
| `archiver.add()` → `open(file)` | `PermissionError` / `FileNotFoundError` | skip + `skipped_error_count++` | |
| `archiver.add()` → `read(file)` | `OSError(EIO)` | skip + close partial tar entry | tar 写入 0 字节体 |
| `archiver.add()` → `read(file)` | `OSError(ENOSPC)` | **不 skip**，抛出到 BackupEngine | 磁盘满是全局错误 |
| `archiver.close()` | `OSError(ENOSPC)` | 抛出到 BackupEngine | 写 end-of-archive 也可能满 |
| `BackupEngine.run()` finally | `OSError` on `unlink(.part)` | log ERROR，继续 | `.part` 残留等下次启动清理 |
| `storage.finalize()` → `rename` | `OSError` | 抛 `StorageError` | 同 fs rename 失败极罕见 |
| `state.update()` | `OSError` | log ERROR，**不回滚 archive** | archive 已在磁盘 |
| `notifier.*()` | `Exception` | log WARNING，吞掉 | 通知失败不影响备份 |
| `scheduler` job 函数 | `Exception`（未被上层捕获的） | APScheduler 捕获，log ERROR | job 不会因此从调度器中移除 |
| `main` → `scheduler.start()` | `KeyboardInterrupt` | graceful shutdown | |
| `main` → top level | `Exception` | log CRITICAL + `exit(2)` | systemd `Restart=on-failure` |

---

## 附录 E: 开发环境快速启动

```bash
# 1. 克隆
git clone <repo-url> && cd backup-agent

# 2. 创建虚拟环境 + 安装
uv venv --python python3.11
uv pip install -e ".[dev]"

# 3. 校验配置
uv run backup-agent validate --config deploy/config.example.toml

# 4. 干跑
uv run backup-agent dryrun --job etc-backup --config deploy/config.example.toml

# 5. 跑测试
make test

# 6. 完整检查
make all  # format + lint + typecheck + test

# 7. 本地调试运行（前台，Ctrl+C 停止）
uv run backup-agent run --config deploy/config.example.toml
```

---

*文档结束。最后更新：2026-04-18 17:25*
