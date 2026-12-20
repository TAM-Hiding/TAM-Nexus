"""Operator chat and fixture evaluations. This ledger has no operational work or grant handles."""

from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import re
import secrets
import time

from . import captures, compact, demo_disclosure, model_adapter as adapter, profiles, reasoning
from .storage import digest, encode, open_database, private_directory, transaction

LIMITS = {"chat": 32, "evaluation": 16}
LOCAL = {"invalid_reference", "context_limit"}
REASONING = {"comparison", "uncertainty", "proposal", "legacy"}
TASKS = LOCAL | REASONING | {"chat", "structured", "evidence", "cancellation"}
FIELDS = {
    "session_new": {"kind", "persist"}, "session_history": {"session"},
    "session_preview": {"session", "message", "history", "task", "capture"},
    "session_run": {"request", "digest", "message", "history"},
    "session_review": {"request"}, "session_deny": {"request"}, "session_cancel": {"request"},
    "session_recover": set(), "session_delete": {"session"},
    "session_assess": {"request", "usefulness", "unsupported_claims", "citations"},
}
FIXTURE = "4a338d06ef7074c6cab140e33263cfa0cafee6cb1ea448796f735f8ce587baa2"
SYSTEM = ("You are TAM, a local conversational assistant. You can explain and reason in plain text. "
          "You have no tools, file access, or authority to act. Direct operational requests to "
          "Investigations for separate operator review. Do not claim you performed any actions.")
SCHEMA = (
    """CREATE TABLE sessions(session TEXT PRIMARY KEY, kind TEXT NOT NULL, persist INTEGER NOT NULL,
                             remaining INTEGER NOT NULL CHECK(remaining>=0), created INTEGER NOT NULL)""",
    """CREATE TABLE requests(request TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(session)
            ON DELETE CASCADE, task TEXT NOT NULL, binding TEXT NOT NULL, digest TEXT NOT NULL, payload TEXT,
            message TEXT, status TEXT NOT NULL, approval TEXT NOT NULL, transport_state TEXT, reason TEXT,
            text TEXT, metrics TEXT, assessment TEXT, capture_key TEXT)""",
    "CREATE UNIQUE INDEX one_dispatch ON requests(status) WHERE status='running'",
)


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def _fixture(invocation, seconds):
    # Installed with Nexus. No operator databases, live handoffs, source trees or paths are selectable.
    raw = (Path(__file__).resolve().parents[1] / "examples/nx-008/engineering-handoff.json").read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == FIXTURE, "evaluation_fixture_changed")
    packet = json.loads(raw)
    del packet["followup_observations"]
    return reasoning.make_input(demo_disclosure.OBJECTIVE, invocation, packet, seconds=seconds)


def _chat(message, history, profile):
    _require(type(history) is list and len(history) <= 64 and len(history) % 2 == 0, "invalid_chat_history")
    turns = history + [{"role": "user", "content": message}]
    for index, turn in enumerate(turns):
        _require(type(turn) is dict and turn.keys() == {"role", "content"}
                 and turn["role"] == ("assistant" if index % 2 else "user"), "invalid_chat_history")
        text = turn["content"]
        _require(type(text) is str and text.strip() and "<|" not in text and "\0" not in text,
                 "invalid_chat_message")
    messages = [{"role": "system", "content": SYSTEM}, *turns]
    # A byte ceiling over the entire Qwen ChatML rendering conservatively bounds byte-BPE tokens.
    rendered = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages)
    size = len((rendered + "<|im_start|>assistant\n").encode("utf-8"))
    _require(size + profile["max_tokens"] <= profile["context_tokens"], "chat_context_limit")
    return {"model": profile["model"], "messages": messages, "temperature": 0,
            "max_tokens": profile["max_tokens"], "stream": False}


