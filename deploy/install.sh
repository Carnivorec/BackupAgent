#!/usr/bin/env bash
set -euo pipefail

APP_NAME="backup-agent"
APP_DIR="/usr/local/lib/${APP_NAME}"
CONFIG_DIR="/etc/${APP_NAME}"
STATE_DIR="/var/lib/${APP_NAME}"
LOG_DIR="/var/log/${APP_NAME}"
SERVICE_FILE="/etc/systemd/system/${APP_NAME}.service"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required" >&2
  exit 1
fi

echo "==> Installing ${APP_NAME}"

if ! id -u backup >/dev/null 2>&1; then
  useradd --system --shell /usr/sbin/nologin --home-dir "${STATE_DIR}" backup
fi

install -d -o root -g backup -m 0750 "${CONFIG_DIR}"
install -d -o backup -g backup -m 0750 "${STATE_DIR}" "${STATE_DIR}/locks" "${LOG_DIR}"
install -d -o root -g backup -m 0755 "${APP_DIR}"

rsync -a --exclude='.git' --exclude='.worktrees' --exclude='.venv' --exclude='__pycache__' --exclude='.mypy_cache' --exclude='.pytest_cache' --exclude='.ruff_cache' "${REPO_DIR}/" "${APP_DIR}/src/"

cd "${APP_DIR}"
if [ ! -d .venv ]; then
  uv venv --python 3.11 .venv
fi
uv pip install --python .venv/bin/python -e "${APP_DIR}/src[dev]"

if [ ! -f "${CONFIG_DIR}/config.toml" ]; then
  install -o root -g backup -m 0640 "${APP_DIR}/src/deploy/config.example.toml" "${CONFIG_DIR}/config.toml"
fi

"${APP_DIR}/.venv/bin/python" -m backup_agent validate --config "${CONFIG_DIR}/config.toml"
install -o root -g root -m 0644 "${APP_DIR}/src/deploy/backup-agent.service" "${SERVICE_FILE}"
mkdir -p "/etc/systemd/system/${APP_NAME}.service.d"
"${APP_DIR}/.venv/bin/python" - <<'PY' "${CONFIG_DIR}/config.toml" > "/etc/systemd/system/${APP_NAME}.service.d/paths.conf"
import pathlib
import sys
import tomllib

cfg = tomllib.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))
sources = set()
destinations = {"/var/lib/backup-agent", "/var/log/backup-agent"}
for job in cfg.get('jobs', []):
    sources.add(job['source'])
    destinations.add(job['destination'])
print('[Service]')
if sources:
    print('ReadOnlyPaths=' + ' '.join(sorted(sources)))
print('ReadWritePaths=' + ' '.join(sorted(destinations)))
PY

systemctl daemon-reload

echo "Installation complete."
echo "1. Edit ${CONFIG_DIR}/config.toml"
echo "2. Ensure backup user can read each source directory"
echo "3. systemctl enable --now ${APP_NAME}"
