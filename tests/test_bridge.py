"""Exercise the desktop bridge with a real ledger, published observations and a byte fixture."""

import json
from pathlib import Path
from unittest.mock import patch

from nexus import bridge, lifecycle, model_adapter, reasoning
from nexus.coordinator import Rejected
from nexus.storage import InjectedCrash, encode
from test_linux_worker import LinuxState


class BridgeTests(LinuxState):
    def setUp(self):
        super().setUp()
        self.works = [self.submit(), self.submit()]
        fixture = Path(__file__).resolve().parents[1] / "examples/nx-008/engineering-handoff.json"
        self.packet = json.loads(fixture.read_text())
        del self.packet["followup_observations"]
        # Stub source evidence only. The coordinator still validates the pinned pilot scope.
        self.enterContext(patch("nexus.handoff.build", return_value=self.packet))
        self.ready = {"status": "ready", "pid": 701, "unit_id": "a" * 32, "confinement": True}
        self.control = self.enterContext(patch.object(lifecycle, "control", side_effect=lambda *a, **k: dict(self.ready)))
        self.uid = self.enterContext(patch.object(model_adapter, "_peer_uid", return_value=999))
        self.exchange = self.enterContext(patch.object(model_adapter, "exchange", side_effect=self.send))
        self.citations = ["E1", "E2"]

    def call(self, action, **options):
        # Every call opens the existing private database in a fresh Coordinator.
        return bridge.handle(self.root, action, options)

    def reserve(self, command="reserve", capture=False):
        return self.call("reserve", command=command, works=self.works, capture=capture)["invocation"]

    def preview(self, invocation):
        self.packet_preview = self.call("preview", invocation=invocation)
        return {"invocation": invocation, "digest": self.packet_preview["disclosure_sha256"]}

    def send(self, body, deadline, current, send_gate, uid, approved_pid):
        self.assertTrue(current())
        self.assertEqual((uid, approved_pid), (999, 701))
        with send_gate():
            self.assertEqual(body, self.packet_preview["payload"].encode())
            wire = json.loads(body)
            self.assertEqual(wire["response_format"]["type"], "json_schema")
            self.assertNotIn("tools", wire)
            request = json.loads(wire["messages"][1]["content"])
            self.assertEqual(set(request["observations"]), {"E1", "E2"})
        reply = {"version": 2, "invocation": request["invocation"], "hypotheses": [{
            "explanation": "Private fixture comparison",
            "supporting": self.citations, "contradictory": [],
            "uncertainty": "The exits do not identify the cause.",
            "verification": "Compare independent measurements."}],
            "experiment": {"profile": reasoning.PROFILE, "evidence": ["E1"],
                           "purpose": "Measure baseline geometry.", "value": "Establish a control."}}
        return encode({"model": "nexus-pilot", "choices": [{
            "finish_reason": "stop", "message": {"role": "assistant", "content": encode(reply)}}]}).encode()

    def test_disclosure_is_exact_single_use_and_separate_from_proposal_decision(self):
        invocation = self.reserve()
        self.assertEqual(self.reserve(), invocation)
        args = self.preview(invocation)
        packet = self.packet_preview
        self.assertEqual(packet["version"], 3)
        expected = [o["reference"] for o in self.packet["observations"]]
        self.assertEqual(packet["references"], dict(zip(("E1", "E2"), expected)))
        self.assertNotIn(expected[0]["sha256"], packet["payload"])
        self.assertEqual(packet["compact"]["pid"], 701)
        self.assertFalse(packet["compact"]["capture"])
        with self.assertRaisesRegex(Rejected, "approval_required"):
            self.call("run", **args)
        with self.assertRaisesRegex(Rejected, "digest_mismatch"):
            self.call("authorize", invocation=invocation, digest="0" * 64)
        grant = self.call("authorize", **args)
        self.assertEqual(self.call("authorize", **args), grant)
        self.exchange.assert_not_called()
        result = self.call("run", **args)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["classification"], "unverified_reasoning")
        self.assertEqual(result["reasoning"]["hypotheses"][0]["supporting"], expected)
        self.assertEqual(result["proposal"]["request"]["evidence"], expected[:1])
        self.assertEqual(result["proposal_state"], "proposed")
        self.assertIsNone(result["grant"])
        self.assertNotIn("execution_plan", result["proposal"])
        self.assertEqual(self.call("capture_list")["entries"], [])
        self.assertEqual(self.call("history")["invocations"][0]["disclosure"], result["disclosure"])
        with self.assertRaises(Rejected):
            self.call("run", **args)
        self.exchange.assert_called_once()
        with self.assertRaisesRegex(Rejected, "proposal_digest_mismatch"):
            self.call("proposal_decision", **args, approve=True)
        approved = self.call("proposal_decision", invocation=invocation,
                             digest=result["proposal_digest"], approve=True)
        self.assertEqual(approved["proposal_state"], "approved")
        self.assertNotEqual(approved["grant"], grant["grant"])
        self.assertEqual(self.coordinator.db.execute("SELECT count(*) FROM experiment_runs").fetchone()[0], 0)

    def test_unknown_reference_can_only_be_inspected_in_opted_in_private_capture(self):
        args = self.preview(self.reserve(capture=True))
        self.call("authorize", **args)
        self.citations = ["E3"]
        result = self.call("run", **args)
        self.assertEqual(result["reason"], "model_unknown_evidence")
        self.assertEqual(result["transport_state"], "response_rejected")
        self.assertIsNone(result["reasoning"])
        self.assertIsNone(result["proposal"])
        self.assertNotIn("Private fixture comparison", encode(self.call("history")))
        listing = self.call("capture_list")["entries"]
        self.assertEqual(len(listing), 1)
        key = result["inference_response"]["capture_key"]
        record = self.call("capture_read", key=key)
        self.assertEqual(record["classification"], "rejected")
        self.assertEqual(record["sha256"], result["inference_response"]["response_sha256"])
        self.assertIn("Private fixture comparison", record["text"])
        self.assertTrue(self.call("capture_delete", key=key)["deleted"])
        self.assertEqual(self.call("capture_list")["entries"], [])
        self.assertEqual(self.call("history")["invocations"][0]["reason"], "model_unknown_evidence")

    def test_stale_peer_profile_and_denial_prevent_transmission(self):
        self.ready["confinement"] = False
        with self.assertRaisesRegex(Rejected, "inference_not_ready"):
            self.reserve()
        self.ready["confinement"] = True
        invocation = self.reserve()
        args = self.preview(invocation)
        self.call("authorize", **args)
        with self.assertRaisesRegex(Rejected, "restore_approved_profile"):
            self.call("run", **args, profile_id="cpu-2")
        self.uid.return_value = 998
        with self.assertRaisesRegex(Rejected, "model_peer_mismatch"):
            self.call("run", **args)
        self.uid.return_value = 999
        self.ready["unit_id"] = "b" * 32
        with self.assertRaisesRegex(Rejected, "service_identity_changed"):
            self.call("run", **args)
        self.ready["unit_id"] = "a" * 32
        # A restart between the first readiness check and durable claim must also fail.
        with patch.object(lifecycle, "control", side_effect=[dict(self.ready), dict(self.ready, unit_id="c" * 32)]):
            with self.assertRaisesRegex(Rejected, "service_identity_changed"):
                self.call("run", **args)
        self.ready["pid"] += 1
        with self.assertRaisesRegex(Rejected, "service_identity_changed"):
            self.call("run", **args)
        self.assertEqual(self.call("deny", invocation=invocation)["reason"], "operator_cancelled")
        self.ready["pid"] -= 1
        with self.assertRaises(Rejected):
            self.call("run", **args)
        self.exchange.assert_not_called()

    def test_three_spent_charges_survive_reopening_and_evaluation(self):
        for number in range(1, 4):
            invocation = self.reserve(f"spent-{number}")
            self.call("deny", invocation=invocation)
        with self.assertRaisesRegex(Rejected, "budget_exhausted"):
            self.reserve("fourth")
        original = self.call("history")
        session = self.call("session_new", kind="evaluation", persist=False)["session"]
        preview = self.call("session_preview", session=session, task="invalid_reference")
        self.call("session_run", request=preview["request"], digest=preview["digest"])
        self.assertEqual(self.call("history"), original)
        with self.assertRaisesRegex(Rejected, "budget_exhausted"):
            self.reserve("after-evaluation")
        self.exchange.assert_not_called()

    def test_changed_mapping_invalidates_prior_disclosure_even_with_identical_short_labels(self):
        args = self.preview(self.reserve())
        self.call("authorize", **args)
        self.packet["observations"][1]["reference"]["sha256"] = "1" * 64
        with self.assertRaisesRegex(Rejected, "reasoning_input_changed"):
            self.call("run", **args)
        self.exchange.assert_not_called()

    def test_lost_acknowledgment_after_send_cannot_reopen_grant(self):
        args = self.preview(self.reserve())
        self.call("authorize", **args)

        def interrupted(*call_args, **kwargs):
            self.send(*call_args, **kwargs)
            raise InjectedCrash

        self.exchange.side_effect = interrupted
        with self.assertRaises(InjectedCrash):
            self.call("run", **args)
        self.assertEqual(self.call("history")["invocations"][0]["transport_state"], "outcome_uncertain")
        with self.assertRaises(Rejected):
            self.call("run", **args)
        self.ok("recover")
        with self.assertRaises(Rejected):
            self.call("run", **args)
        self.exchange.assert_called_once()
        self.assertEqual(self.call("history")["invocations"][0]["reason"], "restart_fenced")

    def test_unsupported_commands_and_caller_injected_options_fail_closed(self):
        for action in ("execute", "publish", "command", "shell", "recover", "authorize-pilot"):
            with self.subTest(action=action), self.assertRaises(Rejected):
                self.call(action)
        for key in ("root", "executable", "unit", "model_path", "payload", "recipient_uid", "principal"):
            with self.subTest(key=key), self.assertRaisesRegex(Rejected, "invalid_desktop_request"):
                self.call("reserve", command="bad", works=self.works, capture=False, **{key: "untrusted"})
        self.assertEqual(self.call("history")["invocations"], [])
        self.exchange.assert_not_called()

    def test_unreadable_ledger_blocks_session_disclosures_and_readiness(self):
        session = self.call("session_new", kind="chat", persist=False)["session"]
        ledger = self.root / "nexus.sqlite3"
        ledger.rename(self.root / "unavailable")
        self.assertEqual(self.call("status")["status"], "degraded")
        with self.assertRaisesRegex(Rejected, "missing"):
            self.call("session_preview", session=session, message="Hello")
        self.ready["status"] = "offline"
        self.assertEqual(self.call("stop")["status"], "offline")
        self.assertFalse(ledger.exists())
        self.exchange.assert_not_called()
