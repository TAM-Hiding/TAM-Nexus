"""Offscreen desktop integration. The Unix transport and system service are fixtures."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject, QSettings, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from nexus import bridge, lifecycle, model_adapter
from nexus.coordinator import Coordinator, Rejected
from nexus.desktop import ControlCenter
from nexus.storage import encode


class LocalClient(QObject):
    """Drive the real handler with a private temporary root, without invoking sudo."""
    progress = Signal(str)
    finished_request = Signal()

    def __init__(self, root):
        super().__init__()
        self.root = root
        self.busy = False
        self.actions = []

    def submit(self, action, args, callback):
        self.actions.append(action)
        self.busy = True
        try:
            result = bridge.handle(self.root, action, args, progress=self.progress.emit)
        except (Rejected, ValueError) as exc:
            result = {"error": str(exc)}
        self.busy = False
        callback(result)
        self.finished_request.emit()


def fixture_reply(body, deadline, current, send_gate, uid, pid):
    if not current() or (uid, pid) != (999, 2100):
        raise AssertionError("missing test authorization")
    with send_gate():
        request = json.loads(body)
        if "response_format" in request:
            number = json.loads(request["messages"][-1]["content"])["invocation"]
            answer = encode({"version": 2, "invocation": number, "hypotheses": [{
                "explanation": "The disposable control may report a different volume.",
                "supporting": ["E1", "E2"], "contradictory": [],
                "uncertainty": "The exit codes alone cannot locate the cause.",
                "verification": "Measure the baseline solid independently."}], "experiment": None})
        else:
            answer = ("I can discuss ideas and answer questions here. I have no access to files or tools. "
                      "Use Investigations to review engineering evidence and authorize a separate request.")
    return encode({"model": "nexus-pilot", "choices": [{"finish_reason": "stop",
                   "message": {"role": "assistant", "content": answer}}]}).encode()


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setFont(QFont("Inter"))

    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.root = Path(folder) / "state"
        with Coordinator(self.root):
            pass
        settings = QSettings(str(Path(folder) / "prefs.ini"), QSettings.IniFormat)
        self.enterContext(patch("nexus.desktop.QSettings", return_value=settings))
        self.running = False
        self.enterContext(patch.object(lifecycle, "control", side_effect=self.service))
        self.send = self.enterContext(patch.object(model_adapter, "exchange", side_effect=fixture_reply))
        self.client = LocalClient(self.root)
        self.window = ControlCenter(self.client)
        self.window.resize(1190, 800)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def service(self, action, profile, **kwargs):
        if action in ("start", "restart"):
            self.running = True
        if action == "stop":
            self.running = False
        return {"status": "ready" if self.running else "offline", "confinement": self.running,
                "unit_id": "a" * 32, "pid": 2100 if self.running else None, "sandbox": True if self.running else None,
                "detail": "Simulated service · No live inference" if self.running else "Service stopped"}

    def screenshot(self, name):
        folder = os.environ.get("NX013_SCREENSHOTS")
        if folder:
            self.window.notify("Desktop test   /   Simulated service and model response")
            self.app.processEvents()
            self.assertTrue(self.window.grab().save(str(Path(folder) / f"{name}.png")))

    def choose(self, title):
        self.window.navigation[title].click()
        self.app.processEvents()
        self.assertEqual(self.window.title.text(), title)
        return self.window.pages.currentWidget()

    def review(self, control, text):
        clicked = []

        def decide():
            dialog = self.app.activeModalWidget()
            if dialog:
                for item in dialog.findChildren(QPushButton):
                    if item.text() == text:
                        clicked.append(text)
                        item.click()
                        return
                dialog.reject()

        QTimer.singleShot(0, decide)
        control.click()
        self.app.processEvents()
        self.assertEqual(clicked, [text])

    def test_navigation_profile_and_lifecycle(self):
        home = self.window.overview
        self.assertEqual(self.window.status["status"], "offline")
        self.window.resize(960, 650)
        for name in self.window.navigation:
            self.choose(name)
            self.assertEqual(self.window.width(), 960)
        self.window.settings.profile.setCurrentIndex(0)
        self.window.settings.deadline.setValue(60)
        self.window.settings.save()
        self.assertEqual((self.window.profile_id, self.window.deadline_seconds), ("cpu-2", 60))
        self.choose("Overview")
        home.start.click()
        self.assertEqual(self.window.status["status"], "ready")
        self.window.settings.profile.setCurrentIndex(1)
        self.window.settings.save()
        self.assertEqual(self.window.profile_id, "cpu-2")
        home.restart.click()
        home.stop.click()
        self.assertFalse(self.running)
        home.start.click()
        self.window.close()
        self.app.processEvents()
        self.assertFalse(self.window.isVisible())
        self.assertFalse(self.running)
        self.assertEqual(self.client.actions[-1], "stop")

    def test_chat_deny_then_approve_evaluation_and_private_history(self):
        self.window.overview.start.click()
        self.screenshot("overview")
        chat = self.choose("Conversation")
        chat.editor.setPlainText("Howdy, TAM. What are you capable of right now?")
        self.review(chat.submit, "Deny")
        self.send.assert_not_called()
        self.review(chat.submit, "Approve and send")
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(chat.records[-1]["status"], "completed")
        self.assertIsNone(chat.records[-1]["text"])
        self.assertTrue(any("I can discuss" in node.text() and node.textFormat() == Qt.PlainText
                            for node in chat.findChildren(QLabel)))
        self.assertIn("Ready", self.window.indicator.text())
        self.screenshot("conversation")
        chat.create.click()
        self.assertIsNone(chat.session)

        evaluations = self.choose("Evaluations")
        for task in ("invalid_reference", "context_limit", "comparison"):
            evaluations.tasks.setCurrentIndex(evaluations.tasks.findData(task))
            self.review(evaluations.submit, "Approve and send" if task == "comparison" else "Run check")
        self.assertEqual(self.send.call_count, 2)
        self.assertIn("Supporting", evaluations.details.toPlainText())
        resolved = json.loads(evaluations.selected["text"])["hypotheses"][0]["supporting"]
        self.assertEqual([r["work"] for r in resolved], [1, 2])
        self.screenshot("evaluations")
        with Coordinator(self.root, readonly=True) as coordinator:
            for table in ("reasoning_charges", "grants", "experiment_proposals"):
                self.assertEqual(coordinator.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_collection_scan_is_informational(self):
        folder = self.root.parent
        (folder / "<candidate>.gguf").write_bytes(b"invalid")
        self.window.collection = str(folder)
        self.choose("Models")
        models = self.window.models
        models.scan_button.click()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(3000))
        self.app.processEvents()
        self.assertTrue(models.scan_button.isEnabled())
        self.assertIn("1 GGUF", models.summary.text())
        self.assertIn("Invalid", models.results.itemAt(2).widget().text())
        self.assertFalse(self.running)
        self.send.assert_not_called()

    def test_failed_service_never_discloses(self):
        chat = self.choose("Conversation")
        chat.editor.setPlainText("private text")
        chat.submit.click()
        self.assertIn("not ready", chat.feedback.text())
        self.send.assert_not_called()
        self.window.observed("status", {"error": "bridge_unavailable_or_interrupted"})
        self.assertEqual(self.window.status["status"], "degraded")
        self.assertIn("bridge permissions", self.window.overview.detail.text())

    def test_async_bridge_stdin_cancellation_and_progress(self):
        import sys
        from PySide6.QtCore import QEventLoop, QProcess
        from nexus import desktop_client

        # Real child pipes, Qt signals and bridge framing. No privileged program or model.
        source = """
