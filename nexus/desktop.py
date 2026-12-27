"""Native Linux operator shell. Every coordinator operation goes through the bridge."""

import os
from pathlib import Path
import sys

from PySide6.QtCore import QObject, QRunnable, QSettings, QSize, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMainWindow,
                               QMessageBox, QProgressBar, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import profiles
from .desktop_client import Client
from .widgets import Card, button, clear, icon, label, row, scroll, style

DEFAULT_COLLECTION = "/home/strgzr/AI models"
ACTIVE = {"ready", "busy", "loading", "starting", "stopping", "waiting_for_approval"}
SECTIONS = {
    "Workspace": ("Overview", "Conversation", "Archive", "Investigations", "Approvals"),
    "System": ("Evaluations", "Models", "Diagnostics", "Settings"),
}


def readable(text):
    value = str(text).replace("_", " ").strip()
    return value[:1].upper() + value[1:]


def display(value, suffix=""):
    return "Unknown" if value is None else f"{value:,}{suffix}"


def layout_page():
    content = QWidget()
    content.setObjectName("surface")
    layout = QVBoxLayout(content)
    layout.setAlignment(Qt.AlignTop)
    layout.setContentsMargins(0, 0, 8, 5)
    layout.setSpacing(16)
    return scroll(content), layout


def divider():
    line = QFrame()
    line.setObjectName("line")
    line.setFixedHeight(1)
    return line


def read_cpu():
    try:
        values = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
        return sum(values), sum(values[3:5])
    except (OSError, IndexError, ValueError):
        return None


def read_memory():
    try:
        fields = {line.split(":")[0]: int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()}
        return fields["MemTotal"] - fields["MemAvailable"], fields["MemTotal"]
    except (OSError, KeyError, IndexError, ValueError):
        return None


