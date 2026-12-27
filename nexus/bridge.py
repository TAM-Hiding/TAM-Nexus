"""One bounded desktop request under the dedicated coordinator identity."""

import json
import os
from pathlib import Path
import re
import select
import sqlite3
import sys

from . import demo_disclosure, model_disclosure, profiles, reasoning, reasoning_service as service
from .coordinator import Coordinator, OPERATOR, Rejected
from .storage import EvidenceError, encode

ROOT = Path("/home/nexus-runner/hero-pilot/state")
MAX_REQUEST = 65536
MAX_REPLY = 1024 * 1024
SESSION_ACTIONS = frozenset({
    "session_new", "session_preview", "session_run", "session_history", "session_review",
    "session_deny", "session_cancel", "session_recover", "session_assess", "session_delete",
})


def _summary(c):
    pending = c._row("SELECT count(*) FROM reasoning_invocations WHERE status='issued' "
                     "AND compact_config IS NOT NULL")[0]
    pending += c._row("SELECT count(*) FROM experiment_proposals WHERE state='proposed'")[0]
    last = c._row("SELECT response_metadata FROM reasoning_invocations "
                  "WHERE response_metadata IS NOT NULL ORDER BY id DESC LIMIT 1")
    activity = [f"#{r['seq']}   {r['kind'].replace('_', ' ').capitalize()}" for r in c.db.execute(
        "SELECT seq,kind FROM events ORDER BY seq DESC LIMIT 5")]
    return {"state_available": True, "activity": activity, "pending": pending,
            "last_metrics": json.loads(last[0]) if last else {}}


def _investigations(c):
    items = []
    for row in c.db.execute("SELECT id FROM work ORDER BY id DESC LIMIT 50"):
        work = c._work(row["id"])
        request = c._revision(work)
        if request.get("mode") != "pilot":
            continue
        used = c._row("SELECT count(*) FROM reasoning_charges WHERE work=?", (work["id"],))[0]
        packet = c.engineering_handoff(OPERATOR, [work["id"]])
        items.append({"work": work["id"], "objective": c.message(OPERATOR, request["message"])["text"],
                      "remaining": max(0, reasoning.MAX_INVOCATIONS - used), "handoff": packet})
    return {"works": items}


def _history(c):
    entries = []
    for row in c.db.execute("SELECT * FROM reasoning_invocations ORDER BY id DESC LIMIT 50"):
        entry = service.report(c, OPERATOR, row["id"])
        entry.update(objective=row["objective"], works=json.loads(row["works"]),
                     managed=row["compact_config"] is not None)
        entries.append(entry)
    return {"invocations": entries}


def _engineering(c, action, args, profile, ready, cancelled):
    if action == "investigations":
        return _investigations(c)
    if action == "history":
        return _history(c)
    if action == "reserve":
        peer = ready()
        config = {"profile": profile, "pid": peer["pid"], "unit_id": peer["unit_id"], "capture": args["capture"]}
        result = c.execute(OPERATOR, args["command"], "start-reasoning", works=args["works"],
                           objective=demo_disclosure.OBJECTIVE, implementation="llama-unix-v1",
                           deadline_seconds=profile["deadline_seconds"], compact_config=config)
        if not result["ok"]:
            raise Rejected(result["reason"])
        return result
    invocation = args["invocation"]
    row = service._invocation(c, invocation)
    if action == "proposal_decision":
        return service.decide(c, OPERATOR, invocation, args["digest"], args["approve"])
    if not row["compact_config"]:
        raise Rejected("historical_or_unmanaged_invocation")
    if action == "deny":
        return service.cancel(c, OPERATOR, invocation)
    config = json.loads(row["compact_config"])
    if encode(config["profile"]) != encode(profile):
        raise Rejected("restore_approved_profile")
    peer = ready()
    if peer["pid"] != config["pid"] or peer["unit_id"] != config["unit_id"]:
        raise Rejected("service_identity_changed")
    packet = model_disclosure.preview(c, OPERATOR, invocation)
    if packet["recipient_uid"] != peer["uid"]:
        raise Rejected("model_peer_mismatch")
    if action == "preview":
        return packet
    if action == "authorize":
        return model_disclosure.disclose(c, OPERATOR, invocation, args["digest"])
    if action == "run":
        if packet["disclosure_sha256"] != args["digest"]:
            raise Rejected("disclosure_digest_mismatch")
        return model_disclosure.invoke(c, OPERATOR, invocation, ready=ready, cancelled=cancelled)
    raise Rejected("unknown_action")


