"""Operator-owned, single-event-loop authority for one synthetic Archive session."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import secrets
from threading import get_ident
import time

from . import archive_protocol as protocol, archive_reader as reader, archive_scope as arc
from .archive_reader import SNAPSHOT, require
from .storage import digest, open_database, private_directory

SCHEMA = ("""CREATE TABLE audit(seq INTEGER PRIMARY KEY, occurred INTEGER NOT NULL,
             operator INTEGER NOT NULL, session TEXT NOT NULL, generation INTEGER NOT NULL,
             event TEXT NOT NULL, snapshot TEXT NOT NULL, review TEXT, detail TEXT)""",)
MAX_SENDS = 8
TTL = 300


def _identity():
    return os.geteuid(), os.getpid(), get_ident()


class ArchiveHost:
    """Construct only in trusted desktop code. There is no remote command surface."""
    def __init__(self, state=None):
        self._owner = _identity()
        require(self._owner[0] == os.getuid() and self._owner[0] not in (0, 999, 1001),
                "archive_operator_required")
        self._scope = arc.Scope()
        self._session = secrets.token_hex(16)
        self._model = protocol.MockModel()
        self._generation = self._sent = 0
        self._approved = False
        self._pending = self._running = None
        folder = private_directory(Path.home() / ".tam-nexus-archive" if state is None else state)
        self._db = open_database(folder / "audit.sqlite3", SCHEMA)

    @property
    def approved(self):
        return self._approved

    def _check(self):
        require(self._db is not None and self._owner == _identity(), "archive_session_changed")

    def _record(self, event, review=None, detail=None):
        # Autocommit before dispatch. Never retain a prompt, query, response or
        # replayable grant. The review digest is scoped to an in-memory nonce.
        self._db.execute("INSERT INTO audit VALUES(NULL,?,?,?,?,?,?,?,?)",
                         (int(time.time()), self._owner[0], self._session, self._generation,
                          event, SNAPSHOT, review, detail))

    def approve(self, snapshot):
        self._check()
        require(not self.approved and type(snapshot) is str and snapshot == SNAPSHOT,
                "archive_snapshot_required")
        try:
            reader.snapshot()
            self._scope.index.approve_document("orbit", category="reference")
            reader.snapshot()
            self._generation += 1
            self._record("approved_source")
            self._approved = True
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError("archive_snapshot_unavailable") from None
        finally:
            if not self.approved:
                self._scope.revoke()

    def cancel(self):
        self._check()
        review = self._pending["digest"] if self._pending else self._running
        self._pending = self._running = None
        if review:
            self._record("cancelled", review)

    def revoke(self, *, _drift=False):
        self._check()
        review = self._pending["digest"] if self._pending else self._running
        self._approved = False
        self._pending = self._running = None
        self._scope.revoke()
        self._record("snapshot_changed" if _drift else "revoked_source", review)

    def close(self):
        if self._db is not None:
            self._check()
            try:
                if self.approved:
                    self.revoke()
            finally:
                self._db.close()
                self._db = None

    def _current(self):
        self._check()
        require(self.approved, "archive_source_not_approved")
        if not self._scope.active():
            self.revoke(_drift=True)
            raise ValueError("missing_archive_grant")
        try:
            return reader.snapshot()
        except (OSError, ValueError):
            self.revoke(_drift=True)
            raise ValueError("archive_snapshot_changed") from None

    def search(self, query):
        self.cancel()
        self._current()
        result = self._scope.search(query)
        self._current()
        return result

    def resolve(self, ref):
        self._current()
        return self._scope.resolve(ref)

    def cell(self, ref, row, column):
        self.cancel()
        self._current()
        return self._scope.cell(ref, row, column)

    def page(self, ref):
        item = self.resolve(ref)
        image = reader.render(self._current(), item["page_start"])
        self._current()
        return image

    def _prepare(self, ref, request, created, *, charged=False):
        item = self.resolve(ref)
        scope = self._scope
        issues = protocol.limitations(scope.query, item, scope.candidates, scope.truncated)
        body = protocol.payload(request, scope.query, item, issues, scope.truncated)
        binding = {
            "version": 1, "request": request, "created": created, "expires": created + TTL,
            "operator": self._owner[0], "pid": self._owner[1], "session": self._session,
            "scope": arc.SCOPE, "generation": self._generation, "snapshot": SNAPSHOT,
            "ref": ref, "candidates_sha256": digest(scope.candidates), "reader": reader.ARC_REVISION,
            "destination": self._model.destination, "unit_id": self._model.unit_id,
            "profile": self._model.profile, "send_number": self._sent if charged else self._sent + 1,
            "limits": {"sends": MAX_SENDS, "calls": arc.MAX_CALLS, "result_bytes": arc.MAX_BYTES,
                       "hits": arc.MAX_HITS, "per_call_bytes": arc.MAX_RESULT,
                       "input_bytes": protocol.INPUT_LIMIT, "output_bytes": protocol.OUTPUT_LIMIT},
            "payload_sha256": sha256(body.encode("utf-8")).hexdigest(),
        }
        return {"binding": binding, "digest": digest(binding), "payload": body}, item, issues

    def preview(self, ref):
        self.cancel()
        require(self._sent < MAX_SENDS, "archive_budget_exhausted")
        packet, _, _ = self._prepare(ref, secrets.token_hex(16), int(time.time()))
        self._record("preview", packet["digest"], packet["binding"]["payload_sha256"])
        self._pending = packet
        self._expires = time.monotonic() + TTL
        return deepcopy(packet)

    def _consume(self, review):
        self._check()
        pending, self._pending = self._pending, None
        require(pending and type(review) is str and pending["digest"] == review, "archive_review_fenced")
        return pending

    def deny(self, review):
        self._consume(review)
        self._record("denied", review)

    def _gate(self, binding, review):
        self._current()
        require(self._running == review and self._generation == binding["generation"],
                "archive_review_fenced")
        require(binding["created"] <= time.time() < binding["expires"]
                and time.monotonic() < self._expires, "archive_review_expired")
        require(self._model.unit_id == binding["unit_id"] and self._model.profile == binding["profile"]
                and self._model.destination == binding["destination"], "archive_service_changed")

    def send(self, review):
        """The separate operator confirmation consumes this preview, even on failure."""
        pending = self._consume(review)
        binding = pending["binding"]
        packet, item, issues = self._prepare(binding["ref"], binding["request"], binding["created"])
        require(packet == pending and self._sent < MAX_SENDS, "archive_review_changed")
        self._running = review
        try:
            self._gate(binding, review)
            self._record("approved_outcome_uncertain", review, binding["payload_sha256"])
            self._sent += 1
            # Post-commit, re-check the ARC grant and the exact selected
            # evidence as well as the filesystem before crossing the boundary.
            current, _, _ = self._prepare(binding["ref"], binding["request"], binding["created"], charged=True)
            require(current == packet, "archive_review_changed")
            self._gate(binding, review)
            raw = self._model.exchange(packet["payload"].encode("utf-8"))
            self._gate(binding, review)
            require(self.resolve(item["ref"]) == item, "archive_citation_changed")
            result = protocol.interpret(raw, binding["request"], item, issues)
            self._record(result["status"], review, sha256(raw).hexdigest())
            return result
        except (ValueError, OSError):
            self._record("rejected_or_interrupted", review)
            raise
        finally:
            self._running = None
