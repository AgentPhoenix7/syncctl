import os
import subprocess
from pathlib import Path

from .helpers import append_log, now_ts, read_json, slugify, write_json_atomic
from .paths import MANIFEST_DIR


def manifest_file_for_pair(source: str) -> Path:
    return MANIFEST_DIR / f"{slugify(source)}.json"


def build_local_manifest(source: str) -> dict:
    manifest = {}
    for root, _, files in os.walk(source):
        for name in files:
            full = os.path.join(root, name)
            try:
                st = os.stat(full)
            except OSError:
                continue
            rel = os.path.relpath(full, source).replace("\\", "/")
            manifest[rel] = {
                "size": int(st.st_size),
                "mtime": int(st.st_mtime),
            }
    return manifest


def build_remote_manifest(destination: str) -> dict:
    cmd = ["rclone", "lsjson", destination, "-R", "--files-only"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return {}

    try:
        import json
        items = json.loads(proc.stdout)
    except Exception:
        return {}

    manifest = {}
    for item in items:
        rel = str(item.get("Path", "")).replace("\\", "/")
        if not rel:
            continue
        mod_time = str(item.get("ModTime", ""))
        epoch = 0
        # Keep this intentionally simple and robust.
        manifest[rel] = {
            "size": int(item.get("Size", 0)),
            "mtime": mod_time,
        }
    return manifest


def detect_conflicts(previous: dict, local_now: dict, remote_now: dict) -> list[str]:
    conflicts = []
    for rel, old in previous.items():
        if rel not in local_now or rel not in remote_now:
            continue

        local_changed = (
            local_now[rel].get("size") != old.get("local_size")
            or local_now[rel].get("mtime") != old.get("local_mtime")
        )
        remote_changed = (
            remote_now[rel].get("size") != old.get("remote_size")
            or remote_now[rel].get("mtime") != old.get("remote_mtime")
        )

        if local_changed and remote_changed:
            conflicts.append(rel)

    return conflicts


def preserve_remote_conflict_copy(destination: str, source: str, rel: str, log_file: Path) -> None:
    local_abs = Path(source) / rel
    stem = local_abs.stem
    suffix = local_abs.suffix
    conflict_name = f"{stem}.remote-conflict-{now_ts()}{suffix}"
    conflict_path = str(local_abs.with_name(conflict_name))

    remote_path = f"{destination.rstrip('/')}/{rel}"
    cmd = ["rclone", "copyto", remote_path, conflict_path]
    append_log(log_file, f"⚠️ Conflict detected for {rel}; preserving remote copy at {conflict_path}")
    subprocess.run(cmd, capture_output=True, text=True)


def resolve_conflicts(pair: dict, policy: str, log_file: Path) -> dict:
    mf = manifest_file_for_pair(pair["source"])
    previous = read_json(mf, {})
    if not previous:
        return {"count": 0, "paths": []}

    local_now = build_local_manifest(pair["source"])
    remote_now = build_remote_manifest(pair["destination"])
    conflicts = detect_conflicts(previous, local_now, remote_now)

    if policy == "keep-both":
        for rel in conflicts:
            preserve_remote_conflict_copy(pair["destination"], pair["source"], rel, log_file)
    elif policy == "prefer-local":
        # No extra action: sync will overwrite remote.
        pass
    elif policy == "prefer-remote":
        # Preserve local version before remote wins later if user decides.
        for rel in conflicts:
            local_abs = Path(pair["source"]) / rel
            stem = local_abs.stem
            suffix = local_abs.suffix
            backup = str(local_abs.with_name(f"{stem}.local-conflict-{now_ts()}{suffix}"))
            try:
                import shutil
                shutil.copy2(str(local_abs), backup)
                append_log(log_file, f"⚠️ Conflict detected for {rel}; preserving local copy at {backup}")
            except Exception:
                pass

    return {"count": len(conflicts), "paths": conflicts}


def save_pair_manifest(pair: dict) -> None:
    local_now = build_local_manifest(pair["source"])
    remote_now = build_remote_manifest(pair["destination"])

    merged = {}
    all_paths = set(local_now) | set(remote_now)
    for rel in all_paths:
        merged[rel] = {
            "local_size": local_now.get(rel, {}).get("size"),
            "local_mtime": local_now.get(rel, {}).get("mtime"),
            "remote_size": remote_now.get(rel, {}).get("size"),
            "remote_mtime": remote_now.get(rel, {}).get("mtime"),
        }

    write_json_atomic(manifest_file_for_pair(pair["source"]), merged)