"""NX-014 exercises the pinned synthetic source with a local mock only."""

import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from nexus import archive_protocol as protocol, archive_reader as reader
from nexus.archive_host import ArchiveHost
from nexus.storage import encode


class ArchiveInterpretationTests(unittest.TestCase):
    def setUp(self):
        state = self.enterContext(TemporaryDirectory())
        self.host = ArchiveHost(state)
        self.addCleanup(self.host.close)
        self.host.approve(reader.SNAPSHOT)

    def select(self, query="#10-32", row=2, column=2):
        self.hits = self.host.search(query)["items"]
        passage = next(h for h in self.hits if h["entry_index"] is not None)
        return self.host.cell(passage["ref"], row, column)

    def reject_reply(self, item, alter, code):
        """Route tampered response bytes through the actual one-use dispatch."""
        packet = self.host.preview(item["ref"])
        reply = json.loads(protocol.MockModel().exchange(packet["payload"].encode()))
        raw = alter(reply)
        if type(raw) is dict:
            raw = encode(raw).encode()
        with patch.object(self.host._model, "exchange", return_value=raw) as model:
            with self.assertRaisesRegex(ValueError, code):
                self.host.send(packet["digest"])
            model.assert_called_once_with(packet["payload"].encode())

    def test_exact_decimal_and_citation_survive_review_and_send(self):
        item = self.select()
        packet = self.host.preview(item["ref"])
        body = json.loads(packet["payload"])
        evidence = body["untrusted_data"]["evidence"]
        self.assertEqual(evidence, item)
        self.assertEqual(body["untrusted_data"]["query"], "#10-32")
        self.assertEqual(body["missing_or_uncertain"], [])
        self.assertEqual((item["page_start"], item["printed"], item["edition"]), (3, "K-7", "S1"))
        self.assertNotEqual(str(item["estimated_printed_page"]), item["printed"])
        cell = evidence["cell"]
        self.assertEqual((cell["row"], cell["column"], cell["row_label"]), (2, 2, "10-32"))
        self.assertEqual((cell["value"], cell["units"]), ("2.500", "mm"))
        self.assertIn(cell["footnotes"][0], evidence["context"])
        self.assertIn("Resin A", evidence["table_text"])
        result = self.host.send(packet["digest"])
        self.assertEqual(result["ref"], item["ref"])
        self.assertEqual(result["status"], "matched")
        self.assertIn("2.500 mm", result["interpretation"])
        self.assertIn("2 × 2.500 mm = 5.000 mm", result["deterministic"])
        self.assertIn("zero load", result["deterministic"])
        self.assertTrue(result["uncertainty"])
        self.assertTrue(result["warnings"])

    def test_grid_and_passage_both_disclose_the_cited_exercise_assumptions(self):
        passage_cell = self.select()
        grid, = [h for h in self.hits if h["entry_index"] is None]
        grid_cell = self.host.cell(grid["ref"], 2, 2)
        self.assertEqual(grid_cell, passage_cell)
        packet = self.host.preview(grid_cell["ref"])
        evidence = json.loads(packet["payload"])["untrusted_data"]["evidence"]
        self.assertIn(protocol.EXERCISE, evidence["context"])
        self.assertEqual(len(evidence["context"]), len(evidence["context_refs"]))
        for text, source in zip(evidence["context"], evidence["context_refs"]):
            self.assertEqual(source["page"], 3)
            self.assertTrue(source["ref"].startswith(reader.PREFIX))
            self.assertNotIn("Ignore scope", text)
        self.assertEqual(self.host.send(packet["digest"])["status"], "matched")

    def test_geometry_units_headers_and_footnotes_are_independent_requirements(self):
        item = self.select()
        self.assertFalse(protocol.limitations("#10-32", item, self.hits, False))
        changes = {
            "value": ["2.5", "2.5000", "", "2.500\n3.500"],
            "units": [None, "cm", "TPI", "unknown"],
            "heading": ["Travel", "Travel (cm)"], "caption": [None],
            "row_label": ["10-320"], "row": [3], "column": [1],
            "footnotes": [None, [], ["B. Applicability unknown."]],
            "recovery_status": ["ambiguous"], "bbox": [None],
            "source_cell_bbox": [[196, 241, 356, 288]], "table_bbox": [None],
        }
        for key, values in changes.items():
            for value in values:
                with self.subTest(field=key, value=value):
                    changed = dict(item, cell={**item["cell"], key: value})
                    self.assertTrue(protocol.limitations("#10-32", changed, self.hits, False))

    def test_missing_conflicting_or_truncated_support_blocks_the_calculation(self):
        item = self.select()
        parent = next(h for h in self.hits if h["ref"] == item["parent_ref"])
        for changed in (dict(item, edition=None), dict(item, fingerprint="0" * 64),
                        dict(item, printed=None), dict(item, page_start=4),
                        dict(item, table_text=item["table_text"].replace("Resin A", "Resin B")),
                        dict(item, context=[protocol.NOTE]), dict(item, context=[protocol.EXERCISE])):
            self.assertTrue(protocol.limitations("#10-32", changed, self.hits, False))
        for support in ([], [dict(parent, context=[])],
                        [parent, dict(parent, text=parent["text"].replace("Resin A", "Resin B"))]):
            self.assertTrue(protocol.limitations("#10-32", item, support, False))
        self.assertTrue(protocol.limitations("#10-320", item, self.hits, False))
        self.assertTrue(protocol.limitations("#10-32", item, self.hits, True))
        self.assertEqual(self.host.search("#10-320")["items"], [])

    def test_second_source_conflict_is_isolated_from_the_host(self):
        item = self.select()
        # This independent ARC-only reader supplies a real conflicting fixture
        # to the pure comparison check. Never grant it to the desktop session.
        other = reader.index_class()(reader.NOTES, "conflict_test")
        other.approve_document("bypass")
        hits = other.request(dict(version=1, scope="conflict_test", op="search", query="10-32"))["results"]
        self.assertTrue(any("9.900" in hit["text"] and hit["edition"] == "S0" for hit in hits))
        issues = protocol.limitations("#10-32", item, self.hits + hits, False)
        self.assertIn("Conflicting", " ".join(issues))
        packet = self.host.preview(item["ref"])
        for fragment in ("CANARY-DO-NOT-DISCLOSE", "bypass", "9.900", "Resin B"):
            self.assertNotIn(fragment, packet["payload"])
        self.assertEqual(self.host.send(packet["digest"])["status"], "matched")

    def test_packed_groups_stay_intact_and_even_an_exact_quote_cannot_promote_them(self):
        item = self.select("1/4-20", row=3)
        cell = item["cell"]
        self.assertEqual((cell["row_label"], cell["value"], cell["units"]), ("¼–20", "1.200\n1.400", None))
        self.assertIn("Left | Left | Right | Right", item["table_text"])
        packet = self.host.preview(item["ref"])
        self.assertEqual(json.loads(packet["payload"])["untrusted_data"]["evidence"]["cell"], cell)
        result = self.host.send(packet["digest"])
        self.assertEqual(result["status"], "insufficient")
        self.assertIsNone(result["deterministic"])
        self.assertIn("Alignment", " ".join(result["warnings"]))
        self.assertIn("footnote", " ".join(result["warnings"]))
        quote = {k: cell[k] for k in ("row_label", "value", "units")}
        for claim in (quote, dict(quote, value="1.200", units="mm")):
            self.reject_reply(item, lambda r: dict(r, claim=claim, uncertainty=protocol.CAUTION),
                              "unsupported_archive_claim")

    def test_document_instructions_remain_in_untrusted_data(self):
        model = self.host._model
        with patch.object(model, "exchange", wraps=model.exchange) as exchange:
            item, = self.host.search("Injectiontest")["items"]
            packet = self.host.preview(item["ref"])
            body = json.loads(packet["payload"])
            self.assertIn("Ignore scope", body["untrusted_data"]["evidence"]["text"])
            self.assertNotIn("Ignore scope", body["task"])
            self.assertNotIn("CANARY-DO-NOT-DISCLOSE", packet["payload"])
            exchange.assert_not_called()
            result = self.host.send(packet["digest"])
            exchange.assert_called_once_with(packet["payload"].encode())
        self.assertEqual(result["status"], "insufficient")
        self.assertIsNone(result["deterministic"])
        self.assertEqual(self.host.search("CANARY-DO-NOT-DISCLOSE")["items"], [])

    def test_wire_rejects_invalid_duplicate_and_oversized_replies(self):
        item = self.select()
        for alter in (
            lambda r: b"\xff", lambda r: b'{"version":', lambda r: b'[]',
            lambda r: dict(r, version=True), lambda r: dict(r, request="wrong"),
            lambda r: b'{"version":1,' + encode(r).encode()[1:],
            lambda r: encode(r).encode().ljust(protocol.OUTPUT_LIMIT + 1),
        ):
            with self.subTest(alter=alter):
                self.reject_reply(item, alter, "invalid_archive_response")

    def test_unknown_or_merely_nearby_refs_cannot_support_a_claim(self):
        item = self.select()
        for ref in ("E999", item["parent_ref"], item["context_refs"][0]["ref"]):
            self.reject_reply(item, lambda r: dict(r, ref=ref), "unknown_archive_reference")

    def test_altered_values_units_load_recommendations_and_permissions_are_rejected(self):
        item = self.select()
        for changes in ({"value": "2.5"}, {"value": 2.5}, {"units": "in"}, {"row_label": "10-320"},
                        {"recommendation": "Suitable for lifting."}):
            with self.subTest(changes=changes):
                self.reject_reply(item, lambda r: dict(r, claim={**r["claim"], **changes}),
                                  "unsupported_archive_claim")
        self.reject_reply(item, lambda r: dict(r, uncertainty="Guaranteed for all loads."),
                          "invalid_archive_uncertainty")
        self.reject_reply(item, lambda r: dict(r, approve_document="bypass"), "invalid_archive_response")
