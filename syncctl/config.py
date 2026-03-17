import os
import socket
from pathlib import Path

from .helpers import read_json, write_json_atomic, normalize_source
from .paths import CONFIG_FILE, IGNORE_FILE, ensure_dirs
from .paths import HOSTNAME

DEFAULT_CONFIG = {
    "debounce_seconds": 3,
    "poll_interval_seconds": 1,
    "progress_refresh_seconds": 1,
    "default_log_lines": 50,
    "retry_backoff_seconds": 5,
    "max_retries": 10,
    "conflict_policy": "keep-both",
    "rclone_remote_prefix": "google-drive:machines/{hostname}",
    "sync_pairs": []
}


def bootstrap_defaults() -> None:
    ensure_dirs()
    if not CONFIG_FILE.exists():
        write_json_atomic(CONFIG_FILE, DEFAULT_CONFIG)

    if not IGNORE_FILE.exists():
        IGNORE_FILE.write_text(
            "# one pattern per line\n"
            "*.tmp\n"
            "*.temp\n"
            "*.swp\n"
            "*.swx\n"
            "*~\n"
            ".git/**\n"
            "__pycache__/**\n"
            ".venv/**\n"
            "node_modules/**\n",
            encoding="utf-8",
        )


def load_ignore_patterns() -> list[str]:
    bootstrap_defaults()
    patterns: list[str] = []
    for line in IGNORE_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        patterns.append(line)
    return patterns


def load_config() -> dict:
    bootstrap_defaults()
    cfg = read_json(CONFIG_FILE, DEFAULT_CONFIG)

    hostname = socket.gethostname()
    remote_prefix = str(cfg.get("rclone_remote_prefix", DEFAULT_CONFIG["rclone_remote_prefix"]))
    remote_prefix = remote_prefix.format(hostname=hostname)

    pairs = []
    for item in cfg.get("sync_pairs", []):
        if not isinstance(item, dict):
            continue

        source = normalize_source(str(item.get("source", "")).strip())
        if not source:
            continue

        name = str(item.get("name", "")).strip() or Path(source).name
        destination = str(item.get("destination", "")).strip()
        if not destination:
            destination = f"{remote_prefix}/{name}"

        pairs.append(
            {
                "source": source,
                "destination": destination,
                "enabled": bool(item.get("enabled", True)),
                "watch": bool(item.get("watch", True)),
                "name": name,
            }
        )

    cfg["sync_pairs"] = pairs
    cfg["debounce_seconds"] = int(cfg.get("debounce_seconds", DEFAULT_CONFIG["debounce_seconds"]))
    cfg["poll_interval_seconds"] = float(cfg.get("poll_interval_seconds", DEFAULT_CONFIG["poll_interval_seconds"]))
    cfg["progress_refresh_seconds"] = float(cfg.get("progress_refresh_seconds", DEFAULT_CONFIG["progress_refresh_seconds"]))
    cfg["default_log_lines"] = int(cfg.get("default_log_lines", DEFAULT_CONFIG["default_log_lines"]))
    cfg["retry_backoff_seconds"] = int(cfg.get("retry_backoff_seconds", DEFAULT_CONFIG["retry_backoff_seconds"]))
    cfg["max_retries"] = int(cfg.get("max_retries", DEFAULT_CONFIG["max_retries"]))
    cfg["conflict_policy"] = str(cfg.get("conflict_policy", DEFAULT_CONFIG["conflict_policy"]))
    cfg["rclone_remote_prefix"] = remote_prefix
    return cfg