"""NX-012 coordinator tests with a local Unix HTTP fixture and synthetic replies."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import time
from unittest.mock import patch

from nexus import demo_disclosure, model_adapter, model_disclosure, reasoning_service as service
from nexus.coordinator import Coordinator, OPERATOR, Rejected
from nexus.storage import InjectedCrash, encode
from test_linux_worker import LinuxState

LIVE = "llama-unix-v1"


class LiveCommissioningTests(LinuxState):
    def setUp(self):
        super().setUp()
        self.works = [self.submit(), self.submit()]
        fixture = Path(__file__).resolve().parents[1] / "examples/nx-008/engineering-handoff.json"
        handoff = json.loads(fixture.read_text())
        del handoff["followup_observations"]
        self.enterContext(patch("nexus.handoff.build", return_value=handoff))
        # The test process owns both sides. SO_PEERCRED still runs on the connected socket.
        self.enterContext(patch.object(model_adapter, "_peer_uid", return_value=os.getuid()))

    def start_live(self, command="issue", **options):
        return service.start(self.coordinator, OPERATOR, demo_disclosure.OBJECTIVE,
                             self.works, command, implementation=LIVE, **options)

    def approve(self, invocation):
        packet = model_disclosure.preview(self.coordinator, OPERATOR, invocation)
        model_disclosure.disclose(self.coordinator, OPERATOR, invocation, packet["disclosure_sha256"])
        return packet

    @contextmanager
    def connected_pair(self):
        # Synthetic dial only. Read, write, deadlines and peer credentials use the real socketpair.
        client, peer = socket.socketpair()
        with client, peer, patch.object(socket.socket, "connect") as dial, patch.object(
                socket, "socket", return_value=client):
            yield peer
            dial.assert_called_once_with(str(model_adapter.SOCKET_PATH))

    def exchange(self, invocation, packet, respond):
        def serve(connection):
            with connection, connection.makefile("rb") as stream:
                connection.settimeout(6)
                self.assertEqual(stream.readline(), b"POST /v1/chat/completions HTTP/1.1\r\n")
                headers = dict(line.split(b": ", 1) for line in iter(stream.readline, b"\r\n"))
                self.assertEqual(stream.read(int(headers[b"Content-Length"])), packet["payload"].encode())
                respond(connection)

        with self.connected_pair() as peer, ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(serve, peer)
            try:
                return service.run(self.coordinator, OPERATOR, invocation)
            finally:
                request.result(timeout=8)

    def assert_fenced(self, invocation, reason):
        with Coordinator(self.root) as reopened:
            record = service.report(reopened, OPERATOR, invocation)
            self.assertEqual(record["reason"], reason)
            self.assertEqual(record["status"], "interrupted")
            self.assertEqual(record["transport_state"], "outcome_uncertain")
            self.assertIsNone(record["reasoning"])
            self.assertIsNone(record["proposal"])
            with self.assertRaisesRegex(Rejected, "fenced"):
                service.run(reopened, OPERATOR, invocation)

    def test_invalid_deadlines_never_charge_work(self):
        for i, seconds in enumerate((False, True, -1, 0, 301, 1.5, "120", float("inf"), float("nan"))):
            with self.subTest(seconds=seconds), self.assertRaises(Rejected):
                self.start_live(f"invalid-{i}", deadline_seconds=seconds)
        for implementation in (service.WORKER, "mock-v1"):
            with self.subTest(implementation=implementation), self.assertRaisesRegex(Rejected, "deadline_requires_live"):
                service.start(self.coordinator, OPERATOR, demo_disclosure.OBJECTIVE, self.works,
                              implementation, implementation=implementation, deadline_seconds=120)
        self.assertEqual(self.coordinator.db.execute("SELECT COUNT(*) FROM reasoning_charges").fetchone()[0], 0)

    def test_read_only_plan_matches_preview_without_contact_or_charge(self):
        with Coordinator(self.root, readonly=True) as reader, patch.object(model_adapter, "recipient") as recipient:
            with self.assertRaisesRegex(Rejected, "operator_required"):
                model_disclosure.plan(reader, object(), self.works)
            plan = model_disclosure.plan(reader, OPERATOR, self.works, 37)
            recipient.assert_not_called()
            self.assertEqual(reader.db.execute("SELECT COUNT(*) FROM reasoning_charges").fetchone()[0], 0)
        invocation = self.start_live(deadline_seconds=37, expected_payload_sha256=plan["payload_sha256"])
        preview = model_disclosure.preview(self.coordinator, OPERATOR, invocation)
        for field in ("payload_sha256", "payload", "budget", "invocation"):
            self.assertEqual(plan[field], preview[field])
        with self.assertRaisesRegex(Rejected, "approval_required"):
            service.run(self.coordinator, OPERATOR, invocation)

    def test_approved_deadline_cannot_change_or_be_replayed(self):
        invocation = self.start_live(deadline_seconds=300)
        packet = self.approve(invocation)
        self.assertEqual(packet["budget"]["deadline_seconds"], 300)
        self.assertEqual(self.start_live(deadline_seconds=300), invocation)
        with self.assertRaisesRegex(Rejected, "command_conflict"):
            self.start_live(deadline_seconds=20)
        self.coordinator.db.execute("UPDATE reasoning_invocations SET live_deadline_seconds=20 WHERE id=?",
                                    (invocation,))
        with patch.object(model_adapter, "infer") as send, self.assertRaisesRegex(Rejected, "reasoning_input_changed"):
            service.run(self.coordinator, OPERATOR, invocation)
        send.assert_not_called()

    def test_late_but_authorized_response_survives_reopen(self):
        invocation = self.start_live()
        packet = self.approve(invocation)
        self.assertEqual(packet["budget"]["deadline_seconds"], 120)
        payload = json.loads(packet["payload"])
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertEqual(json.loads(payload["messages"][1]["content"])["limits"]["seconds"], 120)
        answer = {"schema": "nexus.reasoning-output", "version": 1, "invocation": invocation,
                  "hypotheses": [], "experiment": None}
        response = encode({"model": "nexus-pilot",
                           "timings": {"prompt_ms": 75.2, "predicted_ms": 2000, "predicted_per_second": 20},
                           "usage": {"prompt_tokens": 1550, "completion_tokens": 40},
                           "choices": [{"finish_reason": "stop", "message": {
                               "role": "assistant", "content": encode(answer)}}]}).encode()

        def delayed(connection):
            time.sleep(2.1)
            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                               + str(len(response)).encode() + b"\r\n\r\n" + response)

        result = self.exchange(invocation, packet, delayed)
        with Coordinator(self.root, readonly=True) as reopened:
            self.assertEqual(service.report(reopened, OPERATOR, invocation), result)
        self.assertEqual(result["transport_state"], "response_received")
        self.assertEqual(result["reasoning"], answer)
        metrics = result["inference_response"]
        self.assertGreaterEqual(metrics["elapsed_ms"], 2000)
        self.assertEqual(metrics["response_bytes"], len(response))
        self.assertEqual(metrics["deadline_seconds"], 120)
        self.assertEqual(metrics["termination"], "completed")
        self.assertEqual(metrics["finish_reason"], "stop")
        self.assertEqual((metrics["prompt_ms"], metrics["predicted_ms"], metrics["predicted_per_second"]),
                         (75.2, 2000, 20))
        self.assertEqual((metrics["prompt_tokens"], metrics["completion_tokens"]), (1550, 40))

    def test_configured_timeout_closes_connection_and_consumes_last_slot(self):
        for command in ("first", "second"):
            service.cancel(self.coordinator, OPERATOR, self.start_live(command))
        invocation = self.start_live("third", deadline_seconds=1)
        packet = self.approve(invocation)
        result = self.exchange(invocation, packet, lambda connection: self.assertEqual(connection.recv(1), b""))
        self.assertGreaterEqual(result["inference_response"]["elapsed_ms"], 1000)
        self.assert_fenced(invocation, "model_timeout")
        with self.assertRaisesRegex(Rejected, "budget_exhausted"):
            self.start_live("fourth")

    def test_cancellation_after_disclosure_interrupts_wait(self):
        invocation = self.start_live()
        packet = self.approve(invocation)

        def cancel(connection):
            with Coordinator(self.root) as other:
                service.cancel(other, OPERATOR, invocation)
            self.assertEqual(connection.recv(1), b"")

        self.exchange(invocation, packet, cancel)
        self.assert_fenced(invocation, "operator_cancelled")

    def test_partial_response_after_disclosure_cannot_be_retried(self):
        invocation = self.start_live()
        packet = self.approve(invocation)
        self.exchange(invocation, packet, lambda connection: connection.sendall(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 10\r\n\r\n{"))
        self.assert_fenced(invocation, "model_incomplete_response")

    def test_malformed_response_retains_measurements_without_provider_text(self):
        invocation = self.start_live()
        packet = self.approve(invocation)
        raw = b"private-provider-error"
        result = self.exchange(invocation, packet, lambda connection: connection.sendall(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
            + str(len(raw)).encode() + b"\r\n\r\n" + raw))
        self.assertEqual(result["transport_state"], "response_rejected")
        self.assertEqual(result["inference_response"]["response_bytes"], len(raw))
        self.assertIsNone(result["reasoning"])
        self.assertNotIn(raw.decode(), encode(result))

    def test_unexpected_peer_uid_receives_no_request(self):
        invocation = self.start_live()
        with self.connected_pair() as peer, patch.object(model_adapter, "_peer_uid", return_value=os.getuid() + 1):
            self.approve(invocation)
            result = service.run(self.coordinator, OPERATOR, invocation)
            peer.settimeout(2)
            self.assertEqual(peer.recv(1), b"")
        self.assertEqual(result["reason"], "model_peer_mismatch")
        self.assertIsNone(result["reasoning"])

    def test_process_interruption_after_send_requires_recovery_and_remains_fenced(self):
        invocation = self.start_live()
        packet = self.approve(invocation)
        with patch.object(model_adapter, "_receive", side_effect=InjectedCrash), self.assertRaises(InjectedCrash):
            self.exchange(invocation, packet, lambda connection: self.assertEqual(connection.recv(1), b""))
        with Coordinator(self.root) as reopened:
            self.ok("recover", coordinator=reopened, restore=True)
        self.assert_fenced(invocation, "restart_fenced")

    def test_stale_plan_is_rejected_before_reservation(self):
        plan = model_disclosure.plan(self.coordinator, OPERATOR, self.works)
        pin = plan["payload_sha256"]
        with self.assertRaisesRegex(Rejected, "planned_payload_changed"):
            self.start_live("changed", deadline_seconds=119, expected_payload_sha256=pin)
        self.assertEqual(self.coordinator.db.execute("SELECT count(*) FROM reasoning_charges").fetchone()[0], 0)
        self.assertEqual(self.start_live("exact", expected_payload_sha256=pin), plan["invocation"])

    def test_coordinator_discards_result_if_acceptance_exceeds_deadline(self):
        invocation = self.start_live(deadline_seconds=1)
        packet = self.approve(invocation)
        response = encode({"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": encode({"schema": "nexus.reasoning-output", "version": 1,
                "invocation": invocation, "hypotheses": [], "experiment": None})}}]}).encode()
        original = service._accept

        def slow_accept(*args):
            original(*args)
            time.sleep(1.05)

        with patch.object(service, "_accept", slow_accept):
            self.exchange(invocation, packet, lambda connection: connection.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(response)).encode() + b"\r\n\r\n" + response))
        self.assert_fenced(invocation, "model_timeout")
        self.assertIsNone(self.coordinator.db.execute(
            "SELECT 1 FROM events WHERE kind='reasoning_accepted'").fetchone())

    def test_oversized_response_never_accepted_or_retried(self):
        invocation = self.start_live()
        packet = self.approve(invocation)
        self.exchange(invocation, packet, lambda connection: connection.sendall(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 32769\r\n\r\n"))
        self.assert_fenced(invocation, "model_response_too_large")