class Overview:
    def __init__(self, host):
        self.host = host
        self.page, layout = layout_page()
        model = Card()
        badge = label("")
        badge.setPixmap(icon("Models", "#77ddd1", 31).pixmap(31, 31))
        badge.setStyleSheet("background:#294144; border-radius:11px; padding:10px;")
        self.model_name = label("", "metric")
        self.description = label("", "muted", True)
        profile_text = QVBoxLayout()
        profile_text.setSpacing(4)
        profile_text.addWidget(self.model_name)
        profile_text.addWidget(self.description)
        header = QHBoxLayout()
        header.setSpacing(15)
        header.addWidget(badge)
        header.addLayout(profile_text, 1)
        header.addWidget(button("Configure", lambda: host.navigate("Settings"), "link"))
        model.box.addLayout(header)
        self.start = button("Start Nexus", lambda: host.control("start"), "primary")
        self.stop = button("Stop", lambda: host.control("stop"))
        self.restart = button("Restart", lambda: host.control("restart"))
        for widget, name, color in ((self.start, "Start", "#19252a"), (self.stop, "Stop", "#c4cfd9"),
                                    (self.restart, "Refresh", "#c4cfd9")):
            widget.setIcon(icon(name, color))
            widget.setIconSize(QSize(17, 17))
        model.box.addLayout(row(self.start, self.stop, self.restart, None))
        self.detail = label("", "muted", True)
        model.box.addWidget(self.detail)
        layout.addWidget(model)

        grid = QGridLayout()
        grid.setSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        checks = Card("System checks")
        self.checks = {}
        for name in ("Coordinator", "Inference", "Linux sandbox", "Persistent state"):
            value = label("Unknown", "muted")
            checks.box.addLayout(row(label(name), None, value))
            self.checks[name] = value
        checks.box.addStretch()
        grid.addWidget(checks, 0, 0)

        resources = Card("Workstation")
        self.cpu = label("Measuring…", "muted")
        self.memory = label("Unknown", "muted")
        self.bars = []
        for name, value in (("CPU", self.cpu), ("RAM", self.memory)):
            resources.box.addLayout(row(label(name), None, value))
            bar = QProgressBar()
            bar.setFixedHeight(8)
            bar.setTextVisible(False)
            bar.setRange(0, 100)
            bar.setValue(0)
            self.bars.append(bar)
            resources.box.addWidget(bar)
        resources.box.addLayout(row(label("VRAM"), None, label("Unknown  ·  CPU profile", "muted")))
        grid.addWidget(resources, 0, 1)
        self.previous_cpu = read_cpu()
        self.sample()
        QTimer.singleShot(350, self.sample)
        self.timer = QTimer(host)
        self.timer.timeout.connect(self.sample)
        self.timer.start(2500)

        recent = Card()
        recent.box.addLayout(row(label("Recent activity", "heading"), None,
                                 button("View all", lambda: host.navigate("Investigations"), "link")))
        self.activities = QVBoxLayout()
        recent.box.addLayout(self.activities)
        recent.box.addStretch()
        self.approvals = button("Approvals", lambda: host.navigate("Approvals"), "link")
        recent.box.addLayout(row(self.approvals, None))
        grid.addWidget(recent, 1, 0)
        metrics = Card()
        metrics.box.addLayout(row(label("Last inference", "heading"), None,
                                  button("Details", lambda: host.navigate("Diagnostics"), "link")))
        self.metrics = {}
        for name in ("Elapsed", "Prompt tokens", "Generated tokens", "Throughput"):
            value = label("Unknown", "muted")
            self.metrics[name] = value
            metrics.box.addLayout(row(label(name), None, value))
        metrics.box.addStretch()
        grid.addWidget(metrics, 1, 1)

    def sample(self):
        cpu = read_cpu()
        if cpu and self.previous_cpu and cpu[0] > self.previous_cpu[0]:
            ratio = 1 - (cpu[1] - self.previous_cpu[1]) / (cpu[0] - self.previous_cpu[0])
            percent = max(0, min(100, round(ratio * 100)))
            self.cpu.setText(f"{percent}%")
            self.bars[0].setValue(percent)
        elif not cpu:
            self.cpu.setText("Unknown")
            self.bars[0].setValue(0)
        self.previous_cpu = cpu
        memory = read_memory()
        if memory and memory[1]:
            used, total = memory
            self.memory.setText(f"{used / 2**20:.1f} / {total / 2**20:.1f} GiB")
            self.bars[1].setValue(round(used / total * 100))
        else:
            self.memory.setText("Unknown")
            self.bars[1].setValue(0)

    def render(self):
        host = self.host
        info = host.status
        state = info.get("status", "unknown")
        profile = profiles.get(host.profile_id, host.deadline_seconds)
        self.model_name.setText(profile["name"])
        self.description.setText(
            f"{profile['quantization']}   ·   CPU / {profile['threads']} threads   ·   "
            f"{profile['context_tokens']:,} context   ·   {host.deadline_seconds} s deadline")
        detail = info.get("detail") or info.get("error") or ""
        self.detail.setText(readable(detail))
        self.detail.setVisible(bool(detail))
        self.start.setEnabled(state not in ACTIVE and not host.client.busy)
        self.stop.setEnabled(state not in ("offline", "stopping", "unknown"))
        self.restart.setEnabled(state in ("ready", "failed", "degraded") and not host.client.busy)

        def check(value):
            if value is None:
                return "Unknown"
            return "Ready" if value is True or value == "ready" else "Unavailable"

        states = [check(info.get("coordinator", info.get("state_available"))),
                  readable(state), check(info.get("sandbox")), check(info.get("state_available"))]
        for widget, value in zip(self.checks.values(), states):
            widget.setText("●  " + value)
            color = {"Ready": "#7ddbd0", "Failed": "#ffb0a5",
                     "Unavailable": "#e8b87e"}.get(value, "#a1afbc")
            widget.setStyleSheet(f"color: {color};")
        clear(self.activities)
        activity = info.get("activity") or []
        for item in activity[:3]:
            self.activities.addWidget(label(str(item), "body", True))
        if not activity:
            self.activities.addWidget(label("No recent records available.", "muted", True))
        pending = info.get("pending")
        self.approvals.setText("Open approvals" if pending is None else f"Pending approvals  ·  {pending}")
        metrics = info.get("last_metrics") or {}
        elapsed = metrics.get("elapsed_ms")
        rate = metrics.get("predicted_per_second")
        self.metrics["Elapsed"].setText("Unknown" if elapsed is None else f"{elapsed / 1000:.3f} s")
        self.metrics["Prompt tokens"].setText(display(metrics.get("prompt_tokens")))
        self.metrics["Generated tokens"].setText(display(metrics.get("completion_tokens")))
        self.metrics["Throughput"].setText("Unknown" if rate is None else f"{rate:.1f} tok/s")


