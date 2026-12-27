# NX-014 · Archive evidence in the Control Center

**Draft for synthetic acceptance.** The operator can select one reviewed snapshot,
inspect an original PDF page, and separately approve a single disclosure to a
deterministic local mock. No model, real notes tree or running service is needed.
The demonstration stops at human review.

[Trust decision](boundary.md) · [Dell playtest and rollback](dell.md) ·
[Verification and closeout](verification.md)

![Orbit calibration, cited evidence and a separate decimal check](screenshots/archive.png)

## Reproduce the result without installing

Use a disposable checkout of this candidate with the
[ARC-001 merge](https://github.com/TAM-Hiding/archive-v0/commit/f97da3affc0494b72289ec83226d48f8b4ba2901)
in a sibling directory named `archive-v0`. Use ordinary operator Python 3.12 on
Linux with Poppler's `/usr/bin/pdftoppm`. From the Nexus root run
`python3.12 -B -m tools.nx014_demo`. This exercises the real ARC index and
a temporary audit. It scripts the operator decisions **only** for the bundled
synthetic fixture. No original invocation, session or grant is needed.

| Operator action | Expected observation |
| --- | --- |
| Open Archive | Zero approvals. Only synthetic Orbit S1 can be selected. The second PDF stays locked. |
| Approve the displayed snapshot and search `#10-32` | Zero direct hits. The `10-32` probe finds a structural passage and its grid. Neither is an independent corroborating source. |
| Choose row 2, column 2 and Read cell | The exact string is `2.500` under Travel (mm). [Original PDF page 3](screenshots/original.png) shows printed K-7, including the Resin A footnote. The extraction estimate of 15 has no navigation role. |
| Review disclosure, then Deny | No bytes sent, no send budget used. Closing the dialog has the same effect. |
| Review again and Approve once | The [fresh review](screenshots/disclosure.png) binds the exact UTF-8 JSON and mock instance. The mock quotes the cited value. Decimal arithmetic gives two strokes × 2.500 mm = 5.000 mm, subject to the printed zero-load, axial, same-direction and no-slip conditions. |
| Search `1/4-20`, read row 3, column 2 and review | The `¼–20` probe finds [two column families](screenshots/ambiguous.png). The packed readings stay together. Their units, alignment and correction applicability are unknown. No calculation. |
| Revoke during a fresh preview | No new send. The source, pending approval, results and visible interpretation clear. Old citations cannot open. |

**Interpretation.** The mock copies an eligible quote or abstains. The response
validator checks a closed schema, request ID, exact selected reference, exact
numeric string, units, code and allowed uncertainty. A nearby citation or a
spurious grant, recommendation or extra field fails. A matching response
remains untrusted. The calculation uses the reviewed source string under a
fixture-specific rule. Its constant, conditions, geometry and provenance are
independently checked. No load recommendation, general PDF accuracy, reasoning
quality or engineering fitness follows.

## Implementation and limits

* [Reader](../../nexus/archive_reader.py) pins both Archive Python files before
  execution and ignores compiled cache files. Reader code comes from the sibling
  checkout in development or the two staged files with the Archive license on
  the desktop. ARC retains extraction and storage ownership. No change to Archive,
  embedding store or ingestion. The display uses local Poppler on the pinned PDF
  bytes over stdin, a checked physical page number and no live links. Labels are
  reviewed per page of this exact PDF. No arithmetic offset.
* [Scope](../../nexus/archive_scope.py) issues ARC v1 operations with a fixed
  document filter. The [planner](../../nexus/technical_query.py) retains original
  terms, probes up to 19 spellings and post-filters the original text. Separated
  fields can recall a candidate but never prove the relationship. No inferred
  digits, pitch or unit conversions. Literal non-designation searches are
  conservative. Very long gaps, wrong characters, words across structural
  boundaries and some forms of packed extraction can still miss.
* Follow the structural citation, its source, one neighbor per side and the
  stop exercise one additional step after its footnote. Cell selection requires
  the current search result and a one-based coordinate. A matching grid can
  use its unique structural twin. Preserve row and column headers, layout,
  caption, original text, coordinates, units, warnings, page estimate, printed
  label and context refs. No fuzzy table joins. Only the pinned Orbit row has
  a calculation rule. The conflicting Bypass source is exercised separately by
  direct reader tests and never approved in this UI.
* [Host](../../nexus/archive_host.py) owns one operator event loop and one
  volatile consumer. Budgets per host are 2,048 ARC requests, 4 MiB of serialized
  result arrays and eight dispatches, including uncertain sends. Up to eight
  results and 16 KiB per call. The reader conservatively reserves space for a
  complete next response. At top-K saturation or truncation, calculations stop.
  [Protocol](../../nexus/archive_protocol.py) limits the payload to 6,144 UTF-8
  bytes and the reply to 1,024. Oversized messages are rejected intact.
* A review expires after five minutes. A new review, search or cell request
  cancels a pending review. The send action consumes it before any exchange.
  Re-resolve and reconstruct the complete body and binding before and after
  recording a durable claim. Cancellation or revocation after delivery prevents
  acceptance. Reopening always starts empty. Separate simultaneous desktops
  have independent sessions. Close or revoke each one to withdraw all local
  access. Revocation cannot recall a previous disclosure, screenshot or output.
* Only private `~/.tam-nexus-archive/audit.sqlite3` persists on operator use.
  It records event order and time, operator, random session, generation,
  snapshot, review and payload or response digests. No body or reusable
  permission is restored. An unmatched uncertain event stays uncertain. No
  automatic retry, historical cleanup, schema upgrade or charge replenishment.
  A damaged or unavailable audit blocks new disclosure. The test audit is temporary.

## Next work

**NX-015** should compare separately authorized models on matched synthetic
questions. Score protocol, claim support, unsupported claims, abstention,
usefulness, timing and token counts independently. A live route would need its
own reviewed runner contract, verified instance and peer binding, final
revocation check, and explicit disclosure approval. Real source onboarding
requires its own selected-snapshot and page-verification workflow. Keep the
negative controls. Revisit Archive extraction separately only for demonstrated
failures that query planning cannot address.
