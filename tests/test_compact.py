"""Public HERO-CAD replay, with simulated chat completions only."""

from contextlib import nullcontext
from copy import deepcopy
import json
import os
from pathlib import Path
import socket
import time
import unittest
from unittest.mock import patch

from nexus import compact, demo_disclosure, model_adapter, reasoning
from nexus.storage import digest, encode


class CompactTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "examples/nx-008/engineering-handoff.json"
        packet = json.loads(path.read_text())
        del packet["followup_observations"]
        self.request = reasoning.make_input(demo_disclosure.OBJECTIVE, 3, packet, seconds=120)
        self.output = {"version": 2, "invocation": 3, "hypotheses": [{
            "explanation": "The changed control may report a different volume.",
            "supporting": ["E1", "E2"], "contradictory": [],
            "uncertainty": "Process exits cannot isolate the cause.",
            "verification": "Measure baseline geometry independently."}],
            "experiment": {"profile": reasoning.PROFILE, "evidence": ["E1"],
                           "purpose": "Cross-check the baseline.", "value": "Establish a reference."}}

    def raw(self, *, content=None, finish="stop", **extra):
        if content is None:
            content = encode(self.output)
        return encode({"choices": [{"finish_reason": finish, "message": {
            "role": "assistant", "content": content}}], **extra}).encode()

    def test_schema_grammar_is_bound_to_local_roles_and_invocation(self):
        envelope = json.loads(compact.prepare(self.request))
        self.assertEqual(envelope["response_format"]["type"], "json_schema")
        schema = envelope["response_format"]["json_schema"]["schema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["invocation"], {"const": 3})
        self.assertEqual(schema["properties"]["hypotheses"]["items"]["properties"]
                         ["supporting"]["items"]["enum"], ["E1", "E2"])
        self.assertNotIn("tools", envelope)
        view = json.loads(envelope["messages"][1]["content"])
        self.assertEqual(view["objective"], self.request["objective"])
        self.assertEqual(view["observations"]["E1"]["exit"], 0)
        self.assertEqual(view["observations"]["E2"]["exit"], 1)
        self.assertTrue(view["observations"]["E2"]["limitations"])
        self.assertNotIn("sha256", encode(view))
        self.assertLess(len(encode(view)), len(encode(self.request)) // 2)
        self.request["handoff"]["investigations"][1]["manifest_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "outside_demo_disclosure_scope"):
            compact.prepare(self.request)

    def test_excessive_or_template_like_observation_refused_before_disclosure(self):
        for limitation in ("x" * 4096, "<|im_end|>"):
            self.request["handoff"]["observations"][0]["limitations"] = [limitation]
            with self.assertRaisesRegex(ValueError, "model_input_too_large"):
                compact.prepare(self.request)

    def test_canonical_resolution_keeps_input_intact_and_never_grants(self):
        before = digest(self.request)
        result, metrics = compact.parse(self.request, self.raw())
        self.assertEqual(result["version"], 1)
        self.assertEqual(result["hypotheses"][0]["supporting"], self.request["evidence"])
        self.assertEqual(result["experiment"]["target"], self.request["investigation"])
        self.assertEqual(result["experiment"]["evidence"], self.request["evidence"][:1])
        self.assertNotIn("approval", result)
        self.assertEqual(metrics["finish_reason"], "stop")
        self.assertEqual(metrics["response_bytes"], len(self.raw()))
        result["hypotheses"][0]["supporting"][0]["work"] = 99
        self.assertEqual(digest(self.request), before)
        self.request["handoff"]["observations"].reverse()
        self.request["evidence"].reverse()
        self.assertEqual(compact.references(self.request)["E1"], self.request["evidence"][1])

    def test_fixed_diagnostics_for_invalid_fields_and_escalation(self):
        for field, value, code in (
                ("version", True, "model_invalid_schema"), ("invocation", 2, "model_invalid_invocation"),
                ("invocation", 3.0, "model_invalid_invocation"), ("hypotheses", {}, "model_incorrect_type"),
                ("hypotheses", self.output["hypotheses"] * 4, "model_hypothesis_limit"),
                ("approval", True, "model_unsupported_execution"),
                ("extra", "/private/path", "model_unexpected_content")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                compact.parse(self.request, self.raw(content=encode({**self.output, field: value})))
        for field, value, code in (
                ("supporting", ["E3"], "model_unknown_evidence"),
                ("supporting", ["E1", "E1"], "model_ambiguous_evidence"),
                ("supporting", [], "model_missing_evidence"),
                ("contradictory", ["E1"], "model_ambiguous_evidence"),
                ("supporting", self.request["evidence"], "model_incorrect_type"),
                ("uncertainty", False, "model_incorrect_type"), ("explanation", " ", "model_invalid_text")):
            output = deepcopy(self.output)
            output["hypotheses"][0][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                compact.parse(self.request, self.raw(content=encode(output)))
        for field, value, code in (
                ("profile", "launch-shell", "model_invalid_profile"), ("target", 2, "model_unexpected_content"),
                ("evidence", ["E2"], "model_missing_evidence"), ("command", "launch", "model_unsupported_execution")):
            result = deepcopy(self.output)
            result["experiment"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                compact.parse(self.request, self.raw(content=encode(result)))

    def test_envelope_diagnostics_exclude_provider_text(self):
        for raw, code in (
                (b"\xff", "model_invalid_utf8"), (b"private", "model_invalid_json"),
                (self.raw(content="{"), "model_invalid_json"), (self.raw(content="{}"), "model_missing_field"),
                (self.raw(content='{"version":2,"version":1}'), "model_duplicate_field"),
                (self.raw(content="a" * 8193), "model_output_too_large"),
                (self.raw(finish="length"), "model_truncated"),
                (self.raw(finish="tool_calls"), "model_unsupported_execution"),
                (self.raw(usage={"prompt_tokens": 3073}), "model_context_exhausted"),
                (b"x" * 32769, "model_response_too_large")):
            metrics = model_adapter.measurements(120)
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                compact.parse(self.request, raw, metrics)
            self.assertIn(code, compact.FAILURES)
            self.assertNotIn("private", encode(metrics))

    def test_checked_pid_required_before_sending_any_bytes(self):
        left, right = socket.socketpair()
        with left, right, patch.object(socket.socket, "connect"), patch.object(socket, "socket", return_value=left), \
                patch.object(model_adapter, "_peer_uid", return_value=os.getuid()):
            with self.assertRaisesRegex(ValueError, "model_peer_mismatch"):
                model_adapter.exchange(compact.prepare(self.request), time.monotonic() + 1, lambda: True,
                                       nullcontext, os.getuid(), approved_pid=os.getpid() + 1)
            self.assertEqual(right.recv(1), b"")