def _evaluation(task, number, profile):
    if task in LOCAL:
        return {"local_check": task, "synthetic": True, "input": "E3" if task == "invalid_reference"
                else "4096 ASCII bytes plus template and generation reserve"}
    if task in REASONING:
        request = _fixture(number, profile["deadline_seconds"])
        if task == "legacy":
            return json.loads(adapter.prepare(request, seconds=profile["deadline_seconds"]))
        body = json.loads(compact.prepare(request, max_tokens=profile["max_tokens"]))
        if task == "uncertainty":
            body["messages"][0]["content"] += " Focus on what the two exit statuses cannot establish."
        if task == "proposal":
            body["messages"][0]["content"] += " Propose one offered measurement if it could reduce uncertainty."
        return body
    if task == "chat":
        return _chat("Howdy, TAM. What are you capable of right now?", [], profile)
    if task == "cancellation":
        return _chat("Count from 1 to 500 in words, one number per line.", [], profile)
    if task == "structured":
        field, values, prompt = "status", ["ready"], 'Return the status "ready" as JSON.'
    else:
        field, values = "evidence", ["E1", "E2"]
        prompt = "E1 baseline exited 0. E2 disposable control exited 1. Select the failed test as evidence."
    body = _chat(prompt, [], profile)
    schema = {"type": "object", "properties": {field: {"type": "string", "enum": values}},
              "required": [field], "additionalProperties": False}
    body["response_format"] = {"type": "json_schema", "json_schema": {
        "name": "evaluation", "strict": True, "schema": schema}}
    return body


def _local_check(task, number, profile):
    if task == "context_limit":
        try:
            _chat("x" * 4096, [], profile)
        except ValueError as exc:
            if str(exc) == "chat_context_limit":
                return "The local context guard refused an oversized synthetic message before disclosure."
            raise
    else:
        request = _fixture(number, profile["deadline_seconds"])
        fabricated = {"version": 2, "invocation": number, "experiment": None,
                      "hypotheses": [{"explanation": "Fixture", "supporting": ["E3"], "contradictory": [],
                                      "uncertainty": "Unknown", "verification": "Inspect fixture"}]}
        raw = encode({"choices": [{"message": {"role": "assistant", "content": encode(fabricated)},
                                   "finish_reason": "stop"}]}).encode()
        try:
            compact.parse(request, raw)
        except ValueError as exc:
            if str(exc) == "model_unknown_evidence":
                return "The local validator rejected synthetic E3. Only E1 and E2 were supplied."
            raise
    raise ValueError("local_guard_failed")


def _interpret(task, number, profile, raw, metrics):
    if task in REASONING:
        request = _fixture(number, profile["deadline_seconds"])
        if task == "legacy":
            content = adapter.completion(raw, metrics)
            output = reasoning.validate(request, adapter.parse_json(content.encode(), reasoning.MAX_OUTPUT),
                                        seconds=profile["deadline_seconds"])
        else:
            output, _ = compact.parse(request, raw, metrics, max_tokens=profile["max_tokens"],
                                      context_tokens=profile["context_tokens"])
        return encode(output)
    text = adapter.completion(raw, metrics, max_tokens=profile["max_tokens"],
                              context_tokens=profile["context_tokens"])
    _require(text.strip() and "\0" not in text and "<|" not in text, "model_unexpected_content")
    _require(len(encode(text)) <= reasoning.MAX_OUTPUT, "model_output_too_large")
    if task in ("structured", "evidence"):
        result = adapter.parse_json(text.encode(), reasoning.MAX_OUTPUT)
        if task == "structured":
            _require(result == {"status": "ready"}, "model_invalid_schema")
        else:
            _require(result in ({"evidence": "E1"}, {"evidence": "E2"}), "model_unknown_evidence")
            metrics["selection_correct"] = result["evidence"] == "E2"
    return text


def _session(db, key):
    _require(isinstance(key, str), "invalid_session")
    row = db.execute("SELECT * FROM sessions WHERE session=?", (key,)).fetchone()
    _require(row is not None, "unknown_session")
    return {**dict(row), "persist": bool(row["persist"])}


def _row(db, key):
    _require(isinstance(key, str), "invalid_session_request")
    row = db.execute("SELECT * FROM requests WHERE request=?", (key,)).fetchone()
    _require(row is not None, "unknown_session_request")
    return row


