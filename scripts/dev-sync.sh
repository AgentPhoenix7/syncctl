#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_HOME="$HOME/.local/share/syncctl"
APP_CODE_DIR="$APP_HOME/app"
APP_CONFIG_DIR="$APP_HOME/config"
SYSTEMD_DIR="$HOME/.config/systemd/user"

mkdir -p "$APP_HOME" "$APP_CODE_DIR" "$APP_CONFIG_DIR" "$SYSTEMD_DIR"

echo "==> syncing code"
rsync -a --delete "$PROJECT_ROOT/syncctl/" "$APP_CODE_DIR/syncctl/"

echo "==> syncing systemd service"
cp "$PROJECT_ROOT/systemd/syncctl.service" "$SYSTEMD_DIR/syncctl.service"

echo "==> keeping user config unless missing"
[[ -f "$APP_CONFIG_DIR/config.json" ]] || cp "$PROJECT_ROOT/config/config.json" "$APP_CONFIG_DIR/config.json"
[[ -f "$APP_CONFIG_DIR/ignore" ]] || cp "$PROJECT_ROOT/config/ignore" "$APP_CONFIG_DIR/ignore"

echo "==> reinstalling python dependencies"
python3 -m pip install --user -r "$PROJECT_ROOT/requirements.txt"

echo "==> reloading systemd"
systemctl --user daemon-reload

if systemctl --user is-active --quiet syncctl; then
    echo "==> restarting daemon"
    systemctl --user restart syncctl
else
    echo "==> daemon not running, not restarting"
fi

echo "Done."