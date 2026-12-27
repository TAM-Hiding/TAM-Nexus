# Install the Control Center on the commissioned Dell

This is a one-time administrator-reviewed installation for the existing two service accounts. No step downloads a model, rebuilds llama.cpp, starts generation, alters CAD sources or authorizes an experiment. Stop at any failed check. Do not run the installer, desktop or coordinator as root.

## 1. Inspect the candidate and the idle host

In a desktop terminal as `strgzr`, use the exact reviewed PR head. Replace the placeholder with the full 40-character SHA from the PR. Keep the existing runner installation, runtime, evidence and backups in place.

```bash
set -euo pipefail
candidate=REPLACE_WITH_REVIEWED_PR_HEAD
git clone --single-branch -b feature/nx-013-control-center https://github.com/TAM-Hiding/TAM-Nexus.git "$HOME/TAM-Nexus-NX013"
cd "$HOME/TAM-Nexus-NX013"
test "$(git rev-parse HEAD)" = "$candidate"
test "$(git rev-parse HEAD^)" = 58cc6613935f0bb47313d9e40db5f7046faced1a
git diff --stat HEAD^ HEAD
less deploy/install-desktop.sh deploy/nexus-bridge deploy/nexus-lifecycle deploy/*.sudoers deploy/upgrade-ledger.py
sudo namei -l /usr/bin/python3 /usr/bin/python3.12 /usr/local/libexec /opt /etc/sudoers.d
sudo systemctl list-units --all '*nexus*'
sudo systemctl list-jobs
sudo ps -u nexus-infer -o pid,comm || true
sudo ps -u nexus-runner -o pid,comm || true
sudo find /var/lib/nexus-pilot.T362nqND -xdev -printf '%m %u:%g %y /%P\n'
sudo ls -ld /run/tam-nexus-inference{,/inference.sock} || true
sudo -u nexus-runner -H ls -ld /home/nexus-runner/hero-pilot/{state,before-nx012.hV9R3sbq}
```

Require no active inference processes, activation units, queued starts, other launchers or state writers. Close other Nexus sessions. See [lifecycle checks](lifecycle.md) for jail layout, pinned hashes, ACLs, mount restrictions and emergency stop. Do not install the gate separately if using this installer. New install destinations should be absent. Existing ancestors and system interpreters must be root-controlled without non-root write access or unexpected links. Verify sudo configuration allows the exact two rules, no broad service privileges and no pipe logging. Keep the service account dedicated and the desktop operator session trusted. Any process acting as the operator can invoke the same bridge as the desktop.

Require the already commissioned system Python and root-managed `/usr/bin/python3.12` with venv support, cgroup v2, systemd-run, ACL tools, unprivileged namespaces, seccomp and the existing Bubblewrap pin. If the separately installed Python is elsewhere, stop for a reviewed path change. Do not point the bridge at a writable interpreter. Qt needs a functional desktop session with display libraries including xkbcommon, GL and the XCB cursor library for X11. The lock file targets x86-64 Linux with glibc 2.28 or later. Only the isolated desktop environment uses PySide6 Essentials and shiboken6 6.8.3.

## 2. Verify on a disposable copy and install

Run strict tests as the commissioned runner from a fresh private copy of the reviewed tree. Tests use temporary ledgers. They do not operate on the commissioning state.

```bash
stage=$(sudo -u nexus-runner -H mktemp -d /home/nexus-runner/nx013-tests.XXXXXXXX)
git archive "$candidate" | sudo -u nexus-runner -H tar -x -C "$stage"
sudo -u nexus-runner -H /bin/bash -eu -s -- "$stage" <<'RUNNER'
cd "$1"
export NEXUS_BWRAP="$HOME/tools/bwrap"
export NEXUS_BWRAP_SHA256="$(cat "$HOME/tools/bwrap.sha256")"
python3.12 -m nexus preflight --staging-directory "$HOME/hero-pilot"
for mask in 0022 0077; do
    (umask "$mask"; NEXUS_REQUIRE_LINUX=1 python3.12 -B -m unittest discover -s tests -v)
done
RUNNER
bash deploy/install-desktop.sh "$candidate"
```