def _report(db, row, preview=False):
    session = _session(db, row["session"])
    binding = json.loads(row["binding"])
    profile = binding["profile"]
    result = {**session, **binding, "profile": profile["id"], "model": profile["name"],
              "max_tokens": profile["max_tokens"], "context_tokens": profile["context_tokens"],
              "deadline_seconds": profile["deadline_seconds"], "threads": profile["threads"],
              "memory_bytes": profile["memory_bytes"], "model_sha256": profile["model_sha256"],
              "engine_sha256": profile["engine_sha256"]}
    for name in ("request", "task", "message", "text", "digest", "approval", "status", "transport_state",
                 "reason", "capture_key"):
        result[name] = row[name]
    result["metrics"] = json.loads(row["metrics"]) if row["metrics"] else {}
    result["assessment"] = json.loads(row["assessment"]) if row["assessment"] else None
    if preview:
        result["payload"] = row["payload"]
    return result


def _payload(db, session, args, task, number, profile):
    if session["kind"] == "evaluation":
        _require(task in TASKS and "message" not in args and "history" not in args, "invalid_evaluation_task")
        return encode(_evaluation(task, number, profile))
    _require(task == "chat", "invalid_chat_task")
    if session["persist"]:
        _require("history" not in args, "invalid_chat_history")
        history = []
        for row in db.execute("SELECT message,text FROM requests WHERE session=? AND status='completed' "
                              "ORDER BY rowid", (session["session"],)):
            history.extend([{"role": "user", "content": row["message"]}, {"role": "assistant", "content": row["text"]}])
    else:
        history = args.get("history", [])
    return encode(_chat(args.get("message"), history, profile))


def _peer(task, ready):
    if task in LOCAL:
        return {"uid": None, "pid": None, "unit_id": None}
    peer = ready()
    unit_id = peer.get("unit_id")
    _require(type(unit_id) is str and re.fullmatch("[0-9a-f]{32}", unit_id)
             and unit_id != "0" * 32, "service_identity_unavailable")
    return peer


def _preview(db, args, profile, ready):
    session = _session(db, args.get("session"))
    _require(session["remaining"] > 0, "session_budget_exhausted")
    task = args.get("task", "chat")
    capture = args.get("capture", False)
    _require(type(capture) is bool and type(task) is str, "invalid_session_options")
    peer = _peer(task, ready)
    with transaction(db):
        key = session["session"]
        session = _session(db, key)
        _require(session["remaining"] > 0, "session_budget_exhausted")
        _require(not db.execute("SELECT 1 FROM requests WHERE session=? AND status='running'", (key,)).fetchone(),
                 "session_busy")
        request = secrets.token_hex(16)
        number = db.execute("SELECT count(*)+1 FROM requests WHERE session=?", (key,)).fetchone()[0]
        payload = _payload(db, session, args, task, number, profile)
        now = int(time.time())
        binding = {"version": 1, "session": key, "kind": session["kind"], "request": request, "task": task,
                   "number": number, "profile": profile, "recipient_uid": peer["uid"], "recipient_pid": peer["pid"],
                   "unit_id": peer["unit_id"],
                   "destination": "local-validator" if task in LOCAL else str(adapter.SOCKET_PATH),
                   "created": now, "expires": now + 300, "capture": capture and task not in LOCAL,
                   "payload_sha256": hashlib.sha256(payload.encode()).hexdigest(),
                   "fixture_sha256": FIXTURE if task in REASONING or task == "invalid_reference" else None}
        db.execute("UPDATE requests SET status='denied', approval='superseded' "
                   "WHERE session=? AND status='previewed'", (key,))
        db.execute("INSERT INTO requests(request,session,task,binding,digest,payload,message,status,approval) "
                   "VALUES(?,?,?,?,?,?,?,'previewed','pending')",
                   (request, key, task, encode(binding), digest(binding), payload if session["persist"] else None,
                    args.get("message") if session["persist"] else None))
        return {**_report(db, _row(db, request)), "payload": payload}


