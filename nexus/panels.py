"""Plain-text views of verified investigations, one-use decisions and private diagnostics."""

import json
import uuid

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QPlainTextEdit, QScrollArea,
                               QVBoxLayout, QWidget)

from .demo_disclosure import DEMO
from .widgets import Card, button, clear, label, row

EXPLANATIONS = {
    "model_response_invalid": "The earlier validator rejected the response. Its exact cause is unknown.",
    "model_unknown_evidence": "A citation did not belong to this request. Only E1 and E2 were offered.",
    "model_ambiguous_evidence": "An evidence reference was repeated or used on both sides of a claim.",
    "model_truncated": "Generation stopped at a limit. An incomplete answer cannot be accepted.",
    "model_context_exhausted": "The prompt and generation reserve exceeded the approved context.",
    "model_timeout": "The deadline elapsed. Server completion is uncertain. Do not retry this request.",
    "model_unsupported_execution": "The response attempted to add an action outside its authority.",
    "model_peer_mismatch": "The connected process did not match the approved service identity.",
    "model_invalid_invocation": "The model cited another invocation.",
    "model_invalid_profile": "The proposal named a profile that was not offered.",
    "model_missing_field": "A required field was absent from the response.",
    "model_incorrect_type": "A response field had the wrong data type.",
    "model_invalid_schema": "The model returned an unsupported contract version.",
    "model_invalid_json": "The response could not be parsed as JSON.",
    "model_invalid_utf8": "The response could not be decoded as UTF-8.",
    "model_unexpected_content": "The response contained an unsupported field or message.",
    "model_output_too_large": "The assistant message exceeded the approved output limit.",
}


def readable(value):
    return str(value or "unknown").replace("_", " ").capitalize()


def detail(parent, title, contents, accept=None):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(710, 520)
    layout = QVBoxLayout(dialog)
    layout.addWidget(label(title, "heading", True))
    body = QPlainTextEdit()
    body.setReadOnly(True)
    body.setPlainText(contents if isinstance(contents, str) else json.dumps(contents, indent=2, ensure_ascii=False))
    layout.addWidget(body)
    controls = row(None, button("Cancel" if accept else "Close", dialog.reject))
    if accept:
        confirm = button(accept, dialog.accept, "primary")
        confirm.setAutoDefault(False)
        controls.addWidget(confirm)
    layout.addLayout(controls)
    return dialog.exec() == QDialog.Accepted


def performance(metrics):
    data = metrics or {}
    def field(name, unit):
        number = data.get(name)
        return f"{number:,} {unit}" if type(number) in (int, float) else "Unknown"
    return "    ·    ".join((field("elapsed_ms", "ms"), field("prompt_tokens", "in"),
                            field("completion_tokens", "out"), field("predicted_per_second", "tokens/s")))


