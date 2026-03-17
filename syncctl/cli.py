import argparse
import os
import signal
import subprocess
import sys
import time

from .config import bootstrap_defaults, load_config
from .helpers import (
    human_bytes,
    normalize_source,
    path_to_name,
    pid_running,
    read_json,
    write_json_atomic,
)
from .paths import (
    APP_HOME,
    CONFIG_FILE,
    DAEMON_PID_FILE,
    LOCK_FILE,
    LOG_FILE,
    PROGRESS_FILE,
    QUEUE_FILE,
    STATE_FILE,
    STATUS_FILE,
    ensure_dirs,
)
from .queue_manager import enqueue_all_pairs


def get_daemon_pid():
    if not DAEMON_PID_FILE.exists():
        return None
    try:
        return int(DAEMON_PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def reload_daemon():
    pid = get_daemon_pid()
    if not pid:
        print("⚠️ Daemon not running")
        return

    try:
        os.kill(pid, signal.SIGHUP)
        print("🔄 Daemon reloaded")
    except Exception:
        print("⚠️ Failed to reload daemon")


def ensure_daemon():
    pid = get_daemon_pid()
    if pid and pid_running(pid):
        return

    print("🚀 Starting daemon...")
    subprocess.call(["systemctl", "--user", "start", "syncctl"])


def get_folder_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except Exception:
                pass
    return total


def exists(config, path):
    return any(normalize_source(p["source"]) == path for p in config["sync_pairs"])


def cmd_add(args):
    config = load_config()

    if args.path:
        paths = [args.path]
    else:
        try:
            out = subprocess.check_output(
                "find ~ -type d 2>/dev/null | fzf",
                shell=True,
                text=True,
            )
            paths = [out.strip()]
        except Exception:
            print("❌ fzf not installed")
            return

    changed = False
    for p in paths:
        path = normalize_source(p)

        if not os.path.isdir(path):
            print(f"❌ Invalid: {path}")
            continue

        if exists(config, path):
            print(f"⚠️ Already added: {path}")
            continue

        size = get_folder_size(path)
        if size > 1_000_000_000:
            print(f"⚠️ Large folder: {human_bytes(size)}")

        config["sync_pairs"].append(
            {
                "source": path,
                "destination": "",
                "enabled": True,
                "watch": True,
                "name": path_to_name(path),
            }
        )

        print(f"✅ Added: {path}")
        changed = True

    if changed:
        write_json_atomic(CONFIG_FILE, config)
        reload_daemon()
        ensure_daemon()


def cmd_add_all(args):
    base = normalize_source(args.path)
    config = load_config()

    if not os.path.isdir(base):
        print(f"❌ Invalid directory: {base}")
        return

    changed = False
    for name in sorted(os.listdir(base)):
        full = os.path.join(base, name)

        if not os.path.isdir(full):
            continue

        if exists(config, full):
            print(f"⚠️ Already added: {full}")
            continue

        config["sync_pairs"].append(
            {
                "source": full,
                "destination": "",
                "enabled": True,
                "watch": True,
                "name": name,
            }
        )
        print(f"✅ Added: {full}")
        changed = True

    if changed:
        write_json_atomic(CONFIG_FILE, config)
        reload_daemon()
        ensure_daemon()


def cmd_remove(args):
    config = load_config()
    path = normalize_source(args.path)

    new = [p for p in config["sync_pairs"] if normalize_source(p["source"]) != path]

    if len(new) == len(config["sync_pairs"]):
        print("❌ Not found")
        return

    config["sync_pairs"] = new
    write_json_atomic(CONFIG_FILE, config)

    print(f"🗑 Removed: {path}")
    reload_daemon()


def cmd_list(args):
    config = load_config()

    if not config["sync_pairs"]:
        print("📭 No folders")
        return

    print("📁 Synced folders\n-----------------")
    for i, p in enumerate(config["sync_pairs"], 1):
        print(f"{i}. {p['name']} → {p['source']}")
        print(f"   destination={p['destination']}")
        print(f"   enabled={p['enabled']} watch={p['watch']}")
        print()


def cmd_toggle(args):
    config = load_config()
    path = normalize_source(args.path)

    found = False
    for p in config["sync_pairs"]:
        if normalize_source(p["source"]) == path:
            p["enabled"] = not p["enabled"]
            print(f"🔁 {path} → enabled={p['enabled']}")
            found = True

    if found:
        write_json_atomic(CONFIG_FILE, config)
        reload_daemon()
    else:
        print("❌ Not found")


def cmd_rename(args):
    config = load_config()
    path = normalize_source(args.path)

    found = False
    for p in config["sync_pairs"]:
        if normalize_source(p["source"]) == path:
            p["name"] = args.name
            print(f"✏️ Renamed → {args.name}")
            found = True

    if found:
        write_json_atomic(CONFIG_FILE, config)
        reload_daemon()
    else:
        print("❌ Not found")


def render_progress(payload: dict) -> str:
    folder = payload.get("folder") or "-"
    bytes_value = human_bytes(float(payload.get("bytes", 0)))
    total_bytes = human_bytes(float(payload.get("total_bytes", 0)))
    speed = human_bytes(float(payload.get("speed", 0))) + "/s"
    eta = str(payload.get("eta", "-"))
    transfers = int(payload.get("transfers", 0))
    total_transfers = int(payload.get("total_transfers", 0))
    current_file = payload.get("current_file") or "-"
    status = payload.get("status") or "-"
    mode = payload.get("mode") or "-"
    last_update = payload.get("last_update") or "-"

    return (
        f"Folder: {folder}\n"
        f"Status: {status}\n"
        f"Mode: {mode}\n"
        f"Progress: {bytes_value} / {total_bytes}\n"
        f"Speed: {speed}\n"
        f"ETA: {eta}\n"
        f"Files: {transfers} / {total_transfers}\n"
        f"--------------------------------\n"
        f"Current File:\n{current_file}\n"
        f"--------------------------------\n"
        f"Last Update: {last_update}\n"
    )


def cmd_progress(args):
    if not PROGRESS_FILE.exists() and not LOCK_FILE.exists():
        print("ℹ️ No running sync")
        return

    print("📡 Live Sync Progress (Ctrl+C to exit)\n")
    try:
        while True:
            os.system("clear")
            payload = read_json(PROGRESS_FILE, {})
            if payload:
                print(render_progress(payload))
            else:
                print("Waiting for data...")

            lock = read_json(LOCK_FILE, {})
            pid = int(lock.get("pid") or 0)
            if not pid or not pid_running(pid):
                break

            time.sleep(1)
    except KeyboardInterrupt:
        pass


def cmd_status(args):
    config = load_config()
    queue = read_json(QUEUE_FILE, [])
    state = read_json(STATE_FILE, {})
    status = read_json(STATUS_FILE, {})

    print("📊 Status\n---------")
    pid = get_daemon_pid()

    if pid and pid_running(pid):
        print(f"Daemon: RUNNING (PID {pid})")
    else:
        print("Daemon: STOPPED")

    print(f"Sync:   {status.get('sync', 'idle').upper()}")
    print(f"Last:   {state.get('last_result', 'never')}")
    print(f"Home:   {APP_HOME}")

    pending = sum(1 for j in queue if j.get("status") in {"pending", "retry-wait"})
    running = sum(1 for j in queue if j.get("status") == "running")
    failed = sum(1 for j in queue if j.get("status") == "failed")
    cancelled = sum(1 for j in queue if j.get("status") == "cancelled")

    print(f"Queue:  pending={pending} running={running} failed={failed} cancelled={cancelled}")
    print()
    print("Folders:")
    if not config["sync_pairs"]:
        print("  (none)")
    for pair in config["sync_pairs"]:
        print(f"  - {pair['name']} | enabled={pair['enabled']} | watch={pair['watch']}")
        print(f"    {pair['source']} -> {pair['destination']}")


def cmd_logs(args):
    lines = int(args.lines)

    if not LOG_FILE.exists():
        print("No logs")
        return

    if args.follow:
        os.system(f"tail -n {lines} -f {LOG_FILE}")
    else:
        os.system(f"tail -n {lines} {LOG_FILE}")


def cmd_start(args):
    os.system("systemctl --user start syncctl")


def cmd_stop(args):
    os.system("systemctl --user stop syncctl")


def cmd_restart(args):
    os.system("systemctl --user restart syncctl")


def cmd_run(args):
    config = load_config()
    added = enqueue_all_pairs(config["sync_pairs"], mode="normal", reason="manual")
    ensure_daemon()
    print(f"📦 queued {added} job(s)")


def cmd_force(args):
    config = load_config()
    added = enqueue_all_pairs(config["sync_pairs"], mode="force", reason="manual-force")
    ensure_daemon()
    print(f"🔥 queued {added} force job(s)")


def cmd_cancel(args):
    lock = read_json(LOCK_FILE, {})
    pid = int(lock.get("pid") or 0)
    if pid <= 0:
        print("ℹ️ no running sync")
        return

    try:
        os.killpg(pid, signal.SIGTERM)
    except Exception:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass

    print("🛑 cancel signal sent")


def cmd_queue(args):
    queue = read_json(QUEUE_FILE, [])
    if not queue:
        print("📭 queue empty")
        return

    print("📦 Queue")
    print("--------")
    for job in queue:
        print(
            f"{job.get('id')} | {job.get('status')} | retries={job.get('retry_count', 0)} | "
            f"{job.get('mode')} | {job.get('folder_name')} | {job.get('reason')}"
        )


def cmd_tray(args):
    from .tray_ui import main as tray_main
    tray_main()


def cmd_daemon_run(args):
    from .daemon import main as daemon_main
    daemon_main()


def build_parser():
    parser = argparse.ArgumentParser(prog="syncctl")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list")

    add = sub.add_parser("add")
    add.add_argument("path", nargs="?")

    addall = sub.add_parser("add-all")
    addall.add_argument("path")

    rem = sub.add_parser("remove")
    rem.add_argument("path")

    tog = sub.add_parser("toggle")
    tog.add_argument("path")

    ren = sub.add_parser("rename")
    ren.add_argument("path")
    ren.add_argument("name")

    sub.add_parser("progress")
    sub.add_parser("status")
    sub.add_parser("start")
    sub.add_parser("stop")
    sub.add_parser("restart")
    sub.add_parser("run")
    sub.add_parser("force")
    sub.add_parser("cancel")
    sub.add_parser("queue")
    sub.add_parser("tray")
    sub.add_parser("daemon-run")

    logs = sub.add_parser("logs")
    logs.add_argument("-n", "--lines", default=50)
    logs.add_argument("-f", "--follow", action="store_true")

    return parser


def main():
    ensure_dirs()
    bootstrap_defaults()

    parser = build_parser()
    args = parser.parse_args()

    if args.cmd == "add":
        cmd_add(args)
    elif args.cmd == "add-all":
        cmd_add_all(args)
    elif args.cmd == "remove":
        cmd_remove(args)
    elif args.cmd == "list":
        cmd_list(args)
    elif args.cmd == "toggle":
        cmd_toggle(args)
    elif args.cmd == "rename":
        cmd_rename(args)
    elif args.cmd == "progress":
        cmd_progress(args)
    elif args.cmd == "status":
        cmd_status(args)
    elif args.cmd == "logs":
        cmd_logs(args)
    elif args.cmd == "start":
        cmd_start(args)
    elif args.cmd == "stop":
        cmd_stop(args)
    elif args.cmd == "restart":
        cmd_restart(args)
    elif args.cmd == "run":
        cmd_run(args)
    elif args.cmd == "force":
        cmd_force(args)
    elif args.cmd == "cancel":
        cmd_cancel(args)
    elif args.cmd == "queue":
        cmd_queue(args)
    elif args.cmd == "tray":
        cmd_tray(args)
    elif args.cmd == "daemon-run":
        cmd_daemon_run(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()