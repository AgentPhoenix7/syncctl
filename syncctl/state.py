import threading
import time


class DaemonState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._changed_pairs: dict[str, float] = {}
        self._pending_resync_pairs: set[str] = set()
        self._sync_running = False
        self._active_source = ""
        self._active_job_id = ""

    def mark_change(self, pair_source: str) -> None:
        with self._lock:
            self._changed_pairs[pair_source] = time.time()
            if self._sync_running:
                self._pending_resync_pairs.add(pair_source)

    def matured_pairs(self, debounce_seconds: int) -> list[str]:
        now = time.time()
        matured = []
        with self._lock:
            for source, ts in list(self._changed_pairs.items()):
                if now - ts >= debounce_seconds:
                    matured.append(source)
        return matured

    def clear_change(self, pair_source: str) -> None:
        with self._lock:
            self._changed_pairs.pop(pair_source, None)

    def set_running(self, running: bool, active_source: str = "", active_job_id: str = "") -> None:
        with self._lock:
            self._sync_running = running
            self._active_source = active_source
            self._active_job_id = active_job_id

    def is_running(self) -> bool:
        with self._lock:
            return self._sync_running

    def active_source(self) -> str:
        with self._lock:
            return self._active_source

    def has_pending_resync(self, pair_source: str) -> bool:
        with self._lock:
            return pair_source in self._pending_resync_pairs

    def clear_pending_resync(self, pair_source: str) -> None:
        with self._lock:
            self._pending_resync_pairs.discard(pair_source)