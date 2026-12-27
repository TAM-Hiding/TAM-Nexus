"""A single volatile ARC-001 consumer. No request can select a source path."""
from copy import deepcopy
import re

from . import archive_reader as reader, technical_query
from .archive_reader import require
from .storage import encode

SCOPE = "orbit_lab"
MAX_HITS = 8
MAX_CALLS = 2048
MAX_BYTES = 4 * 1024**2
MAX_RESULT = 16384
COMMON = set("ref doc_id source category title edition author fingerprint content_type sections "
             "text entry_index page_start page_end layout_id neighbors warnings score".split())
OPTIONAL = {"section_printed_page", "estimated_printed_page", "figure_ids", "figure_labels", "cell"}
CELL = set("row column value heading row_label units caption footnotes bbox source_cell_bbox "
           "table_bbox recovery_status".split())


def _validate(item):
    require(type(item) is dict and COMMON <= item.keys() <= COMMON | OPTIONAL
            and type(item["ref"]) is str
            and re.fullmatch(reader.PREFIX + r"[0-9]{1,2}(?::[1-9][0-9]{0,2}:[1-9][0-9]{0,2})?", item["ref"])
            and item["doc_id"] == "orbit" and item["fingerprint"] == reader.PDF_HASH
            and item["source"] == "pdf" and item["category"] == "reference"
            and all(type(item[k]) is str for k in ("text", "edition", "title", "author", "content_type"))
            and (item["score"] is None or type(item["score"]) is int)
            and (item["entry_index"] is None or type(item["entry_index"]) is int)
            and type(item["page_start"]) is int and type(item["page_end"]) is int
            and item["page_start"] in reader.PRINTED and item["page_start"] == item["page_end"]
            and item["layout_id"] in (None, "stops", "groups")
            and all(type(item[k]) is list and all(type(v) is str for v in item[k])
                    for k in ("neighbors", "warnings", "sections")), "invalid_archive_result")
    if "cell" in item:
        cell = item["cell"]
        require(type(cell) is dict and cell.keys() == CELL
                and type(cell["row"]) is int and type(cell["column"]) is int
                and item["ref"].endswith(f':{cell["row"]}:{cell["column"]}')
                and type(cell["value"]) is str and type(cell["footnotes"]) is list
                and all(type(v) is str for v in cell["footnotes"])
                and all(cell[k] is None or type(cell[k]) is str
                        for k in ("heading", "row_label", "units", "caption", "recovery_status")),
                "invalid_archive_cell")


