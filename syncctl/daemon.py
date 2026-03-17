import os
import signal
import time

from .config import bootstrap_defaults, load_config, load_ignore_patterns
from .helpers import (
    append_log,
    now_iso,
    now_ts,
    pid_running,
    read_json,
    safe_unlink,
    write_json_atomic,
    kill_process_group,
)
from .paths import (
    DAEMON_PID_FILE,
    LOCK_FILE,
    LOG_FILE,
    STATE_FILE,
    STATUS_FILE,
    ensure_dirs,
)
from .queue_manager import (
    enqueue_all_pairs,
    get_next_runnable_job,
    load_queue,
    save_queue,
    queue_has_active_job,
    make_job,
)
from .state import DaemonState
from .sync_engine import run_pair_sync
from .watcher import FolderWatcher

RUNNING = True
RELOAD_REQUESTED = False


def daemon_log(msg: str) -> None:
    append_log(LOG_FILE, msg)


def signal_stop(signum, frame):
    global RUNNING
    RUNNING = False


def signal_reload(signum, frame):
    global RELOAD_REQUESTED
    RELOAD_REQUESTED = True


def load_state_data() -> dict:
    return read_json(
        STATE_FILE,
        {
            "last_run": None,
            "last_result": "never",
            "last_error": "",
        },
    )


def save_state_data(data: dict) -> None:
    write_json_atomic(STATE_FILE, data)


def write_status(status: dict) -> None:
    write_json_atomic(STATUS_FILE, status)


def ensure_single_daemon() -> None:
    if DAEMON_PID_FILE.exists():
        try:
            old_pid = int(DAEMON_PID_FILE.read_text(encoding="utf-8").strip())
        except Exception:
            old_pid = 0

        if old_pid and pid_running(old_pid):
            raise RuntimeError(f"syncctl daemon already running with PID {old_pid}")

        safe_unlink(DAEMON_PID_FILE)


def write_daemon_pid() -> None:
    DAEMON_PID_FILE.write_text(str(os.getpid()) + "\n", encoding="utf-8")


def pair_lookup(config: dict) -> dict[str, dict]:
    return {pair["source"]: pair for pair in config["sync_pairs"] if pair.get("enabled")}


def schedule_retry(queue: list[dict], job_id: str, retry_backoff_seconds: int, max_retries: int, error: str) -> None:
    now = now_ts()
    for job in queue:
        if job.get("id") != job_id:
            continue

        retry_count = int(job.get("retry_count", 0)) + 1
        job["retry_count"] = retry_count
        job["error"] = error

        if retry_count > max_retries:
            job["status"] = "failed"
            job["finished_at"] = now_iso()
        else:
            backoff = retry_backoff_seconds * (2 ** (retry_count - 1))
            job["status"] = "retry-wait"
            job["next_retry_at"] = now + backoff
        break


