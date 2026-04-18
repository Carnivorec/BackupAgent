# backup-agent

> 面向 Linux 主机的本地目录备份守护进程。按计划把目录流式打包为 `.tar.zst`，生成 `.sha256` 与 `.manifest.json`，并按保留策略清理旧备份。项目统一使用 `uv` 管理 Python 环境与依赖，既支持 `systemd` 部署，也提供本地开发脚本。

## 适用场景

- 备份 `/etc`、应用配置、站点目录、业务数据目录等本地文件树
- 将备份落到本机其他挂载点、数据盘或已挂载的备份目录
- 一台机器上配置多个独立 job，分别定义计划、保留和排除规则
- 需要可审计的产物：压缩包、校验文件、摘要清单、结构化日志

## 非目标

当前项目不是对象存储同步器，也不是去重备份、增量块存储或端到端加密方案。它专注于：**单机、本地目录、可验证产物、可运维部署**。

## 核心特性

- **TOML 配置驱动**：`agent` / `defaults` / `jobs` 三层结构，适合多任务统一管理
- **多计划调度**：每个 job 支持 `interval_seconds` 或 `cron`，并可设置 `run_on_start`
- **流式归档**：使用 `tar + zstd` 直接输出 `.tar.zst`，避免先完整落盘再压缩
- **备份摘要**：每次备份产出 `.sha256` 与 `.manifest.json`，可选 `.manifest.ndjson.zst` 文件级清单
- **排除规则**：支持 `file_globs`、`dir_globs`、`regexes`、`path_prefixes`
- **保留策略**：按天数 / 个数清理旧备份，并检查最小剩余磁盘容量 / 百分比
- **结构化日志**：JSON 文件日志 + `systemd journal`，便于日志采集与排障
- **运维命令**：支持 `validate`、`run`、`run-once`、`dryrun`、`status`
- **热重载**：守护进程支持重新加载配置并重新编排任务

## 备份产物说明

一次成功备份通常会得到以下文件：

```text
<destination>/
├── <archive>.tar.zst
├── <archive>.tar.zst.sha256
├── <archive>.tar.zst.manifest.json
└── <archive>.tar.zst.manifest.ndjson.zst   # 仅在 manifest_include_entries=true 时生成
```

其中：

- `.tar.zst`：实际备份归档
- `.sha256`：GNU 兼容格式的 SHA-256 校验侧车文件
- `.manifest.json`：本次备份摘要，包含 job 名称、主机名、开始/结束时间、统计信息、配置摘要等
- `.manifest.ndjson.zst`：可选的逐文件条目清单，适合审计和后续分析

## 项目结构

```text
backup-agent/
├── src/backup_agent/           # 核心实现
├── tests/                      # 单元与集成测试
├── deploy/                     # systemd 单元、安装脚本、示例配置
├── scripts/                    # 本地一键运行脚本
├── docs/                       # 中文设计、配置与排障文档
├── pyproject.toml              # 项目元数据与工具配置
├── uv.lock                     # 依赖锁文件（应提交到 Git）
├── Makefile                    # 开发常用命令入口
├── .gitignore                  # 仓库忽略规则
└── README.md                   # 项目总览与快速上手
```

重点模块：

- `config/`：配置模型、默认值、校验逻辑
- `engine/`：遍历、排除、归档、manifest / sha256 生成
- `jobs/`：单个 job 执行与结果汇总
- `retention/`：旧备份清理策略
- `scheduler/`：APScheduler 封装与任务注册
- `state/`：运行状态持久化、锁文件管理
- `notify/`：通知接口与日志通知实现
- `storage/`：存储后端抽象，目前内置本地文件系统实现

## 环境要求

### 运行环境

- Python `3.11`
- `uv`
- Linux 主机（生产部署脚本默认依赖 `systemd`）

### 开发环境

- Windows / Linux 都可做本地开发
- 统一使用 `uv` 创建虚拟环境并安装依赖
- 仓库内 `uv.lock` **需要纳入版本控制**，用于固定依赖解析结果

## 快速开始

### 方式一：使用一键脚本

**PowerShell（Windows）**

```powershell
.\scripts\run-dev.ps1
```

**Bash（Linux / macOS / WSL）**

```bash
./scripts/run-dev.sh
```

这两个脚本都会自动：

1. 检查 `uv` 是否可用
2. 不存在时创建 `.venv`
3. 安装 `.[dev]` 依赖
4. 使用 `deploy/config.example.toml` 启动守护进程

### 方式二：手动运行

**Windows PowerShell**

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
uv run backup-agent validate --config deploy/config.example.toml
uv run backup-agent run --config deploy/config.example.toml
```

**Linux / Bash**

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
uv run backup-agent validate --config deploy/config.example.toml
uv run backup-agent run --config deploy/config.example.toml
```

## 配置概览

示例配置见：`deploy/config.example.toml`

完整说明见：[`docs/configuration.md`](docs/configuration.md)

配置由三部分组成：

### 1. `[agent]`

控制守护进程级别行为，例如：

- `state_file`：状态文件路径
- `lock_dir`：任务锁目录
- `log_file`：JSON 日志文件路径
- `timezone`：调度时区
- `scheduler_max_workers`：调度线程池大小
- `scheduler_misfire_grace_sec`：计划错过后的补偿窗口
- `manifest_include_entries`：是否生成逐文件清单
- `shutdown_timeout_sec`：优雅退出等待上限

### 2. `[defaults]`

为所有 job 提供默认值，例如：

