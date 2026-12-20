# NX-012 • Dell commissioning

> **Historical procedure.** Invocation 3 has already run. Both works have spent all three charges. Preserve the current database and backup. See the [physical closeout](README.md#physical-workstation-closeout) before using this record.

Use two local Bash terminals. Keep screens and shell output private. Stop at any failed check. The operator reported a stopped server, a consumed grant on invocation 2 and one remaining charge on each work. Recheck these facts before proceeding. Leave other clients and service launchers stopped throughout. The development tests use fixtures.

## 1. Stage the reviewed code

In terminal A, as the workstation operator, start in your own TAM-Nexus Git clone. Paste the full reviewed pull request SHA when prompted. This transfers only tracked files to the runner, which needs no Git credentials.

```bash
set -euo pipefail
read -rp 'Reviewed NX-012 commit: ' candidate
git fetch origin feature/nx-012-live-inference
test "$(git rev-parse FETCH_HEAD)" = "$candidate"
git merge-base --is-ancestor 58974ad93b6bc983a549bb42e3bd80d85297b58c "$candidate"
test "$(id -u nexus-runner)" = 1001
test "$(id -u nexus-infer)" = 999
sudo -u nexus-runner -H mkdir -m 700 /home/nexus-runner/TAM-Nexus.nx012
git archive "$candidate" | sudo -u nexus-runner -H tar -x -C /home/nexus-runner/TAM-Nexus.nx012
```

Open terminal B with `sudo -u nexus-runner -H bash`. Keep this shell open. Validate the staged installation before touching the existing state. Require a successful sandbox probe and all strict tests passing with zero skips. The generic probe omits the optional CAD import check. These instructions reuse the two existing captures.

```bash
set -euo pipefail
umask 077
cd "$HOME/TAM-Nexus.nx012"
export NEXUS_BWRAP="$HOME/tools/bwrap"
export NEXUS_BWRAP_SHA256="$(cat "$HOME/tools/bwrap.sha256")"
state="$HOME/hero-pilot/state"
test "$HOME" = /home/nexus-runner
test "$(realpath -e "$state")" = "$state"
test -s "$state/nexus.sqlite3"
test -d "$state/artifacts"
test -s "$state/fixture-provider.sqlite3"
python3.12 -m nexus preflight --staging-directory "$HOME/hero-pilot"
NEXUS_REQUIRE_LINUX=1 python3.12 -m unittest discover -s tests -v
```

Before starting the timed service, stage the [offline tokenizer](context.md#stage-the-tokenizer) from A. Keep the model and CAD runtime intact.

## 2. Back up, upgrade and check history

In B, verify the databases with all writers stopped. Copy the entire private state including evidence and sidecars. Keep the previous installation separate. Stop if the old installation contains additional operator-managed files needed by the new installation.

```bash
check_history() {
  python3.12 -I -S - "$1" <<'PY'
from pathlib import Path
import sqlite3, sys
root = Path(sys.argv[1])
for name in ("fixture-provider.sqlite3", "nexus.sqlite3"):
    db = sqlite3.connect((root / name).as_uri() + "?mode=ro", uri=True)
    assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
rows = db.execute("SELECT id,status,reason,transport_state,disclosure_grant "
                  "FROM reasoning_invocations ORDER BY id").fetchall()
print(rows)
assert len(rows) == 2 and rows[0][:2] == (1, "completed")
assert rows[1] == (2, "interrupted", "model_timeout", "outcome_uncertain", 1)
assert db.execute("SELECT work,invocation FROM reasoning_charges ORDER BY work,invocation").fetchall() == [
    (1, 1), (1, 2), (2, 1), (2, 2)]
PY
}
check_history "$state"
backup=$(mktemp -d "$HOME/hero-pilot/before-nx012.XXXXXXXX")
echo "$backup"
cp -a "$state" "$backup/state"
diff -qr "$state" "$backup/state"
check_history "$backup/state"
test ! -e "$HOME/TAM-Nexus.before-nx012"
test ! -L "$HOME/TAM-Nexus"
mv -T "$HOME/TAM-Nexus" "$HOME/TAM-Nexus.before-nx012"
mv -T "$HOME/TAM-Nexus.nx012" "$HOME/TAM-Nexus"
cd "$HOME/TAM-Nexus"
nexus_pilot() {
  test -s "$state/nexus.sqlite3" || return 1
  python3.12 -m nexus --state "$state" "$@"
}
nexus_pilot report 1 --json >/dev/null
check_history "$state"
nexus_pilot reason show 1
nexus_pilot reason show 2
nexus_pilot handoff 1 2 --json
```

The first writable open migrates coordinator schema 7 to 8 transactionally. Existing rows get a null live deadline and retain their original semantics. Check the original input and disclosure digests, both unchanged-source flags, exits 0 and 1 in order, and an empty evidence issue list. Keep invocation 2 interrupted. If migration fails **before any subsequent command changes state**, stop every client, preserve the failed copy and restore the pair in B.

```bash
# Rollback only, before any new charge, grant or send
cd "$HOME"
mkdir "$backup/failed"
mv -T "$state" "$backup/failed/state"
cp -a "$backup/state" "$state"
mv -T TAM-Nexus "$backup/failed/install"
mv -T TAM-Nexus.before-nx012 TAM-Nexus
check_history "$state"
```

After new work, retain the newest state, including spent charges and uncertain outcomes. Restoring an earlier counter or grant can allow a second disclosure.

## 3. Check the service boundary

In A, inspect the existing jail and runtime directory. Confirm the jail contains only the previously approved static binary, model and empty mount points, with no unrelated files, credentials, links, writable program files or unexpected submounts. Verify the recorded in-jail paths against the listing. The collection and llama.cpp checkout under `/home/strgzr/AI models` stay outside.

```bash
jail=/var/lib/nexus-pilot.T362nqND
sockdir=/run/tam-nexus-inference
sock="$sockdir/inference.sock"
unit=nexus-inference-pilot.service
test "$(sudo realpath -e "$jail")" = "$jail"
sudo find "$jail" -xdev -printf '%m %u:%g %y /%P\n'
sudo findmnt -rn -o TARGET | awk -v p="$jail/" 'index($0,p)==1'
sudo ls -ld "$sockdir" "$sock" || true
sudo systemctl list-units --all '*nexus*'
sudo ps -u nexus-infer -o pid,comm || true
server=/bin/llama-server
model=/model/pilot.gguf
for item in "$server" "$model"; do
    [[ "$item" = /* && "$(sudo realpath -e "$jail$item")" = "$jail$item" ]]
    sudo test -f "$jail$item"
done
binary_sha=802708e91703658d9c93d073bd2a168b0f4616aa8fe274fe7fa1087199ed1fd7
model_sha=6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
printf '%s  %s\n' "$binary_sha" "$jail$server" "$model_sha" "$jail$model" | sudo sha256sum -c -
```

Require exclusive control of the dedicated service account, no active or starting inference unit and no socket activation. Keep any other launchers disabled for this maintenance window. An absent or refused HTTP health check alone cannot establish that a socket is stale. This guard checks the filesystem socket directly across network namespaces. It quarantines a refused socket only when the dedicated UID is idle and the inode is unchanged. Stop on any other result.

```bash
sudo python3 -I -S - "$sockdir" <<'PY'
import os, pathlib, socket, stat, subprocess, sys, tempfile
folder = pathlib.Path(sys.argv[1])
def idle():
    if subprocess.run(["pgrep", "-u", "999"], stdout=subprocess.DEVNULL).returncode != 1:
        raise SystemExit("service UID active or process check unavailable")
idle()
if not os.path.lexists(folder):
    folder.mkdir(mode=0o700)
    os.chown(folder, 999, -1)
d = folder.lstat()
if not stat.S_ISDIR(d.st_mode) or d.st_uid != 999 or d.st_mode & 0o022:
    raise SystemExit("unsafe socket directory")
path = folder / "inference.sock"
if list(folder.iterdir()):
    if list(folder.iterdir()) != [path]:
        raise SystemExit("unexpected directory contents")
    old = path.lstat()
    if not stat.S_ISSOCK(old.st_mode) or old.st_uid != 999:
        raise SystemExit("unexpected socket")
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(1)
        try:
            client.connect(str(path))
        except ConnectionRefusedError:
            pass
        else:
            raise SystemExit("listener active")
    idle()
    if not os.path.samestat(old, path.lstat()):
        raise SystemExit("socket changed")
    quarantine = tempfile.mkdtemp(prefix="nx012-stale.", dir="/run")
    path.rename(pathlib.Path(quarantine) / path.name)
    print("Quarantined stale socket in", quarantine)
PY
```

## 4. Start one temporary CPU service and inspect it

In A, reuse the dedicated service identity, jail and named ACLs from commissioning. Check the directory has only owner access and runner traversal, with no default ACL or other named grants. Confirm that the original unit is inactive and no start job is queued. The command keeps CPU inference offline, suppresses output and explicitly disables context shifting. Compare against local policy before launch. If any original read-only mounts are absent, restore only those approved mounts and repeat the hash checks first.

```bash
sudo -u nexus-infer -- setfacl -m u:nexus-runner:--x "$sockdir"
sudo getfacl -p "$sockdir"
sudo systemctl list-jobs
sudo systemd-run --unit="$unit" --collect --service-type=exec \
    -p User=nexus-infer -p Group=nexus-infer -p "RootDirectory=$jail" -p WorkingDirectory=/ \
    -p "BindPaths=$sockdir:/run/tam-nexus-inference" -p "ReadWritePaths=$sockdir" \
    -p ProtectSystem=strict -p ProtectHome=yes -p ProtectProc=invisible -p ProcSubset=pid \
    -p PrivateNetwork=yes -p RestrictAddressFamilies=AF_UNIX -p PrivateDevices=yes \
    -p CapabilityBoundingSet= -p AmbientCapabilities= -p NoNewPrivileges=yes \
    -p SystemCallArchitectures=native -p 'SystemCallFilter=~io_uring_setup io_uring_enter io_uring_register' \
    -p RestrictNamespaces=yes -p RestrictSUIDSGID=yes -p LockPersonality=yes \
    -p ProtectKernelTunables=yes -p ProtectKernelModules=yes -p ProtectControlGroups=yes \
    -p MemoryAccounting=yes -p MemoryMax=4G -p TasksMax=64 -p RuntimeMaxSec=900 -p Restart=no \
    -p UMask=0077 -p LimitCORE=0 -p LimitMEMLOCK=0 -p StandardInput=null -p StandardOutput=null -p StandardError=null \
    -- "$server" --offline --model "$model" --alias nexus-pilot --host "$sock" \
    --threads 4 --threads-batch 4 --parallel 1 --ctx-size 4096 --n-gpu-layers 0 \
    --no-context-shift --no-webui --log-disable
trap 'sudo systemctl stop nexus-inference-pilot.service || true' EXIT
pid=$(sudo systemctl show "$unit" -p MainPID --value)
test "$pid" -gt 1
sudo systemctl show "$unit" -p MainPID -p User -p RootDirectory -p ExecStart \
    -p PrivateNetwork -p PrivateDevices -p RestrictAddressFamilies -p SystemCallFilter \
    -p ProtectSystem -p ProtectKernelTunables -p ProtectKernelModules -p ProtectControlGroups \
    -p MemoryMax -p RuntimeMaxUSec -p StandardOutput -p StandardError
sudo readlink "/proc/$pid/root" "/proc/$pid/ns/net" /proc/1/ns/net
sudo grep -E '^(Uid|CapEff|CapBnd|NoNewPrivs|Seccomp):' "/proc/$pid/status"
sudo findmnt -N "$pid" -rn -o TARGET,VFS-OPTIONS
sudo ls -la "/proc/$pid/root/dev"
sudo sha256sum "/proc/$pid/exe"
```

Require UID 999, the expected executable digest, jail root, distinct network namespaces, AF_UNIX only, CapEff and CapBnd zero, NoNewPrivs 1, Seccomp 2, module protection enabled, no GPU devices, read-only root, kernel tunables and cgroup mounts, and no unrelated host binds. Inspect the actual arguments and limits. If any check fails, stop the service using step 6 and diagnose the unit locally. Keep output suppression enabled.

Once the socket appears, grant the named runner access as the unprivileged socket owner. Inspect the ACL for unexpected entries. In A verify the listener PID, UID and model readiness. A loading response allows another health check only.

```bash
test "$(sudo stat -c '%F:%u' "$sock")" = socket:999
sudo -u nexus-infer -- setfacl -m u:nexus-runner:rw- "$sock"
sudo getfacl -p "$sock"
check_nexus_service() {
    test "$(sudo systemctl show "$unit" -p MainPID --value)" = "$pid" || return 1
    sudo -u nexus-runner -H python3.12 -I -S - "$sock" "$pid" <<'PY'
import socket, struct, sys
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(3)
    client.connect(sys.argv[1])
    pid, uid, gid = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    assert (pid, uid) == (int(sys.argv[2]), 999)
PY
    sudo -u nexus-runner -H curl -q --noproxy '*' --unix-socket "$sock" \
        -fsS --max-time 5 http://localhost/health
}
check_nexus_service
```

Require `{"status":"ok"}`. A fresh launch needs a new inspection. Leave more than 120 seconds on the 15-minute unit clock.

## 5. Reserve, review, authorize and run once

In B, complete the [offline context check](context.md#check-the-planned-request) first. Require invocation 3, record the planned payload SHA-256 as `planned_sha` in B and verify the rendered prompt plus 1,024 reserved tokens fits 4,096. Stay here if the count is unknown or too large. In A repeat `check_nexus_service` before proceeding.

**The next start charges the final slot on both works.** Only proceed once ready. In B run these two commands and pause.

```bash
nexus_pilot reason start 1 2 --id nx012-live-box-3 --implementation llama-unix-v1 \
    --deadline-seconds 120 --expected-payload-sha256 "$planned_sha" \
    --objective 'Compare the pinned box baseline with its disposable negative control.'
nexus_pilot reason preview 3
```

Inspect the entire payload locally. Require the planned digest, recipient UID 999, the fixed socket, alias nexus-pilot, invocation 3 and the reviewed limits. Check A again for the same ready process. If declining disclosure, stop the service. Cancellation fences the invocation without refunding it.

Only after your explicit approval, enter the new **disclosure** digest from this preview. The payload digest and grant 1 cannot authorize this request.

```bash
read -rp 'Approved invocation 3 disclosure SHA-256: ' approved
[[ "$approved" =~ ^[a-f0-9]{64}$ ]]
nexus_pilot reason disclose 3 "$approved"
nexus_pilot reason run 3 || echo 'Inspect the record. Do not retry.'
nexus_pilot reason show 3
```

## 6. Shut down and assess

In A stop the temporary unit even on timeout, rejected output or cancellation. If already collected, verify the listener and process are gone. Leave any leftover socket for step 3.

```bash
sudo systemctl stop nexus-inference-pilot.service || echo 'Check whether the unit was collected.'
sudo systemctl is-active nexus-inference-pilot.service || true
trap - EXIT
sudo ps -u nexus-infer -o pid,comm || true
```

If B died, reopen it as the runner, restore the working directory, state variable and helper from steps 1–2, then use `nexus_pilot reason show 3`. If still running after confirmed coordinator death, use `nexus_pilot command recover --id nx012-recover-3` once with all clients stopped. Inspect again. Never replay an uncertain request or approve or execute a proposed experiment during this pilot.

Record the highest consecutive level observed. Level 1 requires a complete live reply within budget. Level 2 requires accepted structured reasoning. Level 3 requires accurate evidence references and correct baseline/control interpretation. Level 4 requires a useful, appropriately uncertain explanation or bounded experiment. Score only facts actually disclosed. Report coordinator elapsed time and transport status separately from server-reported token counts, timing and throughput. Keep missing metrics unknown.