def _run(db, root, args, profile, ready, cancelled):
    key = args.get("request")
    started = time.monotonic()
    seconds = profile["deadline_seconds"]
    deadline = started + seconds
    row = _row(db, key)
    _require(row["status"] == "previewed", "session_request_fenced")
    task = row["task"]
    offline = task in LOCAL
    peer = _peer(task, ready)
    with transaction(db):
        row = _row(db, key)
        binding = json.loads(row["binding"])
        session = _session(db, row["session"])
        _require(row["status"] == "previewed" and row["approval"] == "pending", "session_request_fenced")
        _require(digest(binding) == row["digest"] == args.get("digest")
                 and binding["session"] == session["session"] and binding["request"] == key
                 and binding["kind"] == session["kind"] and binding["task"] == task
                 and binding["profile"] == profile, "session_disclosure_changed")
        _require(binding["recipient_uid"] == peer["uid"] and binding["recipient_pid"] == peer["pid"]
                 and binding.get("unit_id") == peer["unit_id"],
                 "service_identity_changed")
        _require(binding["created"] <= time.time() < binding["expires"], "session_disclosure_expired")
        _require(not db.execute("SELECT 1 FROM requests WHERE status='running'").fetchone(), "session_busy")
        _require(session["remaining"] > 0, "session_budget_exhausted")
        if session["persist"]:
            _require("message" not in args and "history" not in args, "session_disclosure_changed")
            source = {"message": row["message"]} if session["kind"] == "chat" else {}
        else:
            source = args
        payload = _payload(db, session, source, task, binding["number"], profile)
        _require(hashlib.sha256(payload.encode()).hexdigest() == binding["payload_sha256"]
                 and (not session["persist"] or row["payload"] == payload), "session_disclosure_changed")
        _require(not cancelled(), "operator_cancelled")
        db.execute("UPDATE sessions SET remaining=remaining-1 WHERE session=?", (session["session"],))
        db.execute("UPDATE requests SET status='running',approval='approved',transport_state=? WHERE request=?",
                   ("local_check" if offline else "outcome_uncertain", key))

    def active():
        return not cancelled() and _row(db, key)["status"] == "running"

    @contextmanager
    def send_gate():
        with transaction(db):
            _require(active(), "operator_cancelled")
            _require(binding["created"] <= time.time() < binding["expires"], "session_disclosure_expired")
            yield

    metadata = adapter.measurements(seconds)
    raw, text, reason, capture_key = None, None, None, None
    try:
        if offline:
            text = _local_check(task, binding["number"], profile)
        else:
            raw = adapter.exchange(payload.encode(), deadline, active, send_gate, peer["uid"], peer["pid"])
            text = _interpret(task, binding["number"], profile, raw, metadata)
    except (ValueError, OSError) as exc:
        codes = compact.FAILURES | {"model_cancelled", "operator_cancelled", "model_timeout",
            "model_transport_unavailable", "model_incomplete_response", "model_invalid_response_length",
            "model_http_failure", "model_invalid_headers", "model_headers_too_large", "model_unsupported_framing",
            "model_peer_mismatch", "local_guard_failed", "evaluation_fixture_changed", "session_disclosure_expired"}
        reason = str(exc) if str(exc) in codes else "session_response_invalid"
    with transaction(db):
        current = _row(db, key)
        if current["status"] != "running":
            return _report(db, current)
        if cancelled():
            reason = "operator_cancelled"
        elif time.monotonic() >= deadline:
            reason = "model_timeout"
        if reason is None:
            status = "completed"
        elif raw is not None and reason not in ("model_timeout", "operator_cancelled"):
            status = "rejected"
        else:
            status = "interrupted"
        transport = current["transport_state"]
        if raw is not None:
            if status == "completed":
                transport = "response_received"
            elif status == "rejected":
                transport = "response_rejected"
            if binding["capture"]:
                capture_key = ("chat-" if session["kind"] == "chat" else "eval-") + key
                try:
                    classification = {"completed": "validated", "rejected": "rejected",
                                      "interrupted": "unvalidated"}[status]
                    captures.save(root, capture_key, raw, classification)
                except (OSError, ValueError):
                    capture_key = None
                    metadata["capture_failed"] = True
        metadata.update(elapsed_ms=int((time.monotonic() - started) * 1000), termination=reason or status)
        if status != "completed":
            text = None
        db.execute("UPDATE requests SET status=?,reason=?,transport_state=?,metrics=?,text=?,capture_key=? "
                   "WHERE request=?", (status, reason, transport, encode(metadata),
                                      text if session["persist"] else None, capture_key, key))
        return {**_report(db, _row(db, key)), "text": text}


