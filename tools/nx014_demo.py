"""Run python3.12 -B -m tools.nx014_demo as the operator. Synthetic mock only."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from nexus.archive_host import ArchiveHost
from nexus.archive_reader import SNAPSHOT, require


def blocked(code, operation, *args):
    try:
        operation(*args)
    except ValueError as exc:
        if str(exc) == code:
            return
        raise
    raise RuntimeError(f"{operation.__name__} unexpectedly accepted")


def select(host, query, alias, row):
    result = host.search(query)
    counts = dict(zip(result["aliases"], result["counts"], strict=True))
    require(counts[query] == 0 and counts[alias] > 0 and not result["truncated"], "unexpected retrieval")
    print(f"ARC hits   {query}  {counts[query]}   →   {alias}  {counts[alias]}")
    table, = (hit for hit in result["items"] if hit["entry_index"] is not None)
    return host.cell(table["ref"], row, 2)


def review(host, evidence):
    packet = host.preview(evidence["ref"])
    body, binding = packet["payload"], packet["binding"]
    require(binding["snapshot"] == SNAPSHOT and binding["profile"] == "orbit-quote-v1"
            and binding["destination"] == "In-process mock · no live inference"
            and binding["payload_sha256"] == sha256(body.encode()).hexdigest()
            and json.loads(body)["untrusted_data"]["evidence"] == evidence, "unexpected preview")
    require(all(token not in body for token in ("CANARY-DO-NOT-DISCLOSE", "bypass", "9.900", "Resin B")),
            "negative control leaked")
    return packet["digest"]


def demo(host, audit):
    def events():
        return [row[0] for row in audit.execute("SELECT event FROM audit ORDER BY seq")]

    require(not host.approved and not events(), "expected empty scope")
    blocked("archive_source_not_approved", host.search, "10-32")
    host.approve(SNAPSHOT)
    print("Synthetic scope   empty → Orbit S1 only   ·   in-process mock")
    item = select(host, "#10-32", "10-32", 2)
    ref, cell = item["ref"], item["cell"]
    require((item["page_start"], item["printed"], item["estimated_printed_page"]) == (3, "K-7", 15)
            and (cell["row"], cell["column"], cell["value"], cell["units"]) == (2, 2, "2.500", "mm")
            and host.resolve(ref) == item and host.page(ref).startswith(b"\x89PNG\r\n\x1a\n"),
            "original citation mismatch")
    print("Original   PDF 3 rendered   ·   printed K-7   ·   estimate 15 rejected")
    print(f"Table K    row 2, column 2   ·   2.500 mm   ·   {ref}")

    denied = review(host, item)
    host.deny(denied)
    blocked("archive_review_fenced", host.send, denied)
    require(events() == ["approved_source", "preview", "denied"], "unexpected disclosure")
    print("Denied     no dispatch or grant recorded   ·   replay blocked")
    fresh = review(host, item)
    require(fresh != denied, "reused review")
    answer = host.send(fresh)
    require(answer["status"] == "matched" and answer["ref"] == ref and answer["uncertainty"]
            and "2 × 2.500 mm = 5.000 mm" in answer["deterministic"], "unexpected result")
    print("Untrusted mock   ", answer["interpretation"], answer["uncertainty"])
    print("Calculation      ", answer["deterministic"])

    packed = select(host, "1/4-20", "¼–20", 3)
    result = host.send(review(host, packed))
    require(result["status"] == "insufficient" and result["deterministic"] is None
            and packed["cell"]["value"] == "1.200\n1.400" and packed["cell"]["units"] is None,
            "ambiguous cell promoted")
    print("Packed rows   ", result["uncertainty"], "No calculation.")
    pending = review(host, packed)
    host.revoke()
    blocked("archive_review_fenced", host.send, pending)
    blocked("archive_source_not_approved", host.resolve, packed["ref"])
    blocked("archive_source_not_approved", host.search, "10-32")
    require(events().count("approved_outcome_uncertain") == 2 and events()[-1] == "revoked_source",
            "unexpected dispatch history")
    print("Revoked    pending send, citation and search blocked   ·   2 mock sends   ·   canary absent")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, closing(ArchiveHost(tmp)) as host:
        uri = (Path(tmp) / "audit.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as audit:
            demo(host, audit)
