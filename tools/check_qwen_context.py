"""Offline operator check for the pinned Qwen2.5 ChatML pilot. No Nexus state access."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

WHEEL = "369cc9fc8cc10cb24143873a0d95438bb8ee257bb80c71989e3ee290e8d72c67"
VOCAB = "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539"


def verified(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise SystemExit(f"Unexpected {path.name} digest")
    return data


def count(folder, plan):
    payload = plan["payload"].encode("ascii")
    body = json.loads(payload)
    budget = plan["budget"]
    messages = body["messages"]
    if (sha256(payload).hexdigest() != plan["payload_sha256"]
            or body["model"] != "nexus-pilot" or body["max_tokens"] != 1024
            or budget["max_tokens"] != 1024 or budget["context_tokens"] != 4096
            or [m["role"] for m in messages] != ["system", "user"]
            or "tools" in body or any("<|" in m["content"] for m in messages)):
        raise SystemExit("Unexpected payload or profile")
    # Exact no-tools, system + user branch of the pinned Qwen chat template.
    prompt = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages)
    prompt += "<|im_start|>assistant\n"
    vocab = verified(folder / "tokenizer.json", VOCAB)
    with TemporaryDirectory(dir=folder) as root:
        with ZipFile(BytesIO(verified(folder / "tokenizers.whl", WHEEL))) as wheel:
            wheel.extractall(root)
        sys.path.insert(0, root)
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_str(vocab.decode("utf-8"))
        tokenizer.no_truncation()
        tokens = len(tokenizer.encode(prompt).ids)
    spare = budget["context_tokens"] - tokens - body["max_tokens"]
    print(json.dumps({"payload_sha256": plan["payload_sha256"], "invocation": plan["invocation"],
                      "payload_bytes": len(payload), "prompt_bytes": len(prompt.encode("utf-8")),
                      "prompt_tokens": tokens, "reserved_tokens": body["max_tokens"],
                      "spare_tokens": spare}))
    if spare < 0:
        raise SystemExit("Context overflow. Stop before issuing an invocation.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit("Use python3.12 -I -S tools/check_qwen_context.py TOKENIZER_DIRECTORY")
    count(Path(sys.argv[1]), json.load(sys.stdin))
