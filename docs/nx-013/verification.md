# Verification and independent security review

## Reproduce

Run as a non-root Linux user with the normal strict sandbox prerequisites. Use the pinned desktop environment described in [deployment](deployment.md) for the second command. No model, privileged launcher or operational state is necessary.

```bash
set -eu
for mask in 0022 0077; do
    (
        umask "$mask"
        NEXUS_REQUIRE_LINUX=1 python3.12 -m unittest discover -s tests -v
        QT_QPA_PLATFORM=offscreen "$HOME/.local/share/tam-nexus/qt-6.8.3/bin/python" -m unittest discover -s desktop_tests -v
    )
done
```

Development host was Debian 13, Linux 6.18.64 x86-64, Python 3.12.16, Bubblewrap 0.12.0, PySide6 Essentials and shiboken6 6.8.3. The corrected NX-012 baseline passed 142/142 under both masks before implementation. The final runs used mandatory real Linux worker isolation and the offscreen Qt platform.

| Mask | Strict core | Qt integration | Failures / skips |
| --- | --- | --- | --- |
| 0022 | 190 in 17.549 s | 6 in 3.572 s | 0 / 0 |
| 0077 | 190 in 22.211 s | 6 in 3.983 s | 0 / 0 |

196 distinct tests. Controlled exchanges, temporary SQLite files and simulated systemd observations exercise approvals, recovery, evaluation isolation, operational handoff and rejection, inspections, identity and service controls. Qt tests navigate all eight sections down to 960×650, approve and deny requests, display plain text, inspect the engineering record, scan a local collection and verify shutdown. A real QProcess child exercises progress and EOF cancellation with the administrator launcher replaced. Set `NX013_SCREENSHOTS` to an existing private directory for labeled native fixture screenshots. An isolated venv also installed from the two locked wheels offline and correctly showed degraded status without a runner.

A schema-8 fixture with two works, six charges, three invocation outcomes and two disclosures passed the actual migration helper. Its original logical records survived unchanged and a fourth request failed. Schema-7 upgrade tests remain in the suite. No Dell database was accessed. The [pinned tokenizer comparison](protocol.md) measured 2,062 versus 292 tokens on the public replay. This measures input cost only.

## Review record

A separate read-only reviewer examined privileged service management, bridge commands, model discovery, capture retention, conversation and evaluation separation, compact mapping, cancellation and crash recovery.

1. A healthy endpoint could yield a ready indicator with unavailable coordinator records. Status now degrades on missing state. Session disclosures require the existing ledger and Stop remains independent. A regression removes the test ledger and checks these boundaries.
2. UID and PID alone could survive process-number reuse. The gate now exports the verified systemd invocation ID. Both binding paths compare it, and the connected peer still has to pass socket credentials. Tests change only the service instance and also change it between readiness and claim.
3. A parsed raw capture can precede a cancellation or failed authority check. Diagnostics and the guide explicitly separate format validation and final coordinator acceptance.

The second review confirmed the two material corrections, ran 50 focused checks, inspected the deployment and privilege boundary, verified wheel hashes and reviewed installer syntax and gate compatibility with Python 3.10 syntax. No further material source issue was reported. No UI process runs as administrator. The only inherited operator privilege is the ability to issue fixed requests as the trusted desktop account. Avoid broad sudo rules and writable installed imports.

## Acceptance boundary

Level A has development regression and migration evidence. B requires real systemd, sudoers, ACL, jail, health, stale endpoint, shutdown and confinement verification on the Dell. C and D require actual conversation and structured neural inference. E has native offscreen visual and behavioral evidence, with desktop launcher, display scaling and physical usability to verify. No privileged installation, model inference, operator-state mutation, experiment execution or paid service was used in NX-013 development.
