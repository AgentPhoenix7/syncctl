from pathlib import Path
import socket

HOSTNAME = socket.gethostname()

APP_HOME = Path.home() / ".local" / "share" / "syncctl"

APP_CODE_DIR = APP_HOME / "app"
CONFIG_DIR = APP_HOME / "config"
RUNTIME_DIR = APP_HOME / "runtime"
LOG_DIR = RUNTIME_DIR / "logs"
MANIFEST_DIR = RUNTIME_DIR / "manifests"

CONFIG_FILE = CONFIG_DIR / "config.json"
IGNORE_FILE = CONFIG_DIR / "ignore"

QUEUE_FILE = RUNTIME_DIR / "queue.json"
STATE_FILE = RUNTIME_DIR / "state.json"
STATUS_FILE = RUNTIME_DIR / "status.json"
PROGRESS_FILE = RUNTIME_DIR / "progress.json"
LOCK_FILE = RUNTIME_DIR / "lock.json"
DAEMON_PID_FILE = RUNTIME_DIR / "daemon.pid"

LOG_FILE = LOG_DIR / "sync.log"


def ensure_dirs() -> None:
    for d in [APP_HOME, APP_CODE_DIR, CONFIG_DIR, RUNTIME_DIR, LOG_DIR, MANIFEST_DIR]:
        d.mkdir(parents=True, exist_ok=True)