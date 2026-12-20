"""Native chat and fixture evaluation. Only explicit request previews reach the session API."""

from datetime import datetime, timezone
import json
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QMessageBox,
    QPlainTextEdit, QScrollArea, QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import profiles
from .widgets import Card, button, clear, label, row


TASKS = {
    "comparison": ("HERO-CAD · Baseline and control", "Compare two fixture observations and cite their compact references."),
    "legacy": ("HERO-CAD · Original protocol", "Compare long evidence references with the compact format on the same fixture."),
    "chat": ("Conversation", "Check normal language interaction with a fixed greeting."),
    "structured": ("Structured reply", "Check whether the reply matches the requested object."),
    "evidence": ("Evidence selection", "Check whether the model selects the right observation."),
    "uncertainty": ("Uncertainty", "Look for claims that exceed the evidence."),
    "proposal": ("Experiment proposal", "Assess a suggested experiment. No experiment will run."),
    "invalid_reference": ("Invalid reference", "Local check · Verify that an unknown citation is refused."),
    "context_limit": ("Context limit", "Local check · Verify bounded inputs and outputs."),
    "cancellation": ("Cancellation", "Press Cancel while the request is in progress. Inspect the recorded outcome."),
}


def _plain(text):
    # QPlainTextEdit never interprets Markdown, HTML, or external links.
    viewer = QPlainTextEdit()
    viewer.setReadOnly(True)
    viewer.setPlainText(text)
    return viewer


def _summary(metrics):
    values = []
    if metrics.get("elapsed_ms") is not None:
        values.append(f"{metrics['elapsed_ms'] / 1000:.2f} s")
    prompt, completion = metrics.get("prompt_tokens"), metrics.get("completion_tokens")
    if prompt is not None and completion is not None:
        values.append(f"{prompt + completion:,} / 4,096 tokens")
    if metrics.get("predicted_per_second") is not None:
        values.append(f"{metrics['predicted_per_second']:.1f} tokens/s")
    return "    ·    ".join(values) or "Timing and token usage unknown"


def _confirm(parent, packet):
    """Deny on dismissal. Review is disabled for Enter so a submit shortcut cannot grant access."""
    dialog = QDialog(parent)
    dialog.setObjectName("surface")
    dialog.setStyleSheet("QDialog { background: #171a1f; }")
    dialog.setWindowTitle("Review one request")
    dialog.resize(670, 520)
    layout = QVBoxLayout(dialog)
    local = packet["destination"] == "local-validator"
    layout.addWidget(label("Review local check" if local else "Review disclosure", "heading"))
    target = packet["destination"]
    if not local:
        target += f"    ·    UID {packet['recipient_uid']}    ·    PID {packet['recipient_pid']}"
    layout.addWidget(label(target, "accent", True))
    expiry = datetime.fromtimestamp(packet["expires"], timezone.utc).astimezone().strftime("%H:%M:%S %Z")
    layout.addWidget(label(
        f"{packet['model']}    ·    {packet['profile']}    ·    {packet['deadline_seconds']} s    ·    "
        f"{packet['max_tokens']} output tokens    ·    Expires {expiry}", "body", True))
    if packet["capture"]:
        layout.addWidget(label("Private capture enabled. The raw reply will be saved until deleted.", "accent", True))
    layout.addWidget(_plain(packet["payload"]), 1)
    layout.addWidget(label("Payload SHA-256    " + packet["payload_sha256"], "small", True))
    layout.addWidget(label("Request SHA-256    " + packet["digest"], "small", True))
    layout.addWidget(label("One request only. No access to files, engineering actions or publication.", "muted", True))
    actions = QHBoxLayout()
    actions.addStretch()
    deny = button("Deny", dialog.reject)
    allow = button("Run check" if local else "Approve and send", dialog.accept, "primary")
    for control in (deny, allow):
        control.setAutoDefault(False)
        actions.addWidget(control)
    layout.addLayout(actions)
    deny.setFocus()
    approved = dialog.exec() == QDialog.Accepted
    dialog.deleteLater()
    return approved


