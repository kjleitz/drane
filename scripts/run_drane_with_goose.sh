#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "${SCRIPT_DIR}/.." && pwd)

CONFIG_PATH=${1:-${REPO_ROOT}/drane.yaml}

if [[ ! -f "${CONFIG_PATH}" ]]; then
  echo "drane config not found at ${CONFIG_PATH}" >&2
  exit 1
fi

export PATH="${REPO_ROOT}/.local/bin:${HOME}/.local/bin:${PATH}"
export GOOSE_LOG_DIR="${GOOSE_LOG_DIR:-${REPO_ROOT}/.drane/goose-logs}"
mkdir -p "${GOOSE_LOG_DIR}"

python3.11 -m drane --config "${CONFIG_PATH}" run
