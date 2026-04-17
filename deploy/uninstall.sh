#!/usr/bin/env bash
set -euo pipefail

APP_NAME="backup-agent"

move_to_delete() {
  local target="$1"
  if [ ! -e "$target" ]; then
    return 0
  fi
  local parent
  parent="$(dirname "$target")"
  local delete_dir="${parent}/.delete"
  mkdir -p "$delete_dir"
  local base
  base="$(basename "$target")"
  local candidate="${delete_dir}/${base}"
  if [ -e "$candidate" ]; then
    local index=1
    while [ -e "${delete_dir}/${base}.${index}" ]; do
      index=$((index + 1))
    done
    candidate="${delete_dir}/${base}.${index}"
  fi
  mv "$target" "$candidate"
}

systemctl stop "${APP_NAME}" 2>/dev/null || true
systemctl disable "${APP_NAME}" 2>/dev/null || true
move_to_delete "/etc/systemd/system/${APP_NAME}.service"
move_to_delete "/etc/systemd/system/${APP_NAME}.service.d"
systemctl daemon-reload

echo "The application data has not been deleted. Review /etc, /var/lib, /var/log and /usr/local/lib manually if needed."