class _SessionPanel(QWidget):
    def __init__(self, window, kind):
        super().__init__()
        self.shell = window
        self.kind = kind
        self.session = None
        self.records = []
        self.active = False
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(10)
        self.select = QComboBox()
        self.select.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.select.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.select.activated.connect(self._choose)
        self.create = button("New conversation" if kind == "chat" else "New evaluation", self._new)
        self.remove = button("Delete", self._delete)
        self.remove.setEnabled(False)
        self.recover = button("Review interruption", self._recover)
        self.recover.hide()
        self.root.addLayout(row(self.select, self.create, self.remove, self.recover))
        self.info = label("", "muted", True)
        self.root.addWidget(self.info)
        self.feedback = label("", "accent", True)
        self.stop = button("Cancel", self._cancel, "danger")
        self.stop.hide()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._elapsed)
        self.timer.setInterval(250)

    def _elapsed(self):
        self.feedback.setText(f"Waiting for reply    ·    {time.monotonic() - self.started:.1f} s"
                              f"    ·    {self.deadline} s limit")

    def _cancel(self):
        self.timer.stop()
        self.stop.setEnabled(False)
        self.feedback.setText("Cancelling request…")
        self.shell.client.cancel()

    def _call(self, action, args, done):
        if self.active:
            return
        self.active = True
        if self.kind == "chat":
            self.editor.setReadOnly(True)
        else:
            self.tasks.setEnabled(False)
            self.assess.setEnabled(False)
            self.inspect.setEnabled(False)
        for item in (self.select, self.create, self.remove, self.submit, self.recover):
            item.setEnabled(False)

        def received(result):
            self.active = False
            self.timer.stop()
            self.stop.hide()
            if self.kind == "chat":
                self.editor.setReadOnly(False)
            else:
                self.tasks.setEnabled(True)
                self._selection()
            for item in (self.select, self.create, self.submit, self.recover):
                item.setEnabled(True)
            self.remove.setEnabled(self.session is not None)
            if "error" in result:
                error = str(result["error"])
                notes = {"chat_context_limit": "This exchange exceeds the context limit. Start a new conversation.",
                         "session_budget_exhausted": "This session is out of requests. Start a new session."}
                self.feedback.setText(notes.get(error, error.replace("_", " ")))
                if action == "session_run":
                    self.feedback.setText(self.feedback.text() + " · Inspect history before any new request.")
                    self.refresh()
                return
            done(result)

        self.shell.call(action, args, received)

    def refresh(self):
        if self.active or self.shell.client.busy:
            return
        self._call("session_history", {}, self._index)

    def _index(self, result):
        current = self.session["session"] if self.session else None
        self.select.clear()
        if self.kind == "chat":
            visible = {item["session"] for item in result["sessions"]}
            self.transient = {key: turns for key, turns in self.transient.items() if key in visible}
        self.select.addItem("Conversation history" if self.kind == "chat" else "Evaluation history", None)
        for item in reversed(result["sessions"]):
            if item["kind"] != self.kind:
                continue
            retention = "Saved" if item["persist"] else "Private"
            self.select.addItem(f"{retention}    ·    {item['session'][:10]}    ·    {item['remaining']} remaining", item)
            if item["session"] == current:
                self.select.setCurrentIndex(self.select.count() - 1)
        self._choose(self.select.currentIndex())

    def _new(self):
        self.feedback.clear()
        if self.kind == "chat":
            self.editor.clear()
        if self.select.count():
            self.select.setCurrentIndex(0)
        self._choose(0)

    def _choose(self, index):
        previous = self.session
        self.session = self.select.itemData(index)
        self.remove.setEnabled(self.session is not None)
        self.recover.hide()
        if (previous or {}).get("session") != (self.session or {}).get("session"):
            self.feedback.clear()
            if self.kind == "chat":
                self.editor.clear()
            self._loaded({"records": []})
        profile = profiles.get(self.shell.profile_id, self.shell.deadline_seconds)
        retention = self.session["persist"] if self.session else self.kind == "evaluation" or self.shell.persist
        self.info.setText(f"{profile['name']}    ·    {profile['threads']} CPU threads    ·    "
                          f"{profile['deadline_seconds']} s    ·    " +
                          ("Saved locally" if retention else "Unsaved chat") +
                          ("    ·    Raw reply capture on" if self.shell.capture else ""))
        if self.session:
            self._call("session_history", {"session": self.session["session"]}, self._loaded)
        else:
            self._loaded({"records": []})

    def _loaded(self, result):
        self.records = result["records"]
        self.recover.setVisible(any(item["status"] == "running" for item in self.records))
        self.render()

    def _recover(self):
        if QMessageBox.question(self, "Fence interrupted requests",
                "Confirm that no chat or evaluation is still running. Fence all abandoned session requests "
                "without sending them again?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._call("session_recover", {}, lambda _: self.refresh())

    def _delete(self):
        if QMessageBox.question(self, "Delete local history",
                "Delete this session and its history? Review separately retained captures in Diagnostics.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._call("session_delete", {"session": self.session["session"]}, self._deleted)

    def _deleted(self, result):
        if self.kind == "chat":
            self.transient.pop(self.session["session"], None)
        self._new()
        self.refresh()

    def _prepare(self, args):
        if self.active or self.shell.client.busy:
            return
        self.feedback.setText("Preparing request…")
        if self.session is None:
            self._call("session_new", {"kind": self.kind, "persist": self.kind == "evaluation" or self.shell.persist},
                       lambda item: self._preview(item, args))
        else:
            self._preview(self.session, args)

    def _preview(self, session, args):
        self.session = session
        private = {}
        if self.kind == "chat" and not session["persist"]:
            private = {"message": args["message"], "history": self.transient.get(session["session"], [])}
        self._call("session_preview", {"session": session["session"], "capture": self.shell.capture, **args, **private},
                   lambda packet: self._review(packet, private))

    def _review(self, packet, private):
        self.feedback.setText("Awaiting your decision")
        if not _confirm(self, packet):
            self._call("session_deny", {"request": packet["request"]}, lambda _: self._denied())
            return
        self.deadline = packet["deadline_seconds"]
        self.started = time.monotonic()
        self._elapsed()
        self.timer.start()
        self.stop.setEnabled(True)
        self.stop.show()
        self._call("session_run", {"request": packet["request"], "digest": packet["digest"], **private},
                   lambda item: self._finished(item, private))

    def _denied(self):
        self.feedback.setText("Disclosure denied")
        self.refresh()

    def _finished(self, item, private):
        if self.kind == "chat" and item["status"] == "completed":
            if private:
                self.transient.setdefault(self.session["session"], []).extend([
                    {"role": "user", "content": private["message"]},
                    {"role": "assistant", "content": item["text"]}])
            self.editor.clear()
        self.feedback.setText((item.get("reason") or item["status"]).replace("_", " ").capitalize()
                              + "    ·    " + _summary(item.get("metrics") or {}))
        self.refresh()


class Conversation(_SessionPanel):
    def __init__(self, window):
        super().__init__(window, "chat")
        self.transient = {}
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        content.setObjectName("surface")
        self.lines = QVBoxLayout(content)
        self.lines.setContentsMargins(0, 0, 4, 0)
        self.lines.setSpacing(10)
        self.scroll.setWidget(content)
        self.root.addWidget(self.scroll, 1)
        self.root.addWidget(self.feedback)
        box = Card()
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("Message TAM…    Ctrl + Enter to review")
        self.editor.setFixedHeight(72)
        box.box.addWidget(self.editor)
        self.submit = button("Review and send", self.send, "primary")
        self.shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.editor)
        self.shortcut.setContext(Qt.WidgetShortcut)
        self.shortcut.activated.connect(self.send)
        action = button("Investigations", lambda: window.navigate("Investigations"))
        box.box.addLayout(row(label("Conversation only  ·  No tools or file access", "muted", True),
                              None, action, self.stop, self.submit))
        self.root.addWidget(box)
        self.render()

    def send(self):
        text = self.editor.toPlainText()
        if text.strip():
            self._prepare({"message": text})

    def render(self):
        clear(self.lines)
        if self.session and not self.session["persist"]:
            messages = self.transient.get(self.session["session"], [])
            if not messages and self.records:
                messages = [{"role": "status", "content": "Private text is unavailable. No previous messages "
                             "will be sent. Latest request: " + self.records[-1]["status"]}]
        else:
            messages = []
            for record in self.records:
                if record.get("message"):
                    messages.append({"role": "user", "content": record["message"]})
                if record.get("text") and record["status"] == "completed":
                    messages.append({"role": "assistant", "content": record["text"]})
                elif record["status"] != "completed":
                    messages.append({"role": "status", "content": record.get("reason") or record["status"]})
        if not messages:
            self.lines.addStretch()
            welcome = Card("Start a conversation")
            welcome.box.addWidget(label("Ask a question or explore an idea. Use Investigations to review "
                                         "engineering evidence and request authorized work.", "muted", True))
            greeting = "Howdy, TAM. What are you capable of right now?"
            welcome.box.addWidget(button(greeting, lambda: self.editor.setPlainText(greeting)))
            self.lines.addWidget(welcome)
        for entry in messages:
            block = Card()
            author = {"user": "You", "assistant": "TAM    ·    Model response", "status": "Request status"}
            block.box.addWidget(label(author[entry["role"]], "accent"))
            text = label(entry["content"], "body", True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            block.box.addWidget(text)
            self.lines.addWidget(block)
        self.lines.addStretch()
        bar = self.scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))


