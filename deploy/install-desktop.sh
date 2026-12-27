#!/bin/bash
# From a clean, reviewed checkout as the desktop operator. Never run this script as root.
set -euo pipefail
if [[ -f "$(dirname -- "$0")/upgrade-desktop.py" ]]; then
    echo "This is the NX-013 installer. For NX-014 use docs/nx-014/dell.md." >&2
    exit 1
fi
umask 077
export PATH=/usr/bin:/bin
[[ $(id -un) == strgzr && $HOME == /home/strgzr ]]
[[ $(id -u nexus-runner) == 1001 && $(id -u nexus-infer) == 999 ]]
[[ $# == 1 && $1 =~ ^[a-f0-9]{40}$ && $(git rev-parse HEAD) == "$1" ]]
[[ -z $(git status --porcelain) ]]
app=/opt/tam-nexus/nx013
qt=$HOME/.local/share/tam-nexus/qt-6.8.3
lib=/usr/local/libexec
for tool in python3.12 python3 systemd-run systemctl sudo pgrep setfacl getfacl; do
    test -x /usr/bin/"$tool" || { echo "Missing /usr/bin/$tool"; exit 1; }
done
test -f /sys/fs/cgroup/cgroup.controllers
for dest in "$app" "$lib/nexus-bridge" "$lib/nexus-lifecycle" /etc/sudoers.d/nexus-{bridge,lifecycle}; do
    if sudo test -e "$dest" || sudo test -L "$dest"; then echo "Inspect existing $dest before proceeding"; exit 1; fi
done
test ! -e "$qt"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
git archive "$1" nexus examples/nx-008/engineering-handoff.json deploy | tar -x -C "$stage"
cd "$stage"
test -z "$(find . ! -type f ! -type d -print -quit)"
python3.12 -I -m venv "$qt"
"$qt/bin/python" -I -m pip install --only-binary=:all: --require-hashes -r deploy/requirements-desktop.txt
[[ -n ${DISPLAY:-} || -n ${WAYLAND_DISPLAY:-} ]]
"$qt/bin/python" -IB -c 'from PySide6.QtWidgets import QApplication; app=QApplication([])'
# Verify native controls before changing service access or state.
cd - >/dev/null
QT_QPA_PLATFORM=offscreen "$qt/bin/python" -B -m unittest discover -s desktop_tests -v
cd "$stage"
for item in nexus-bridge nexus-lifecycle; do
    sudo visudo -cf "deploy/$item.sudoers"
done
if ! test -d "$lib"; then sudo install -d -o root -g root -m 0755 "$lib"; fi
sudo install -d -o root -g root -m 0755 "$app" "$app/nexus" "$app/examples/nx-008" "$app/deploy"
sudo install -o root -g root -m 0644 nexus/* "$app/nexus/"
sudo install -o root -g root -m 0644 examples/nx-008/engineering-handoff.json "$app/examples/nx-008/"
sudo install -o root -g root -m 0644 deploy/upgrade-ledger.py "$app/deploy/"
sudo install -o root -g root -m 0755 deploy/nexus-bridge deploy/nexus-lifecycle "$lib/"
# No writable desktop modules or virtual environment under either service identity.
sudo -u nexus-runner -H /bin/bash -eu <<'RUNNER'
umask 077
cd /home/nexus-runner/hero-pilot
test -d before-nx012.hV9R3sbq
test -d state && test ! -L state
backup=$(mktemp -d "$PWD/before-nx013.XXXXXXXX")
echo "Keep the quiescent backup at $backup"
cp -a state "$backup/"
diff -qr state "$backup/state"
/usr/bin/python3.12 -ISB /opt/tam-nexus/nx013/deploy/upgrade-ledger.py
RUNNER
for item in nexus-lifecycle nexus-bridge; do
    sudo install -o root -g root -m 0440 "deploy/$item.sudoers" "/etc/sudoers.d/$item"
done
sudo visudo -c
printf '%s\n' '{"action":"status","args":{}}' | sudo -n -u nexus-runner -- "$lib/nexus-bridge" |
    python3.12 -IS -c 'import json,sys
r=json.load(sys.stdin)
if r.get("status") != "offline" or not r.get("state_available"):
    sys.exit(r.get("detail") or r.get("error") or "Check the service and coordinator")'
site=$("$qt/bin/python" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
printf '%s\n' "$app" > "$site/tam-nexus.pth"
install -Dm644 deploy/tam-nexus.desktop "$HOME/.local/share/applications/tam-nexus.desktop"
echo "Open TAM Nexus from Applications. Check the offline history before Start."