Expect 190 strict tests with no skips per mask and six offscreen desktop tests during installation. The installer checks the display plugin first, installs the two hash-locked wheels in a new operator venv, stages only committed code and the public fixture, and uses sudo for specific administrator and runner steps. The root-owned installation lives in `/opt/tam-nexus/nx013`. The desktop entry uses the isolated venv under `~/.local/share/tam-nexus/qt-6.8.3`. If the Qt loader fails, inspect missing libraries with `ldd ~/.local/share/tam-nexus/qt-6.8.3/lib/python3.12/site-packages/PySide6/Qt/plugins/platforms/libqxcb.so`. Resolve native dependencies separately. Do not disable confinement.

The installer prints a new owner-only backup directory under `/home/nexus-runner/hero-pilot`. Keep it and `before-nx012.hV9R3sbq`. It copies the entire quiescent state with sidecars and compares it before migration. The fixed upgrader checks the expected three outcomes and six charges on works 1 and 2, then opens the existing database in place. Schema 9 adds one nullable configuration column. Historical rows retain null. It compares original invocation fields, charges, grants, work, event and command records and checks SQLite integrity. No invocation is created. The optional session database is created separately on first use.

**If interrupted**, leave both copies intact. Do not rerun setup blindly, remove an active socket or start the older checkout against schema 9. Inspect the printed backup, installed files, `sudo visudo -c`, service status and current schema as the runner with a read-only SQLite connection. Resume only uncompleted installation steps after verifying the installed files against the reviewed archive. If schema 9 was committed, compare the original columns with the backup using the upgrader's history function before completing provisioning. Never replay migration or a disclosure. For rollback, close all clients, confirm service shutdown, remove only the two new sudoers grants under administrator supervision and retain the failed state separately. Restore the quiescent NX-013 backup to a new private path for inspection first. Switch back to the prior install and state only after confirming there were no later decisions, charges, sessions or uncertain effects. Otherwise reconcile forward. Never use the older NX-012 backup to restore budget.

## 3. Native playtest

1. Open **TAM Nexus** from Applications. Confirm **Offline**, available state and the three original invocations in Investigations. The original pair should show zero remaining. Inspect Diagnostics for the timeout and the old generic rejection. Keep captures off unless deliberately inspecting a new response.
2. Select the four-thread profile and 120 seconds in Settings. Press **Start Nexus**. Require verified readiness. During first acceptance independently inspect the unit and its effective controls using [lifecycle.md](lifecycle.md) and the [prior inspection guide](../nx-012/workstation.md). Substitute `nexus-control-infer.service` for the old unit. Do not run old launch or inference commands.
3. In **Conversation** enter “Howdy, TAM. What are you capable of right now?” Review the exact one-use payload, destination, model and limits. Deny the first preview to verify no send. Submit and approve once when ready. Record only safe measurements and your assessment of any capability claims.
4. In **Evaluations** run both local guard checks. Choose the baseline/control comparison and authorize only the public replay. Check E1 passed and E2 failed, uncertainty, citations and proposed measurement. Inspect the reason for rejection if present. Use the legacy comparison only as a separate reviewed request. Never promote a response or approve an operational proposal during this playtest.
5. Test a fresh cancellation task. Inspect the record and never automatically repeat uncertain work. Try an explicitly captured fixture and delete its raw response in Diagnostics. Verify the original records and charge totals remain intact. For a profile change stop first, confirm offline, change threads and start again. Also check Restart with the same profile.
6. Press **Stop**, verify offline and reopen the desktop to confirm history. If shutdown is uncertain use the fixed administrator stop in [lifecycle.md](lifecycle.md). Record A–E results separately, including failed checks, versions and unknown measurements. Stop the pilot after testing.
