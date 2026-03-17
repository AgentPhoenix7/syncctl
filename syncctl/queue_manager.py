from .helpers import new_job_id, now_iso, now_ts, read_json, write_json_atomic
from .paths import QUEUE_FILE


def load_queue() -> list[dict]:
    return read_json(QUEUE_FILE, [])


def save_queue(queue: list[dict]) -> None:
    write_json_atomic(QUEUE_FILE, queue)


def queue_has_active_job(queue: list[dict], source: str) -> bool:
    for job in queue:
        if job.get("source") == source and job.get("status") in {"pending", "running", "retry-wait"}:
            return True
    return False


def make_job(pair: dict, mode: str, reason: str) -> dict:
    return {
        "id": new_job_id(),
        "source": pair["source"],
        "destination": pair["destination"],
        "folder_name": pair["name"],
        "mode": mode,
        "reason": reason,
        "status": "pending",
        "created_at": now_iso(),
        "started_at": None,
        "finished_at": None,
        "retry_count": 0,
        "next_retry_at": now_ts(),
        "error": "",
    }


def enqueue_pair_if_missing(pair: dict, mode: str, reason: str) -> bool:
    queue = load_queue()
    if queue_has_active_job(queue, pair["source"]):
        return False
    queue.append(make_job(pair, mode=mode, reason=reason))
    save_queue(queue)
    return True


def enqueue_all_pairs(pairs: list[dict], mode: str, reason: str) -> int:
    queue = load_queue()
    added = 0
    for pair in pairs:
        if not pair.get("enabled"):
            continue
        if queue_has_active_job(queue, pair["source"]):
            continue
        queue.append(make_job(pair, mode=mode, reason=reason))
        added += 1
    save_queue(queue)
    return added


def get_next_runnable_job() -> tuple[list[dict], dict | None, int | None]:
    queue = load_queue()
    now = now_ts()
    for idx, job in enumerate(queue):
        if job.get("status") == "pending":
            return queue, job, idx
        if job.get("status") == "retry-wait" and int(job.get("next_retry_at", 0)) <= now:
            job["status"] = "pending"
            save_queue(queue)
            return queue, job, idx
    return queue, None, None