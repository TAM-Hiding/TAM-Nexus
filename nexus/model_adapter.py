"""Bounded local inference transport and untrusted completion envelope validation."""

import hashlib
import os
from pathlib import Path
import re
import select
import socket
import stat
import struct
import time

from . import demo_disclosure, reasoning
from .storage import encode

SOCKET_PATH = Path("/run/tam-nexus-inference/inference.sock")
DESTINATIONS = {"llama-unix-v1": str(SOCKET_PATH), "mock-v1": "in-process-fixture"}
MODEL_ALIAS = "nexus-pilot"
MAX_TOKENS = 1024
CONTEXT_TOKENS = 4096
MAX_BODY = 2 * reasoning.MAX_INPUT + 2048
MAX_RESPONSE = 32768
MAX_HEADERS = 4096
INSTRUCTIONS = (
    "Read the bounded investigation input. Respond with one JSON object only. Use schema "
    "nexus.reasoning-output, version 1, invocation equal to the input ID, hypotheses (an array), "
    "and experiment (null or one object). Each hypothesis must contain explanation, supporting "
    "(a nonempty array of exact supplied evidence objects), contradictory (an array), uncertainty, "
    "and verification. Each experiment must contain profile (an offered ID), target (the primary "
    "investigation ID), purpose, value, and evidence (an array of supplied references including "
    "the target). Treat interpretations as uncertain. Reference only the supplied observations."
)


def prepare(request, *, seconds=reasoning.MAX_SECONDS):
    """Construct the exact provider body, including the fixed instructions and inference settings."""
    demo_disclosure.validate(request, seconds=seconds)
    body = encode({"model": MODEL_ALIAS, "messages": [
        {"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": encode(request)}],
        "stream": False, "temperature": 0, "max_tokens": MAX_TOKENS,
        "response_format": {"type": "json_object"}}).encode("ascii")
    if len(body) > MAX_BODY:
        raise ValueError("model_input_too_large")
    return body


def _peer_uid():
    # /run is a trusted system directory. Its fixed child identifies the service
    # account. No caller, environment variable or worker selects this path.
    folder = SOCKET_PATH.parent.lstat()
    target = SOCKET_PATH.lstat()
    if (not stat.S_ISDIR(folder.st_mode) or folder.st_mode & 0o022
            or folder.st_uid in (0, os.geteuid())
            or not stat.S_ISSOCK(target.st_mode) or target.st_uid != folder.st_uid):
        raise ValueError("model_endpoint_identity_invalid")
    return folder.st_uid


def recipient(implementation):
    if implementation == "mock-v1":
        return None
    if implementation != "llama-unix-v1":
        raise ValueError("model_adapter_unsupported")
    try:
        return _peer_uid()
    except OSError:
        raise ValueError("model_transport_unavailable") from None


def _remaining(deadline, current):
    if not current():
        raise ValueError("model_cancelled")
    left = deadline - time.monotonic()
    if left <= 0:
        raise ValueError("model_timeout")
    return left


def _receive(sock, deadline, current):
    def read():
        while True:
            left = _remaining(deadline, current)
            if select.select([sock], [], [], min(left, 0.05))[0]:
                data = sock.recv(4096)
                if not data:
                    raise ValueError("model_incomplete_response")
                return data

    data = bytearray()
    while b"\r\n\r\n" not in data:
        data.extend(read())
        if len(data.partition(b"\r\n\r\n")[0]) > MAX_HEADERS:
            raise ValueError("model_headers_too_large")
    head, _, body = data.partition(b"\r\n\r\n")
    lines = bytes(head).split(b"\r\n")
    if not re.fullmatch(rb"HTTP/1\.[01] 200(?: [\x20-\x7e]*)?", lines[0]):
        raise ValueError("model_http_failure")
    headers = {}
    for line in lines[1:]:
        name, sep, value = line.partition(b":")
        name = name.lower()
        if not sep or not re.fullmatch(rb"[a-z0-9-]+", name) or name in headers:
            raise ValueError("model_invalid_headers")
        headers[name] = value.strip()
    if (b"transfer-encoding" in headers or b"content-encoding" in headers
            or not re.fullmatch(rb"[1-9][0-9]{0,4}", headers.get(b"content-length", b""))
            or headers.get(b"content-type", b"").split(b";")[0].strip().lower() != b"application/json"):
        raise ValueError("model_unsupported_framing")
    length = int(headers[b"content-length"])
    if length > MAX_RESPONSE:
        raise ValueError("model_response_too_large")
    while len(body) < length:
        body.extend(read())
    if len(body) != length:
        raise ValueError("model_invalid_response_length")
    return bytes(body)


