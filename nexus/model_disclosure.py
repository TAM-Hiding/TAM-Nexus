"""Operator disclosure and single-use dispatch for optional reasoning implementations."""

import hashlib
import json
import re
import time
from contextlib import contextmanager

from . import demo_disclosure, model_adapter, reasoning
from . import reasoning_service as service
from .coordinator import Rejected
from .storage import digest, encode, transaction

IMPLEMENTATIONS = ("mock-v1", "llama-unix-v1")
ACTION = "disclose_reasoning_input"
FAILURES = frozenset({
    "model_timeout", "model_cancelled", "model_response_invalid", "model_transport_unavailable",
    "model_endpoint_identity_invalid", "model_peer_mismatch", "model_incomplete_response",
    "model_headers_too_large", "model_response_too_large", "model_http_failure",
    "model_invalid_headers", "model_unsupported_framing", "model_invalid_response_length",
})


def payload_digest(request, seconds):
    return hashlib.sha256(model_adapter.prepare(request, seconds=seconds)).hexdigest()


def plan(c, principal, works, deadline_seconds=None):
    """Render a local estimate of the next invocation ID without charging or contacting a peer."""
    service._operator(principal)
    seconds = reasoning.live_seconds(reasoning.LIVE_SECONDS if deadline_seconds is None else deadline_seconds)
    with transaction(c.db, write=False):
        service._check_works(c, works)
        invocation = c._row("SELECT coalesce(max(id),0)+1 FROM reasoning_invocations")[0]
        row = {"id": invocation, "works": encode(works), "objective": demo_disclosure.OBJECTIVE,
               "policy": c._settings()["policy"], "input_digest": None, "live_deadline_seconds": seconds}
        body = model_adapter.prepare(service._request(c, row), seconds=seconds)
        return {"invocation": invocation, "budget": model_adapter.budget(seconds),
                "payload": body.decode("ascii"), "payload_sha256": hashlib.sha256(body).hexdigest()}


def check_config(config, seconds):
    from . import profiles

    if (type(config) is not dict or set(config) != {"profile", "capture", "pid", "unit_id"}
            or type(config["profile"]) is not dict or type(config["capture"]) is not bool
            or type(config["unit_id"]) is not str or config["unit_id"] == "0" * 32
            or not re.fullmatch("[0-9a-f]{32}", config["unit_id"])
            or type(config["pid"]) is not int or config["pid"] <= 1
            or encode(config["profile"]) != encode(profiles.get(config["profile"].get("id"), seconds))):
        raise ValueError("invalid_compact_configuration")


def _payload(c, row):
    implementation = row["implementation"]
    c._require(implementation in IMPLEMENTATIONS, "no_inference_disclosure")
    request = service._request(c, row)
    config = json.loads(row["compact_config"]) if row["compact_config"] is not None else None
    if config is not None:
        from . import compact

        check_config(config, service._seconds(row))
        body = compact.prepare(request)
    else:
        body = model_adapter.prepare(request, seconds=service._seconds(row))
    binding = {"version": 1, "invocation": row["id"], "work": row["origin"],
               "policy": row["policy"], "implementation": implementation,
               "destination": model_adapter.DESTINATIONS[implementation],
               "recipient_uid": model_adapter.recipient(implementation),
               "input_sha256": row["input_digest"], "payload_sha256": hashlib.sha256(body).hexdigest()}
    if row["live_deadline_seconds"] is not None:
        binding.update(version=2, budget=model_adapter.budget(service._seconds(row)))
    if config is not None:
        binding.update(version=3, compact=config, references=compact.references(request))
    return binding, body


def preview(c, principal, invocation):
    service._operator(principal)
    with transaction(c.db, write=False):
        row = service._invocation(c, invocation)
        c._require(row["status"] == "issued", "reasoning_not_issued")
        binding, body = _payload(c, row)
        return {**binding, "payload": body.decode("utf-8"), "disclosure_sha256": digest(binding)}


def _grant_current(c, row, binding):
    return c._row("SELECT grants.id FROM grants JOIN settings ON settings.id=1 "
                  "WHERE grants.id=? AND grants.work=? AND grants.action=? AND grants.binding=? "
                  "AND grants.principal='operator' AND grants.revoked=0 AND grants.policy=settings.policy "
                  "AND grants.expiry>settings.tick",
                  (row["disclosure_grant"], row["origin"], ACTION, encode(binding))) is not None


def disclose(c, principal, invocation, expected):
    service._operator(principal)
    with transaction(c.db):
        row = service._invocation(c, invocation)
        c._require(row["status"] == "issued", "reasoning_not_issued")
        binding, _ = _payload(c, row)
        c._require(digest(binding) == expected, "disclosure_digest_mismatch")
        grant = row["disclosure_grant"]
        if grant is None:
            grant = c.db.execute("INSERT INTO grants(work,action,binding,principal,policy,expiry) "
                                 "VALUES(?,?,?,'operator',?,?)",
                                 (row["origin"], ACTION, encode(binding), row["policy"],
                                  c._settings()["tick"] + 10)).lastrowid
            c.db.execute("UPDATE reasoning_invocations SET disclosure_grant=? WHERE id=?", (grant, invocation))
            c._event("inference_disclosure_authorized", row["origin"], actor="operator",
                     invocation=invocation, grant=grant, disclosure_sha256=expected,
                     implementation=binding["implementation"], recipient_uid=binding["recipient_uid"],
                     destination=binding["destination"], payload_sha256=binding["payload_sha256"])
        else:
            c._require(_grant_current(c, row, binding), "stale_disclosure_grant")
        return {"invocation": invocation, "grant": grant, "disclosure_sha256": expected}


