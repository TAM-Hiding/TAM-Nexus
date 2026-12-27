"""Synthetic-only integration with the real ARC reader and a private audit."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from nexus import archive_host as host, archive_reader as reader, archive_scope as arc
from nexus import archive_protocol as protocol, bridge
from nexus.coordinator import Rejected
from nexus.storage import digest, InjectedCrash
from test_linux_worker import probe


class HostTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.temp / "audit"
        self.app = self.enterContext(closing(host.ArchiveHost(self.state)))
        model = self.app._model
        self.wire = self.enterContext(patch.object(model, "exchange", wraps=model.exchange))

    def events(self):
        with closing(sqlite3.connect((self.state / "audit.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
            return [r[0] for r in db.execute("SELECT event FROM audit ORDER BY seq")]

    def select(self):
        self.app.approve(reader.SNAPSHOT)
        self.passage = self.app.search("#10-32")["items"][0]["ref"]
        self.ref = self.app.cell(self.passage, 2, 2)["ref"]
        return self.app.preview(self.ref)["digest"]

    def test_empty_scope_and_no_unapproved_document_access(self):
        paths = []
        original = os.open

        def record(path, *args, **kwargs):
            paths.append(str(path))
            return original(path, *args, **kwargs)

        with patch("os.open", side_effect=record):
            for candidate in ("bypass", "../orbit", "orbit", "reference", "", 1):
                with self.assertRaises(ValueError):
                    self.app.approve(candidate)
            with self.assertRaisesRegex(ValueError, "not_approved"):
                self.app.search("10-32")
            self.assertFalse(paths)
            self.assertEqual(self.events(), [])
            self.app.deny(self.select())
            self.assertEqual(self.app.search("CANARY-DO-NOT-DISCLOSE")["items"], [])
            self.assertIn("source.pdf", paths)
            self.assertFalse(any("bypass" in part for part in paths))
        self.assertEqual(self.events(), ["approved_source", "preview", "denied"])
        self.wire.assert_not_called()

    def test_one_use_exact_bytes_denial_cancellation_replay_and_budget(self):
        denied = self.select()
        self.app.deny(denied)
        with self.assertRaises(ValueError):
            self.app.send(denied)
        cancelled = self.app.preview(self.ref)
        self.app.cancel()
        with self.assertRaises(ValueError):
            self.app.send(cancelled["digest"])
        self.wire.assert_not_called()
        for i in range(host.MAX_SENDS):
            packet = self.app.preview(self.ref)
            self.assertEqual(packet["binding"]["send_number"], i+1)
            self.assertEqual(digest(packet["binding"]), packet["digest"])
            self.app.send(packet["digest"])
            self.assertEqual(self.wire.call_args.args[0], packet["payload"].encode())
            self.assertEqual(sha256(self.wire.call_args.args[0]).hexdigest(), packet["binding"]["payload_sha256"])
            with self.assertRaises(ValueError):
                self.app.send(packet["digest"])
        self.app.revoke()
        self.app.approve(reader.SNAPSHOT)
        with self.assertRaisesRegex(ValueError, "budget_exhausted"):
            self.app.preview(self.ref)
        self.assertEqual(self.wire.call_count, host.MAX_SENDS)

    def test_withdrawal_drops_every_route_and_reapproval_never_revives_old_review(self):
        pending = self.select()
        self.app.revoke()
        self.assertFalse(self.app._scope.items)
        self.assertIsNone(self.app._scope.query)
        for call, args in [(self.app.resolve, [self.ref]), (self.app.search, ["10-32"]),
                           (self.app.page, [self.ref]), (self.app.preview, [self.ref]),
                           (self.app.cell, [self.passage, 2, 2])]:
            with self.assertRaisesRegex(ValueError, "not_approved"):
                call(*args)
        self.app.approve(reader.SNAPSHOT)
        with self.assertRaises(ValueError):
            self.app.resolve(self.ref)
        self.app.search("#10-32")
        self.app.cell(self.passage, 2, 2)
        with self.assertRaises(ValueError):
            self.app.send(pending)
        self.wire.assert_not_called()
        self.assertIn("revoked_source", self.events())

    def test_scope_identity_clock_service_budget_and_payload_binding(self):
        self.select()
        for obj, key, value in [(self.app._model, "unit_id", "new-service"),
                                (self.app._model, "profile", "other"),
                                (self.app._model, "destination", "other"),
                                (self.app, "_session", "other"),
                                (self.app, "_generation", 7),
                                (self.app._scope, "query", "10-32"),
                                (self.app, "_expires", 0),
                                (arc, "MAX_BYTES", 2**24),
                                (protocol, "TASK", "Unreviewed")]:
            with self.subTest(key=key):
                pending = self.app.preview(self.ref)
                with patch.object(obj, key, value), self.assertRaises(ValueError):
                    self.app.send(pending["digest"])
                with self.assertRaises(ValueError):
                    self.app.send(pending["digest"])
        pending = self.app.preview(self.ref)
        self.app._pending["payload"] += " "
        with self.assertRaisesRegex(ValueError, "review_changed"):
            self.app.send(pending["digest"])
        pending = self.app.preview(self.ref)
        with patch("nexus.archive_host.time.time", return_value=pending["binding"]["expires"]):
            with self.assertRaisesRegex(ValueError, "review_expired"):
                self.app.send(pending["digest"])
        self.wire.assert_not_called()

    def test_process_change_and_restart_do_not_transfer_authority(self):
        pending = self.select()
        with patch("nexus.archive_host.os.getpid", return_value=1):
            with self.assertRaisesRegex(ValueError, "session_changed"):
                self.app.send(pending)
        with closing(host.ArchiveHost(self.state)) as fresh:
            self.assertFalse(fresh.approved)
            with self.assertRaises(ValueError):
                fresh.send(pending)
            with self.assertRaises(ValueError):
                fresh.resolve(self.ref)
        self.wire.assert_not_called()
        self.app.close()
        with closing(host.ArchiveHost(self.state)) as fresh:
            self.assertFalse(fresh.approved)
            self.assertEqual(self.events(), ["approved_source", "preview", "revoked_source"])
        data = self.state / "audit.sqlite3"
        self.assertEqual(data.stat().st_mode & 0o777, 0o600)
        for content in (b"2.500", b"10-32", b"Resin", b"CANARY"):
            self.assertNotIn(content, data.read_bytes())

    def test_abrupt_operator_exit_cannot_restore_a_pending_review(self):
        # A genuinely separate Python process commits a review and exits
        # without close(). Only the audit survives.
        child = """
