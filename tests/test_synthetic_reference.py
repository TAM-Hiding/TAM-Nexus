"""Check the authored synthetic oracles independently of the desktop display."""

import json
import subprocess
import unittest
from xml.etree import ElementTree

from nexus import archive_reader as reader


def page_words():
    raw = subprocess.run(
        ["/usr/bin/pdftotext", "-bbox", "-", "-"], input=reader.snapshot(),
        capture_output=True, check=True, timeout=5,
    ).stdout
    return [
        [(word.text, *(float(word.get(k)) for k in ("xMin", "yMin", "xMax", "yMax")))
         for word in page.findall("{*}word")]
        for page in ElementTree.fromstring(raw).iterfind(".//{*}page")
    ]


class SyntheticReferenceTests(unittest.TestCase):
    def test_original_physical_pages_and_all_cell_boxes(self):
        pages = page_words()
        # Measure the footer, not the front matter's table of contents.
        labels = {i: [word for word, x, y, _, _ in words if x > 500 and y > 730]
                  for i, words in enumerate(pages, 1)}
        self.assertEqual(labels, {1: ["i"], 2: ["ii"], 3: ["K-7"], 4: ["R-2"]})
        self.assertEqual(labels, {p: [label] for p, label in reader.PRINTED.items()})
        folder = reader.NOTES / "_archive_data/documents/orbit"
        layouts = json.loads((folder / "table_layout.json").read_bytes())["layouts"]
        for layout in layouts:
            words = pages[layout["page_number"] - 1]
            self.assertIn(layout["footnotes"][0], " ".join(w[0] for w in words))
            for cell in layout["cells"]:
                left, top, right, bottom = cell["bbox"]
                actual = [w for w, x, y, u, v in words
                          if left <= x <= u <= right and top <= y <= v <= bottom]
                expected = layout["grid"][cell["row_index"]][cell["column_index"]]
                self.assertEqual(actual, expected.split())

    def test_negative_control_is_a_real_conflicting_hit_only_in_separate_test_scope(self):
        # Exercise the reader directly. The operator host never admits bypass.
        index = reader.index_class()(reader.NOTES, "controls")

        def call(op, **fields):
            return index.request(dict(version=1, scope="controls", op=op, **fields))["results"]

        index.approve_document("orbit")
        self.assertFalse(call("search", query="CANARY-DO-NOT-DISCLOSE"))
        index.approve_document("bypass")
        self.assertEqual({h["doc_id"] for h in call("search", query="10-32")}, {"orbit", "bypass"})
        marker, = call("search", query="CANARY-DO-NOT-DISCLOSE")
        self.assertEqual(marker["doc_id"], "bypass")
        for doc, expected in (("orbit", "2.500"), ("bypass", "9.900")):
            hit, = call("table", doc_id=doc, layout_id="stops", row=2, column=2)
            self.assertEqual(hit["cell"]["row_label"], "10-32")
            self.assertEqual(hit["cell"]["value"], expected)
        index.revoke("bypass")
        self.assertFalse(call("resolve", ref=marker["ref"]))
        self.assertFalse(call("table", doc_id="bypass", layout_id="stops", row=2, column=2))
