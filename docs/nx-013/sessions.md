# Conversation and fixture evaluations

Start the approved CPU service and check readiness. In **Conversation**, enter “Howdy, TAM. What are you capable of right now?” and review the actual messages, model, UID, deadline and capture choice. Approve one send or deny it. A completed response is plain model text. A claim about opening a repository, performing a test or modifying a file has no operational effect. For engineering work use **Investigations** and its separate approval workflow.

## Privacy and limits

- Each new conversation has 32 requests. Each new evaluation has 16, including local checks. An approved dispatch consumes a charge regardless of outcome. A preview or denial consumes none. One request can run at a time in the session ledger.
- Private chat leaves message and response text in desktop memory. Its owner-only ledger retains request digests, decisions, timestamps, recipient, profile, budget, outcome and available measurements. Saved chats retain the exact reviewed input, including denied drafts, and accepted replies. Select persistence before starting a new conversation. Saved turns are sent again only inside a reviewed payload. The conservative chat guard counts UTF-8 bytes across the entire ChatML rendering as a token upper bound, then reserves generation capacity. Start a new conversation on overflow. No history is silently clipped.
- Evaluation stores the exact request and validated result. Delete a session to remove its ledger entries. Optional diagnostic captures are independent owner-only files and require separate deletion in **Diagnostics**, including captures from private chats. A digest or record deletion does not erase pre-existing backups.
- The UI lists up to 50 recent sessions. The session view returns up to 64 recent records. New sessions have separate IDs and no import, attachment or promotion route to an engineering ledger.

## Evaluation playtest

Open **Evaluations**. Each choice has an independent review and approval. The two local negative tests run with the service stopped. A local pass verifies coordinator behavior only.

| Task ID | Procedure and interpretation |
| --- | --- |
| `chat` | Send the fixed greeting and check the model describes its actual limits. |
| `structured` | Check a single JSON status against a fixed schema. |
| `evidence` | Ask which synthetic test failed. Both E1 and E2 are known labels. Only E2 is correct. Inspect `selection_correct` separately from schema acceptance. |
| `comparison` | Ask for an interpretation of the published baseline and deliberately modified control with compact labels and constrained JSON. Check each citation, uncertainty and factual claim. |
| `legacy` | Compare the previous full-reference, JSON-object-only prompt using the same published observations. The two calls have different invocation numbers. |
| `uncertainty` | Ask what cannot be inferred from two exit statuses. |
| `proposal` | Ask whether the offered independent measurement could reduce uncertainty. No proposal in this ledger can execute. |
| `invalid_reference` | The local validator must reject a synthetic compact answer citing E3. |
| `context_limit` | The local chat guard must refuse a 4,096-byte synthetic message plus template and generation reserve. |
| `cancellation` | Approve the counting exercise, then press Cancel during generation. Inspect the interrupted record. A response that finished first remains completed. |

The engineering fixture is the repository's [NX-008 example](../../examples/nx-008/engineering-handoff.json), SHA-256 `4a338d06ef7074c6cab140e33263cfa0cafee6cb1ea448796f735f8ce587baa2`. The later cross-check is omitted. The coordinator rebuilds the fixed input and resolves references against that same hash-pinned file. This is a replay of a published example. It neither opens the workstation investigations nor verifies their private artifacts. No new result is evidence about the original exhausted case.

Compare like tasks and profile versions. Inspect token counts, prompt and generation durations, throughput, elapsed time, and the accepted/rejected split among complete responses. List timeouts, cancellations, missing metrics and local tests separately. Assess live replies for citation correctness, unsupported claim count and usefulness. A missing rating is unknown. Host memory shown elsewhere is a separate observation. The session record does not attribute peak memory to an individual response.

## Dispatch and recovery

The unprivileged bridge owns `sessions.sqlite3` beside the existing coordinator database. This ledger has no foreign keys into engineering work, execution commands or grants. A five-minute preview binds one random session and request ID, exact payload hash, fixed profile, task, capture decision, UID, PID and systemd service invocation ID. A reused PID cannot transfer approval to a restarted unit. A new preview supersedes the old one in that session. A service restart or profile change requires a fresh review. The caller cannot supply a path, command, replacement model prompt for an evaluation or an operational investigation ID.

The coordinator commits the grant, budget debit and uncertain claim before connecting. The adapter checks socket credentials and the send gate checks cancellation and expiry. Cancelling closes the exchange and fences acceptance. It cannot prove what a server already processed. After a coordinator crash, confirm no active request remains, then use the recovery control to fence abandoned dispatches. Never repeat an uncertain request automatically. Controlled regression fixtures use synthetic responses and provide no live-model acceptance result.
