import fnmatch
import os
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

BUILTIN_IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "node_modules",
    ".idea",
    ".vscode",
}

BUILTIN_IGNORED_SUFFIXES = {
    ".swp",
    ".swx",
    ".tmp",
    ".temp",
    ".part",
    ".crdownload",
    "~",
}


def should_ignore_path(path: str, ignore_patterns: list[str]) -> bool:
    normalized = path.replace("\\", "/")

    parts = Path(normalized).parts
    for part in parts:
        if part in BUILTIN_IGNORED_DIRS:
            return True

    for suffix in BUILTIN_IGNORED_SUFFIXES:
        if normalized.endswith(suffix):
            return True

    for pattern in ignore_patterns:
        if fnmatch.fnmatch(normalized, pattern):
            return True
        if fnmatch.fnmatch(Path(normalized).name, pattern):
            return True

    return False


def best_pair_for_path(path: str, sync_pairs: list[dict]) -> dict | None:
    path = os.path.realpath(path)
    candidates = []
    for pair in sync_pairs:
        source = os.path.realpath(pair["source"])
        try:
            common = os.path.commonpath([path, source])
        except ValueError:
            continue
        if common == source:
            candidates.append((len(source), pair))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


class ChangeHandler(FileSystemEventHandler):
    def __init__(self, state, sync_pairs: list[dict], ignore_patterns: list[str], logger):
        self.state = state
        self.sync_pairs = sync_pairs
        self.ignore_patterns = ignore_patterns
        self.logger = logger

    def on_any_event(self, event):
        path = getattr(event, "src_path", None)
        if not path:
            return

        if should_ignore_path(path, self.ignore_patterns):
            return

        pair = best_pair_for_path(path, self.sync_pairs)
        if not pair:
            return

        self.state.mark_change(pair["source"])
        self.logger(f"FS event: {event.event_type} -> {path}")


class FolderWatcher:
    def __init__(self, state, sync_pairs: list[dict], ignore_patterns: list[str], logger):
        self.state = state
        self.sync_pairs = [p for p in sync_pairs if p.get("enabled") and p.get("watch")]
        self.ignore_patterns = ignore_patterns
        self.logger = logger
        self.observer = Observer()
        self.started = False

    def start(self) -> None:
        if self.started:
            return

        handler = ChangeHandler(self.state, self.sync_pairs, self.ignore_patterns, self.logger)

        for pair in self.sync_pairs:
            source = pair["source"]
            if os.path.isdir(source):
                self.observer.schedule(handler, source, recursive=True)
                self.logger(f"Watching: {source}")

        self.observer.start()
        self.started = True

    def stop(self) -> None:
        if not self.started:
            return
        self.observer.stop()
        self.observer.join()
        self.started = False