import os
import subprocess
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .helpers import read_json
from .paths import PROGRESS_FILE, STATUS_FILE, QUEUE_FILE


class TrayWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("syncctl")
        self.resize(420, 240)

        self.status_label = QLabel("Status: -")
        self.progress_label = QLabel("Progress: -")
        self.queue_label = QLabel("Queue: -")

        self.btn_run = QPushButton("Queue Sync Now")
        self.btn_force = QPushButton("Force Sync")
        self.btn_cancel = QPushButton("Cancel Active Sync")
        self.btn_logs = QPushButton("Open Logs")

        self.btn_run.clicked.connect(lambda: subprocess.Popen(["syncctl", "run"]))
        self.btn_force.clicked.connect(lambda: subprocess.Popen(["syncctl", "force"]))
        self.btn_cancel.clicked.connect(lambda: subprocess.Popen(["syncctl", "cancel"]))
        self.btn_logs.clicked.connect(lambda: subprocess.Popen(["syncctl", "logs", "-f"]))

        layout = QVBoxLayout()
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_label)
        layout.addWidget(self.queue_label)
        layout.addWidget(self.btn_run)
        layout.addWidget(self.btn_force)
        layout.addWidget(self.btn_cancel)
        layout.addWidget(self.btn_logs)
        self.setLayout(layout)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def refresh(self):
        status = read_json(STATUS_FILE, {})
        progress = read_json(PROGRESS_FILE, {})
        queue = read_json(QUEUE_FILE, [])

        pending = sum(1 for j in queue if j.get("status") in {"pending", "retry-wait"})
        running = sum(1 for j in queue if j.get("status") == "running")
        failed = sum(1 for j in queue if j.get("status") == "failed")

        self.status_label.setText(
            f"Status: daemon={status.get('daemon', 'stopped')} sync={status.get('sync', 'idle')} folder={status.get('folder', '-')}"
        )
        self.progress_label.setText(
            f"Progress: {progress.get('status', '-')} | {progress.get('folder', '-')} | {progress.get('bytes', 0)} bytes | {progress.get('speed', 0)} B/s"
        )
        self.queue_label.setText(f"Queue: pending={pending} running={running} failed={failed}")


class TrayApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.window = TrayWindow()

        self.tray = QSystemTrayIcon()
        self.tray.setToolTip("syncctl")

        menu = QMenu()

        act_show = QAction("Show")
        act_show.triggered.connect(self.window.show)

        act_run = QAction("Queue Sync Now")
        act_run.triggered.connect(lambda: subprocess.Popen(["syncctl", "run"]))

        act_force = QAction("Force Sync")
        act_force.triggered.connect(lambda: subprocess.Popen(["syncctl", "force"]))

        act_cancel = QAction("Cancel Active Sync")
        act_cancel.triggered.connect(lambda: subprocess.Popen(["syncctl", "cancel"]))

        act_start = QAction("Start Daemon")
        act_start.triggered.connect(lambda: subprocess.Popen(["syncctl", "start"]))

        act_stop = QAction("Stop Daemon")
        act_stop.triggered.connect(lambda: subprocess.Popen(["syncctl", "stop"]))

        act_quit = QAction("Quit Tray")
        act_quit.triggered.connect(self.app.quit)

        menu.addAction(act_show)
        menu.addSeparator()
        menu.addAction(act_run)
        menu.addAction(act_force)
        menu.addAction(act_cancel)
        menu.addSeparator()
        menu.addAction(act_start)
        menu.addAction(act_stop)
        menu.addSeparator()
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_activated)
        self.tray.show()

    def on_activated(self, reason):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def run(self):
        return self.app.exec()


def main():
    tray = TrayApp()
    sys.exit(tray.run())


if __name__ == "__main__":
    main()