class ScanResult(QObject):
    completed = Signal(object, str)


class Scan(QRunnable):
    def __init__(self, directory, result):
        super().__init__()
        self.directory = directory
        self.result = result

    def run(self):
        try:
            items = profiles.discover(self.directory)
        except (OSError, ValueError):
            self.result.completed.emit([], "Could not inspect this directory. Check its path and permissions.")
            return
        self.result.completed.emit(items, "")


class Models(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.page, layout = layout_page()
        approved = Card("Approved model")
        self.active = label("", "metric")
        approved.box.addLayout(row(self.active, None, button("Change profile", lambda: host.navigate("Settings"))))
        self.limits = label("", "muted", True)
        approved.box.addWidget(self.limits)
        self.identity = label("", "small", True)
        self.identity.setTextInteractionFlags(Qt.TextSelectableByMouse)
        approved.box.addWidget(self.identity)
        layout.addWidget(approved)
        collection = Card("Local collection")
        self.directory = label("", "muted", True)
        self.scan_button = button("Scan GGUF files", self.scan, "primary")
        collection.box.addLayout(row(self.directory, None, self.scan_button))
        collection.box.addWidget(label("Only matching approved artifacts can use an installed profile. "
                                        "Scanning does not load files into the inference service.", "muted", True))
        self.summary = label("Choose Scan GGUF files to verify local fingerprints.", "small", True)
        collection.box.addWidget(self.summary)
        self.results = QVBoxLayout()
        collection.box.addLayout(self.results)
        layout.addWidget(collection)
        self.signal = ScanResult(host)
        self.signal.completed.connect(self.complete)

    def refresh(self):
        profile = profiles.get(self.host.profile_id, self.host.deadline_seconds)
        self.active.setText(profile["name"])
        self.limits.setText(f"{profile['engine']}  ·  {profile['quantization']}  ·  {profile['threads']} CPU threads"
                            f"  ·  {profile['context_tokens']:,} context  ·  4 GiB ceiling  ·  {self.host.deadline_seconds} s")
        self.identity.setText("Expected SHA-256   " + profile["model_sha256"])
        if self.directory.text() != self.host.collection:
            self.directory.setText(self.host.collection)
            clear(self.results)
            self.summary.setText("Ready to inspect this directory.")

    def scan(self):
        clear(self.results)
        self.scan_directory = self.host.collection
        self.scan_button.setEnabled(False)
        self.summary.setText("Inspecting headers and computing fingerprints…")
        QThreadPool.globalInstance().start(Scan(self.scan_directory, self.signal))

    @Slot(object, str)
    def complete(self, items, error):
        self.scan_button.setEnabled(True)
        if self.host.collection != self.scan_directory:
            self.refresh()
            return
        self.summary.setText(error or f"{len(items)} GGUF files found")
        for item in items:
            self.results.addWidget(divider())
            self.results.addWidget(label(item["name"], "body", True))
            size = item["size_bytes"]
            info = [readable(item["status"]), f"{size / 2**20:,.1f} MiB" if size is not None else "Size unknown"]
            if item.get("quantization"):
                info.append(item["quantization"])
            info.extend(item.get("profiles", []))
            self.results.addWidget(label("  ·  ".join(info), "muted", True))
            if item["sha256"]:
                fingerprint = label(item["sha256"], "small", True)
                fingerprint.setTextInteractionFlags(Qt.TextSelectableByMouse)
                self.results.addWidget(fingerprint)


class Settings:
    def __init__(self, host):
        self.host = host
        self.page, layout = layout_page()
        profile = Card("Inference profile")
        self.profile = QComboBox()
        for key, threads in profiles.THREADS.items():
            self.profile.addItem(f"Qwen2.5-1.5B-Instruct   ·   CPU / {threads} threads", key)
        self.profile.setCurrentIndex(self.profile.findData(host.profile_id))
        self.deadline = QSpinBox()
        self.deadline.setRange(1, 300)
        self.deadline.setValue(host.deadline_seconds)
        self.deadline.setSuffix(" seconds")
        form = QFormLayout()
        form.setSpacing(12)
        form.addRow("Approved profile", self.profile)
        form.addRow("Inference deadline", self.deadline)
        profile.box.addLayout(form)
        profile.box.addWidget(label("The approved CPU profiles use a 4,096-token context, 1,024 generated tokens "
                                    "and a 4 GiB memory ceiling. Stop Nexus before changing CPU profiles.", "muted", True))
        layout.addWidget(profile)

        options = Card("Local preferences")
        self.directory = QLineEdit(host.collection)
        self.directory.setAccessibleName("Model collection directory")
        self.directory.setMaxLength(4096)
        options.box.addLayout(row(self.directory, button("Choose folder", self.choose)))
        self.persist = QCheckBox("Save new conversations locally")
        self.persist.setChecked(host.persist)
        self.capture = QCheckBox("Allow private diagnostic capture for this desktop session")
        self.large = QCheckBox("Use larger interface text")
        self.large.setChecked(host.large)
        for option in (self.persist, self.capture, self.large):
            options.box.addWidget(option)
        options.box.addWidget(label("Captures may contain private, untrusted responses. "
                                    "Inspect and delete them in Diagnostics.", "muted", True))
        layout.addWidget(options)
        layout.addLayout(row(None, button("Save settings", self.save, "primary")))

    def choose(self):
        selected = QFileDialog.getExistingDirectory(self.host, "Choose model collection", self.directory.text(),
                                                    QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks)
        if selected:
            self.directory.setText(selected)

    def save(self):
        host = self.host
        directory = self.directory.text()
        if not directory.startswith("/") or any(part in ("", ".", "..") for part in directory[1:].split("/")):
            host.notify("Use an absolute directory path without empty or relative components.")
            return
        selected = profiles.get(self.profile.currentData(), self.deadline.value())
        if host.client.busy:
            host.notify("Wait for the current operation to finish before saving.")
            return
        if selected["id"] != host.profile_id and host.status.get("status") != "offline":
            host.notify("Stop Nexus and confirm offline status before changing CPU profiles.")
            return
        host.profile_id = selected["id"]
        host.deadline_seconds = selected["deadline_seconds"]
        host.persist = self.persist.isChecked()
        host.capture = self.capture.isChecked()
        host.collection = directory
        host.large = self.large.isChecked()
        for key in ("profile_id", "deadline_seconds", "persist", "collection", "large"):
            host.preferences.setValue(key, getattr(host, key))
        host.preferences.sync()
        style(QApplication.instance(), host.large)
        host.refresh()
        host.overview.render()
        host.notify("Settings saved. Changes apply to new requests.")


class ControlCenter(QMainWindow):
    def __init__(self, client=None):
        super().__init__()
        from .archive_panel import ArchivePanel
        from .panels import build_panels

        self.setWindowTitle("TAM Nexus")
        self.setWindowIcon(icon("Nexus", size=48))
        self.setMinimumSize(960, 650)
        screen = self.screen().availableGeometry()
        self.resize(min(1220, screen.width() - 48), min(810, screen.height() - 70))
        self.preferences = QSettings("TAM", "Nexus")
        self.profile_id = self.preferences.value("profile_id", "cpu-4", type=str)
        self.deadline_seconds = self.preferences.value("deadline_seconds", 120, type=int)
        try:
            profiles.get(self.profile_id, self.deadline_seconds)
        except ValueError:
            self.profile_id, self.deadline_seconds = "cpu-4", 120
        self.collection = self.preferences.value("collection", DEFAULT_COLLECTION, type=str)
        self.large = self.preferences.value("large", False, type=bool)
        self.persist = self.preferences.value("persist", False, type=bool)
        self.capture = False
        self.status = {}
        self.current = ""
        self.operation = None
        self.deferred_refresh = False
        self.stop_requested = False
        self.owns_service = False
        self.closing = False
        self.allow_close = False
        self.client = client if client is not None else Client(self)
        self.client.progress.connect(self.progress)
        self.client.finished_request.connect(self.finished)
        style(QApplication.instance(), self.large)
        surface = QWidget()
        surface.setObjectName("surface")
        self.setCentralWidget(surface)
        shell = QHBoxLayout(surface)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.navigation = {}
        shell.addWidget(self.sidebar())
        main = QVBoxLayout()
        main.setSpacing(18)
        main.setContentsMargins(28, 24, 20, 18)
        shell.addLayout(main, 1)
        self.title = label("", "title")
        self.indicator = label("Checking…")
        self.refresh_button = button("", self.refresh)
        self.refresh_button.setToolTip("Refresh current view")
        self.refresh_button.setAccessibleName("Refresh current view")
        self.refresh_button.setIcon(icon("Refresh", "#cad6df", 18))
        self.refresh_button.setFixedSize(36, 36)
        self.refresh_button.setStyleSheet("padding: 6px;")
        top = row(self.title, None, self.indicator, self.refresh_button)
        top.setContentsMargins(0, 0, 8, 0)
        main.addLayout(top)
        self.banner = label("", "warning", True)
        self.banner.hide()
        main.addWidget(self.banner)
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self.banner.hide)
        self.pages = QStackedWidget()
        main.addWidget(self.pages, 1)
        self.overview = Overview(self)
        self.models = Models(self)
        self.settings = Settings(self)
        self.archive = ArchivePanel(self)
        self.screens = {"Overview": self.overview.page, "Models": self.models.page, "Archive": self.archive,
                        "Settings": self.settings.page, **build_panels(self)}
        for page in self.screens.values():
            self.pages.addWidget(page)
        self.navigate("Overview")
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.poll_overview)
        self.poll.start(15000)

    def sidebar(self):
        rail = QFrame()
        rail.setObjectName("sidebar")
        rail.setFixedWidth(216)
        column = QVBoxLayout(rail)
        column.setContentsMargins(15, 24, 15, 20)
        column.setSpacing(5)
        mark = label("")
        mark.setPixmap(icon("Nexus", size=34).pixmap(34, 34))
        brand = row(mark, label("TAM Nexus", "brand"), None)
        brand.setContentsMargins(6, 0, 0, 6)
        column.addLayout(brand)
        for category, titles in SECTIONS.items():
            group = label(category.upper(), "category")
            group.setContentsMargins(12, 21, 0, 6)
            column.addWidget(group)
            for title in titles:
                control = button("  " + title, lambda name=title: self.navigate(name), "nav")
                control.setIconSize(QSize(19, 19))
                control.setCheckable(True)
                self.navigation[title] = control
                column.addWidget(control)
        column.addStretch()
        column.addWidget(divider())
        self.local = label("", "muted")
        chip = label("")
        chip.setPixmap(icon("CPU", size=21).pixmap(21, 21))
        hardware = row(chip, self.local, None)
        hardware.setContentsMargins(10, 11, 0, 0)
        column.addLayout(hardware)
        return rail

    def notify(self, text):
        self.banner.setText(str(text))
        self.banner.show()
        self.notice_timer.start(7000)

    def navigate(self, title):
        self.current = title
        self.deferred_refresh = self.client.busy
        self.title.setText(title)
        self.pages.setCurrentWidget(self.screens[title])
        self.banner.hide()
        for name, control in self.navigation.items():
            control.setChecked(name == title)
            control.setIcon(icon(name, "#82e1d6" if name == title else "#a5b2be"))
        self.refresh()

    def refresh(self):
        self.local.setText(f"CPU  ·  {profiles.THREADS[self.profile_id]} threads")
        if self.current == "Models":
            self.models.refresh()
        elif self.current == "Overview":
            self.overview.render()
            self.poll_overview()
        elif not self.client.busy:
            refresh = getattr(self.pages.currentWidget(), "refresh", None)
            if refresh:
                refresh()

    def poll_overview(self):
        if self.current == "Overview" and not self.client.busy and not self.closing:
            self.control("status")

    def call(self, action, args, callback):
        options = {**args, "profile_id": self.profile_id, "deadline_seconds": self.deadline_seconds}
        if self.client.busy:
            callback({"error": "busy"})
            return
        self.operation = action
        if action in ("run", "session_run"):
            self.set_indicator("busy")

            def received(result):
                # The callback may immediately begin a history refresh.
                self.set_indicator(self.status.get("status", "unknown"))
                callback(result)

            self.client.submit(action, options, received)
        else:
            self.client.submit(action, options, callback)

    def set_indicator(self, state):
        colors = {"ready": ("#25403d", "#83e4ce"), "offline": ("#292f37", "#bcc7d2"),
                  "unknown": ("#292f37", "#bcc7d2"), "failed": ("#462f35", "#ffb9b0"),
                  "degraded": ("#45392a", "#f3c687"), "interrupted": ("#45392a", "#f3c687")}
        background, color = colors.get(state, ("#263b4b", "#9dd8f8"))
        self.indicator.setStyleSheet(f"background:{background}; color:{color}; border-radius:10px; "
                                     "padding:7px 13px; font-weight:600;")
        self.indicator.setText("●  " + readable(state))

    def progress(self, stage):
        if self.operation in ("start", "restart", "stop"):
            self.overview.detail.setText(stage)
            self.overview.detail.show()
            if "loading" in stage.lower():
                self.set_indicator("loading")

    def control(self, action):
        if self.client.busy:
            if action == "stop":
                self.client.cancel()
                self.stop_requested = True
                self.notify("Cancelling the current request before shutdown…")
            return
        if action != "status":
            state = "stopping" if action == "stop" else "starting"
            self.status = {**self.status, "status": state, "detail": ""}
            self.set_indicator(state)
            self.overview.render()
        self.call(action, {}, lambda result: self.observed(action, result))

    def observed(self, action, result):
        if "error" in result:
            result = {**result, "status": "degraded"}
            if result["error"].startswith("bridge_unavailable"):
                result["detail"] = "Coordinator unavailable. Check the runner installation and bridge permissions."
        state = result.get("status", "unknown")
        if action in ("start", "restart") and state == "ready":
            self.owns_service = True
        if state == "offline":
            self.owns_service = False
        if self.status.get("sandbox") and self.status.get("pid") == result.get("pid") and state == "ready":
            result.setdefault("sandbox", self.status["sandbox"])
        self.status = result
        self.set_indicator(state)
        self.overview.render()
        pending = result.get("pending")
        self.navigation["Approvals"].setText("  Approvals" + (f"   {pending}" if pending else ""))
        if self.closing and action == "stop":
            if state != "offline":
                dialog = QMessageBox(self)
                dialog.setTextFormat(Qt.PlainText)
                dialog.setWindowTitle("Shutdown unconfirmed")
                dialog.setText("The service may still be running. Close the window anyway?")
                dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
                dialog.setDefaultButton(QMessageBox.No)
                if dialog.exec() != QMessageBox.Yes:
                    self.closing = False
                    return
            self.allow_close = True
            QTimer.singleShot(0, self.close)

    def finished(self):
        if self.client.busy:
            return
        previous = self.operation
        self.operation = None
        if self.allow_close:
            return
        if self.closing or self.stop_requested:
            self.stop_requested = False
            if self.closing and not self.owns_service and previous not in ("start", "restart"):
                self.allow_close = True
                self.close()
            else:
                self.control("stop")
            return
        if self.deferred_refresh:
            self.deferred_refresh = False
            self.refresh()
        elif self.current == "Overview":
            self.overview.render()

    def closeEvent(self, event):
        if self.allow_close or (not self.client.busy and not self.owns_service):
            self.archive.shutdown()
            event.accept()
            return
        event.ignore()
        if self.closing:
            return
        self.closing = True
        self.notify("Finishing the current request and shutting down…")
        if self.client.busy:
            self.client.cancel()
        else:
            self.control("stop")


def main():
    if os.geteuid() == 0:
        raise SystemExit("Launch TAM Nexus from the unprivileged desktop account.")
    app = QApplication(sys.argv)
    app.setApplicationName("TAM Nexus")
    app.setWindowIcon(icon("Nexus"))
    fonts = QFontDatabase.families()
    for family in ("Inter", "Noto Sans", "Ubuntu", "DejaVu Sans"):
        if family in fonts:
            app.setFont(QFont(family))
            break
    window = ControlCenter()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
