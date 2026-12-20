# NX-013 · Nexus Control Center

**Status** — Implemented for desktop commissioning. Real service operation and model quality on the Dell remain open. Start with the [incremental installation and playtest](deployment.md). See [verification and independent review](verification.md) before granting service access.

![Offscreen Qt desktop with a simulated ready service](screenshots/overview.png)

[Conversation](screenshots/conversation.png) and [Evaluations](screenshots/evaluations.png) show fixture responses in the native application. The status banner identifies simulation.

## Durable state

PR #11 closed NX-012 at `73a61209fe0ab9c88463c31116ffdb0f0b74cb09`. Its verified main merge is `58cc6613935f0bb47313d9e40db5f7046faced1a`. The [Dell closeout](../nx-012/README.md#physical-workstation-closeout) remains authoritative. The 142-test physical run passed. Invocation 1 is deterministic. Invocation 2 timed out with uncertain delivery. Invocation 3 received 491 generated tokens after a 2,063-token prompt in 38.955 s. Transport passed, the reasoning contract failed, and grounding and usefulness are unknown. No raw response survived. Neither work has any charges left. No path here resets them.

## Decisions and operator workflow

- **Overview** starts, checks, restarts and stops the [approved CPU service](lifecycle.md). The native PySide6 client runs as the desktop operator. A bounded, single-request JSON pipe runs the coordinator as UID 1001. Only a standalone administrator-installed gate manages the fixed transient service as UID 999. It accepts four literal actions. Credentials, custom units, shell commands, model arguments and filesystem paths are absent from the bridge API.
- **Settings and Models** keep the charcoal palette, restrained cyan accents, 8–12 px rounded controls and scalable type. The desktop scans a selected collection locally. The [two approved profiles](profiles.md) select the same independently pinned jailed model. CPU allocations are switchable when stopped. Context and memory ceilings are displayed policy limits. No user-editable field can raise them.
- **Conversation** supports private or saved multiline turns, bounded non-streaming generation, cancellation and a separate review for each send. Nothing in text can dispatch a task. For engineering requests, explicitly switch to Investigations. A spoken or written claim by a model does not change the real capabilities shown in the interface.
- **Investigations and Approvals** show existing pilot work, verified handoffs, unverified interpretations, conclusions and proposal decisions. Only an eligible pair can reserve a new invocation. Reservation charges both works even if a later disclosure is denied. Disclosure binds the exact payload, full evidence mapping, operator profile, capture choice, UID, PID and systemd invocation ID. Closing the review grants nothing. Sending requires a separate confirmation. An experiment decision has no dispatch route in the desktop.
- **Evaluations** uses the [independent session ledger](sessions.md) and a fixed published replay. New comparison requests cannot spend operational grants or attach results to work. Compare legacy and [compact v2](protocol.md) on matched profiles. Review citation accuracy, unsupported statements and usefulness individually. A valid structure alone establishes none of these.
- **Diagnostics** displays observed service state, timings, rejection codes and explicitly retained private captures. The validation label on a raw body concerns parsing only. The final coordinator record determines acceptance. Content remains plain, untrusted text.

## Remaining work

Prioritize native commissioning and measured outcomes before adding capabilities. Record physical A–E results, rejection codes and usability feedback without prompts or raw replies. Then compare the two approved CPU allocations and the old versus compact format. Investigate only observed schema, readiness or interaction problems. Measure before changing context, model or backend.

Known limits include one approved artifact, an exclusive service identity, a 15-minute transient unit, a single non-streaming request per desktop client, manual assessment of claims, conservative chat byte limits, recent-history windows and no automatic recovery of uncertain work. The operational selector uses existing HERO-CAD work. New source intake remains the coordinator's responsibility. The pilot trusts the administrator, desktop operator and runner accounts. No protection is claimed against compromise of those accounts or the kernel.

Defer additional model provisioning, GPU profiles, streaming, full conversation memory, multi-agent orchestration, remote compute, voice, physical controls and wider execution privileges. Preserve the rounded desktop treatment in later passes. No canonical cross-project standard was verified during this pass. Keep these decisions, field notes, tests, review and backlog with the repository.
