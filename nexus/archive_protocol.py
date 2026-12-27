"""Closed synthetic interpretation and an independent two-stroke calculation."""
from decimal import Decimal, localcontext
import json
import secrets

from . import reasoning
from .archive_reader import PDF_HASH, PREFIX, require
from .storage import encode
from .technical_query import matches

INPUT_LIMIT = 6144
OUTPUT_LIMIT = 1024
TASK = ("Identify the quoted travel of one Orbit stop for the requested code. "
        "If the evidence is incomplete or ambiguous, abstain. No recommendations.")
CAUTION = "Synthetic source only. Check the original and the zero-load assumptions."
UNKNOWN = "Insufficient evidence for a unique, applicable travel."
NOTE = "A. Row 2 only. Add two independent axial increments in Resin A at zero load."
EXERCISE = ("How far does the carriage move after two full strokes in the same direction? "
            "The carriage starts at zero. There is no slip or reversal.")
GRID = "Code | Travel (mm) | Material\n10-32 | 2.500 | Resin A"


def limitations(query, item, candidates, truncated):
    """Only the original, reviewed synthetic row has a known interpretation.

    ARC positional headers, estimated page labels and numbers quoted by a model
    are never by themselves enough to authorize arithmetic.
    """
    issues = []
    if truncated:
        issues.append("Retrieval was truncated. Missing context may change the result.")
    identity = (item["doc_id"], item["edition"], item["fingerprint"])
    if any((hit["doc_id"], hit["edition"], hit["fingerprint"]) != identity or
           (hit.get("layout_id") == "stops" and hit["text"] != GRID) for hit in candidates):
        issues.append("Conflicting source, edition or reading. Resolve against the originals.")
    if item.get("layout_id") == "groups":
        issues.append("Repeated column families and packed subrows. Alignment, units, material "
                      "and footnote applicability are unknown.")
    cell = item.get("cell")
    if not cell:
        issues.append("No single cell selected.")
    elif not (identity == ("orbit", "S1", PDF_HASH) and item["ref"] == PREFIX + "18:2:2"
              and item["page_start"] == item["page_end"] == 3 and item["printed"] == "K-7"
              and item["layout_id"] == "stops" and cell["caption"] == "Table K. Stop travel"
              and cell["row"] == cell["column"] == 2 and cell["heading"] == "Travel (mm)"
              and cell["units"] == "mm" and cell["row_label"] == "10-32"
              and matches(query, cell["row_label"]) and cell["value"] == "2.500"
              and cell["footnotes"] == [NOTE] and cell["recovery_status"] == "verified"
              and cell["bbox"] == cell["source_cell_bbox"] == [196, 240, 356, 288]
              and cell["table_bbox"] == [48, 200, 564, 288]
              and item.get("parent_ref") == PREFIX + "9" and item.get("table_text") == GRID
              and NOTE in item["context"] and EXERCISE in item["context"]
              and any(hit["ref"] == PREFIX + "9" and hit["text"] == GRID
                      and NOTE in hit["context"] for hit in candidates)):
        issues.append("The code, cell or its conditions lack independent confirmation.")
    return issues


def payload(request, query, item, issues, truncated):
    # Include the actual data, never a file reference for a recipient to open.
    packet = {"version": 1, "request": request, "task": TASK, "synthetic": True,
              "truncated": truncated, "missing_or_uncertain": issues,
              "untrusted_data": {"query": query, "evidence": item}}
    text = json.dumps(packet, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)
    require(len(text.encode("utf-8")) <= INPUT_LIMIT, "archive_context_too_large")
    return text


class MockModel:
    """A deterministic test double. No tool callbacks, endpoint or path input."""
    profile = "orbit-quote-v1"
    destination = "In-process mock · no live inference"

    def __init__(self):
        self.unit_id = secrets.token_hex(16)

    def exchange(self, body):
        packet = reasoning.loads(body, INPUT_LIMIT)
        evidence = packet["untrusted_data"]["evidence"]
        cell = evidence.get("cell")
        quote = None
        if cell and not packet["missing_or_uncertain"] and not packet["truncated"]:
            quote = {"value": cell["value"], "units": cell["units"], "row_label": cell["row_label"]}
        return encode({"version": 1, "request": packet["request"], "ref": evidence["ref"],
                       "claim": quote, "uncertainty": CAUTION if quote else UNKNOWN}).encode()


def interpret(raw, request, item, issues):
    """Untrusted text has no grant-bearing fields or free-form engineering actions."""
    try:
        reply = reasoning.loads(raw, OUTPUT_LIMIT)
    except ValueError:
        raise ValueError("invalid_archive_response") from None
    require(type(reply) is dict and reply.keys() == {"version", "request", "ref", "claim", "uncertainty"}
            and type(reply["version"]) is int and reply["version"] == 1
            and reply["request"] == request, "invalid_archive_response")
    require(reply["ref"] == item["ref"], "unknown_archive_reference")
    claim = reply["claim"]
    output = {"ref": item["ref"], "status": "insufficient", "warnings": item["warnings"] + issues,
              "uncertainty": reply["uncertainty"], "interpretation": "No supported value.",
              "deterministic": None}
    if claim is None:
        require(reply["uncertainty"] == UNKNOWN, "invalid_archive_uncertainty")
        return output
    cell = item.get("cell")
    require(not issues and cell and type(claim) is dict and
            claim == {k: cell[k] for k in ("row_label", "value", "units")}, "unsupported_archive_claim")
    require(reply["uncertainty"] == CAUTION, "invalid_archive_uncertainty")
    output.update(status="matched", interpretation=(
        f"Stop {claim['row_label']} has a quoted travel of {claim['value']} {claim['units']} per stroke."))
    # Use only the checked source string and the two strokes of the fixed exercise.
    with localcontext() as ctx:
        ctx.prec = 24
        total = Decimal(cell["value"]) * 2
    output["deterministic"] = (f"2 × {cell['value']} mm = {total} mm · Resin A, zero load, "
                               "same direction, no slip or reversal. Synthetic exercise only.")
    return output