import os, sys
sys.path.insert(0, sys.argv[1])
from nexus.archive_host import ArchiveHost, SNAPSHOT
app = ArchiveHost(sys.argv[2])
app.approve(SNAPSHOT)
item = app.search("10-32")["items"][0]
print(app.preview(item["ref"])["digest"], flush=True)
os._exit(0)
"""
        pending = subprocess.check_output([sys.executable, "-IB", "-c", child, reader.ROOT, self.state],
                                          cwd="/", text=True, timeout=10).strip()
        with closing(host.ArchiveHost(self.state)) as fresh:
            self.assertFalse(fresh.approved)
            with self.assertRaisesRegex(ValueError, "review_fenced"):
                fresh.send(pending)
            self.assertEqual(self.events(), ["approved_source", "preview"])

    def test_arc_withdrawal_between_charge_and_send_rejects_delivery(self):
        pending = self.select()
        record = self.app._record

        def after(event, *args):
            record(event, *args)
            if event == "approved_outcome_uncertain":
                self.app._scope.index.revoke("orbit")

        with patch.object(self.app, "_record", side_effect=after), self.assertRaisesRegex(ValueError, "missing"):
            self.app.send(pending)
        self.assertFalse(self.app.approved)
        self.assertFalse(self.app._scope.items)
        self.wire.assert_not_called()

    def test_reader_pin_prevents_import_of_substituted_code(self):
        target = self.temp / "arc001"
        target.mkdir()
        (target / "retrieval_sources.py").write_text("raise AssertionError('executed')")
        with patch.object(reader, "ROOT", self.temp), self.assertRaisesRegex(ValueError, "reader_changed"):
            reader.index_class()

    def test_drift_after_preview_revokes_even_if_original_is_restored(self):
        notes = shutil.copytree(reader.NOTES, self.temp / "notes")
        with patch.object(reader, "NOTES", notes), closing(host.ArchiveHost(self.state)) as instance:
            instance.approve(reader.SNAPSHOT)
            item = instance.search("#10-32")["items"][0]
            pending = instance.preview(item["ref"])
            table = notes / "_archive_data/documents/orbit/table_layout.json"
            original = table.read_bytes()
            table.write_bytes(original.replace(b"2.500", b"2.501"))
            with patch.object(instance._model, "exchange") as wire:
                with self.assertRaisesRegex(ValueError, "snapshot_changed"):
                    instance.send(pending["digest"])
                table.write_bytes(original)
                with self.assertRaises(ValueError):
                    instance.resolve(item["ref"])
                self.assertFalse(instance.approved)
                self.assertEqual(self.events()[-1], "snapshot_changed")
                wire.assert_not_called()
            table.unlink()
            table.symlink_to(notes / "_archive_data/documents/bypass/table_layout.json")
            with self.assertRaisesRegex(ValueError, "snapshot_unavailable"):
                instance.approve(reader.SNAPSHOT)

    def test_revocation_or_cancellation_at_durable_claim_stops_delivery(self):
        record = self.app._record
        for action in (self.app.cancel, self.app.revoke):
            if self.app.approved:
                self.app.revoke()
            pending = self.select()

            def withdraw(event, *args):
                record(event, *args)
                if event == "approved_outcome_uncertain":
                    action()

            with patch.object(self.app, "_record", side_effect=withdraw), self.assertRaises(ValueError):
                self.app.send(pending)
        self.wire.assert_not_called()

    def test_interruption_after_delivery_blocks_result_and_never_retries(self):
        pending = self.select()
        def cancel(body):
            self.app.cancel()
            return protocol.MockModel().exchange(body)
        self.wire.side_effect = cancel
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.app.send(pending)
        self.assertNotIn("matched", self.events())
        pending = self.app.preview(self.ref)["digest"]
        self.wire.side_effect = InjectedCrash
        with self.assertRaises(InjectedCrash):
            self.app.send(pending)
        self.assertEqual(self.events()[-1], "approved_outcome_uncertain")
        with self.assertRaises(ValueError):
            self.app.send(pending)
        self.assertEqual(self.wire.call_count, 2)

    def test_missing_stale_foreign_and_non_numeric_coordinates(self):
        pending = self.select()
        with self.assertRaises(ValueError):
            self.app.cell(self.passage, True, 2)
        with self.assertRaisesRegex(ValueError, "missing"):
            self.app.cell(self.passage, 999, 999)
        for ref in ["bypass:123:0", "../source.pdf", "https://example.invalid", reader.PREFIX + "1"]:
            with self.assertRaises(ValueError):
                self.app.page(ref)
        with self.assertRaises(ValueError):
            self.app.send(pending)
        self.app._scope.index.revoke("orbit")
        with self.assertRaisesRegex(ValueError, "missing"):
            self.app.resolve(self.ref)
        self.wire.assert_not_called()

    def test_strict_arc_envelopes_and_aggregate_limits(self):
        self.app.approve(reader.SNAPSHOT)
        index = self.app._scope.index
        actual = index.request
        for change in ({"scope": "other"}, {"version": True}, {"untrusted": False},
                       {"model_disclosure": True}, {"path": "/tmp"}, {"truncated": 1}):
            with patch.object(index, "request", side_effect=lambda req: {**actual(req), **change}):
                with self.assertRaisesRegex(ValueError, "envelope"):
                    self.app.search("10-32")
        with patch.object(index, "request", side_effect=lambda req: {
                **actual(req), "truncated": req["op"] == "search"}):
            result = self.app.search("10-32")
        self.assertTrue(result["truncated"])
        item = self.app.cell(result["items"][0]["ref"], 2, 2)
        with patch.object(protocol, "INPUT_LIMIT", 256), self.assertRaisesRegex(ValueError, "context_too_large"):
            self.app.preview(item["ref"])
        packet = self.app.preview(item["ref"])
        self.assertEqual(self.app.send(packet["digest"])["status"], "insufficient")
        for cap in ("MAX_BYTES", "MAX_CALLS"):
            with patch.object(arc, cap, 1), self.assertRaisesRegex(ValueError, "budget"):
                self.app.search("#10-32")

    def test_audit_must_succeed_before_disclosure(self):
        pending = self.select()
        with patch.object(self.app, "_record", side_effect=sqlite3.OperationalError), self.assertRaises(sqlite3.Error):
            self.app.send(pending)
        with self.assertRaises(ValueError):
            self.app.send(pending)
        self.wire.assert_not_called()

    def test_no_service_principal_or_new_bridge_action(self):
        for uid in (0, 999, 1001):
            with patch("os.getuid", return_value=uid), patch("os.geteuid", return_value=uid):
                with self.assertRaisesRegex(ValueError, "operator_required"):
                    host.ArchiveHost(self.state)
        for action in ("archive_search", "approve_document", "archive_send", "open_page"):
            with self.assertRaisesRegex(Rejected, "unknown_action"):
                bridge.handle(self.temp / "missing", action, {})

    def test_real_linux_worker_cannot_open_operator_archive_or_audit(self):
        self.select()
        files = [reader.NOTES / "_archive_data/documents" / doc / "source.pdf" for doc in ("orbit", "bypass")]
        files.append(self.state / "audit.sqlite3")
        self.assertTrue(all(p.is_file() for p in files))
        script = b"""import json
from pathlib import Path
paths = json.loads(Path('/input/job.json').read_bytes())['paths']
absent = []
for path in paths:
    try:
        Path(path).open("rb").close()
    except FileNotFoundError:
        absent.append(True)
    else:
        absent.append(False)
print(json.dumps({"absent": absent}))
"""
        result = probe(script, json.dumps({"paths": list(map(str, files))}).encode())
        self.assertEqual(result["status"], "observed", result)
        self.assertEqual(result["output"], {"absent": [True, True, True]})
