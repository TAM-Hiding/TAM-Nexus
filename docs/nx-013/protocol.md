# Model communication and validation

## What changes for the model

Nexus retains its version 1 investigation input and reasoning output in the coordinator. The compact version 2 view sends the approved objective, the supervisor's test identifier, baseline and control exit observations, scoped source status, limitations and offered profile. It names the deliberately modified control. Its exact change and the source files stay private. A process exit alone cannot identify a defect.

The coordinator verifies the original pinned demo pair, assigns `E1` to the baseline and `E2` to the control by work identity, and binds the full work/attempt/SHA-256 mapping, input digest and exact wire digest to the operational disclosure. This assignment is independent of the order of observations. Previewing a short label gives no authorization. New IDs are scoped to the invocation. The comparison fixture has a separate, pinned public input and evaluation ledger.

The response below is a **synthetic format example**. No live model produced it.

```json
{
  "version": 2,
  "invocation": 3,
  "hypotheses": [{
    "explanation": "The control may report a different volume for the same geometry.",
    "supporting": ["E1", "E2"],
    "contradictory": [],
    "uncertainty": "The exits alone cannot identify the failing assertion.",
    "verification": "Establish an independent baseline volume."
  }],
  "experiment": {
    "profile": "hero-cad-volume-crosscheck-v1",
    "purpose": "Measure the baseline.",
    "value": "Establish a reference for later comparison.",
    "evidence": ["E1"]
  }
}
```

The fixed alternative to an experiment object is `null`. The model cannot specify a target work, shell, command, grant or permission. Nexus resolves only the exact supplied labels, requires the baseline in a proposal and reconstructs the target from the original work. It separately runs the version 1 reasoning validator over the expanded result, including the 8 KiB bound. A schema-valid claim remains unverified. Proposals carry no permission to run.

## Generation and acceptance

The adapter uses the [pinned llama.cpp chat parser](https://github.com/ggml-org/llama.cpp/blob/171527522610996f5f0acf12334e185156ca8f44/tools/server/server-common.cpp#L1525-L1543) and its [native schema-to-grammar path](https://github.com/ggml-org/llama.cpp/blob/171527522610996f5f0acf12334e185156ca8f44/common/json-schema-to-grammar.cpp). The request's `response_format.type` is `json_schema`. Its nested schema specifies the invocation and protocol constants, closed objects, allowed references, profile, and bounded collections. No fallback to a weaker format, network endpoint or retry occurs. Compare with the explicitly selected legacy evaluation for the earlier JSON-object request. Native grammar behavior and reasoning quality still need verification on the commissioned service.

A complete HTTP response may fail several checks. Nexus records the first applicable fixed diagnostic code. HTTP status, length, header and framing errors are separate from a missing reply. New response diagnostics distinguish malformed UTF-8 or JSON, duplicate fields, invalid completion structure or usage, context overrun, truncated generation, unsupported tool requests, missing fields, wrong types, unexpected fields, schema or invocation mismatch, invalid text, excessive output, unknown or conflicting references and invalid experiment profiles. A length stop can mean a generation cap or context limit. Without supporting usage data the cause remains uncertain. Optional duration and throughput measurements are server claims. No parser excerpt is logged. A private raw capture, when explicitly selected, is untrusted diagnostic data. The original workstation invocation 3 has no raw capture and its specific rejection remains unknown.

## Reproduce the comparison offline

Use the [verified NX-012 tokenizer directory](../nx-012/context.md#stage-the-tokenizer). Run from the candidate root using the same invocation number for both local serializations. These commands read a published example and never access operational state or an inference endpoint.

```bash
set -euo pipefail
folder="$HOME/tools/nx012-tokenizer"
for variant in legacy compact; do
    python3.12 - "$variant" <<'PY' | python3.12 -I -S tools/check_qwen_context.py "$folder"
from hashlib import sha256
import json, pathlib, sys
from nexus import compact, demo_disclosure, model_adapter, reasoning
fixture = json.loads(pathlib.Path("examples/nx-008/engineering-handoff.json").read_text())
del fixture["followup_observations"]
request = reasoning.make_input(demo_disclosure.OBJECTIVE, 3, fixture, seconds=120)
body = compact.prepare(request) if sys.argv[1] == "compact" else model_adapter.prepare(request, seconds=120)
print(json.dumps(dict(invocation=3, payload=body.decode("ascii"),
                      payload_sha256=sha256(body).hexdigest(), budget=model_adapter.budget(120))))
PY
done
```

| Public input, invocation 3 | HTTP body bytes | ChatML prompt bytes | Qwen prompt tokens | Free after reserving 1,024 of 4,096 |
| --- | ---: | ---: | ---: | ---: |
| Version 1 | 5,146 | 4,708 | 2,062 | 1,010 |
| Version 2 | 2,793 | 1,424 | 292 | 2,780 |

Measured with the hash-pinned Qwen2.5-1.5B-Instruct tokenizer and tokenizers 0.22.2. The schema travels in the HTTP envelope outside the two ChatML messages. Version 2 reduced the rendered token count by 85.8%. The public replay differs from the historical Dell count of 2,063. This comparison measures prompt size only. It makes no speed, grounding or model-quality prediction. The compact path also rejects template markers and prompts whose conservative rendered byte bound plus generation reserve would exceed the approved context. It never shortens observations.