- 压缩级别与线程数
- 默认保留天数 / 保留数量
- 最小剩余磁盘阈值
- 是否跟随符号链接
- 是否限制单文件系统
- 归档命名模板与时间格式

### 3. `[[jobs]]`

每个 job 至少需要：

- `name`
- `source`
- `destination`
- `schedule.interval_seconds` **或** `schedule.cron`（二选一）

常用补充字段：

- `enabled`
- `run_on_start`
- `retention.keep_days`
- `retention.keep_count`
- `retention.cleanup_interval_seconds`
- `exclude.file_globs`
- `exclude.dir_globs`
- `exclude.regexes`
- `exclude.path_prefixes`

### 归档命名模板占位符

`archive_name_template` 支持以下占位符：

- `{job}`
- `{timestamp}`
- `{host}`
- `{date}`
- `{time}`

默认值为：

```toml
archive_name_template = "{job}-{timestamp}.tar.zst"
timestamp_format = "%Y%m%dT%H%M%S"
```

## CLI 命令速查

### 校验配置

```bash
uv run backup-agent validate --config deploy/config.example.toml
```

### 启动守护进程

```bash
uv run backup-agent run --config deploy/config.example.toml
```

### 只执行一次某个 job

```bash
uv run backup-agent run-once --config deploy/config.example.toml --job etc-backup
```

### 预览匹配 / 排除结果

```bash
uv run backup-agent dryrun --config deploy/config.example.toml --job etc-backup --limit 50
```

### 查看状态摘要

```bash
uv run backup-agent status --config deploy/config.example.toml
```

状态输出会展示每个 job 最近一次：

- 运行状态
- 归档文件名
- 文件大小
- 运行时间
- 持续时长

## 部署到 Linux / systemd

仓库提供了：

- `deploy/install.sh`：安装脚本
- `deploy/backup-agent.service`：systemd 单元文件
- `deploy/config.example.toml`：示例配置

### 推荐部署流程

```bash
sudo bash deploy/install.sh
sudo editor /etc/backup-agent/config.toml
sudo systemctl enable --now backup-agent
sudo systemctl status backup-agent
```

安装脚本会自动：

- 创建 `backup` 系统用户（若不存在）
- 创建 `/etc/backup-agent`、`/var/lib/backup-agent`、`/var/log/backup-agent`
- 同步仓库内容到 `/usr/local/lib/backup-agent`
- 创建 `.venv` 并安装项目
- 校验配置
- 安装并刷新 `systemd` 服务
- 根据配置自动生成 `ReadOnlyPaths` / `ReadWritePaths` override

### 常用 systemd 运维命令

```bash
sudo systemctl start backup-agent
sudo systemctl stop backup-agent
sudo systemctl restart backup-agent
sudo systemctl reload backup-agent
sudo journalctl -u backup-agent -f
```

其中 `reload` 会触发配置重载与任务重新编排。

## 开发工作流

### 常用 Make 目标

```bash
make format
make lint
make typecheck
make test
make test-cov
make validate
make all
```

对应行为：

- `format`：`ruff format`
- `lint`：`ruff check`
- `typecheck`：`mypy --strict`
- `test`：运行全部测试
- `test-cov`：生成终端覆盖率并输出 `htmlcov/`
- `validate`：校验示例配置
- `all`：依次执行格式化、Lint、类型检查、测试

### 清理开发产物

```bash
make clean
```

该命令会把以下目录 / 文件移动到仓库根目录的 `.delete/`，而不是直接删除：

- `.mypy_cache`
- `.pytest_cache`
- `.ruff_cache`
- `htmlcov`
- `.coverage`

## Git 与仓库卫生

当前仓库约定：

- **提交**：源码、测试、部署脚本、文档、`uv.lock`
- **忽略**：`.venv/`、缓存目录、根目录 `.delete/`、运行期 `state.json`、`.part`、真实 `config.toml`
- **不要提交**：本机生成的临时文件、运行状态、私有配置、日志缓存

这意味着：

- `uv.lock` 是依赖锁文件，**应该跟随代码一起提交**
- `config.toml` 不提交，只提交 `deploy/config.example.toml`
- 执行 `make clean` 后出现的根目录 `.delete/` 不应进入版本控制

## 故障排查

更多细节见：[`docs/troubleshooting.md`](docs/troubleshooting.md)

### 1. `validate` 失败

优先检查：

- 路径是否为绝对路径
- `source` 是否存在且可读
- `destination` 是否可写
- `schedule` 是否只设置了一种模式
- `regex` / `glob` 是否合法

### 2. 任务一直失败

先看：

```bash
journalctl -u backup-agent -f
uv run backup-agent status --config /etc/backup-agent/config.toml
```

重点排查：

- 目标磁盘空间不足
- `backup` 用户没有读取源目录权限
- 源目录或目标挂载点不可用
- 保留策略或最低磁盘阈值过严

### 3. 残留 `.part` / 清理产物

运行过程中出现中断时，临时文件或待清理产物会被转移到相邻 `.delete/` 目录，便于排查，而不是直接硬删除。

## 文档索引

- [`docs/configuration.md`](docs/configuration.md)：配置字段与状态输出说明
- [`docs/troubleshooting.md`](docs/troubleshooting.md)：常见故障与排障命令
- [`docs/design.md`](docs/design.md)：设计文档、实现取舍与目录结构说明

---

**文档更新时间**：2026-04-18 11:28:35

**本次更新摘要**：

- 扩展 README，覆盖使用者与开发者两类读者
- 增补配置、CLI、部署、开发流程、排障与仓库卫生说明
- 明确 `uv.lock` 需要提交、运行期产物与缓存目录需要忽略