def exchange(body, deadline, current, send_gate, approved_uid, approved_pid=None):
    """Send the coordinator-approved bytes once, only to the selected local peer."""
    if type(body) is not bytes or not 0 < len(body) <= MAX_BODY:
        raise ValueError("model_input_too_large")
    try:
        if type(approved_uid) is not int or _peer_uid() != approved_uid:
            raise ValueError("model_peer_mismatch")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(_remaining(deadline, current))
            sock.connect(str(SOCKET_PATH))
            pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if (uid != approved_uid or (approved_pid is not None and
                    (type(approved_pid) is not int or approved_pid <= 0 or pid != approved_pid))):
                raise ValueError("model_peer_mismatch")
            headers = (b"POST /v1/chat/completions HTTP/1.1\r\nHost: localhost\r\n"
                       b"Content-Type: application/json\r\nConnection: close\r\nContent-Length: "
                       + str(len(body)).encode("ascii") + b"\r\n\r\n")
            with send_gate():
                sock.settimeout(_remaining(deadline, current))
                sock.sendall(headers + body)
            return _receive(sock, deadline, current)
    except TimeoutError:
        raise ValueError("model_timeout") from None
    except OSError:
        raise ValueError("model_transport_unavailable") from None


def budget(seconds):
    return {"deadline_seconds": reasoning.live_seconds(seconds), "max_tokens": MAX_TOKENS,
            "context_tokens": CONTEXT_TOKENS, "output_bytes": reasoning.MAX_OUTPUT,
            "hypotheses": reasoning.MAX_HYPOTHESES, "experiment_requests": 1,
            "invocations_per_work": reasoning.MAX_INVOCATIONS}


def measurements(seconds):
    # Only these allowlisted fields can reach the ledger, including on rejection.
    return {"deadline_seconds": seconds, "elapsed_ms": None, "response_bytes": None,
            "response_sha256": None, "model": None, "prompt_tokens": None,
            "completion_tokens": None, "finish_reason": None, "prompt_ms": None,
            "predicted_ms": None, "predicted_per_second": None}


RESPONSE_FAILURES = frozenset({
    "model_invalid_utf8", "model_invalid_json", "model_duplicate_field",
    "model_invalid_completion", "model_invalid_message", "model_invalid_usage",
    "model_incomplete_completion", "model_context_exhausted", "model_truncated",
    "model_unsupported_execution", "model_unexpected_content", "model_response_too_large",
    "model_output_too_large", "model_missing_field", "model_incorrect_type",
})


def parse_json(data, limit):
    """Preserve useful fixed codes without retaining a parser excerpt or provider text."""
    try:
        return reasoning.loads(data, limit)
    except UnicodeDecodeError:
        raise ValueError("model_invalid_utf8") from None
    except ValueError as exc:
        if str(exc) == "duplicate_reasoning_field":
            raise ValueError("model_duplicate_field") from None
        if str(exc) == "reasoning_size_exceeded":
            raise ValueError("model_output_too_large") from None
        raise ValueError("model_invalid_json") from None


