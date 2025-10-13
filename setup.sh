#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "This script must be run as root. Try: sudo $0" >&2
  exit 1
fi

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
ENV_FILE="${ENV_FILE:-$REPO_DIR/.env}"
VENV_DIR="${VENV_DIR:-$REPO_DIR/.venv}"
SERVICE_USER="${SERVICE_USER:-${SUDO_USER:-$(whoami)}}"
PYTHON_BIN="${PYTHON_BIN:-$VENV_DIR/bin/python}"
EDITOR_CMD="${EDITOR_CMD:-nano}"

log() {
  printf '\n[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

require_command() {
  local cmd="$1"
  local suggestion="${2:-}"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    if [[ -n "$suggestion" ]]; then
      echo "Missing required command '$cmd'. $suggestion" >&2
    else
      echo "Missing required command '$cmd'." >&2
    fi
    exit 1
  fi
}

install_with_apt() {
  local packages=("$@")
  if [[ ${#packages[@]} -eq 0 ]]; then
    return
  fi

  if ! command -v apt-get >/dev/null 2>&1; then
    echo "Automatic installation requires apt-get. Install ${packages[*]} manually and re-run." >&2
    exit 1
  fi

  log "Installing packages: ${packages[*]}"
  apt-get update
  apt-get install -y "${packages[@]}"
}

ensure_dependencies() {
  local packages=()

  if command -v python3 >/dev/null 2>&1; then
    if ! python3 -m venv --help >/dev/null 2>&1; then
      packages+=(python3-venv)
    fi
  else
    packages+=(python3 python3-venv)
  fi

  if ! command -v pip3 >/dev/null 2>&1; then
    packages+=(python3-pip)
  fi

  if ! command -v "$EDITOR_CMD" >/dev/null 2>&1; then
    packages+=(nano)
  fi

  install_with_apt "${packages[@]}"
}

create_virtualenv() {
  if [[ ! -d "$VENV_DIR" ]]; then
    log "Creating virtual environment in $VENV_DIR"
    python3 -m venv "$VENV_DIR"
  else
    log "Virtual environment already exists at $VENV_DIR"
  fi

  require_command "$PYTHON_BIN" "Expected Python interpreter at $PYTHON_BIN. Set PYTHON_BIN to override."

  log "Upgrading pip inside the virtual environment"
  "$PYTHON_BIN" -m pip install --upgrade pip

  log "Installing Python dependencies from requirements.txt"
  "$PYTHON_BIN" -m pip install -r "$REPO_DIR/requirements.txt"
}

edit_env_file() {
  if [[ ! -f "$ENV_FILE" ]]; then
    log "Creating environment file at $ENV_FILE"
    printf 'PLATEREC_TOKEN=your_api_token_here\n' > "$ENV_FILE"
    chown "$SERVICE_USER":"$SERVICE_USER" "$ENV_FILE" || true
  fi

  log "Opening $ENV_FILE in $EDITOR_CMD. Save and exit to continue."
  "$EDITOR_CMD" "$ENV_FILE"
}

write_service() {
  local name="$1"
  local description="$2"
  local workdir="$3"
  local exec_cmd="$4"

  cat > "/etc/systemd/system/${name}.service" <<SERVICE
[Unit]
Description=${description}
After=network.target

[Service]
Type=simple
User=${SERVICE_USER}
WorkingDirectory=${workdir}
EnvironmentFile=-${ENV_FILE}
ExecStart=${exec_cmd}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
SERVICE
}

setup_systemd_services() {
  require_command systemctl "Install systemd (systemctl) or run this script on a systemd-based distribution."
  log "Writing systemd unit files"
  write_service "capture" "ALPR capture web UI" "$REPO_DIR/capture" "$PYTHON_BIN $REPO_DIR/capture/capture.py"
  write_service "alpr" "ALPR HTTP service" "$REPO_DIR" "$PYTHON_BIN $REPO_DIR/alpr/alpr.py"
  write_service "crm" "ALPR CRM service" "$REPO_DIR/crm" "$PYTHON_BIN $REPO_DIR/crm/crm.py"

  log "Reloading systemd and enabling services"
  systemctl daemon-reload
  systemctl enable --now capture.service
  systemctl enable --now alpr.service
  systemctl enable --now crm.service
}

main() {
  log "Ensuring required system packages are installed"
  ensure_dependencies

  create_virtualenv
  edit_env_file
  setup_systemd_services

  log "Setup complete. Services capture, alpr, and crm are running."
}

main "$@"
