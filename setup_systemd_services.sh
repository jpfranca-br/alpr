#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "This script must be run as root. Try: sudo $0" >&2
  exit 1
fi

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"

if [[ -z "${PYTHON_BIN:-}" ]]; then
  if [[ -x "${REPO_DIR}/.venv/bin/python" ]]; then
    PYTHON_BIN="${REPO_DIR}/.venv/bin/python"
  elif [[ -x "${REPO_DIR}/venv/bin/python" ]]; then
    PYTHON_BIN="${REPO_DIR}/venv/bin/python"
  elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
  else
    PYTHON_BIN="/usr/bin/env python3"
  fi
fi
ALPR_USER="${ALPR_USER:-${SUDO_USER:-$(whoami)}}"
CRM_USER="${CRM_USER:-$ALPR_USER}"
ALPR_ENV_FILE="${ALPR_ENV_FILE:-$REPO_DIR/.env}"
CRM_ENV_FILE="${CRM_ENV_FILE:-$ALPR_ENV_FILE}"

cat > /etc/systemd/system/alpr.service <<SERVICE
[Unit]
Description=ALPR HTTP service
After=network.target

[Service]
Type=simple
User=${ALPR_USER}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=-${ALPR_ENV_FILE}
ExecStart=${PYTHON_BIN} ${REPO_DIR}/alpr/alpr.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
SERVICE

cat > /etc/systemd/system/crm.service <<SERVICE
[Unit]
Description=CRM webhook receiver for ALPR events
After=network.target

[Service]
Type=simple
User=${CRM_USER}
WorkingDirectory=${REPO_DIR}/crm
EnvironmentFile=-${CRM_ENV_FILE}
ExecStart=${PYTHON_BIN} ${REPO_DIR}/crm/crm.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
SERVICE

systemctl daemon-reload
systemctl enable --now alpr.service
systemctl enable --now crm.service

echo "Systemd services alpr.service and crm.service have been installed and started."
