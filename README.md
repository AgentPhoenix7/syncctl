# syncctl

Dropbox-like desktop sync client built with Python, watchdog, systemd, rclone, and a tray UI.

## Features

- background daemon
- real-time file watcher
- debounce
- queue system
- no parallel syncs
- cancel active sync
- progress JSON + live progress viewer
- logs
- multi-folder sync
- ignore file support
- conflict resolution
- retry logic
- offline queue
- tray UI
- install + dev sync scripts

## Install

```bash
./scripts/install.sh