"""Open a representative schema-7 ledger and retain both historical charges."""

from pathlib import Path
import json
from unittest.mock import patch

from nexus import demo_disclosure, model_disclosure, reasoning, reasoning_service as service
from nexus.coordinator import Coordinator, OPERATOR, Rejected
from nexus.storage import COORDINATOR_MIGRATIONS, digest, encode
from test_linux_worker import LinuxState


class CommissioningMigrationTests(LinuxState):
    def test_existing_mode_refuses_missing_state(self):
        missing = self.root / "missing"
        with self.assertRaises(Rejected):
            Coordinator(missing, existing=True)
        self.assertFalse(missing.exists())

    def test_preserve_completed_and_uncertain_invocations(self):
        works = [self.submit(), self.submit()]
        fixture = Path(__file__).resolve().parents[1] / "examples/nx-008/engineering-handoff.json"
        packet = json.loads(fixture.read_text())
        packet.pop("followup_observations")
        self.enterContext(patch("nexus.handoff.build", return_value=packet))
        c = self.coordinator
        db = c.db
        # Reconstruct NX-011 before inserting any historical rows.
        db.execute("ALTER TABLE reasoning_invocations DROP COLUMN compact_config")
        db.execute("ALTER TABLE reasoning_invocations DROP COLUMN live_deadline_seconds")
        db.execute("PRAGMA user_version=7")
        objective = demo_disclosure.OBJECTIVE
        for number, worker in enumerate((service.WORKER, "llama-unix-v1"), 1):
            request = reasoning.make_input(objective, number, packet)
            db.execute("INSERT INTO reasoning_invocations(id,origin,objective,works,policy,implementation,"
                       "input_digest,status,output,reason,transport_state) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (number, works[0], objective, encode(works), c._settings()["policy"], worker,
                        digest(request), "completed" if number == 1 else "interrupted",
                        encode(reasoning.investigate(request)) if number == 1 else None,
                        None if number == 1 else "model_timeout", None if number == 1 else "outcome_uncertain"))
            db.executemany("INSERT INTO reasoning_charges VALUES(?,?)", [(number, w) for w in works])
        binding = encode({"version": 1, "invocation": 2, "input_sha256": digest(request), "recipient_uid": 999})
        db.execute("INSERT INTO grants(work,action,binding,principal,policy,expiry) VALUES(?,?,?,'operator',?,10)",
                   (works[0], model_disclosure.ACTION, binding, c._settings()["policy"]))
        db.execute("UPDATE reasoning_invocations SET disclosure_grant=1 WHERE id=2")
        def history(connection):
            return [list(map(tuple, connection.execute(query))) for query in (
                "SELECT id,objective,input_digest,output,status,reason,transport_state,disclosure_grant "
                "FROM reasoning_invocations WHERE id<=2 ORDER BY id",
                "SELECT * FROM grants", "SELECT * FROM reasoning_charges WHERE invocation<=2")]
        before = history(db)
        with self.assertRaisesRegex(ValueError, "upgrade"):
            Coordinator(self.root, readonly=True)
        with Coordinator(self.root, existing=True) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone()[0],
                             len(COORDINATOR_MIGRATIONS) + 1)
            self.assertEqual(history(upgraded.db), before)
            with self.assertRaisesRegex(Rejected, "fenced"):
                service.run(upgraded, OPERATOR, 2)
            self.assertEqual(service.report(upgraded, OPERATOR, 2)["transport_state"], "outcome_uncertain")
            self.assertEqual(model_disclosure.plan(upgraded, OPERATOR, works)["invocation"], 3)
            self.assertEqual(service.start(upgraded, OPERATOR, objective, works, "live3", "llama-unix-v1"), 3)
            with self.assertRaisesRegex(Rejected, "budget_exhausted"):
                service.start(upgraded, OPERATOR, objective, works, "live4", "llama-unix-v1")
            self.assertEqual(history(upgraded.db), before)

    def test_existing_mode_never_recreates_missing_provider(self):
        provider = self.root / "fixture-provider.sqlite3"
        provider.rename(self.root / "unavailable")
        with self.assertRaises(FileNotFoundError):
            Coordinator(self.root, existing=True)
        self.assertFalse(provider.exists())

    def test_dell_upgrade_preserves_all_three_spent_charges(self):
        import runpy
        upgrade = runpy.run_path(str(Path(__file__).resolve().parents[1] / "deploy/upgrade-ledger.py"))["upgrade"]
        works = [self.submit(), self.submit()]
        db = self.coordinator.db
        db.execute("ALTER TABLE reasoning_invocations DROP COLUMN compact_config")
        db.execute("PRAGMA user_version=8")
        for number, state, reason, transport in (
                (1, "completed", None, None),
                (2, "interrupted", "model_timeout", "outcome_uncertain"),
                (3, "interrupted", "model_response_invalid", "response_rejected")):
            db.execute("INSERT INTO reasoning_invocations(id,origin,objective,works,policy,implementation,"
                       "input_digest,status,reason,transport_state,response_metadata) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (number, 1, demo_disclosure.OBJECTIVE, encode(works), 1,
                        service.WORKER if number == 1 else "llama-unix-v1", digest(number),
                        state, reason, transport, encode({"elapsed_ms": 38955}) if number == 3 else None))
            db.executemany("INSERT INTO reasoning_charges VALUES(?,?)", [(number, w) for w in works])
            if number > 1:
                grant = db.execute("INSERT INTO grants(work,action,binding,principal,policy,expiry) "
                                   "VALUES(?,?,?,'operator',1,10)",
                                   (1, model_disclosure.ACTION, encode({"invocation": number}))).lastrowid
                db.execute("UPDATE reasoning_invocations SET disclosure_grant=? WHERE id=?", (grant, number))
        with patch("builtins.print"):
            upgrade(self.root)
        with self.assertRaisesRegex(ValueError, "schema 8"):
            upgrade(self.root)
        with Coordinator(self.root, existing=True) as upgraded:
            with self.assertRaisesRegex(Rejected, "budget_exhausted"):
                service.start(upgraded, OPERATOR, demo_disclosure.OBJECTIVE, works, "fourth")
            self.assertEqual(service.report(upgraded, OPERATOR, 3)["reason"], "model_response_invalid")
