# NX-012 • Practical inference budgets

**Closed at Level 1.** The Dell received a complete live response within budget. Nexus rejected it during validation. The three charges on both original works are exhausted. Keep the existing state and the pre-NX-012 backup intact. The [deployment](workstation.md) and [context](context.md) instructions document the original commissioning run.

## Physical workstation closeout

The operator reported 142/142 strict tests passing on the Dell G16-7620 with Ubuntu 22.04, CPython 3.12.16 and Bubblewrap 0.13.1. The confined CPU service used llama.cpp and Qwen2.5-1.5B-Instruct Q4_K_M with four threads. The exact offline workstation count matched the server count. The public demonstration below uses a different payload.

| Invocation 3 measurement | Operator-reported value |
| --- | --- |
| Context and prompt | 4,096 capacity, 2,063 prompt tokens |
| Completion | 491 generated tokens, finish reason `stop` |
| Processing and generation | 17.054 s prompt, 21.871 s generation, 22.404 tokens/s |
| Total elapsed and response | 38.955 s, 2,091 bytes |
| Validation and transport | `model_response_invalid`, `response_rejected` |
| Service resources at shutdown | 883,625,984 bytes current memory, 157.902 s cumulative CPU time, peak memory unknown |
| External expenditure | $0 |

Level 1 (live transport) passed. Level 2 (reasoning contract) did not pass. Levels 3 (grounding) and 4 (engineering utility) remain unknown. The raw response was not retained. The digest and timing data cannot identify the exact validation failure. No engineering reasoning from invocation 3 was accepted.

Preserve invocation 1 as completed deterministic reasoning, invocation 2 as interrupted with uncertain transport, and invocation 3 as rejected after completed generation. Do not replay grants, restore counters or retry this comparison against the exhausted work. Use separately authorized evaluation fixtures for future communication tests.

### Test fixture correction

Under umask `0077`, the test's requested directory mode `0755` became `0700`, which correctly passed production checks. The isolated test now explicitly sets `0755` after creation. Development reproduced the original failure and verified the corrected test individually under both masks. On Debian 13 x86-64, Linux 6.18.64, CPython 3.12.16 and Bubblewrap 0.12.0, both strict runs passed all 142 tests with zero skips (15.077 s under `0022`, 15.065 s under `0077`).

```bash
(umask 0022 && NEXUS_REQUIRE_LINUX=1 python3 -m unittest discover -s tests -v)
(umask 0077 && NEXUS_REQUIRE_LINUX=1 python3 -m unittest discover -s tests -v)
```

## What changed

New `llama-unix-v1` invocations use 120 seconds by default. The operator can select an integer from 1 through 300 with `reason start --deadline-seconds`. This allows a bounded CPU pilot within the 15-minute service lifetime. The single measured latency is a commissioning observation. Deterministic, mock and pre-upgrade invocations retain two seconds. The fixed profile allows 1,024 generated tokens, 4,096 total tokens, 8,192 reasoning output bytes, three hypotheses, one optional proposal and three charges per selected investigation. The 32,768-byte HTTP body ceiling includes the outer completion envelope.

`reason plan 1 2` constructs the next live request from revalidated evidence and the fixed demo objective in a read-only transaction. Its local output contains the exact redacted payload. Pipe this directly to the offline counter. No endpoint lookup, charge or grant occurs. Use the resulting hash with `reason start --expected-payload-sha256` so an intervening change rolls back the reservation. Reusing the same command ID returns the earlier receipt, including a rejection. Replan and choose a new ID if the rejected inputs have changed.

New live grants use binding version 2. The deadline travels in the canonical input and the full budget is bound alongside the invocation, policy, work, input and payload hashes, implementation, destination and recipient UID. Preview and approve that exact disclosure separately. The coordinator commits the one-use claim before contact, verifies the connected UID and rechecks the grant and all bytes inside the send gate. One monotonic clock covers the claim, exchange, parsing and coordinator validation. A late acceptance rolls back the output, proposal and acceptance event together. Closing the socket cannot prove that remote computation ceased. A timeout or lost reply remains uncertain and fenced. Never retry it. Proposals from the model have no execution plan.