def _update(db, action, args):
    if action == "session_new":
        kind = args.get("kind")
        _require(type(kind) is str and kind in LIMITS, "invalid_session_kind")
        persist = args.get("persist", False)
        _require(type(persist) is bool, "invalid_persistence")
        key = secrets.token_hex(16)
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",
                   (key, kind, persist or kind == "evaluation", LIMITS[kind], int(time.time())))
        return _session(db, key)
    if action == "session_history":
        key = args.get("session")
        rows = db.execute("SELECT session FROM sessions ORDER BY rowid DESC LIMIT 50")
        sessions = [_session(db, key)] if key else [_session(db, item[0]) for item in rows]
        if key:
            records = db.execute("SELECT * FROM requests WHERE session=? ORDER BY rowid DESC LIMIT 64", (key,))
        else:
            records = db.execute("SELECT * FROM requests ORDER BY rowid DESC LIMIT 30")
        return {"sessions": sessions[::-1], "records": [_report(db, item) for item in records][::-1]}
    if action == "session_recover":
        count = db.execute("UPDATE requests SET status='interrupted', reason='restart_fenced' "
                           "WHERE status='running'").rowcount
        return {"interrupted": count}
    if action == "session_delete":
        key = _session(db, args.get("session"))["session"]
        _require(not db.execute("SELECT 1 FROM requests WHERE session=? AND status='running'", (key,)).fetchone(),
                 "session_busy")
        db.execute("DELETE FROM sessions WHERE session=?", (key,))
        return {"session": key, "deleted": True}
    key = args.get("request")
    row = _row(db, key)
    if action == "session_review":
        _require(row["payload"] is not None, "session_text_not_retained")
        return _report(db, row, preview=True)
    if action in ("session_cancel", "session_deny"):
        if row["status"] == "previewed":
            db.execute("UPDATE requests SET status='denied',approval='denied',reason='operator_denied' "
                       "WHERE request=?", (key,))
        else:
            _require(action == "session_cancel" and row["status"] == "running", "session_request_fenced")
            db.execute("UPDATE requests SET status='interrupted',reason='operator_cancelled' WHERE request=?", (key,))
    elif action == "session_assess":
        _require(row["status"] == "completed" and row["task"] not in LOCAL
                 and _session(db, row["session"])["kind"] == "evaluation", "evaluation_result_required")
        _require(row["assessment"] is None, "assessment_recorded")
        claims = args.get("unsupported_claims")
        usefulness = args.get("usefulness")
        citations = args.get("citations", "unknown")
        _require(type(claims) is int and 0 <= claims <= 100 and usefulness in ("useful", "limited", "unhelpful")
                 and citations in ("correct", "incorrect", "unknown"), "invalid_evaluation_assessment")
        review = {"usefulness": usefulness, "unsupported_claims": claims, "citations": citations}
        db.execute("UPDATE requests SET assessment=? WHERE request=?", (encode(review), key))
    else:
        raise ValueError("unknown_session_action")
    return _report(db, _row(db, key))


def handle(root, action, args, profile, ready, cancelled):
    """Trusted operator bridge entry point. No path or service command comes from a session."""
    _require(action in FIELDS and type(args) is dict and args.keys() <= FIELDS[action], "invalid_session_fields")
    profile = profiles.validate(profile)
    root = private_directory(root, create=False)
    with closing(open_database(root / "sessions.sqlite3", SCHEMA)) as db:
        db.execute("PRAGMA secure_delete = ON")
        if action == "session_preview":
            return _preview(db, args, profile, ready)
        if action == "session_run":
            return _run(db, root, args, profile, ready, cancelled)
        with transaction(db, write=action not in ("session_review", "session_history")):
            return _update(db, action, args)
