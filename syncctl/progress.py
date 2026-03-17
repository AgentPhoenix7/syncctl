from .helpers import now_iso, write_json_atomic
from .paths import PROGRESS_FILE


def write_progress_json(
    running: bool,
    pid,
    folder: str,
    bytes_value: int,
    total_bytes: int,
    speed: float,
    eta: str,
    transfers: int,
    total_transfers: int,
    status: str,
    current_file: str = "",
    mode: str = "",
    message: str = "",
) -> None:
    payload = {
        "running": running,
        "pid": pid,
        "folder": folder,
        "bytes": int(bytes_value),
        "total_bytes": int(total_bytes),
        "speed": float(speed),
        "eta": str(eta),
        "transfers": int(transfers),
        "total_transfers": int(total_transfers),
        "current_file": current_file or "",
        "status": status,
        "mode": mode or "",
        "message": message or "",
        "last_update": now_iso(),
    }
    write_json_atomic(PROGRESS_FILE, payload)


def reset_progress() -> None:
    write_progress_json(
        running=False,
        pid=None,
        folder="",
        bytes_value=0,
        total_bytes=0,
        speed=0,
        eta="-",
        transfers=0,
        total_transfers=0,
        status="idle",
        current_file="",
        mode="",
        message="idle",
    )