class Panel(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        content.setObjectName("surface")
        self.setWidget(content)
        self.box = QVBoxLayout(content)
        self.box.setAlignment(Qt.AlignTop)
        self.box.setContentsMargins(0, 0, 8, 8)
        self.box.setSpacing(14)

    def card(self, title, description=None):
        card = Card(title)
        if description:
            card.box.addWidget(label(description, "muted", True))
        self.box.addWidget(card)
        return card.box

    def call(self, action, args, success):
        def complete(result):
            if result.get("error"):
                self.window.notify(readable(result["error"]))
            else:
                success(result)
        self.window.call(action, args, complete)

    def refresh_header(self, description):
        clear(self.box)
        self.box.addLayout(row(label(description, "muted", True), None, button("Refresh", self.refresh)))


class Investigations(Panel):
    def refresh(self):
        self.refresh_header("Select existing, authorized source investigations. Evidence stays on the coordinator.")
        self.call("investigations", {}, self.show_works)

    def show_works(self, data):
        selectors = [QComboBox(), QComboBox()]
        for item in data["works"]:
            handoff = item["handoff"]
            subject = handoff["investigations"][0]
            pin = subject["source_revision"]
            for i, demo in enumerate(DEMO):
                if pin == demo[0]:
                    selectors[i].addItem(f"Work {item['work']}   ·   {item['remaining']} left", item)
        if all(combo.count() for combo in selectors):
            box = self.card("HERO-CAD   /   Box regeneration",
                            "Compare a baseline and a disposable negative control. Each reservation charges both works.")
            reserve = button("Request reasoning", lambda: self.reserve(selectors), "primary")
            def update():
                reserve.setEnabled(all(combo.currentData()["remaining"] > 0 for combo in selectors))
            for combo in selectors:
                combo.currentIndexChanged.connect(update)
            update()
            box.addLayout(row(label("Baseline"), selectors[0], label("Control"), selectors[1], None, reserve))
        if not data["works"] or not all(combo.currentData() and combo.currentData()["remaining"] for combo in selectors):
            self.card("Try the public comparison", "Evaluations use a separate fixture and budget.").addLayout(
                row(button("Open evaluations", lambda: self.window.navigate("Evaluations")), None))
        for item in data["works"]:
            packet = item["handoff"]
            subject = packet["investigations"][0]
            box = self.card(f"Work {item['work']}    ·    {subject['repository']}    /    {subject['source_revision'][:12]}",
                            item["objective"])
            box.addWidget(label(f"{readable(subject['state'])}    ·    " + "  /  ".join(subject["approved_scope"]),
                                "accent", True))
            for observation in packet["observations"]:
                box.addWidget(label(f"Exit {observation['exit_status']}    ·    {observation['test']}", wrap=True))
                box.addWidget(label("  ".join(observation["limitations"]), "muted", True))
            for issue in packet["evidence_issues"]:
                box.addWidget(label(readable(issue["reason"]), "warning", True))
            box.addLayout(row(button("Evidence and provenance", lambda p=packet: detail(self, "Verified handoff", p)), None))
        self.call("history", {}, self.show_history)

    def reserve(self, selectors):
        works = [s.currentData()["work"] for s in selectors]
        scope = {"works": works, "profile": self.window.profile_id, "seconds": self.window.deadline_seconds,
                 "capture": self.window.capture, "effect": "Spend one charge per work. Disclosure requires separate approval."}
        if detail(self, "Reserve one reasoning invocation", scope, "Reserve"):
            self.call("reserve", {"works": works, "capture": self.window.capture, "command": uuid.uuid4().hex},
                      lambda _: self.window.navigate("Approvals"))

    def show_history(self, data):
        for item in data["invocations"]:
            reason = item["reason"]
            box = self.card(f"Invocation {item['invocation']}    ·    {readable(item['status'])}",
                            item["objective"])
            box.addWidget(label(item["implementation"] + "    ·    " + performance(item["inference_response"]),
                                "small", True))
            if reason:
                box.addWidget(label(EXPLANATIONS.get(reason, readable(reason)), "warning", True))
            for h in (item["reasoning"] or {}).get("hypotheses", []):
                box.addWidget(label("Unverified hypothesis", "accent"))
                box.addWidget(label(h["explanation"], wrap=True))
                box.addWidget(label("Uncertainty  ·  " + h["uncertainty"], "muted", True))
                box.addWidget(label("Next check  ·  " + h["verification"], "muted", True))
            if item["proposal"]:
                box.addWidget(label("Proposed experiment  ·  " + item["proposal"]["request"]["purpose"], wrap=True))
            for entry in item["conclusions"]:
                assessment = entry.get("assessment", {})
                box.addWidget(label("Operator assessment  ·  " + readable(assessment.get("disposition"))
                                    + "   " + assessment.get("rationale", ""), "accent", True))
            box.addLayout(row(button("Full record", lambda r=item: detail(self, "Invocation record", r)), None))


class Approvals(Panel):
    def refresh(self):
        self.refresh_header("Decisions apply to one exact request. A disclosure never approves an experiment.")
        self.call("history", {}, self.populate)

    def populate(self, data):
        count = 0
        for item in data["invocations"]:
            number = item["invocation"]
            if item["managed"] and item["status"] in ("issued", "running"):
                count += 1
                box = self.card(f"Invocation {number}   /   {item['implementation']}", item["objective"])
                if item["status"] == "issued":
                    caption = "Review approved send" if item["disclosure_grant"] else "Review disclosure"
                    box.addLayout(row(button(caption, lambda n=number: self.review(n), "primary"),
                                      button("Deny", lambda n=number: self.deny(n), "danger"), None))
                else:
                    box.addWidget(label("Running or interrupted. Cancellation permanently fences this invocation.",
                                        "warning", True))
                    box.addLayout(row(button("Fence invocation", lambda n=number: self.deny(n), "danger"), None))
            if item["proposal_state"] == "proposed":
                count += 1
                spec = item["proposal"]
                box = self.card(f"Read-only experiment   /   Invocation {number}", spec["request"]["purpose"])
                box.addWidget(label(f"{spec['worker']}   ·   {spec['request']['profile']}   ·   "
                                    f"Work {spec['origin']}   ·   {spec['limits']['wall_seconds']} s", "accent", True))
                box.addWidget(label("Expires after 10 coordinator ticks or policy change. "
                                    "Approval records a decision only. " + readable(item["execution_support"]),
                                    "muted", True))
                box.addLayout(row(button("Review proposal", lambda i=item: self.decide(i, True)),
                                  button("Deny", lambda i=item: self.decide(i, False), "danger"), None))
        if not count:
            self.card("No pending engineering decisions",
                      "Chat and evaluation disclosures are reviewed in their own sessions.")
        log = self.card("Decision history")
        for item in data["invocations"]:
            decision = item.get("proposal_state") or item.get("reason") or item["status"]
            grant = item.get("disclosure_grant")
            log.addLayout(row(label(f"Invocation {item['invocation']}   ·   {readable(decision)}"
                                    + (f"   ·   Disclosure grant {grant}" if grant else ""), wrap=True),
                              None, button("Inspect", lambda i=item: detail(self, "Authority and outcome", i))))

    def deny(self, number):
        self.call("deny", {"invocation": number}, lambda _: self.refresh())

    def decide(self, item, approve):
        if approve and not detail(self, "Approve this exact proposal only", item["proposal"], "Approve proposal"):
            return
        self.call("proposal_decision", {"invocation": item["invocation"], "digest": item["proposal_digest"],
                                       "approve": approve}, lambda _: self.refresh())

    def review(self, number):
        def show(packet):
            record = {"invocation": number, "uid": packet["recipient_uid"], "destination": packet["destination"],
                      "scope": "One local disclosure. No tools. Valid for 10 coordinator ticks or until revoked.",
                      "budget": packet["budget"], "capture": packet["compact"]["capture"],
                      "mapping": packet["references"], "exact_payload": json.loads(packet["payload"]),
                      "binding": packet}
            args = {"invocation": number, "digest": packet["disclosure_sha256"]}
            if detail(self, "Review disclosure and evidence mapping", record, "Authorize once"):
                self.call("authorize", args, lambda _: self.send(args))
        self.call("preview", {"invocation": number}, show)

    def send(self, args):
        if detail(self, "Send the approved request once", args, "Run once"):
            self.refresh_header("Waiting for the local model…")
            self.box.addWidget(button("Cancel inference", self.window.client.cancel, "danger"))
            self.call("run", args, lambda _: self.window.navigate("Investigations"))
        else:
            self.refresh()


class Diagnostics(Panel):
    def refresh(self):
        self.refresh_header("Coordinator observations and server-reported measurements")
        state = self.window.status
        box = self.card(readable(state.get("status")), state.get("detail", "Refresh Overview to inspect the service."))
        box.addLayout(row(button("Service details", lambda: detail(self, "Last observed service status", state)), None))
        self.call("capture_list", {}, self.show_captures)

    def show_captures(self, data):
        box = self.card("Private response captures", "Untrusted content. Captures remain local until deleted. "
                        "Validated means the response passed format checks. See the invocation for final acceptance.")
        if not data["entries"]:
            box.addWidget(label("No captures retained", "accent"))
        for item in data["entries"]:
            key = item["key"]
            box.addLayout(row(label(f"{key}   ·   {item['classification']}   ·   {item['size_bytes']} bytes"),
                              None, button("Inspect", lambda k=key: self.inspect(k)),
                              button("Delete", lambda k=key: self.delete(k), "danger")))
        self.call("history", {}, self.show_records)

    def inspect(self, key):
        self.call("capture_read", {"key": key},
                  lambda r: detail(self, "Raw response   /   Untrusted data", r["text"]))

    def delete(self, key):
        if detail(self, "Delete this private capture permanently?", key, "Delete capture"):
            self.call("capture_delete", {"key": key}, lambda _: self.refresh())

    def show_records(self, data):
        for item in data["invocations"]:
            reason = item.get("reason")
            box = self.card(f"Invocation {item['invocation']}    ·    {readable(item['transport_state'])}",
                            performance(item["inference_response"]))
            if reason:
                box.addWidget(label(EXPLANATIONS.get(reason, readable(reason)), "warning", True))
            box.addLayout(row(button("Measurements", lambda r=item: detail(self, "Recorded details", r)), None))


def build_panels(window):
    from .dialogue import Conversation, Evaluations
    return {"Conversation": Conversation(window), "Investigations": Investigations(window),
            "Approvals": Approvals(window), "Evaluations": Evaluations(window),
            "Diagnostics": Diagnostics(window)}
