"""One-time NX-012 workstation check and additive migration. Run offline as nexus-runner."""
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, "/opt/tam-nexus/nx013")
from nexus.coordinator import Coordinator
from nexus.storage import private_directory


def history(db):
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("Stop. SQLite integrity check failed.")
    tables = ("reasoning_invocations", "reasoning_charges", "grants", "events", "work", "commands")
    data = {}
    for table in tables:
        cols = [r[1] for r in db.execute(f"PRAGMA table_info({table})") if r[1] != "compact_config"]
        data[table] = db.execute(f"SELECT {','.join(cols)} FROM {table} ORDER BY rowid").fetchall()
    return data


def upgrade(root):
    target = private_directory(root, create=False) / "nexus.sqlite3"
    if target.is_symlink() or not (root / "fixture-provider.sqlite3").is_file():
        raise ValueError("Check original coordinator and provider paths.")
    db = sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)
    try:
        if db.execute("PRAGMA user_version").fetchone()[0] != 8:
            raise ValueError("Expected NX-012 schema 8. Do not recreate state.")
        before = history(db)
        rows = db.execute("SELECT id,status,reason,transport_state FROM reasoning_invocations ORDER BY id").fetchall()
        if (len(rows) != 3 or rows[0][:2] != (1, "completed")
                or rows[1] != (2, "interrupted", "model_timeout", "outcome_uncertain")
                or rows[2] != (3, "interrupted", "model_response_invalid", "response_rejected")
                or sorted(before["reasoning_charges"]) != [(i, w) for i in (1, 2, 3) for w in (1, 2)]):
            raise ValueError("Commissioning history differs. Inspect records before upgrading.")
    finally:
        db.close()
    with Coordinator(root, existing=True) as c:
        c.db.row_factory = None
        if c.db.execute("PRAGMA user_version").fetchone()[0] != 9 or history(c.db) != before:
            raise ValueError("Stop. Preserve both copies for inspection.")
    print("Schema 9 verified. Three historical invocations preserved. No charges available.")


if __name__ == "__main__":
    if os.getuid() != 1001 or not sys.flags.isolated or len(sys.argv) != 1:
        raise SystemExit("Run with isolated Python as nexus-runner.")
    os.umask(0o077)
    upgrade(Path("/home/nexus-runner/hero-pilot/state"))