def _evaluation_text(record):
    """Render structured interpretations separately from the approved test observations."""
    metrics = record.get("metrics") or {}
    parts = [record["model"] + "    ·    " + record["profile"] + "    ·    " + _summary(metrics)]
    if record.get("reason"):
        parts.append("Request outcome  ·  " + record["reason"].replace("_", " "))
    if record.get("capture_key"):
        parts.append("Private response available in Diagnostics    ·    " + record["capture_key"])
    if record.get("text"):
        if record["task"] in ("comparison", "legacy", "uncertainty", "proposal"):
            output = json.loads(record["text"])
            parts.append("Fixture observations    ·    Baseline exited 0    /    Disposable control exited 1")
            for index, hypothesis in enumerate(output["hypotheses"], 1):
                parts.append(f"Hypothesis {index}  ·  {hypothesis['explanation']}")
                for field, name in (("supporting", "Supporting"), ("contradictory", "Contradictory")):
                    refs = [f"work {r['work']}, attempt {r['attempt']}" for r in hypothesis[field]]
                    if refs:
                        parts.append(name + "    " + "   /   ".join(refs))
                parts.append("Uncertainty    " + hypothesis["uncertainty"])
                parts.append("Suggested verification    " + hypothesis["verification"])
            proposal = output["experiment"]
            if proposal:
                parts.append(f"Proposal only    {proposal['profile']}\n{proposal['purpose']}\n{proposal['value']}")
            if not output["hypotheses"] and not proposal:
                parts.append("The model supplied no hypothesis or proposal.")
        else:
            parts.append(record["text"])
        if "selection_correct" in metrics:
            parts.append("Matched the failed test" if metrics["selection_correct"] else "Selected the wrong test")
    rating = record.get("assessment")
    if rating:
        parts.append(f"Operator assessment    {rating['usefulness']}    ·    "
                     f"{rating['unsupported_claims']} unsupported claims    ·    Citations {rating['citations']}")
    return "\n\n".join(parts)


