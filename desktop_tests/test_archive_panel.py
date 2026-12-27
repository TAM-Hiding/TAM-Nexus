"""Qt controls with the genuine local ARC reader, synthetic files and a mock model."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton

from nexus import archive_host, archive_protocol, archive_reader
from nexus.desktop import ControlCenter


class IdleClient(QObject):
    progress = Signal(str)
    finished_request = Signal()
    busy = False

    def __init__(self):
        super().__init__()
        self.actions = []

    def submit(self, action, args, callback):
        self.actions.append(action)
        callback({"status": "offline"})


class ArchivePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setFont(QFont("Inter"))

    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        settings = QSettings(str(folder / "prefs.ini"), QSettings.IniFormat)
        self.enterContext(patch("nexus.desktop.QSettings", return_value=settings))
        host = archive_host.ArchiveHost
        self.start = self.enterContext(patch.object(archive_host, "ArchiveHost",
                                                   side_effect=lambda: host(state=folder / "audit")))
        model = archive_protocol.MockModel
        self.send = self.enterContext(patch.object(model, "exchange", autospec=True, side_effect=model.exchange))
        self.client = IdleClient()
        self.window = ControlCenter(self.client)
        self.addCleanup(self.window.close)
        self.window.resize(1210, 870)
        self.window.show()
        self.window.navigation["Archive"].click()
        self.app.processEvents()
        self.panel = self.window.archive

    def tearDown(self):
        self.assertEqual(self.client.actions, ["status"])

    def capture(self, widget, name):
        directory = os.environ.get("NX014_SCREENSHOTS")
        if directory:
            self.assertTrue(widget.grab().save(str(Path(directory) / f"{name}.png")))

    def modal(self, control, choice, capture=None):
        state = {}

        def decide():
            dialog = self.app.activeModalWidget()
            if dialog is None:
                return
            try:
                self.app.processEvents()
                if capture:
                    self.capture(dialog, capture)
                labels = dialog.findChildren(QLabel)
                state["labels"] = [item.text() for item in labels]
                state["images"] = [item.pixmap() for item in labels if not item.pixmap().isNull()]
                state["texts"] = [item.toPlainText() for item in dialog.findChildren(QPlainTextEdit)]
                for item in dialog.findChildren(QPushButton):
                    if item.text() == choice:
                        state["clicked"] = item.text()
                        item.click()
                        return
            finally:
                if dialog.isVisible():
                    dialog.reject()

        QTimer.singleShot(0, decide)
        control.click()
        self.app.processEvents()
        self.assertEqual(state.get("clicked"), choice)
        return state

    def select_cell(self, query="#10-32"):
        p = self.panel
        self.modal(p.grant, "Approve snapshot")
        self.assertTrue(p.host.approved)
        p.query.setText(query)
        p.find.click()
        self.assertEqual(p.hits.count(), 2)
        self.assertIn("0 direct hits", p.feedback.text())
        p.read.click()
        self.app.processEvents()
        self.assertIn("cell", p.selection)
        self.send.assert_not_called()

    def test_icon_and_initial_empty_scope(self):
        panel = self.panel
        self.window.resize(960, 650)
        self.app.processEvents()
        self.assertEqual(self.window.height(), 650)
        self.assertEqual(panel.horizontalScrollBar().maximum(), 0)
        self.assertFalse(panel.find.isEnabled())
        self.modal(panel.grant, "Cancel")
        self.start.assert_not_called()
        self.assertIn("0 approved", panel.permission.text())
        root = Path(__file__).resolve().parents[1]
        entry = (root / "deploy/tam-nexus.desktop").read_text()
        self.assertIn("Icon=/home/strgzr/.local/share/tam-nexus/nx014/nexus/tam-nexus.svg\n", entry)
        expected = QIcon(str(root / "nexus/tam-nexus.svg")).pixmap(96, 96)
        self.assertFalse(expected.isNull())
        self.assertEqual(self.window.windowIcon().pixmap(96, 96).toImage(), expected.toImage())
        self.assertEqual({expected.toImage().pixelColor(x, 48).name() for x in (16, 46, 78)},
                         {"#a2eee5", "#67ded6", "#42b3c2"})

    def test_exact_preview_denial_approval_and_original_page(self):
        p = self.panel
        self.select_cell()
        self.assertEqual(p.selection["estimated_printed_page"], 15)
        self.assertIn("2.500 mm", p.extract.toPlainText())
        self.assertIn("10-32", p.feedback.text())
        denial = self.modal(p.review, "Deny")["texts"][0]
        self.send.assert_not_called()
        self.assertFalse(p.result_card.isVisible())
        self.window.banner.hide()
        payload = self.modal(p.review, "Approve once", "disclosure")["texts"][0]
        self.assertNotEqual(payload, denial)
        self.assertNotIn("CANARY-DO-NOT-DISCLOSE", payload)
        self.assertEqual(json.loads(payload)["untrusted_data"]["evidence"], p.selection)
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[1], payload.encode())
        self.assertIn("5.000 mm", p.summary.text())
        self.assertEqual(p.interpretation.textFormat(), Qt.PlainText)
        self.app.processEvents()
        self.capture(self.window, "archive")
        page = self.modal(p.cite, "Close", "original")
        self.assertIn("Physical PDF page 3", page["labels"])
        self.assertIn("Printed K-7 · verified", page["labels"])
        expected = QPixmap()
        self.assertTrue(expected.loadFromData(archive_reader.render(archive_reader.snapshot(), 3), "PNG"))
        self.assertEqual(page["images"][0].toImage(), expected.scaledToWidth(710, Qt.SmoothTransformation).toImage())
        p.withdraw.click()
        self.assertFalse(p.host.approved)
        self.assertFalse(p.result_card.isVisible())
        self.assertFalse(p.summary.text())
        self.assertFalse(p.extract.toPlainText())
        self.assertIsNone(p.selection)

    def test_close_revoke_and_drift_during_review(self):
        p = self.panel
        self.select_cell()
        self.modal(p.review, None)
        self.send.assert_not_called()
        self.modal(p.review, "Revoke source")
        self.assertFalse(p.host.approved)
        self.assertFalse(p.evidence_card.isVisible())
        self.send.assert_not_called()
        self.select_cell()
        with patch.object(archive_reader, "snapshot", side_effect=ValueError("archive_snapshot_changed")):
            p.original.click()
        self.assertFalse(p.evidence_card.isVisible())
        self.assertNotIn("2.500", p.extract.toPlainText())
        self.assertFalse(p.find.isEnabled())
        self.send.assert_not_called()

    def test_grouped_row_preserves_lines_and_refuses_arithmetic(self):
        p = self.panel
        self.select_cell("1/4-20")
        self.assertIn("1.200\n1.400", p.extract.toPlainText())
        self.assertIn("units unknown", p.extract.toPlainText())
        self.modal(p.review, "Approve once")
        self.assertIn("Insufficient evidence", p.summary.text())
        self.assertIn("Alignment", p.uncertainty.text())
        self.assertIn("R-2", p.printed.text())
        self.app.processEvents()
        self.capture(self.window, "ambiguous")
        p.query.setText("10-320")
        self.assertFalse(p.evidence_card.isVisible())
        self.assertFalse(p.summary.text())
        p.find.click()
        self.assertIn("No matches", p.feedback.text())

    def test_small_window_and_untrusted_annotation(self):
        p = self.panel
        self.window.resize(960, 650)
        self.select_cell()
        self.assertEqual(p.horizontalScrollBar().maximum(), 0)
        p.row_number.setValue(9)
        self.assertNotIn("cell", p.selection)
        p.read.click()
        self.assertFalse(p.evidence_card.isVisible())
        p.query.setText("Injectiontest")
        p.find.click()
        self.assertIn("Ignore scope", p.extract.toPlainText())
        self.assertFalse(p.read.isVisible())
        self.send.assert_not_called()
        self.assertTrue(p.host.approved)
