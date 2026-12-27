"""Unprivileged lifecycle client for the two administrator-approved CPU profiles."""

import json
import os
from pathlib import Path
import socket
import sqlite3
import struct
import subprocess
import time

from . import model_adapter, pilot, profiles
from .coordinator import Coordinator, Rejected

GATE = "/usr/local/libexec/nexus-lifecycle"
STATE = Path("/home/nexus-runner/hero-pilot/state")
STARTUP_SECONDS = 90
SERVICE_UID = 999


def _gate(action):
    if action not in ("start-2", "start-4", "stop", "status"):
        raise ValueError("Unsupported service action")
    reply = subprocess.run(
        ["/usr/bin/sudo", "-n", "--", GATE, action], stdin=subprocess.DEVNULL, capture_output=True,
        timeout=45 if action.startswith("start") else 20,
        env={"PATH": "/usr/bin:/bin", "LANG": "C"}, cwd="/")
    if reply.returncode or len(reply.stdout) > 4096:
        raise ValueError("Check the administrator-installed service gate and exact sudoers rule")
    return json.loads(reply.stdout)


def _health(pid):
    if model_adapter.recipient("llama-unix-v1") != SERVICE_UID:
        raise ValueError("Unexpected endpoint owner")
    deadline = time.monotonic() + 2
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect(str(model_adapter.SOCKET_PATH))
        peer = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if peer[:2] != (pid, SERVICE_UID):
            raise ValueError("Wrong process on inference socket")
        sock.sendall(b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        # A warming llama-server returns 503. Never send evidence in a probe.
        if sock.recv(13, socket.MSG_PEEK).startswith((b"HTTP/1.1 503", b"HTTP/1.0 503")):
            return False
        data = model_adapter._receive(sock, deadline, lambda: True)
        return model_adapter.reasoning.loads(data, 4096) == {"status": "ok"}


def _inspect(profile):
    result = _gate("status")
    if result["status"] == "loading":
        if result.get("confinement") is not True or result.get("threads") != profile["threads"]:
            return {**result, "status": "degraded", "detail": "Verify the selected profile and restart"}
        if result.get("endpoint"):
            try:
                if _health(result["pid"]):
                    result.update(status="ready", detail="Verified local CPU service")
            except (ConnectionRefusedError, TimeoutError):
                result.update(detail="Waiting for model health")
            except ValueError as error:
                if str(error) != "model_timeout":
                    raise
    return result


def _preflight():
    with Coordinator(STATE, readonly=True) as c:
        if c.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Coordinator ledger failed integrity check")
    checks = pilot.preflight(staging_directory=str(STATE.parent))
    if not checks["ok"]:
        raise ValueError(checks["hint"])


def control(action, profile, cancelled=lambda: False, progress=lambda stage: None):
    """One bounded lifecycle action. Stop remains usable even if state is broken."""
    stage = "Checking runner identity"
    launched = False
    try:
        if os.geteuid() != 1001:
            raise ValueError("Use the nexus-runner bridge")
        if action == "stop":
            progress("Stopping service")
            return _gate("stop")
        if action not in ("start", "restart", "status"):
            raise ValueError("Unsupported lifecycle action")
        profile = profiles.validate(profile)
        stage = "Inspecting service"
        if action == "status":
            return {**_inspect(profile), "checked_at": int(time.time())}
        deadline = time.monotonic() + STARTUP_SECONDS
        stage = "Checking coordinator state and Linux sandbox"
        progress(stage)
        _preflight()
        if cancelled():
            return {"status": "interrupted", "detail": "Startup cancelled"}
        if action == "restart":
            stage = "Stopping previous service"
            progress(stage)
            stopped = _gate("stop")
            if stopped["status"] != "offline":
                return stopped
        stage = "Verifying model, executable and service isolation"
        progress(stage)
        if cancelled():
            return {"status": "interrupted", "detail": "Startup cancelled"}
        result = _gate("start-" + str(profile["threads"]))
        if result["status"] != "starting":
            return result
        launched = True
        stage = "Loading model"
        progress(stage)
        while not cancelled() and time.monotonic() < deadline:
            result = _inspect(profile)
            if cancelled() or time.monotonic() >= deadline:
                break
            if result["status"] == "ready" and result.get("pid"):
                return {**result, "checked_at": int(time.time()), "sandbox": "ready", "state": "available"}
            if result["status"] not in ("loading", "starting"):
                raise ValueError(result["detail"])
            time.sleep(0.5)
        reason = "Startup cancelled" if cancelled() else "Model readiness timed out"
        status = "interrupted" if cancelled() else "failed"
    except (OSError, sqlite3.Error, ValueError, KeyError, Rejected, subprocess.SubprocessError) as exc:
        status = "failed"
        reason = f"{stage} — {exc}" if isinstance(exc, (ValueError, Rejected)) else f"{stage} — check installation"
    if launched:
        try:
            if _gate("stop")["status"] != "offline":
                raise ValueError("Stop unconfirmed")
        except (OSError, KeyError, ValueError, subprocess.SubprocessError):
            status, reason = "failed", reason + ". Shutdown unconfirmed. Inspect the unit."
    return {"status": status, "detail": reason}
