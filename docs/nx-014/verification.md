# NX-014 · Verification and work-order closeout

26 December 2026 Pacific. **Development gate passed for the synthetic mock.**
The candidate is for draft review. No merge, branch deletion, model download,
live inference, operational experiment, private corpus access, workstation
deployment or external spend. Physical NX-014 acceptance is open.

## Provenance

Before branching, GitHub reported both prerequisites merged. Fresh main
checkouts matched the order. Each merge tree equaled its reviewed second
parent tree. No intervening main changes were present at recheck.

| Repository | Main and reviewed parent | Tree and observed checks |
| --- | --- | --- |
| [Nexus #12](https://github.com/TAM-Hiding/TAM-Nexus/pull/12#issuecomment-8109915156) | `b4698422832e307f39f54b99ccb5c31d6e993550` from `5de455db05526f1eb74b4aeae357d0f846c729be` | `10cc83bf0419a850576b64787911261e0d49daef` · no push Actions run or combined status entries returned |
| [Archive #47](https://github.com/TAM-Hiding/archive-v0/pull/47#issuecomment-8109915362) | `f97da3affc0494b72289ec83226d48f8b4ba2901` from `2f73b2c5d4bd46a1c4d69ff880c6297b6c6ae638` | `9b773aeaa6da00c541ab65e6bac782e3db8d60d9` · [post-merge run succeeded](https://github.com/TAM-Hiding/archive-v0/actions/runs/52045125483) |

Nexus branch `feature/nx-014-archive-grounding`. The [trust decision](boundary.md)
was committed first at local `a06967735b034dc98d211b77366c8b9bc6424f2a`
and published as `e1990ddc46e350bd1f0d333aea3b9246ed8a74ab`.
The tested local implementation `8e451d1471187237897392e007e65229a19f7677`
and published implementation `eaba6e06e1806fa7a45765bd14ca979754a26cdb`
share Git tree `95d51b4ac7f4df625a54fddf58b15909b4a5a690`.
Direct Git push lacked credentials. GitHub's connected Git data API created
the equivalent commits and each tree ID was checked before publication.
The draft description records the exact publication head after documentation.
Archive is unchanged. No ARC-002 candidate or extractor modifications were needed.
Its prior 243-test record belongs to ARC-001. This pass used the pinned reader
directly and did not repeat the separate Archive application suite or benchmark.

## Local evidence

Debian 13 x86-64, Linux 6.18.64, CPython 3.12.16, Bubblewrap 0.12.0,
Poppler 25.03.0, PySide6 Essentials and shiboken6 6.8.3. Qt ran offscreen.
The baseline ran before implementation, in the same environment. Both discovery
commands preserved all original tests. Every row has zero failures and skips.

| Revision | umask | Strict Linux | Native Qt | Mock demo wall time |
| --- | --- | --- | --- | --- |
| NX-013 main | 0022 | 190 in 22.640 s | 6 in 6.028 s | — |
| NX-013 main | 0077 | 190 in 21.523 s | 6 in 4.994 s | — |
| NX-014 implementation | 0022 | 224 in 19.258 s | 13 in 13.575 s | 0.291 s |
| NX-014 implementation | 0077 | 224 in 18.214 s | 13 in 14.998 s | 0.271 s |

237 distinct tests, repeated under both masks. An earlier local pass at
`9225581a2ee0dce4d07acbeca50ee9a606cd8c3e` passed 222 + 13 per mask before
the final process-exit and ARC-withdrawal regressions. The demo timing includes
a local PDF render. No neural model latency, tokens, throughput or usefulness
were measured.

### Reproduction

Use a disposable Nexus tree, the sibling Archive checkout described in
[the Dell guide](dell.md), the existing [strict Linux prerequisites](../nx-003/README.md)
and Poppler utilities. Run as a non-root operator distinct from the two service
accounts. The test virtual environment below is a fresh development directory.

```bash
set -eu
python3.12 -m venv ../nxenv
../nxenv/bin/python -m pip install --only-binary=:all: --require-hashes -r deploy/requirements-desktop.txt
../nxenv/bin/python -m pip check
for mask in 0022 0077; do
    (
        umask "$mask"
        NEXUS_REQUIRE_LINUX=1 python3.12 -B -m unittest discover -s tests -v
        QT_QPA_PLATFORM=offscreen ../nxenv/bin/python -B -m unittest discover -s desktop_tests -v
        time python3.12 -B -m tools.nx014_demo
    )
done
bash -n deploy/install-desktop.sh
desktop-file-validate deploy/tam-nexus.desktop
git diff --check b4698422832e307f39f54b99ccb5c31d6e993550 HEAD
```

The pinned Qt venv passed pip check. Desktop entry validation exited successfully
with the inherited two-main-category hint. The offscreen plugin emitted routine
size-hint notices. For the four [captures](screenshots/) use an empty directory
and `QT_QPA_PLATFORM=offscreen NX014_SCREENSHOTS="$folder" ../nxenv/bin/python -B -m unittest desktop_tests.test_archive_panel -v`.
Capture IDs and expiry times vary. The SVG reproduces all three prior polygon
coordinates and colors. A temporary-home test runs the isolated launcher, reads
the icon, checks the installed paths and restores the prior launcher bytes. A
separate rehearsal used the real Git archives at both pins, the same staging
functions, a temporary home and a disposable Qt venv. It opened page 3, completed
the mock calculation, and restored the original entry on both masks. No real
Applications menu, administrator unit or workstation path was switched.

Fixture regeneration used ReportLab 4.4.10 only during authoring and verification.

```bash
tmp=$(mktemp -d)
python3.12 -B tools/make_nx014_reference.py "$tmp/demo"
diff -qr examples/nx-014/notes "$tmp/demo/notes"
```

The regenerated files matched. Poppler text positions confirmed every Orbit
cell box, footnote and footer label. The UI capture test compared its displayed
image against a fresh render of physical page 3. The extraction estimate 15
never selected a page. The clear exercise gave 5.000 mm, while packed readings,
missing evidence and conflicting or unsupported inputs withheld arithmetic.

## Trust review and remaining limits

* Implementation self-review and collaborative regression tests, without a
  separate formal review or security certification. The grid route initially
  lacked the passage's exercise conditions. Both routes now attach the same
  reviewed parent, row footnote and following exercise. Missing or truncated
  support blocks calculation. The final pass also checks the live ARC grant
  after recording an uncertain claim. An abrupt child-process exit leaves the
  audit and no usable pending consent. The legacy installer exits before any
  NX-013 provisioning step on this branch.
* A real Bubblewrap worker could open neither synthetic source nor the operator
  audit. Existing Linux tests retained network, descriptor, filesystem and
  process containment. The mock runs in the trusted desktop. There was no
  claim of live model confinement based on this test. Existing bridge,
  lifecycle gate, sudoers, jailed adapter, session storage and coordinator
  schema have zero diff. The two service identities cannot create this host.
* Tests exercised source drift, link substitution, budget limits, revoked or
  invented references, duplicate keys, malformed and oversized replies, expired
  and changed reviews, denial, cancellation, loss of acknowledgement, conflicting
  sources and inert document instructions. The control PDF is a genuine hit
  only when deliberately admitted in a separate test index. No control value or
  marker was present in the approved mock body.
* Existing migration fixtures preserved the completed deterministic invocation,
  timeout with uncertain delivery and rejected response. Six charges remained
  across works 1 and 2. A fourth request was refused. This is fixture evidence.
  Actual historical rows, individual ACLs and service properties on the Dell
  were not reinspected. The two earlier live comparisons failed reasoning
  quality even when their structure passed. This mock provides no revised
  assessment of those results.

Next steps are [operator acceptance](dell.md) followed by the separately scoped
[NX-015 evaluation](README.md#next-work). Keep private material out of reports.