## Reading a result

Use `reason show 3` on the commissioned state. Inspect `status`, `reason`, `implementation`, `disclosure`, `transport_state` and `inference_response` together.

| Source | Fields and limits |
| --- | --- |
| Coordinator | Approved deadline in seconds, elapsed milliseconds from dispatch through the decision, termination code, actual complete HTTP body byte count and SHA-256. The clock excludes operator review and the final report read. |
| Server, advisory | `model` only for the public alias, `prompt_tokens`, `completion_tokens`, `prompt_ms`, `predicted_ms`, `predicted_per_second` in tokens/s, and allowlisted `finish_reason`. The approved alias alone cannot attest the loaded weights. |
| Unavailable | Missing timings and unknown fields remain null. Invalid token counts reject the response. External cancellation or process death can fence the row before measurements are saved, leaving the whole response null. |

A received response can fail schema validation. A completed invocation can still be poorly grounded. Review model output as unverified reasoning. No raw HTTP body, prompt log or unrestricted server label is added to the ledger. The optional context tool loads an independently hash-pinned native tokenizer into a short-lived operator process. It is separate from Nexus, the inference jail and the CAD runtime.

## State and verification record

The operator reported 124 strict passes on Ubuntu 22.04, Python 3.12.16 and Bubblewrap 0.13.1. HERO-CAD baseline and disposable control exited 0 and 1 with both scoped trees unchanged. Invocation 1 completed deterministically. The first live request, invocation 2, consumed grant 1 and ended in `model_timeout` with `outcome_uncertain`. No reasoning was accepted. Reported service memory was about 772 MiB before and 843 MiB afterward. Peak memory and generation progress are unknown. The operator stopped the server.

Development used Debian 13 x86-64, Linux 6.18.64, CPython 3.12.16 and Bubblewrap 0.12.0. Run `NEXUS_REQUIRE_LINUX=1 python3 -m unittest discover -s tests -v`. Base 58974ad93b6bc983a549bb42e3bd80d85297b58c passed 124 tests in 10.589 seconds. The candidate passed 142 in 14.818 seconds, zero skips. All 15 Bash blocks in the two guides passed syntax checks.

- Connected Unix socketpairs exercised actual byte transfer and peer credentials with synthetic HTTP responses and a substituted dial. A 2.1-second delay succeeded, a one-second deadline expired and a deliberately slow coordinator acceptance rolled back. Other tests cover cancellation, interrupted transmission, crash fencing, malformed or oversized replies, metrics, context overflow, stale plans, grants and exhausted budgets.
- A separate replay used the merged NX-011 code to create a disposable schema-7 ledger with fixture observations, a deterministic result and an injected live timeout. After migration, serialized reports for invocations 1 and 2, grants and charges compared byte for byte. The migration adds one nullable deadline column. The existing-state CLI refuses missing databases. Follow the quiescent backup and restricted rollback instructions before touching the Dell.
- The public Qwen replay measured 2,062 prompt tokens and 1,010 spare tokens after the generation reserve. No model inference ran here. The workstation results above supersede the initial readiness assessment.
- Independent review identified a privileged socket path race in the draft procedure and silent fixture database creation in existing-state mode. The guide now uses the original unprivileged service-owner ACL operation. Both stores require existing files in that mode. The second review confirmed closure. A test wrapper was also updated to forward the deadline argument.

## Deferred backlog • NX-013 Nexus Control Center

Build a lightweight operator interface for one-button startup and shutdown, automatic preflight, readiness and guarded stale-socket handling. Include model selection from the operator collection, explicit CPU and GPU profiles, service health, runtime and context utilization, an investigation activity feed, authorization inbox, persistent investigation and reasoning history, and a foundation for conversation. Route actions through existing coordinator contracts. Keep payload review, single-use authorization, failure visibility and independent human decisions intact. GPU execution, additional models and autonomous or multi-agent behavior remain outside this pass.