import sys,time
from unittest.mock import patch
sys.path.insert(0,sys.argv.pop())
from nexus import bridge
def handle(root, action, args, cancelled, progress):
    assert action == 'status' and args == {}
    progress('Running fixture')
    end = time.monotonic()+3
    while not cancelled() and time.monotonic() < end:
        time.sleep(.01)
    return {'interrupted': cancelled()}
with patch('os.geteuid',return_value=1001),patch.object(bridge,'handle',handle):
    bridge.serve()
"""
        class Child(QProcess):
            def start(child, program, args):
                self.assertEqual(program, "/usr/bin/sudo")
                self.assertEqual(args, ["-n", "-u", "nexus-runner", "--", "/usr/local/libexec/nexus-bridge"])
                super().start(sys.executable, ["-IS", "-c", source, str(Path(__file__).resolve().parents[1])])

        client = desktop_client.Client()
        loop = QEventLoop()
        seen = []
        client.progress.connect(lambda stage: (seen.append(stage), client.cancel()))
        client.finished_request.connect(loop.quit)
        with patch.object(desktop_client, "QProcess", Child):
            client.submit("status", {}, seen.append)
            QTimer.singleShot(5000, loop.quit)
            loop.exec()
        self.assertEqual(seen, ["Running fixture", {"interrupted": True}])
        self.assertFalse(client.busy)

    def test_operational_approval_and_history_views(self):
        from nexus.coordinator import OPERATOR
        with Coordinator(self.root, existing=True) as c:
            for i in (1, 2):
                message = c.execute(OPERATOR, f"m{i}", "message", text="Fixture")["message"]
                c.execute(OPERATOR, f"w{i}", "submit", message=message)
        packet = json.loads((Path(__file__).resolve().parents[1] /
                             "examples/nx-008/engineering-handoff.json").read_text())
        del packet["followup_observations"]
        self.window.overview.start.click()
        self.enterContext(patch("nexus.handoff.build", return_value=packet))
        self.enterContext(patch.object(model_adapter, "_peer_uid", return_value=999))
        self.client.cancel = lambda: None
        self.send.side_effect = lambda *args, approved_pid: fixture_reply(*args, approved_pid)
        result = bridge.handle(self.root, "reserve", {"works": [1, 2], "command": "case", "capture": True})
        self.assertEqual(result["invocation"], 1)
        inbox = self.choose("Approvals")
        with patch("nexus.panels.detail", return_value=True) as dialog:
            inbox.review(1)
            self.assertEqual(dialog.call_count, 2)
        self.assertEqual(self.window.current, "Investigations")
        self.assertTrue(any(node.text() == "Unverified hypothesis" for node in
                            self.window.pages.currentWidget().findChildren(QLabel)))
        self.assertEqual(bridge.handle(self.root, "history", {})["invocations"][0]["status"], "completed")
        self.assertEqual(bridge.handle(self.root, "capture_list", {})["entries"][0]["key"], "op-1")
        self.choose("Diagnostics")
        self.assertEqual(self.send.call_count, 1)
