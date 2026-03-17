#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_HOME="$HOME/.local/share/syncctl"
APP_CODE_DIR="$APP_HOME/app"
APP_CONFIG_DIR="$APP_HOME/config"
APP_RUNTIME_DIR="$APP_HOME/runtime"
APP_LOG_DIR="$APP_RUNTIME_DIR/logs"
BIN_DIR="$HOME/.local/bin"
SYSTEMD_DIR="$HOME/.config/systemd/user"

mkdir -p "$APP_HOME" "$APP_CODE_DIR" "$APP_CONFIG_DIR" "$APP_RUNTIME_DIR" "$APP_LOG_DIR" "$BIN_DIR" "$SYSTEMD_DIR"

echo "==> installing python package files"
rsync -a --delete "$PROJECT_ROOT/syncctl/" "$APP_CODE_DIR/syncctl/"

echo "==> installing default config templates"
[[ -f "$APP_CONFIG_DIR/config.json" ]] || cp "$PROJECT_ROOT/config/config.json" "$APP_CONFIG_DIR/config.json"
[[ -f "$APP_CONFIG_DIR/ignore" ]] || cp "$PROJECT_ROOT/config/ignore" "$APP_CONFIG_DIR/ignore"

echo "==> installing launcher"
cat > "$BIN_DIR/syncctl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
APP_HOME="$HOME/.local/share/syncctl"
export PYTHONPATH="$APP_HOME/app:${PYTHONPATH:-}"
exec python3 -m syncctl.cli "$@"
EOF
chmod +x "$BIN_DIR/syncctl"

echo "==> installing systemd user service"
cp "$PROJECT_ROOT/systemd/syncctl.service" "$SYSTEMD_DIR/syncctl.service"

echo "==> installing python dependencies"
python3 -m pip install --user -r "$PROJECT_ROOT/requirements.txt"

echo "==> reloading systemd"
systemctl --user daemon-reload
systemctl --user enable syncctl >/dev/null 2>&1 || true

echo
echo "Install complete."
echo "Commands:"
echo "  syncctl start"
echo "  syncctl run"
echo "  syncctl status"
echo "  syncctl progress"
echo "  syncctl logs -f"
echo "  syncctl tray"