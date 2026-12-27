# NX-014 · Dell synthetic playtest

The existing NX-013 desktop, runner, service unit gate, jail, ledgers and Qt
environment stay in place. This is a future operator playtest. No deployment
or real inference has been performed or authorized here.

## Before switching

As `strgzr`, close other clients and confirm the approved service is stopped.
Inspect the three original outcomes and zero remaining charges in Investigations
first. Stop on a discrepancy. Leave the existing Archive checkout alone. After
review, use the **full draft head** from GitHub in place of the placeholder.

```bash
set -euo pipefail
umask 077
candidate=REPLACE_WITH_REVIEWED_FULL_HEAD
stage=$(mktemp -d "$HOME/nx014-review.XXXXXXXX")
echo "Keep this review folder for rollback: $stage"
cd "$stage"
git clone --single-branch -b feature/nx-014-archive-grounding https://github.com/TAM-Hiding/TAM-Nexus.git
git clone --no-checkout https://github.com/TAM-Hiding/archive-v0.git
git -C archive-v0 checkout --detach f97da3affc0494b72289ec83226d48f8b4ba2901
cd TAM-Nexus
test "$(git rev-parse HEAD)" = "$candidate"
test -z "$(git status --porcelain)"
git diff --stat b4698422832e307f39f54b99ccb5c31d6e993550 HEAD
less deploy/upgrade-desktop.py deploy/desktop-nx014.py deploy/tam-nexus.desktop
qt="$HOME/.local/share/tam-nexus/qt-6.8.3/bin/python"
test "$(id -un)" = strgzr
test -x "$qt"
test -x /usr/bin/pdftoppm
test -x /usr/bin/pdftotext
test ! -e "$HOME/.local/share/tam-nexus/nx014"
"$qt" -IB -c 'import PySide6, nexus; print(PySide6.__version__, nexus.__file__)'
sha256sum "$HOME/.local/share/applications/tam-nexus.desktop"
python3.12 -B -m tools.nx014_demo
QT_QPA_PLATFORM=offscreen "$qt" -B -m unittest discover -s desktop_tests -v
```

Expect Qt 6.8.3, the original `/opt/tam-nexus/nx013` module, the NX-013
launcher digest `f537d2188e1817cc05808d073254f6012742cb1499ed683b19f26966bfbd85a0`,
a successful demo ending with two mock sends, and 13 passing Qt tests. Check
trusted ownership, ACLs and no unexpected links or writers on the local paths.
Keep the original backups. No coordinator backup or migration is needed for a
launcher switch. Do not run the old installer, change sudoers, grant the runner
Archive access or use the historical migration helper.

## Operator switch and checks

Only after separate authorization, from the same reviewed tree run
`python3.12 -ISB deploy/upgrade-desktop.py "$candidate"`. This exports the
committed client, public fixtures and pinned reader pair to the private
`~/.local/share/tam-nexus/nx014` directory. It saves the old entry as
`previous.desktop`, checks the isolated new launcher and icon offscreen and
atomically replaces just the desktop entry. An interrupted or pre-existing
install requires inspection. Keep both trees and compare the active entry
with the staged and previous entries before acting.

1. Launch from Applications. Verify the same N in the launcher and window,
   Offline status and unchanged history. Leave the service stopped.
2. Open **Archive**. Expect zero approvals. Approve only Orbit S1. Search
   `#10-32`, read row 2 column 2, and open PDF page 3. Check K-7, the exact
   travel, Resin A and footnote A against the original.
3. Review the mock destination and exact body. Deny once. Review again,
   approve once, then check the quote and separate 5.000 mm calculation.
   Search `1/4-20` and check row 3 column 2 stays ambiguous.
4. Choose **Revoke source** during another disclosure review. Expect no
   result, zero approvals and cleared evidence. Close, reopen and confirm
   no grant survived. Recheck the three old outcomes, exhausted allowance,
   saved chats and evaluation history. Report only synthetic outcomes or
   error codes. Stop on any unexpected source, live destination or charge.

## Rollback

Close all clients. From the same reviewed tree run
`python3.12 -ISB deploy/upgrade-desktop.py rollback`. This checks the current
entry and the prior digest before restoring the old launcher. It leaves the
staged tree, operator audit, original backups and both runner ledgers intact.
Reopen offline and verify the prior desktop and histories. Do not restore
an older ledger, retry an uncertain send or remove any branch.