class SyncDaemon:
    def __init__(self):
        ensure_dirs()
        bootstrap_defaults()
        self.config = load_config()
        self.ignore_patterns = load_ignore_patterns()
        self.state = DaemonState()
        self.watcher = None
        self.refresh_runtime_config()

    def refresh_runtime_config(self):
        self.config = load_config()
        self.ignore_patterns = load_ignore_patterns()
        self.debounce_seconds = int(self.config["debounce_seconds"])
        self.poll_interval = float(self.config["poll_interval_seconds"])
        self.retry_backoff_seconds = int(self.config["retry_backoff_seconds"])
        self.max_retries = int(self.config["max_retries"])
        self.conflict_policy = str(self.config["conflict_policy"])

    def restart_watcher(self):
        if self.watcher is not None:
            self.watcher.stop()

        self.watcher = FolderWatcher(
            state=self.state,
            sync_pairs=self.config["sync_pairs"],
            ignore_patterns=self.ignore_patterns,
            logger=daemon_log,
        )
        self.watcher.start()

    def queue_watch_jobs(self):
        queue = load_queue()
        pairs_by_source = pair_lookup(self.config)

        for source in self.state.matured_pairs(self.debounce_seconds):
            pair = pairs_by_source.get(source)
            if not pair:
                self.state.clear_change(source)
                continue

            if queue_has_active_job(queue, source):
                self.state.clear_change(source)
                continue

            queue.append(make_job(pair, mode="normal", reason="watch"))
            daemon_log(f"📦 Queued watch job for {pair['name']}")
            self.state.clear_change(source)

        save_queue(queue)

    def process_one_job(self):
        queue, job, idx = get_next_runnable_job()
        if job is None or idx is None:
            return False

        self.state.set_running(True, active_source=job["source"], active_job_id=job["id"])

        queue[idx]["status"] = "running"
        queue[idx]["started_at"] = now_iso()
        save_queue(queue)

        write_status(
            {
                "daemon": "running",
                "sync": "running",
                "folder": job["folder_name"],
                "mode": job["mode"],
                "job_id": job["id"],
                "updated_at": now_iso(),
            }
        )

        pair = {
            "source": job["source"],
            "destination": job["destination"],
            "name": job["folder_name"],
            "enabled": True,
            "watch": True,
        }

        result = run_pair_sync(
            pair=pair,
            mode=job["mode"],
            conflict_policy=self.conflict_policy,
            daemon_pid=os.getpid(),
            job_id=job["id"],
        )

        queue = load_queue()
        for item in queue:
            if item.get("id") != job["id"]:
                continue

            if result["ok"]:
                item["status"] = "done"
                item["finished_at"] = now_iso()
                item["error"] = ""
            elif result.get("cancelled"):
                item["status"] = "cancelled"
                item["finished_at"] = now_iso()
                item["error"] = "cancelled"
            else:
                schedule_retry(
                    queue=queue,
                    job_id=job["id"],
                    retry_backoff_seconds=self.retry_backoff_seconds,
                    max_retries=self.max_retries,
                    error=f"returncode={result.get('returncode')}",
                )
            break
        save_queue(queue)

        state_data = load_state_data()
        state_data["last_run"] = now_ts()
        state_data["last_result"] = "done" if result["ok"] else ("cancelled" if result.get("cancelled") else "failed")
        state_data["last_error"] = "" if result["ok"] else f"returncode={result.get('returncode')}"
        save_state_data(state_data)

        if self.state.has_pending_resync(job["source"]):
            self.state.clear_pending_resync(job["source"])
            queue = load_queue()
            if not queue_has_active_job(queue, job["source"]):
                pair = pair_lookup(self.config).get(job["source"])
                if pair:
                    queue.append(make_job(pair, mode="normal", reason="pending-resync"))
                    daemon_log(f"🔁 Queued pending resync for {pair['name']}")
                    save_queue(queue)

        self.state.set_running(False)

        write_status(
            {
                "daemon": "running",
                "sync": "idle",
                "folder": "",
                "mode": "",
                "job_id": "",
                "updated_at": now_iso(),
            }
        )

        return True

    def run(self):
        global RELOAD_REQUESTED

        ensure_single_daemon()
        write_daemon_pid()

        signal.signal(signal.SIGINT, signal_stop)
        signal.signal(signal.SIGTERM, signal_stop)
        signal.signal(signal.SIGHUP, signal_reload)

        daemon_log("=== DAEMON START ===")
        write_status(
            {
                "daemon": "running",
                "sync": "idle",
                "folder": "",
                "mode": "",
                "job_id": "",
                "updated_at": now_iso(),
            }
        )

        self.restart_watcher()

        try:
            while RUNNING:
                if RELOAD_REQUESTED:
                    daemon_log("🔄 Reload requested")
                    self.refresh_runtime_config()
                    self.restart_watcher()
                    RELOAD_REQUESTED = False

                self.queue_watch_jobs()
                processed = self.process_one_job()
                if not processed:
                    time.sleep(self.poll_interval)
        finally:
            if self.watcher is not None:
                self.watcher.stop()

            safe_unlink(DAEMON_PID_FILE)
            safe_unlink(LOCK_FILE)
            write_status(
                {
                    "daemon": "stopped",
                    "sync": "idle",
                    "folder": "",
                    "mode": "",
                    "job_id": "",
                    "updated_at": now_iso(),
                }
            )
            daemon_log("=== DAEMON STOP ===")


def main():
    daemon = SyncDaemon()
    daemon.run()


if __name__ == "__main__":
    main()