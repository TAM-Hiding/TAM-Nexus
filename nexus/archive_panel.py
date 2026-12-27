"""Operator-side synthetic Archive workspace. No coordinator or live model calls."""

from datetime import datetime
from functools import wraps
import json
import sqlite3

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QLineEdit, QPlainTextEdit,
                               QSizePolicy, QSpinBox, QVBoxLayout)

from .panels import Panel
from .widgets import button, label, row, scroll

ERRORS = (ValueError, OSError, ImportError, sqlite3.Error)
REVOKE = 2


def guarded(action):
    """Never leave content or a send button attached to a failed request."""
    @wraps(action)
    def perform(self, *args):
        try:
            action(self, *args)
        except ERRORS as error:
            self.clear_evidence()
            self.refresh()
            reason = str(error) if isinstance(error, ValueError) else ""
            if not reason.isascii() or not reason.replace("_", "").isalnum() or len(reason) > 80:
                reason = "check_the_reader_and_private_audit"
            self.feedback.setText("Archive stopped. " + reason.replace("_", " ").capitalize() + ".")
    return perform


def plain(text=""):
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setPlainText(text)
    return view


def review(parent, title, explanation, data, approve=None, *, disclosure=False):
    """Show the original payload verbatim. Enter, Escape and dialog dismissal never grant."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(740, min(710, dialog.screen().availableGeometry().height() - 50) if disclosure else 400)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 20, 22, 20)
    layout.setSpacing(12)
    layout.addWidget(label(title, "heading"))
    layout.addWidget(label(explanation, "muted", True))
    if disclosure:
        binding = data["binding"]
        layout.addWidget(label(f'{binding["destination"]}   ·   Instance {binding["unit_id"]}', "accent", True))
        expiry = datetime.fromtimestamp(binding["expires"]).astimezone().strftime("%H:%M:%S %Z")
        layout.addWidget(label(f'Profile {binding["profile"]}    ·    Send {binding["send_number"]} of '
                               f'{binding["limits"]["sends"]}    ·    Expires {expiry}', "muted", True))
        layout.addWidget(label(f'Exact payload   ·   {len(data["payload"].encode())} bytes', "body"))
        layout.addWidget(plain(data["payload"]), 3)
        layout.addWidget(label("Bound scope, profile and limits"))
        layout.addWidget(plain(json.dumps(binding, indent=2, ensure_ascii=False)), 2)
        layout.addWidget(label("Review SHA-256   " + data["digest"], "small", True))
    else:
        layout.addWidget(plain(json.dumps(data, indent=2, ensure_ascii=False)))
    cancel = button("Deny" if disclosure else "Cancel" if approve else "Close", dialog.reject)
    controls = row(None, cancel)
    if disclosure:
        controls.insertWidget(0, button("Revoke source", lambda: dialog.done(REVOKE), "danger"))
    if approve:
        controls.addWidget(button(approve, dialog.accept, "primary"))
    for index in range(controls.count()):
        control = controls.itemAt(index).widget()
        if control:
            control.setAutoDefault(False)
    layout.addLayout(controls)
    cancel.setFocus()
    result = dialog.exec()
    dialog.deleteLater()
    return result


class ArchivePanel(Panel):
    def __init__(self, window):
        super().__init__(window)
        self.host = self.selection = self.results = None
        scope = self.card("")
        scope.setSpacing(8)
        self.permission = label("", "accent")
        self.grant = button("Approve source", self.approve, "primary")
        self.withdraw = button("Revoke source", self.revoke, "danger")
        scope.addLayout(row(label("Orbit calibration notes   ·   S1", "heading", True),
                            None, self.permission, self.grant, self.withdraw))
        scope.addWidget(label("Synthetic source    ·    Second document locked    ·    Local mock only", "muted", True))
        self.query = QLineEdit("#10-32")
        self.query.setMaxLength(128)
        self.query.setAccessibleName("Search approved Archive sources")
        self.query.setPlaceholderText("Try #10-32 or 1/4-20")
        self.find = button("Search", self.search, "primary")
        self.query.returnPressed.connect(self.find.click)
        self.query.textChanged.connect(self.clear_evidence)
        scope.addLayout(row(self.query, self.find))
        self.feedback = label("", "muted", True)
        scope.addWidget(self.feedback)

        evidence = self.card("")
        evidence.setSpacing(8)
        self.evidence_card = evidence.parentWidget()
        self.original = button("", self.page, "link")
        self.printed = label("", "muted")
        evidence.addLayout(row(label("Source evidence", "heading"), None, self.original, self.printed,
                               button("Details", self.details)))
        self.hits = QComboBox()
        self.hits.setAccessibleName("Select an Archive search result")
        self.hits.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.hits.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.hits.currentIndexChanged.connect(self.select)
        self.row_number, self.column_number = QSpinBox(), QSpinBox()
        for field, title in ((self.row_number, "Row"), (self.column_number, "Column")):
            field.setPrefix(title + " ")
            field.setButtonSymbols(QSpinBox.PlusMinus)
            field.setRange(1, 999)
            field.valueChanged.connect(self.whole)
        self.read = button("Read cell", self.cell)
        evidence.addLayout(row(self.hits, self.row_number, self.column_number, self.read))
        self.extract = plain()
        self.extract.setAccessibleName("Untrusted Archive extraction")
        self.extract.setMinimumHeight(125)
        self.extract.setMaximumHeight(188)
        evidence.addWidget(self.extract)
        self.warning = label("", "warning", True)
        self.review = button("Review disclosure", self.disclose, "primary")
        self.review.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        evidence.addLayout(row(self.warning, self.review))

        output = self.card("")
        output.setSpacing(8)
        self.result_card = output.parentWidget()
        self.summary = label("", "accent", True)
        self.cite = button("", self.page, "link")
        output.addLayout(row(label("Mock interpretation   ·   Untrusted", "heading"), None, self.cite))
        self.interpretation = label("", wrap=True)
        self.uncertainty = label("", "muted", True)
        for widget in (self.interpretation, self.uncertainty, self.summary):
            output.addWidget(widget)
        self.refresh()

    def clear_evidence(self):
        self.results = self.selection = None
        self.hits.clear()
        self.extract.clear()
        self.evidence_card.hide()
        self.feedback.clear()
        for item in (self.printed, self.warning):
            item.clear()
        self.original.setText("")
        self.clear_answer()

    def clear_answer(self):
        self.result_card.hide()
        self.cite.setText("")
        for item in (self.interpretation, self.uncertainty, self.summary):
            item.clear()

    @guarded
    def refresh(self):
        approved = bool(self.host and self.host.approved)
        if approved and self.selection:
            self.host.resolve(self.selection["ref"])
        self.permission.setText("1 approved" if approved else "0 approved")
        self.grant.setVisible(not approved)
        self.withdraw.setVisible(approved)
        self.query.setEnabled(approved)
        self.find.setEnabled(approved)
        if not approved:
            self.query.setText("#10-32")
            self.clear_evidence()
            self.feedback.setText("Approve this snapshot to search. A separate decision controls each disclosure.")

    @guarded
    def approve(self):
        from .archive_host import ArchiveHost, SNAPSHOT
        result = review(self, "Approve one synthetic source",
                        "Search this snapshot in the current session. The second source stays locked. "
                        "No model will receive anything on approval.",
                        {"document": "Orbit calibration notes", "edition": "S1", "source": "orbit",
                         "snapshot": SNAPSHOT}, "Approve snapshot")
        if result == QDialog.Accepted:
            if self.host is None:
                self.host = ArchiveHost()
            self.host.approve(SNAPSHOT)
            self.refresh()
            self.feedback.setText("Try #10-32 for the calibration table or 1/4-20 for a grouped row.")

    @guarded
    def revoke(self):
        self.host.revoke()
        self.window.banner.hide()
        self.refresh()
        self.feedback.setText("Revoked. Previous disclosures and retained outputs cannot be recalled.")

    def shutdown(self):
        if self.host:
            try:
                self.host.close()
            except ERRORS:
                self.window.notify("Archive closed. Check the private audit before reopening.")
            finally:
                self.host = None
                self.refresh()

    @guarded
    def search(self):
        self.clear_evidence()
        self.results = result = self.host.search(self.query.text())
        for i, item in enumerate(result["items"], 1):
            kind = "Grid" if item["entry_index"] is None else "Passage"
            title = item["sections"][-1] if item["sections"] else f'PDF {item["page_start"]}'
            self.hits.addItem(f'{i}   ·   {kind}   /   {title}')
        count = len(result["items"])
        if not count:
            text = "No matches in this scope. Evidence is insufficient."
        else:
            text = f'Original {result["query"]}   ·   {result["counts"][0]} direct hits'
            matches = [alias for alias, hits in zip(result["aliases"][1:], result["counts"][1:]) if hits]
            if matches:
                text += "    /    Alias hits   ·   " + ", ".join(matches[:3])
            text += f'    /    {count} result{"s" if count != 1 else ""}'
            self.evidence_card.show()
        if result["truncated"]:
            text += "   ·   Retrieval truncated"
        self.feedback.setText(text)

    def select(self, index):
        if index < 0:
            return
        item = self.results["items"][index]
        for control in (self.row_number, self.column_number, self.read):
            control.setVisible(bool(item["layout_id"]))
        self.row_number.setValue(3 if item["layout_id"] == "groups" else 2)
        self.column_number.setValue(2)
        self.whole()

    def whole(self):
        self.show_item(self.results["items"][self.hits.currentIndex()])

    @guarded
    def cell(self):
        if "cell" in self.selection:
            self.whole()
            return
        self.show_item(self.host.cell(self.selection["ref"], self.row_number.value(),
                                     self.column_number.value()))

    def show_item(self, item):
        self.clear_answer()
        self.selection = item
        self.original.setText(f'Open PDF page {item["page_start"]}')
        self.printed.setText("Printed " + item["printed"] + " · verified" if item["printed"] else "Print label unknown")
        cell = item.get("cell")
        if cell:
            lines = [f'{cell["caption"]}    ·    Row {cell["row"]}, column {cell["column"]}',
                     f'{cell["row_label"]}    /    {cell["heading"] or "Unknown header"}    ·    {cell["value"]} '
                     f'{cell["units"] or "(units unknown)"}',
                     "Footnotes   ·   " + " ".join(cell["footnotes"] or ["Unknown"])]
            self.read.setText("Whole table")
        else:
            lines = [item["text"]]
            self.read.setText("Read cell")
        for context, ref in zip(item["context"], item["context_refs"]):
            if cell and context in (cell["footnotes"] or []):
                continue
            lines.append(f'PDF {ref["page"]}   ·   {context}')
        self.extract.setPlainText("\n".join(lines))
        warning = " · ".join(item["warnings"]) or "Check the original"
        self.warning.setText("Untrusted extraction   ·   " + warning)

    @guarded
    def details(self):
        self.host.resolve(self.selection["ref"])
        review(self, "Source details", "Untrusted extraction. Only verified printed labels identify a page.",
               {"query": self.results["query"], "raw_hits": dict(zip(self.results["aliases"], self.results["counts"])),
                "truncated": self.results["truncated"], "selected": self.selection})

    @guarded
    def page(self):
        image = QPixmap()
        if not image.loadFromData(self.host.page(self.selection["ref"]), "PNG"):
            raise ValueError("original_page_unavailable")
        dialog = QDialog(self)
        dialog.setWindowTitle("Original synthetic PDF")
        dialog.resize(760, min(850, self.screen().availableGeometry().height() - 50))
        layout = QVBoxLayout(dialog)
        layout.addLayout(row(label(f'Physical PDF page {self.selection["page_start"]}', "heading"),
                             label(self.printed.text(), "muted"), None, button("Close", dialog.reject)))
        view = label("")
        view.setAlignment(Qt.AlignCenter)
        view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        view.setPixmap(image.scaledToWidth(710, Qt.SmoothTransformation))
        area = scroll(view)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(area)
        dialog.exec()
        dialog.deleteLater()

    @guarded
    def disclose(self):
        self.clear_answer()
        selected = self.selection["ref"]
        packet = self.host.preview(selected)
        decision = review(self, "Review one disclosure",
                          "Only this synthetic context goes to the local mock. A later revocation cannot undo a send.",
                          packet, "Approve once", disclosure=True)
        if decision == REVOKE:
            self.revoke()
            return
        if decision != QDialog.Accepted:
            self.host.deny(packet["digest"])
            self.window.notify("Disclosure denied. Nothing sent.")
            return
        if not self.selection or self.selection["ref"] != selected:
            self.host.cancel()
            raise ValueError("selection_changed")
        self.window.banner.hide()
        result = self.host.send(packet["digest"])
        if result["ref"] != self.selection["ref"]:
            raise ValueError("citation_changed")
        self.interpretation.setText(result["interpretation"])
        issues = [warning for warning in result["warnings"] if warning not in self.selection["warnings"]]
        self.uncertainty.setText("Uncertainty   ·   " + "   ·   ".join([result["uncertainty"], *issues]))
        self.summary.setText("Deterministic check   ·   " + (result["deterministic"] or "Insufficient evidence"))
        self.cite.setText(self.original.text())
        self.result_card.show()
        QTimer.singleShot(0, self, lambda: self.ensureWidgetVisible(self.summary))
