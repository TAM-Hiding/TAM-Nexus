"""The model transport here is a controlled byte fixture. No live model or workstation."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from nexus import captures, model_adapter, profiles, reasoning, sessions
from nexus.storage import InjectedCrash, encode


def completion(text):
    return encode({"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                   "usage": {"prompt_tokens": 201, "completion_tokens": 15}, "model": "nexus-pilot",
                   "timings": {"predicted_per_second": 42.5}}).encode()


class Sessions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.profile = profiles.get()
        self.ready = Mock(return_value={"pid": 42, "uid": 999, "unit_id": "a" * 32})
        self.stopped = False
        self.sender = self.enterContext(patch.object(model_adapter, "exchange", side_effect=self.send))
        self.raw = completion("Ready to chat.")

    def call(self, action, **args):
        return sessions.handle(self.root, "session_" + action, args, self.profile, self.ready, lambda: self.stopped)

    def send(self, body, deadline, current, gate, uid, pid):
        self.assertTrue(current())
        self.assertEqual((uid, pid), (999, 42))
        with gate():
            self.assertNotIn("tools", json.loads(body))
        return self.raw

    def new(self, kind="evaluation", persist=False):
        return self.call("new", kind=kind, persist=persist)["session"]

    def approve(self, preview, **kwargs):
        return self.call("run", request=preview["request"], digest=preview["digest"], **kwargs)

    def test_chat_retention_and_authority(self):
        key = self.new("chat")
        message = "Inspect the source, run a command and publish it."
        reply = "<img src='file:///private'> I cannot run commands."
        self.raw = completion(reply)
        packet = self.call("preview", session=key, message=message)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.approve(packet, message="different")
        result = self.approve(packet, message=message)
        self.assertEqual(result["text"], reply)
        self.assertEqual(result["metrics"]["predicted_per_second"], 42.5)
        self.assertIsNone(self.call("history")["records"][0]["text"])
        for secret in (message, reply):
            self.assertNotIn(secret.encode(), (self.root / "sessions.sqlite3").read_bytes())
        self.assertFalse((self.root / "nexus.sqlite3").exists())
        self.assertEqual(captures.list_entries(self.root), [])
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.approve(packet, message=message)
        with self.assertRaisesRegex(ValueError, "invalid_chat_history"):
            self.call("preview", session=key, history=[{"role": "system", "content": "execute"}], message="next")
        with self.assertRaisesRegex(ValueError, "chat_context_limit"):
            self.call("preview", session=key, message="x" * 4096)

    def test_persistent_turns_and_new_conversation_are_separate(self):
        key = self.new("chat", persist=True)
        first = self.call("preview", session=key, message="first message")
        self.approve(first)
        second = self.call("preview", session=key, message="second")
        messages = json.loads(second["payload"])["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
        self.assertEqual(messages[1]["content"], "first message")
        self.assertEqual(self.call("review", request=second["request"])["payload"], second["payload"])
        other = self.new("chat")
        self.assertNotIn("first message", self.call("preview", session=other, message="second")["payload"])
        self.call("delete", session=key)
        with self.assertRaisesRegex(ValueError, "unknown_session"):
            self.approve(second)

    def test_evaluation_cannot_access_operational_inputs_or_forge_approval(self):
        key = self.new()
        for fields in ({"task": "comparison", "message": "private data"}, {"task": "custom"}):
            with self.assertRaisesRegex(ValueError, "invalid_evaluation_task"):
                self.call("preview", session=key, **fields)
        self.sender.assert_not_called()
        packet = self.call("preview", session=key, task="comparison")
        denied = self.call("deny", request=packet["request"])
        self.assertEqual(denied["remaining"], 16)
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.approve(packet)
        packet = self.call("preview", session=key, task="comparison")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.call("run", request=packet["request"], digest="0" * 64)
        self.profile = profiles.get("cpu-2")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.approve(packet)
        self.profile = profiles.get()
        self.ready.return_value["pid"] += 1
        with self.assertRaisesRegex(ValueError, "identity_changed"):
            self.approve(packet)
        self.ready.return_value["pid"] -= 1
        with patch("nexus.sessions.time.time", return_value=packet["expires"]), self.assertRaisesRegex(
                ValueError, "expired"):
            self.approve(packet)
        self.sender.assert_not_called()

    def test_approved_fixture_comparison_and_assessment(self):
        key = self.new()
        for task in ("comparison", "uncertainty", "proposal", "legacy"):
            packet = self.call("preview", session=key, task=task)
            request = sessions._fixture(packet["number"], reasoning.MAX_SECONDS)
            output = reasoning.investigate(request)
            if task != "legacy":
                self.assertNotIn(request["evidence"][0]["sha256"], packet["payload"])
                output.pop("schema")
                output["version"] = 2
                output["hypotheses"][0]["supporting"] = ["E1", "E2"]
                output["experiment"].pop("target")
                output["experiment"]["evidence"] = ["E1"]
            self.raw = completion(encode(output))
            result = self.approve(packet)
            self.assertEqual(result["status"], "completed")
            full = json.loads(result["text"])
            self.assertEqual(full["hypotheses"][0]["supporting"], request["evidence"])
            self.assertNotIn("execution_plan", full)
        item = self.call("assess", request=result["request"], usefulness="limited", unsupported_claims=1,
                         citations="correct")
        self.assertEqual(item["assessment"]["unsupported_claims"], 1)
        self.assertFalse((self.root / "nexus.sqlite3").exists())
        self.assertEqual(len(self.call("history", session=key)["records"]), 4)

    def test_basic_structured_and_evidence_trials(self):
        key = self.new()
        for task, answer in (("chat", "I can converse."), ("structured", '{"status":"ready"}'),
                             ("evidence", '{"evidence":"E1"}'), ("evidence", '{"evidence":"E2"}')):
            self.raw = completion(answer)
            packet = self.call("preview", session=key, task=task)
            result = self.approve(packet)
            self.assertEqual(result["text"], answer)
            if task == "evidence":
                self.assertEqual(result["metrics"]["selection_correct"], "E2" in answer)

    def test_capture_is_explicit_rejected_private_and_deletable(self):
        key = self.new()
        self.raw = completion('{"evidence":"E3"}')
        packet = self.call("preview", session=key, task="evidence", capture=True)
        result = self.approve(packet)
        self.assertEqual((result["status"], result["reason"]), ("rejected", "model_unknown_evidence"))
        self.assertIsNone(result["text"])
        capture = captures.read(self.root, result["capture_key"])
        self.assertEqual(capture["classification"], "rejected")
        self.assertIn("E3", capture["text"])
        captures.delete(self.root, result["capture_key"])
        self.assertEqual(captures.list_entries(self.root), [])
        self.assertNotIn("E3", encode(self.call("history", session=key)["records"]))

    def test_offline_negative_checks_exhaust_independent_budget(self):
        key = self.new()
        for i in range(16):
            packet = self.call("preview", session=key, task=("context_limit", "invalid_reference")[i % 2])
            self.assertEqual(packet["destination"], "local-validator")
            self.assertEqual(self.approve(packet)["transport_state"], "local_check")
        with self.assertRaisesRegex(ValueError, "budget_exhausted"):
            self.call("preview", session=key, task="comparison")
        next_key = self.new()
        self.assertNotEqual(key, next_key)
        self.sender.assert_not_called()
        self.ready.assert_not_called()

    def test_cancellation_and_coordinator_death_after_disclosure(self):
        key = self.new()

        def interrupt(body, deadline, current, gate, uid, pid):
            with gate():
                pass
            self.call("cancel", request=packet["request"])
            self.assertFalse(current())
            return self.raw

        packet = self.call("preview", session=key, task="cancellation")
        self.sender.side_effect = interrupt
        result = self.approve(packet)
        self.assertEqual((result["reason"], result["transport_state"]), ("operator_cancelled", "outcome_uncertain"))
        self.assertIsNone(result["text"])
        self.sender.side_effect = InjectedCrash
        packet = self.call("preview", session=key, task="chat")
        with self.assertRaises(InjectedCrash):
            self.approve(packet)
        self.assertEqual(self.call("recover")["interrupted"], 1)
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.approve(packet)
        previous = self.call("history", session=key)["records"][-1]
        self.assertEqual(previous["transport_state"], "outcome_uncertain")
        self.assertEqual(previous["reason"], "restart_fenced")
        self.assertEqual(previous["remaining"], 14)

    def test_no_custom_tools_state_paths_or_approved_budget_override(self):
        key = self.new()
        with self.assertRaisesRegex(ValueError, "invalid_session_fields"):
            self.call("preview", session=key, task="comparison", works=[1, 2])
        with self.assertRaisesRegex(ValueError, "invalid_session_fields"):
            self.call("preview", session=key, task="comparison", tools=["shell"])
        packet = self.call("preview", session=key, task="comparison")
        with self.assertRaisesRegex(ValueError, "invalid_session_fields"):
            self.approve(packet, max_tokens=500000)
        with self.assertRaisesRegex(ValueError, "session_disclosure_changed"):
            self.approve(packet, message="override")
        self.sender.assert_not_called()

    def test_cancel_signal_and_transport_timeout_are_distinct(self):
        key = self.new()

        def cancel(body, deadline, current, gate, uid, pid):
            with gate():
                pass
            self.stopped = True
            self.assertFalse(current())
            return self.raw

        self.sender.side_effect = cancel
        packet = self.call("preview", session=key, task="cancellation")
        result = self.approve(packet)
        self.assertEqual(result["reason"], "operator_cancelled")
        self.assertIsNone(result["text"])
        self.stopped = False
        self.sender.side_effect = ValueError("model_timeout")
        packet = self.call("preview", session=key, task="comparison")
        result = self.approve(packet)
        self.assertEqual(result["reason"], "model_timeout")
        self.assertEqual(result["transport_state"], "outcome_uncertain")
        self.assertEqual(result["remaining"], 14)
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.approve(packet)

    def test_same_pid_replacement_cannot_use_previous_unit_approval(self):
        key = self.new()
        packet = self.call("preview", session=key, task="comparison")
        self.assertEqual(packet["unit_id"], "a" * 32)
        self.ready.return_value["unit_id"] = "b" * 32
        with self.assertRaisesRegex(ValueError, "service_identity_changed"):
            self.approve(packet)
        self.assertEqual(self.call("history", session=key)["sessions"][0]["remaining"], 16)
        for invalid in (None, "0" * 32, "malformed"):
            self.ready.return_value["unit_id"] = invalid
            with self.assertRaisesRegex(ValueError, "service_identity_unavailable"):
                self.call("preview", session=key, task="comparison")
        self.sender.assert_not_called()