def audit(c, row):
    implementation = row["implementation"]
    grant = c._row("SELECT binding FROM grants WHERE id=?", (row["disclosure_grant"],))
    return {"implementation": implementation, "reasoning_input_sha256": row["input_digest"],
            "disclosure_grant": row["disclosure_grant"],
            "disclosure": json.loads(grant["binding"]) if grant else None,
            "transport_state": row["transport_state"],
            "inference_response": json.loads(row["response_metadata"]) if row["response_metadata"] else None}


def invoke(c, principal, invocation, *, ready=None, cancelled=lambda: False):
    service._operator(principal)
    started = time.monotonic()
    # Commit the one-use claim before opening any transport. A lost reply or
    # process crash leaves a fenced invocation even if disclosure already occurred.
    with transaction(c.db):
        row = service._invocation(c, invocation)
        c._require(row["status"] == "issued", "reasoning_lease_fenced")
        binding, body = _payload(c, row)
        c._require(_grant_current(c, row, binding), "disclosure_approval_required")
        config = binding.get("compact")
        if config is not None:
            c._require(ready is not None, "managed_service_required")
            c._require(ready() == {"uid": binding["recipient_uid"], "pid": config["pid"],
                                   "unit_id": config["unit_id"]},
                       "service_identity_changed")
            request = service._request(c, row)
        c.db.execute("UPDATE reasoning_invocations SET status='running',transport_state='outcome_uncertain' WHERE id=?", (invocation,))
        c._event("reasoning_claimed", row["origin"], invocation=invocation, implementation=row["implementation"])

    seconds = service._seconds(row)
    deadline = started + seconds
    live = row["implementation"] == "llama-unix-v1"
    metadata = model_adapter.measurements(seconds)
    options = {"seconds": seconds, "started": started, "metadata": metadata} if live else {}

    def current():
        latest = service._invocation(c, invocation)
        return not cancelled() and latest["status"] == "running" and _grant_current(c, latest, binding)

    @contextmanager
    def send_gate():
        # Serialize the bounded send with cancellation, grant revocation and policy changes.
        with transaction(c.db):
            c._require(current(), "inference_fenced")
            renewed, exact = _payload(c, service._invocation(c, invocation))
            c._require(binding == renewed and body == exact, "disclosure_changed")
            yield
            c._event("inference_request_sent", row["origin"], invocation=invocation,
                     grant=row["disclosure_grant"], payload_sha256=binding["payload_sha256"])

    def record(reason):
        metadata["elapsed_ms"] = int((time.monotonic() - started) * 1000)
        metadata["termination"] = reason
        c.db.execute("UPDATE reasoning_invocations SET response_metadata=? WHERE id=?",
                     (encode(metadata), invocation))

    response_failures = {"model_response_invalid"}
    try:
        if config is None:
            output, metadata = model_adapter.infer(row["implementation"], c.root, body, current,
                                                   send_gate=send_gate, approved_uid=binding["recipient_uid"], **options)
        else:
            from . import compact, captures

            response_failures.update(compact.FAILURES)
            raw = model_adapter.exchange(body, deadline, current, send_gate, binding["recipient_uid"],
                                         approved_pid=config["pid"])
            classification = "rejected"
            try:
                output, metadata = compact.parse(request, raw, metadata)
                classification = "validated"
            finally:
                if config["capture"]:
                    try:
                        key = f"op-{invocation}"
                        captures.save(c.root, key, raw, classification)
                        metadata["capture_key"] = key
                    except (OSError, ValueError):
                        metadata["capture_error"] = "capture_unavailable"
            model_adapter._remaining(deadline, current)
    except (Rejected, ValueError, OSError) as exc:
        # Retain only fixed diagnostic codes. The durable claim stays consumed.
        reason = str(exc) if str(exc) in FAILURES | response_failures else "inference_incomplete_or_uncertain"
        with transaction(c.db):
            latest = service._invocation(c, invocation)
            if latest["status"] == "running":
                if reason in response_failures:
                    c.db.execute("UPDATE reasoning_invocations SET transport_state='response_rejected' WHERE id=?",
                                 (invocation,))
                service._stop(c, latest, reason)
                record(reason)
        return service.report(c, principal, invocation)
    with transaction(c.db):
        latest = service._invocation(c, invocation)
        if latest["status"] == "running":
            if cancelled():
                reason = "model_cancelled"
            elif not current():
                reason = "inference_authority_lapsed"
            elif time.monotonic() >= deadline:
                reason = "model_timeout"
            else:
                # Roll back any proposal and acceptance event if validation overruns.
                c.db.execute("SAVEPOINT inference_result")
                try:
                    service._accept(c, invocation, output)
                    reason = "model_timeout" if time.monotonic() >= deadline else None
                except (ValueError, Rejected):
                    reason = "reasoning_result_rejected"
                if reason:
                    c.db.execute("ROLLBACK TO inference_result")
                c.db.execute("RELEASE inference_result")
            if reason:
                service._stop(c, latest, reason)
            if reason != "model_timeout":
                c.db.execute("UPDATE reasoning_invocations SET transport_state='response_received' WHERE id=?",
                             (invocation,))
            record(reason or "completed")
    return service.report(c, principal, invocation)
