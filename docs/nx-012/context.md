# Qwen pilot context check

> **Historical procedure.** Invocation 3 has already run. Both works have spent all three charges. Preserve the current database and backup. See the [physical closeout](README.md#physical-workstation-closeout) before using this record.

The Dell's first timeout does not establish context overflow. The development check used the official [Qwen2.5-1.5B-Instruct tokenizer and chat template](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/tree/989aa7980e4cf806f80c7fef2b1adb7bc71aa306) on the public NX-008 example, excluding its later follow-up. The no-tools template wraps system and user messages separately with ChatML role markers, appends an assistant generation prefix and includes its trailing newline. Rendering this branch matched the published Jinja template byte for byte. No model weights or inference were involved.

| Public replay | User JSON bytes | HTTP body bytes | Rendered prompt bytes | Prompt tokens | Reserved generation | Free in 4,096 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Invocation 2, 2 seconds | 3,993 | 5,144 | 4,706 | 2,060 | 1,024 | 1,012 |
| Invocation 3, 120 seconds | 3,995 | 5,146 | 4,708 | 2,062 | 1,024 | 1,010 |

The 65,536-byte reasoning input bound and 8,192-byte output bound protect buffers. Neither predicts model tokens. The HTTP envelope includes escaped JSON and sampling settings outside the rendered chat. Evidence references occur both in the observations and the explicit citation list. Both investigations carry their own runtime fingerprint, scope and source identity. The measured headroom supports retaining these fields and the existing schema. Keep 4,096 tokens, one slot and the 4 GiB ceiling. Stop on overflow or a template mismatch. Any later increase needs operator approval and a fresh memory check because additional context grows the key/value cache.

## Stage the tokenizer

In [workstation terminal A](workstation.md), fetch these two public, hash-locked files or use verified offline copies. This step accesses no evidence. The wheel is the CPython x86-64 Linux build of [Hugging Face tokenizers 0.22.2](https://pypi.org/project/tokenizers/0.22.2/). It is a trusted local counting dependency only. The helper verifies both files again before loading them, uses a private temporary directory and leaves the CAD and inference environments untouched. For a repeat check reuse the verified directory.

```bash
assets=$(mktemp -d)
curl -q -fsSL https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/resolve/989aa7980e4cf806f80c7fef2b1adb7bc71aa306/tokenizer.json -o "$assets/tokenizer.json"
curl -q -fsSL https://files.pythonhosted.org/packages/2e/76/932be4b50ef6ccedf9d3c6639b056a967a86258c6d9200643f01269211ca/tokenizers-0.22.2-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl -o "$assets/tokenizers.whl"
printf '%s  %s\n' c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539 "$assets/tokenizer.json" \
    369cc9fc8cc10cb24143873a0d95438bb8ee257bb80c71989e3ee290e8d72c67 "$assets/tokenizers.whl" | sha256sum -c -
folder=/home/nexus-runner/tools/nx012-tokenizer
sudo -u nexus-runner -H mkdir -m 700 "$folder"
for name in tokenizer.json tokenizers.whl; do
    sudo -u nexus-runner -H tee "$folder/$name" < "$assets/$name" >/dev/null
done
```

## Check the planned request

Use terminal B after confirming service identity, isolation and readiness. First send **only literal synthetic markers** to the local template and vocabulary endpoints. These probes test the two-role rendering, generation prefix, special tokens and BOS behavior of the actual GGUF. They do not submit a chat completion. Require identical output. Never pipe the plan into a service endpoint.

```bash
set -euo pipefail
probe_qwen() {
    curl -q --noproxy '*' --unix-socket /run/tam-nexus-inference/inference.sock \
        -fsS --max-time 5 --max-filesize 65536 -H 'Content-Type: application/json' \
        --data-binary "$2" "http://localhost/$1"
}
probe_qwen apply-template '{"messages":[{"role":"system","content":"S"},{"role":"user","content":"U"}],"response_format":{"type":"json_object"}}' |
    python3.12 -I -S -c 'import json,sys
if json.load(sys.stdin)["prompt"] != "<|im_start|>system\nS<|im_end|>\n<|im_start|>user\nU<|im_end|>\n<|im_start|>assistant\n":
    sys.exit("Unexpected chat template")'
probe_qwen tokenize '{"add_special":true,"parse_special":true,"content":"<|im_start|>system\nS<|im_end|>\n<|im_start|>user\nU<|im_end|>\n<|im_start|>assistant\n"}' |
    python3.12 -I -S -c 'import json,sys
if json.load(sys.stdin)["tokens"] != [151644,8948,198,50,151645,198,151644,872,198,52,151645,198,151644,77091,198]:
    sys.exit("Unexpected tokenization")'
```

Now count the exact local plan offline. No reservation or disclosure occurs. Keep the payload in the pipe, with shell tracing disabled. Require invocation 3, 1,024 reserved tokens and nonnegative remaining space. A changed payload invalidates this measurement. Compare the displayed digest with the preview before granting disclosure.

```bash
folder="$HOME/tools/nx012-tokenizer"
counts=$(python3.12 -m nexus --state "$state" reason plan 1 2 --deadline-seconds 120 |
    python3.12 -I -S tools/check_qwen_context.py "$folder")
printf '%s\n' "$counts"
planned_sha=$(python3.12 -I -S -c 'import json,sys
result=json.load(sys.stdin)
if result["invocation"] != 3:
    sys.exit("Unexpected invocation")
print(result["payload_sha256"])' <<< "$counts")
```

This measures the workstation's planned input with the official tokenizer. The synthetic probes cannot establish that every token boundary in the converted GGUF is identical. Compare the returned server usage with the local count when available. Keep `--no-context-shift` enabled to prevent the server discarding earlier evidence during generation. The [pinned context code](https://github.com/ggml-org/llama.cpp/blob/171527522610996f5f0acf12334e185156ca8f44/tools/server/server-context.cpp) rejects oversized generation prompts and stops at capacity without shifting. The [chat response](https://github.com/ggml-org/llama.cpp/blob/171527522610996f5f0acf12334e185156ca8f44/tools/server/server-task.cpp) can indicate exhaustion through `finish_reason=length` without a separate truncation field. Treat that response as incomplete. Do not retry.

## Reproduce the public measurement

From the candidate root with the staged directory in `folder`, run this offline. Substituting invocation 2 and 2 seconds reproduces the earlier envelope.

```bash
python3.12 - <<'PY' | python3.12 -I -S tools/check_qwen_context.py "$folder"
import hashlib, json, pathlib
from nexus import model_adapter, reasoning, demo_disclosure
packet = json.loads(pathlib.Path("examples/nx-008/engineering-handoff.json").read_text())
del packet["followup_observations"]
request = reasoning.make_input(demo_disclosure.OBJECTIVE, 3, packet, seconds=120)
body = model_adapter.prepare(request, seconds=120)
print(json.dumps(dict(invocation=3, payload=body.decode("ascii"),
                      payload_sha256=hashlib.sha256(body).hexdigest(), budget=model_adapter.budget(120))))
PY
```
