import json
import os
import signal
import subprocess
from pathlib import Path

from .conflicts import resolve_conflicts, save_pair_manifest
from .helpers import append_log
from .paths import IGNORE_FILE, LOCK_FILE, LOG_FILE
from .progress import write_progress_json


def build_rclone_command(source: str, destination: str, mode: str) -> list[str]:
    cmd = [
        "rclone",
        "sync",
        source,
        destination,
        "--stats",
        "2s",
        "--use-json-log",
        "--log-level",
        "INFO",
        "--create-empty-src-dirs",
    ]

    if IGNORE_FILE.exists():
        cmd += ["--exclude-from", str(IGNORE_FILE)]

    if mode == "force":
        pass

    return cmd


def write_lock(proc_pid: int, daemon_pid: int, folder: str, mode: str, job_id: str) -> None:
    payload = {
        "pid": proc_pid,
        "daemon_pid": daemon_pid,
        "folder": folder,
        "mode": mode,
        "job_id": job_id,
    }
    LOCK_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def parse_rclone_json_line(line: str) -> dict | None:
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def run_pair_sync(
    pair: dict,
    mode: str,
    conflict_policy: str,
    daemon_pid: int,
    job_id: str,
    log_file: Path = LOG_FILE,
) -> dict:
    conflicts = resolve_conflicts(pair, conflict_policy, log_file)
    if conflicts["count"] > 0:
        append_log(log_file, f"⚠️ Resolved {conflicts['count']} conflict(s) for {pair['name']}")

    cmd = build_rclone_command(pair["source"], pair["destination"], mode)
    append_log(log_file, f"🔄 Syncing {pair['name']} [{mode}] -> {pair['destination']}")
    append_log(log_file, f"$ {' '.join(cmd)}")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        preexec_fn=os.setsid,
    )

    write_lock(proc.pid, daemon_pid, pair["name"], mode, job_id)

    current_file = ""
    bytes_value = 0
    total_bytes = 0
    speed = 0.0
    eta = "-"
    transfers = 0
    total_transfers = 0

    write_progress_json(
        running=True,
        pid=proc.pid,
        folder=pair["name"],
        bytes_value=0,
        total_bytes=0,
        speed=0,
        eta="-",
        transfers=0,
        total_transfers=0,
        status="running",
        current_file="",
        mode=mode,
        message="sync started",
    )

    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue

            payload = parse_rclone_json_line(line)
            if payload is None:
                append_log(log_file, line)
                continue

            level = str(payload.get("level", "")).lower()
            if level != "debug":
                append_log(log_file, line)

            if "stats" in payload:
                stats = payload["stats"] or {}
                bytes_value = int(stats.get("bytes", bytes_value or 0))
                total_bytes = int(stats.get("totalBytes", total_bytes or 0))
                speed = float(stats.get("speed", speed or 0))
                eta_value = stats.get("eta", eta)
                eta = "-" if eta_value in (None, "", -1) else str(eta_value)
                transfers = int(stats.get("transfers", transfers or 0))
                total_transfers = int(stats.get("totalTransfers", total_transfers or 0))

                write_progress_json(
                    running=True,
                    pid=proc.pid,
                    folder=pair["name"],
                    bytes_value=bytes_value,
                    total_bytes=total_bytes,
                    speed=speed,
                    eta=eta,
                    transfers=transfers,
                    total_transfers=total_transfers,
                    status="running",
                    current_file=current_file,
                    mode=mode,
                    message="sync running",
                )

            msg = str(payload.get("msg", ""))
            if "Transferring" in msg:
                current_file = msg
                write_progress_json(
                    running=True,
                    pid=proc.pid,
                    folder=pair["name"],
                    bytes_value=bytes_value,
                    total_bytes=total_bytes,
                    speed=speed,
                    eta=eta,
                    transfers=transfers,
                    total_transfers=total_transfers,
                    status="running",
                    current_file=current_file,
                    mode=mode,
                    message="transferring",
                )

        proc.wait()

        cancelled = proc.returncode in (-signal.SIGTERM, -signal.SIGINT, 130, 143)

        if proc.returncode == 0:
            save_pair_manifest(pair)
            append_log(log_file, f"✅ Done {pair['name']}")
            write_progress_json(
                running=False,
                pid=proc.pid,
                folder=pair["name"],
                bytes_value=bytes_value,
                total_bytes=total_bytes,
                speed=speed,
                eta=eta,
                transfers=transfers,
                total_transfers=total_transfers,
                status="done",
                current_file=current_file,
                mode=mode,
                message="sync completed",
            )
            return {"ok": True, "returncode": 0, "cancelled": False, "conflicts": conflicts["count"]}

        append_log(log_file, f"❌ Error syncing {pair['name']} (rc={proc.returncode})")
        write_progress_json(
            running=False,
            pid=proc.pid,
            folder=pair["name"],
            bytes_value=bytes_value,
            total_bytes=total_bytes,
            speed=speed,
            eta=eta,
            transfers=transfers,
            total_transfers=total_transfers,
            status="cancelled" if cancelled else "error",
            current_file=current_file,
            mode=mode,
            message="sync cancelled" if cancelled else "sync failed",
        )
        return {"ok": False, "returncode": proc.returncode, "cancelled": cancelled, "conflicts": conflicts["count"]}
    finally:
        try:
            LOCK_FILE.unlink()
        except FileNotFoundError:
            pass