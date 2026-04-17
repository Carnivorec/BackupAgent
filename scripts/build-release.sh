#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${ROOT_DIR}/dist"
DELETE_DIR="${DIST_DIR}/.delete"
RELEASE_NAME="backup-agent-release.tar.gz"
RELEASE_PATH="${DIST_DIR}/${RELEASE_NAME}"

mkdir -p "${DIST_DIR}" "${DELETE_DIR}"
if [ -f "${RELEASE_PATH}" ]; then
  mv "${RELEASE_PATH}" "${DELETE_DIR}/${RELEASE_NAME}.$(date +%s)"
fi

cd "${ROOT_DIR}"
uv build

tar   --exclude='.git'   --exclude='.worktrees'   --exclude='.venv'   --exclude='dist/.delete'   -czf "${RELEASE_PATH}"   pyproject.toml README.md LICENSE Makefile src deploy scripts tests docs .python-version .gitattributes .gitignore

echo "Release created at ${RELEASE_PATH}"