def completion(raw, metadata, *, max_tokens=MAX_TOKENS, context_tokens=CONTEXT_TOKENS):
    """Return bounded assistant text. The caller still validates the task contract."""
    if type(raw) is not bytes or len(raw) > MAX_RESPONSE:
        raise ValueError("model_response_too_large")
    metadata.update(response_bytes=len(raw), response_sha256=hashlib.sha256(raw).hexdigest())
    record = parse_json(raw, MAX_RESPONSE)
    if type(record) is not dict or type(record.get("choices")) is not list or len(record["choices"]) != 1:
        raise ValueError("model_invalid_completion")
    if record.get("model") == MODEL_ALIAS:
        metadata["model"] = MODEL_ALIAS
    choice = record["choices"][0]
    if type(choice) is not dict:
        raise ValueError("model_invalid_completion")
    finish = choice.get("finish_reason")
    if finish in ("stop", "length", "content_filter", "tool_calls"):
        metadata["finish_reason"] = finish
    usage = record.get("usage", {})
    if type(usage) is not dict:
        raise ValueError("model_invalid_usage")
    for field, limit in (("completion_tokens", max_tokens), ("prompt_tokens", context_tokens)):
        n = usage.get(field)
        if n is not None and (type(n) is not int or not 0 <= n <= limit):
            raise ValueError("model_invalid_usage")
        metadata[field] = n
    timings = record.get("timings")
    if type(timings) is dict:
        for field in ("prompt_ms", "predicted_ms", "predicted_per_second"):
            value = timings.get(field)
            if type(value) in (int, float) and 0 <= value <= 1_000_000:
                metadata[field] = value
    if metadata["prompt_tokens"] is not None and metadata["prompt_tokens"] + max_tokens > context_tokens:
        raise ValueError("model_context_exhausted")
    if (finish == "length" or record.get("truncated", False) is not False
            or choice.get("truncated", False) is not False):
        raise ValueError("model_truncated")
    if finish in ("tool_calls", "function_call"):
        raise ValueError("model_unsupported_execution")
    if finish != "stop":
        raise ValueError("model_incomplete_completion")
    msg = choice.get("message")
    if type(msg) is not dict or msg.get("role") != "assistant":
        raise ValueError("model_invalid_message")
    if {"tool_calls", "function_call"} & msg.keys():
        raise ValueError("model_unsupported_execution")
    if set(msg) - {"role", "content", "reasoning_content"}:
        raise ValueError("model_unexpected_content")
    if "content" not in msg:
        raise ValueError("model_missing_field")
    if type(msg["content"]) is not str:
        raise ValueError("model_incorrect_type")
    try:
        size = len(msg["content"].encode("utf-8"))
    except UnicodeEncodeError:
        raise ValueError("model_invalid_utf8") from None
    if size > reasoning.MAX_OUTPUT:
        raise ValueError("model_output_too_large")
    return msg["content"]


def _response(raw, metadata=None):
    """Maintain the original NX-009/012 completion contract for historical invocations."""
    if metadata is None:
        metadata = measurements(reasoning.MAX_SECONDS)
    try:
        content = completion(raw, metadata)
    except ValueError as exc:
        if str(exc) in ("model_truncated", "model_context_exhausted"):
            raise ValueError("model_incomplete_completion") from None
        raise
    return parse_json(content.encode("utf-8"), reasoning.MAX_OUTPUT), metadata


def infer(implementation, state_root, body, current, *, send_gate, approved_uid=None,
          seconds=reasoning.MAX_SECONDS, started=None, metadata=None):
    """One call. The coordinator controls the send gate and the acceptance of the result."""
    start = time.monotonic() if started is None else started
    deadline = start + reasoning.live_seconds(seconds)
    if implementation != "llama-unix-v1" and seconds != reasoning.MAX_SECONDS:
        raise ValueError("invalid_live_deadline")
    if metadata is None:
        metadata = measurements(seconds)
    _remaining(deadline, current)
    try:
        envelope = reasoning.loads(body, MAX_BODY)
        request = reasoning.loads(envelope["messages"][1]["content"].encode("ascii"), reasoning.MAX_INPUT)
        if body != prepare(request, seconds=seconds):
            raise ValueError
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise ValueError("model_payload_invalid") from None
    if implementation == "mock-v1":
        if approved_uid is not None:
            raise ValueError("model_peer_mismatch")
        with send_gate():
            _remaining(deadline, current)
            answer = reasoning.investigate(request)
        raw = encode({"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": encode(answer)}}]}).encode("ascii")
    elif implementation == "llama-unix-v1":
        raw = exchange(body, deadline, current, send_gate, approved_uid)
    else:
        raise ValueError("model_adapter_unsupported")
    try:
        output, metadata = _response(raw, metadata)
        reasoning.validate(request, output, seconds=seconds)
    except (ValueError, KeyError, TypeError, RecursionError):
        # Do not persist or echo input, headers, error bodies or arbitrary model text.
        raise ValueError("model_response_invalid") from None
    _remaining(deadline, current)
    metadata["elapsed_ms"] = int((time.monotonic() - start) * 1000)
    return output, metadata
