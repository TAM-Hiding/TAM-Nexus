"""Exercise the exact privileged policy as an imported module, never as root."""

from contextlib import nullcontext
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import io
import os
from pathlib import Path
import socket
import subprocess
import unittest
from unittest.mock import patch

from nexus import lifecycle, profiles

GATE = Path(__file__).resolve().parents[1] / "deploy" / "nexus-lifecycle"
loader = SourceFileLoader("test_privileged_gate", str(GATE))
gate = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(gate)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.profile = profiles.get()
        self.enterContext(patch.object(os, "geteuid", return_value=1001))
        self.preflight = self.enterContext(patch.object(lifecycle, "_preflight"))
        self.admin = self.enterContext(patch.object(lifecycle, "_gate"))

    def test_startup_polls_for_verified_health_and_emits_progress(self):
        self.admin.side_effect = [{"status": "starting"}, {"status": "loading", "pid": 85, "threads": 4,
            "confinement": True, "endpoint": True, "memory_bytes": 100}]
        stages = []
        with patch.object(lifecycle, "_health", return_value=True) as health:
            result = lifecycle.control("start", self.profile, progress=stages.append)
        health.assert_called_once_with(85)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["memory_bytes"], 100)
        self.assertEqual([call.args for call in self.admin.call_args_list], [("start-4",), ("status",)])
        self.assertIn("Loading model", stages)

    def test_wrong_config_or_uid_does_not_launch(self):
        for profile in (dict(self.profile, threads="4;id"), dict(self.profile, model_path="/tmp/m.gguf"),
                        dict(self.profile, memory_bytes=2**60)):
            self.assertEqual(lifecycle.control("start", profile)["status"], "failed")
        with patch.object(os, "geteuid", return_value=0):
            self.assertEqual(lifecycle.control("start", self.profile)["status"], "failed")
        self.admin.assert_not_called()

    def test_status_never_ready_for_wrong_profile_or_missing_confinement(self):
        with patch.object(lifecycle, "_health") as health:
            for threads, confined in ((4, False), (2, True)):
                self.admin.return_value = {"status": "loading", "pid": 10, "threads": threads,
                                           "confinement": confined, "endpoint": True}
                result = lifecycle.control("status", self.profile)
                self.assertEqual(result["status"], "degraded")
            health.assert_not_called()

    def test_stop_works_with_damaged_state(self):
        self.preflight.side_effect = ValueError("state corrupt")
        self.assertEqual(lifecycle.control("start", self.profile)["status"], "failed")
        self.admin.assert_not_called()
        self.admin.return_value = {"status": "offline"}
        self.assertEqual(lifecycle.control("stop", None)["status"], "offline")
        self.admin.assert_called_once_with("stop")

    def test_cancel_and_failed_verification_stop_launched_service(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel):
                commands = []

                def admin(command):
                    commands.append(command)
                    if command == "status":
                        raise ValueError("confinement lost")
                    return {"status": "starting" if command == "start-4" else "offline"}

                self.admin.side_effect = admin
                result = lifecycle.control("start", self.profile, cancelled=lambda: bool(commands) and cancel)
                self.assertEqual(result["status"], "interrupted" if cancel else "failed")
                self.assertEqual(commands[-1], "stop")

    def test_restart_requires_confirmed_stop(self):
        self.admin.return_value = {"status": "failed", "detail": "shutdown uncertain"}
        self.assertEqual(lifecycle.control("restart", self.profile)["status"], "failed")
        self.admin.assert_called_once_with("stop")

    def test_health_uses_verified_pid_and_uid_before_any_bytes(self):
        with patch.object(lifecycle.model_adapter, "recipient", return_value=999), patch.object(socket, "socket") as factory:
            connection = factory.return_value.__enter__.return_value
            connection.getsockopt.return_value = lifecycle.struct.pack("3i", 222, 999, 999)
            with self.assertRaisesRegex(ValueError, "Wrong process"):
                lifecycle._health(221)
            connection.sendall.assert_not_called()

    def test_health_accepts_only_explicit_ready_body(self):
        client, peer = socket.socketpair()
        with client, peer, patch.object(lifecycle.model_adapter, "recipient", return_value=999), \
                patch.object(socket.socket, "connect"), patch.object(socket.socket, "getsockopt",
                return_value=lifecycle.struct.pack("3i", os.getpid(), 999, 999)), \
                patch.object(socket, "socket", return_value=client):
            peer.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 15\r\n\r\n{"status":"ok"}')
            self.assertTrue(lifecycle._health(os.getpid()))
            self.assertEqual(peer.recv(4096), b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")


class GatePolicy(unittest.TestCase):
    def test_unreviewed_commands_and_caller_settings_cannot_reach_systemd(self):
        for threads in ("4 --help", "1", "../4", "", 4):
            with self.assertRaises(gate.Blocked):
                gate.arguments(threads)
        for threads in ("2", "4"):
            profile = profiles.get("cpu-" + threads)
            self.assertEqual(profile["model_sha256"], gate.PINS[gate.MODEL])
            self.assertEqual(profile["engine_sha256"], gate.PINS[gate.ENGINE])
            argv = gate.arguments(threads)
            self.assertIn("--offline", argv)
            self.assertIn("--no-context-shift", argv)
            self.assertEqual(argv[argv.index("--n-gpu-layers") + 1], "0")
        for policy in ("ProtectSystem=strict", "PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX",
                       "MemoryMax=4G", "CapabilityBoundingSet=", "NoNewPrivileges=yes", "PrivateDevices=yes",
                       "ProtectKernelModules=yes", "ProtectControlGroups=yes", "ProtectKernelTunables=yes"):
            self.assertIn(policy, gate.PROPERTIES)

    def test_active_uncertain_replaced_and_stale_socket(self):
        for error, same, removed in ((None, True, False), (TimeoutError, True, False),
                                     (ConnectionRefusedError, False, False), (ConnectionRefusedError, True, True)):
            with self.subTest(error=error, same=same):
                with patch.object(gate, "idle"), patch.object(gate, "check_directory"), patch.object(
                    gate, "check_socket"), patch.object(gate, "acl"), patch.object(gate, "ENDPOINT") as endpoint, patch.object(
                    gate, "FOLDER") as folder, patch.object(os.path, "lexists", return_value=True), patch.object(
                    os.path, "samestat", return_value=same), patch.object(socket, "socket") as factory:
                    folder.iterdir.return_value = [endpoint]
                    factory.return_value.__enter__.return_value.connect.side_effect = error
                    guard = nullcontext() if removed else self.assertRaises((gate.Blocked, TimeoutError))
                    with guard:
                        gate.prepare_socket()
                    self.assertEqual(endpoint.unlink.called, removed)

    def test_service_tampering_fails_before_health(self):
        with patch.object(gate, "artifacts", return_value={}) as files:
            stamp = {"unit": "approved", "files": {}, "threads": "4"}
            with self.assertRaisesRegex(gate.Blocked, "identity"):
                gate.verify_runtime({"InvocationID": "changed"}, stamp)
            files.assert_not_called()
            with self.assertRaisesRegex(gate.Blocked, "policy"):
                gate.verify_runtime({"InvocationID": "approved", "Transient": "yes", "MemoryMax": "infinity"}, stamp)

    def test_only_service_user_receives_acl_operation(self):
        with patch.object(gate, "invoke") as run, patch.object(gate, "verify_acl"):
            run.return_value.returncode = 0
            gate.acl(gate.ENDPOINT, "rw-")
            run.assert_called_once_with(["/usr/bin/setfacl", "-m", "u:1001:rw-", str(gate.ENDPOINT)], as_service=True)


    def test_post_launch_verification_failure_stops_unit(self):
        offline = {"ActiveState": "inactive"}
        active = {"ActiveState": "active", "InvocationID": "one"}
        with patch.object(gate, "unit", side_effect=[offline, active, active]), \
                patch.object(gate, "artifacts", return_value={}), patch.object(gate, "prepare_socket"), \
                patch.object(gate, "invoke", return_value=subprocess.CompletedProcess([], 0)) as launch, \
                patch.object(gate, "stop") as shutdown:
            with self.assertRaises(gate.Blocked):
                gate.dispatch("start-4", io.StringIO())
            shutdown.assert_called_once_with()
            command = launch.call_args.args[0]
            self.assertEqual(command[0], "/usr/bin/systemd-run")
            self.assertEqual(command[command.index("--") + 1:], gate.arguments("4"))
