# Managed CPU service on the commissioned Dell

The desktop submits typed requests to the unprivileged runner. The runner can call one administrator-installed gate with exactly four allowed commands. `start-2` and `start-4` select fixed thread counts, `status` verifies the running configuration, and `stop` stops only `nexus-control-infer.service`. Restart performs a checked stop before a fresh launch. The runner needs no administrative password. The service has no sudo rule. No command accepts a unit name, file path, systemd property, executable, environment setting or model text.

The gate is a standalone root-owned Python script. It uses the system interpreter with isolated mode and site imports disabled. It reads no Nexus state and imports no application code. Its only persistent authorization is the reviewed sudoers fragment. Its private lock in /run binds the systemd invocation ID to the approved file identities and CPU profile. The unit is transient, has no restart policy, and expires in 15 minutes. Each new launch verifies the complete hashes again.

## One-time administrator checks

Use the [reviewed gate](../../deploy/nexus-lifecycle) and [sudoers fragment](../../deploy/nexus-lifecycle.sudoers) from the same candidate as the coordinator. The installer must copy them into administrator-owned paths. Run the following from a trusted checkout if installing this part separately. Do not repoint either destination at a user-maintained checkout.

```bash
set -euo pipefail
test "$(id -u nexus-runner)" = 1001
test "$(id -u nexus-infer)" = 999
test -f /sys/fs/cgroup/cgroup.controllers
for tool in python3 systemd-run systemctl sudo pgrep setfacl getfacl; do
    test -x "/usr/bin/$tool"
done
sudo namei -l /var/lib/nexus-pilot.T362nqND/bin/llama-server
sudo namei -l /var/lib/nexus-pilot.T362nqND/model/pilot.gguf
sudo find /var/lib/nexus-pilot.T362nqND -xdev -printf '%m %u:%g %y /%P\n'
sudo systemctl list-units --all '*nexus*'
sudo ls -ld /run/tam-nexus-inference /run/tam-nexus-inference/inference.sock || true
sudo ps -u nexus-infer -o pid,comm || true
```

Require the original CPU pilot to be stopped, the dedicated inference account idle, no socket activation and no competing launcher. Reserve this service name and account exclusively. Require the existing static engine, GGUF and all jail directories to be root-owned, free of symlinks, with no group or other write access. No unrelated files, extra mounts or hard links are permitted. The gate checks the pinned NX-012 model and binary hashes. Inspect the home-independent administration path and all ancestors before installing. Keep it root-owned and free of non-root write permissions.

```bash
sudo install -d -o root -g root -m 0755 /usr/local/libexec
sudo namei -l /usr/local/libexec
sudo install -o root -g root -m 0755 deploy/nexus-lifecycle /usr/local/libexec/nexus-lifecycle
sudo visudo -cf deploy/nexus-lifecycle.sudoers
sudo install -o root -g root -m 0440 deploy/nexus-lifecycle.sudoers /etc/sudoers.d/nexus-lifecycle
sudo visudo -c
sudo -u nexus-runner -H sudo -n -- /usr/local/libexec/nexus-lifecycle status
```

Expect offline on first use. A missing prerequisite or permission failure blocks launch. Use the already approved Bubblewrap launcher, CAD state and inference artifacts. The models directory only contributes discovery information. Changing a model requires separate administrator provisioning and review.

## Start, inspect and stop

1. Select the CPU profile and press **Start**. Startup checks the existing database read-only, runs the Linux sandbox probe under the runner, and verifies the fixed jail before launching. A stale socket is eligible for removal only when no process uses the service UID, the unit is inactive, the directory is protected, the original inode remains present and connecting reports a refused connection. A listener, changed inode, timeout, extra files or ambiguous state stops startup. Only the inference UID grants the runner traversal and socket access via named ACLs.
2. The gate verifies the unit identity, process executable and command line, root, separate network namespace, AF_UNIX restriction, seccomp and io_uring restrictions, zero effective and bounding capabilities, no new privileges, kernel protections, read-only mounts, private devices and lack of GPU nodes. It requires unified cgroup v2 under system.slice with effective memory.max = 4294967296 and pids.max = 64. The short-lived unit suppresses output and core dumps. The runner checks the connected PID and UID before sending a health probe. A loading server is eligible for health polling only. Require **Ready** and the expected CPU profile before disclosure.
3. To test a profile switch, press **Stop**, confirm offline, select the other reviewed thread count in Settings and press **Start**. Verify the old unit stopped, a new PID is shown, and the new profile reaches ready. Earlier authorizations tied to the old process cannot be transferred. No prompt is automatically repeated.
4. **Stop** remains available even when coordinator state cannot be opened. The service has an eight-second graceful shutdown interval followed by systemd process-group cleanup. Inspect any uncertain request before considering another separately approved operation. A stale socket can remain until the next controlled startup. After a UI crash, reopen and inspect the current status. If startup lost contact during launch or shutdown is unconfirmed, inspect and stop the exact unit as an administrator.

```bash
sudo systemctl show nexus-control-infer.service -p ActiveState -p MainPID -p Result -p MemoryCurrent -p CPUUsageNSec
sudo systemctl stop nexus-control-infer.service
sudo ps -u nexus-infer -o pid,comm || true
```

The startup polling budget is 90 seconds. Subprocess checks, health requests and cleanup have separate finite timeouts. Failed checks cannot establish readiness. Systemd reports an OOM kill separately from other service exits. MemoryCurrent is instantaneous. A closed request socket cannot prove that inference stopped, and service shutdown cannot validate an interrupted response. If the gate itself dies after a launch, the unit's lifetime remains bounded by systemd.

## Verification limits

The development tests used a non-root process with simulated systemd, service and peer observations. They exercise rejected inputs, socket handling, cancellation, shutdown, profile mismatch and verification gates. The actual administrative install, Ubuntu systemd properties, effective mounts, real ACLs, GPU exclusion, readiness and service stop still require a native Dell playtest. Do not relax failed checks to complete commissioning.