class Scope:
    def __init__(self):
        self.index = reader.index_class()(reader.NOTES, SCOPE)
        self.calls = self.bytes = 0
        self.clear()

    def clear(self):
        self.items = {}
        self.query = None
        self.truncated = False

    def revoke(self):
        self.clear()
        self.index.revoke("orbit")

    def _request(self, op, **fields):
        require(self.calls < MAX_CALLS and self.bytes + MAX_RESULT <= MAX_BYTES, "archive_budget_exhausted")
        self.calls += 1
        reply = self.index.request(dict(op=op, scope=SCOPE, version=1, max_bytes=MAX_RESULT, **fields))
        keys = {"scope", "version", "results", "truncated", "untrusted", "model_disclosure"}
        if op == "status":
            keys.add("status")
        require(type(reply) is dict and reply.keys() == keys
                and type(reply["version"]) is int and reply["version"] == 1 and reply["scope"] == SCOPE
                and reply["untrusted"] is True and reply["model_disclosure"] is False
                and type(reply["truncated"]) is bool and type(reply["results"]) is list
                and len(reply["results"]) <= MAX_HITS, "invalid_archive_envelope")
        try:
            size = len(encode(reply["results"]))
        except (TypeError, RecursionError, ValueError):
            raise ValueError("invalid_archive_result") from None
        require(size <= MAX_RESULT, "archive_response_too_large")
        self.bytes += size
        for item in reply["results"]:
            _validate(item)
            require((item["score"] is not None) == (op == "search"), "invalid_archive_score")
        if reply["truncated"]:
            self.truncated = True
            require(op in ("search", "expand"), "incomplete_archive_citation")
        return reply["status"] if op == "status" else reply["results"]

    def active(self):
        status = self._request("status")
        return (type(status) is dict and type(status.get("documents")) is int
                and status["documents"] == 1 and status.get("categories") == ["reference"]
                and status.get("units") == 20)

    def _one(self, op, **fields):
        rows = self._request(op, **fields)
        require(len(rows) == 1, "missing_archive_citation")
        return rows[0]

    def _resolve(self, candidate):
        ref = candidate["ref"]
        item = self._one("resolve", ref=ref)
        require(item == dict(candidate, score=None), "archive_citation_changed")
        source = self._one("source", ref=ref)
        require(source == {k: v for k, v in dict(item, text="").items() if k != "cell"},
                "archive_provenance_changed")
        nearby = self._request("expand", ref=ref, radius=1) if item["neighbors"] else []
        require(all(n["ref"] in item["neighbors"] for n in nearby), "archive_neighbor_changed")
        if [n["ref"] for n in nearby] != item["neighbors"]:
            self.truncated = True
        # On the reviewed stop table the exercise follows the row footnote.
        # Follow only that forward link, without disclosing the previous page.
        if ref == reader.PREFIX + "9" and nearby and nearby[-1]["ref"] == reader.PREFIX + "10":
            follow = self._request("expand", ref=nearby[-1]["ref"], radius=1)
            require(all(n["ref"] in nearby[-1]["neighbors"] for n in follow), "archive_neighbor_changed")
            if [n["ref"] for n in follow] != nearby[-1]["neighbors"]:
                self.truncated = True
            nearby.extend(n for n in follow if n["ref"] == reader.PREFIX + "11")
        return dict(item, printed=reader.PRINTED[item["page_start"]],
                    context=[n["text"] for n in nearby],
                    context_refs=[{"ref": n["ref"], "page": n["page_start"],
                                   "warnings": n["warnings"]} for n in nearby])

    def search(self, query):
        self.clear()
        probes = technical_query.plan(query)
        require(1 <= len(probes) <= 20, "archive_probe_limit")
        hits, counts = {}, []
        for options in probes:
            rows = self._request("search", documents=["orbit"], limit=MAX_HITS, **options)
            counts.append(len(rows))
            self.truncated |= len(rows) == MAX_HITS  # Top-K may have excluded additional matches.
            for row in rows:
                if technical_query.matches(query, row["text"]):
                    hits.setdefault(row["ref"], row)
        self.truncated |= len(hits) > MAX_HITS
        selected = sorted(hits.values(), key=lambda h: (h["entry_index"] is None, -h["score"]))
        items = [self._resolve(hit) for hit in selected[:MAX_HITS]]
        self.query = query
        self.items = {item["ref"]: item for item in items}
        return dict(query=query, aliases=[p["query"] for p in probes], counts=counts,
                    items=deepcopy(items), truncated=self.truncated)

    @property
    def candidates(self):
        return [item for item in self.items.values() if "cell" not in item]

    def resolve(self, ref):
        require(type(ref) is str and ref in self.items, "unknown_archive_reference")
        cached = self.items[ref]
        raw = {k: v for k, v in cached.items() if k in COMMON | OPTIONAL}
        if "cell" in raw:
            raw.pop("estimated_printed_page", None)
        item = self._resolve(raw)
        if "cell" in item:
            # Standalone ARC grid cells have no neighbors. Keep the actual
            # structural parent and its labeled context alongside the cell.
            parent = self.resolve(cached["parent_ref"])
            item = self._attach(item, parent)
        require(item == cached, "archive_citation_changed")
        return item

    @staticmethod
    def _attach(item, parent):
        require(item["layout_id"] == parent["layout_id"] and item["page_start"] == parent["page_start"],
                "archive_layout_changed")
        return dict(item, parent_ref=parent["ref"], table_text=parent["text"],
                    context=parent["context"], context_refs=parent["context_refs"],
                    estimated_printed_page=parent.get("estimated_printed_page"))

    def cell(self, ref, row, column):
        require(all(type(n) is int and 1 <= n <= 999 for n in (row, column)), "invalid_cell_coordinates")
        item = self.resolve(ref)
        require(item["layout_id"] and "cell" not in item, "select_archive_table")
        # An ARC grid has no edges. Prefer its exact structural twin for
        # the same table and physical page, never a similar-looking row.
        if item["entry_index"] is None:
            parents = [hit for hit in self.candidates if hit["entry_index"] is not None
                       and hit["layout_id"] == item["layout_id"] and hit["text"] == item["text"]
                       and hit["page_start"] == item["page_start"]]
            if len(parents) == 1:
                item = self.resolve(parents[0]["ref"])
        raw = self._one("table", doc_id="orbit", layout_id=item["layout_id"], row=row, column=column)
        require(raw.get("cell", {}).get("row") == row and raw["cell"]["column"] == column,
                "archive_cell_changed")
        cell = self._attach(self._resolve(raw), item)
        self.items[cell["ref"]] = cell
        return deepcopy(cell)