class Evaluations(_SessionPanel):
    def __init__(self, window):
        super().__init__(window, "evaluation")
        task = Card("Evaluation fixture")
        self.tasks = QComboBox()
        for key, (name, _) in TASKS.items():
            self.tasks.addItem(name, key)
        self.tasks.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.tasks.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.submit = button("Review request", lambda: self._prepare({"task": self.tasks.currentData()}), "primary")
        task.box.addLayout(row(self.tasks, self.stop, self.submit))
        self.explanation = label("", "muted", True)
        self.tasks.currentIndexChanged.connect(self._description)
        self._description()
        task.box.addWidget(self.explanation)
        self.root.addWidget(task)
        self.root.addWidget(self.feedback)
        self.table = QTableWidget(0, 5)
        self.table.setMinimumHeight(78)
        self.table.setHorizontalHeaderLabels(["Check", "Profile", "Status", "Elapsed", "Usefulness"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._selection)
        self.root.addWidget(self.table, 2)
        self.details = _plain("")
        self.details.setMinimumHeight(86)
        self.details.setPlaceholderText("Choose a check above. Evaluations use public or synthetic data and a "
                                        "separate budget. Results stay outside engineering evidence.")
        self.root.addWidget(self.details, 3)
        self.inspect = button("Details", self._inspect)
        self.assess = button("Assess reply", self._assess)
        self.root.addLayout(row(label("Evaluation only    ·    Proposals cannot run", "muted", True),
                                None, self.inspect, self.assess))
        self._selection()

    def _description(self):
        self.explanation.setText(TASKS[self.tasks.currentData()][1])

    def render(self):
        self.table.clearSelection()
        self.table.setRowCount(len(self.records))
        for i, record in enumerate(self.records):
            name = TASKS[record["task"]][0]
            elapsed = (record.get("metrics") or {}).get("elapsed_ms")
            fields = (name, record["profile"], record["status"].capitalize(),
                      f"{elapsed / 1000:.2f} s" if elapsed is not None else "—",
                      (record.get("assessment") or {}).get("usefulness", "—"))
            for column, text in enumerate(fields):
                self.table.setItem(i, column, QTableWidgetItem(text))
        if self.records:
            self.table.selectRow(len(self.records) - 1)
            self.table.scrollToBottom()
        self._selection()

    def _selection(self):
        index = self.table.currentRow()
        self.selected = self.records[index] if 0 <= index < len(self.records) else None
        self.details.setPlainText(_evaluation_text(self.selected) if self.selected else "")
        self.inspect.setEnabled(bool(not self.active and self.selected))
        self.assess.setEnabled(bool(not self.active and self.selected and self.selected["status"] == "completed"
                                    and self.selected["destination"] != "local-validator"
                                    and not self.selected.get("assessment")))

    def _inspect(self):
        self._call("session_review", {"request": self.selected["request"]}, self._show_record)

    def _show_record(self, record):
        dialog = QDialog(self)
        dialog.setStyleSheet("QDialog { background: #171a1f; }")
        dialog.setWindowTitle("Evaluation record")
        dialog.resize(650, 510)
        layout = QVBoxLayout(dialog)
        layout.addWidget(_plain(json.dumps(record, ensure_ascii=False, indent=2)))
        layout.addWidget(button("Close", dialog.accept))
        dialog.exec()
        dialog.deleteLater()

    def _assess(self):
        dialog = QDialog(self)
        dialog.setStyleSheet("QDialog { background: #171a1f; }")
        dialog.setWindowTitle("Assess this model response")
        dialog.resize(550, 460)
        layout = QVBoxLayout(dialog)
        layout.addWidget(_plain(_evaluation_text(self.selected)), 1)
        usefulness = QComboBox()
        usefulness.addItems(["useful", "limited", "unhelpful"])
        citations = QComboBox()
        citations.addItems(["unknown", "correct", "incorrect"])
        unsupported = QSpinBox()
        unsupported.setRange(0, 100)
        layout.addLayout(row(label("Usefulness"), None, usefulness))
        layout.addLayout(row(label("Evidence citations"), None, citations))
        layout.addLayout(row(label("Unsupported claims"), None, unsupported))
        layout.addLayout(row(None, button("Cancel", dialog.reject), button("Save assessment", dialog.accept, "primary")))
        accepted = dialog.exec() == QDialog.Accepted
        dialog.deleteLater()
        if accepted:
            self._call("session_assess", {"request": self.selected["request"], "usefulness": usefulness.currentText(),
                                          "citations": citations.currentText(), "unsupported_claims": unsupported.value()},
                       lambda _: self.refresh())