def handle(root, action, options, cancelled=lambda: False, progress=lambda stage: None):
    from . import lifecycle

    if type(options) is not dict or type(action) is not str:
        raise Rejected("invalid_desktop_request")
    args = options.copy()
    profile = profiles.get(args.pop("profile_id", "cpu-4"), args.pop("deadline_seconds", 120))

    fields = {
        "reserve": {"works", "command", "capture"}, "preview": {"invocation"}, "deny": {"invocation"},
        "authorize": {"invocation", "digest"}, "run": {"invocation", "digest"},
        "proposal_decision": {"invocation", "digest", "approve"},
        "capture_read": {"key"}, "capture_delete": {"key"},
    }
    if action not in SESSION_ACTIONS and set(args) != fields.get(action, set()):
        raise Rejected("invalid_desktop_request")

    def ready():
        if cancelled():
            raise Rejected("operator_cancelled")
        if action in SESSION_ACTIONS:
            with Coordinator(root, existing=True, readonly=True) as ledger:
                _summary(ledger)
        check = lifecycle.control("status", profile)
        if (check.get("status") != "ready" or check.get("confinement") is not True
                or type(check.get("unit_id")) is not str or check["unit_id"] == "0" * 32
                or not re.fullmatch("[0-9a-f]{32}", check["unit_id"])
                or type(check.get("pid")) is not int or check["pid"] <= 1):
            raise Rejected("inference_not_ready")
        return {"pid": check["pid"], "uid": 999, "unit_id": check["unit_id"]}

    if action in ("start", "restart", "stop", "status"):
        if action in ("start", "restart"):
            with Coordinator(root, existing=True, readonly=True) as c:
                _summary(c)
        result = lifecycle.control(action, profile, cancelled=cancelled, progress=progress)
        try:
            with Coordinator(root, existing=True, readonly=True) as c:
                result.update(_summary(c))
        except (Rejected, OSError, sqlite3.Error, ValueError):
            if result.get("status") == "ready":
                result["status"] = "degraded"
            result.update(state_available=False, detail="Coordinator state unavailable. Check installation and backup.")
        return result
    if action in SESSION_ACTIONS:
        from . import sessions
        return sessions.handle(root, action, args, profile, ready, cancelled)
    if action in ("capture_list", "capture_read", "capture_delete"):
        from . import captures
        if action == "capture_list":
            return {"entries": captures.list_entries(root)}
        if action == "capture_read":
            return captures.read(root, args["key"])
        return captures.delete(root, args["key"])
    if action not in ("investigations", "history", "reserve", "preview", "deny", "authorize", "run",
                      "proposal_decision"):
        raise Rejected("unknown_action")
    with Coordinator(root, existing=True, readonly=action in ("investigations", "history", "preview")) as c:
        return _engineering(c, action, args, profile, ready, cancelled)


def serve():
    if os.geteuid() != 1001 or len(sys.argv) != 1:
        raise SystemExit("Nexus requires the dedicated runner")
    os.umask(0o077)
    os.chdir("/")
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin", HOME="/home/nexus-runner", LANG="C.UTF-8")
    # The desktop holds stdin open until cancellation. A dead client also fences its request.
    def cancelled():
        return bool(select.select([sys.stdin], [], [], 0)[0])

    def progress(stage):
        print(encode({"progress": stage}), flush=True)

    try:
        raw = sys.stdin.buffer.readline(MAX_REQUEST + 1)
        packet = reasoning.loads(raw, MAX_REQUEST)
        if type(packet) is not dict or set(packet) != {"action", "args"}:
            raise Rejected("invalid_desktop_request")
        if packet["action"] in ("start", "restart"):
            pin = Path("/home/nexus-runner/tools/bwrap.sha256").read_text().strip()
            os.environ.update(NEXUS_BWRAP="/home/nexus-runner/tools/bwrap", NEXUS_BWRAP_SHA256=pin)
        result = handle(ROOT, packet["action"], packet["args"], cancelled, progress)
        reply = encode(result)
        if len(reply) > MAX_REPLY:
            raise Rejected("desktop_reply_too_large")
    except (Rejected, ValueError, EvidenceError, OSError, sqlite3.Error, KeyError, TypeError, RecursionError) as exc:
        code = str(exc) if isinstance(exc, (Rejected, ValueError, EvidenceError)) else ""
        reply = encode({"error": code if re.fullmatch("[a-z_0-9]{1,90}", code) else "desktop_request_failed"})
    print(reply, flush=True)
