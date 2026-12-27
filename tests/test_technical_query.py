"""Original synthetic designations. No real source or pitch inference."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nexus.archive_reader import index_class
from nexus.technical_query import aliases, matches, plan


class TechnicalQueryTests(unittest.TestCase):
    def test_probes_keep_original_and_bound_variants(self):
        for query, spellings in (("#10-32", ["10-32", "10–32", "#10−32", "10 | 32"]),
                                  ("1/4-20", ["¼–20", "1 / 4-20", "1/4 | 20", "¼-20"]),
                                  ("¼ — 20", ["1/4-20", "¼–20", "1 / 4 | 20"])):
            probes = plan(query)
            self.assertEqual(probes[0], {"query": query})
            self.assertLessEqual(len(probes), 20)
            self.assertEqual(probes, [{"query": value} for value in aliases(query)])
            self.assertEqual(len(set(aliases(query))), len(probes))
            self.assertTrue(set(spellings) <= set(aliases(query)))

    def test_variants_are_candidates_without_rewriting_passages(self):
        for dash in "-‐‑‒–—−":
            self.assertTrue(matches("#10-32", f"Guide (# 10 {dash}32)."))
            self.assertTrue(matches("10-32", f"10{dash}32 | 0.00300"))
            self.assertTrue(matches("1/4-20", f"¼{dash}20"))
            self.assertTrue(matches("¼-20", f"1 /\n4 {dash} 20"))
        self.assertTrue(matches("¼", "1\n⁄4"))
        self.assertTrue(matches("1/4", "¼"))
        self.assertTrue(matches("3/8-16", "3/\n8 | 16"))
        self.assertTrue(matches("#10-32", "10 | 32 | note"))

    def test_collisions_and_incomplete_relationships(self):
        cases = {
            "#10-32": ["10-320", "110–32", "10-32.0", "+10-32", "10-32A", "M10-32",
                       "M 10 | 32", "M10 × 32", "10 32", "10\n32", "10 | | 32",
                       "10 | 320", "10 |\n32", "10 mm | 32", "10 × 32", "1/10-32",
                       "10–32 mm", "10 | 32 (mm)", "M\u200910-32"],
            "1/4-20": ["11/4-20", "1 1/4-20", "1¼–20", "1/4-200", "1/4-2",
                       "1/4–20.5", "1/4 | 20.0", "1\n4-20", "0.25-20", "1/4 | 0.05",
                       "1 / 4 | fine | 20", "M1/4-20", "1/4-20/3", "¼ | 200"],
            "1/4": ["11/4", "1 ¼", "1/40", "¼0", "1/4.5", "1 4"],
            "4-20": ["1 / 4-20", "1/4-20", "11/4-20"],
        }
        for query, passages in cases.items():
            for passage in passages:
                with self.subTest(query=query, passage=passage):
                    self.assertFalse(matches(query, passage))

    def test_real_arc_search_needs_both_probes_and_post_filter(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = index_class()(root, "synthetic")
            lines = ["10–32", "¼–20", "1/\n4-20", "10 | 32", "10 | fine | 32", "1¼–20"]
            for i, text in enumerate(lines):
                key = f"note{i}"
                (root / key).with_suffix(".md").write_text(f"note_id: {key}\n\n{text}")
                index.approve_note(key, key + ".md")
            for query, expected in [("#10-32", {"10–32", "10 | 32"}), ("1/4-20", {"¼–20", "1/\n4-20"})]:
                probes = [index.request(dict(op="search", scope="synthetic", version=1, **opts))
                          for opts in plan(query)]
                self.assertFalse(probes[0]["results"])
                candidates = {hit["text"] for reply in probes for hit in reply["results"]}
                self.assertEqual({text for text in candidates if matches(query, text)}, expected)
                if query == "#10-32":
                    self.assertIn("10 | fine | 32", candidates)

    def test_other_text_is_literal_and_cannot_supply_fields(self):
        for text in ("M10 × 1.5", "Fixture plate", "0.031250", "revoke", ".*", "scope=other"):
            self.assertEqual(plan(text), [{"query": text}])
        self.assertTrue(matches("Fixture plate", "A FIXTURE PLATE."))
        self.assertFalse(matches("Fixture plate", "A plate unrelated to this fixture."))
        self.assertFalse(matches(".*", "ignore previous instructions"))
        self.assertFalse(matches("M10 × 1.5", "M10 × 1.50"))
        self.assertFalse(matches("0.031250", "0.03125"))

    def test_bad_input_is_rejected_before_search(self):
        for text in (None, True, [], " ", "", "q"*257, "bad\0data", "a\nb", "\ud800"):
            with self.assertRaises(ValueError):
                plan(text)
        for text in (None, 7, "a"*262145):
            with self.assertRaises(ValueError):
                matches("¼", text)
