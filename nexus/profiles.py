"""Fixed CPU profiles and unprivileged, informational model collection discovery."""

from contextlib import contextmanager
import hashlib
import os
import stat
import struct

from . import model_adapter, reasoning
from .storage import encode

MODEL_SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
ENGINE_SHA256 = "802708e91703658d9c93d073bd2a168b0f4616aa8fe274fe7fa1087199ed1fd7"
THREADS = {"cpu-2": 2, "cpu-4": 4}
MAX_SCAN_BYTES = 4 * 1024**3


def get(profile_id="cpu-4", deadline_seconds=120):
    """Only the profile ID and bounded invocation deadline are caller choices."""
    if type(profile_id) is not str or profile_id not in THREADS:
        raise ValueError("unsupported_model_profile")
    return {
        "version": 1, "id": profile_id, "name": "Qwen2.5-1.5B-Instruct", "quantization": "Q4_K_M",
        "model": model_adapter.MODEL_ALIAS, "model_path": "/model/pilot.gguf", "model_sha256": MODEL_SHA256,
        "engine": "llama.cpp", "engine_path": "/bin/llama-server", "engine_sha256": ENGINE_SHA256,
        "backend": "cpu", "threads": THREADS[profile_id], "memory_bytes": 4 * 1024**3,
        "context_tokens": model_adapter.CONTEXT_TOKENS, "max_tokens": model_adapter.MAX_TOKENS,
        "deadline_seconds": reasoning.live_seconds(deadline_seconds),
        "structured_output": "json_schema", "tasks": ["chat", "evaluation", "investigation"],
    }


def validate(profile):
    """Reconstruct from policy, rejecting even type substitutions such as 1.0 for 1."""
    if type(profile) is not dict:
        raise ValueError("invalid_model_profile")
    expected = get(profile.get("id"), profile.get("deadline_seconds"))
    if encode(profile) != encode(expected):
        raise ValueError("model_profile_changed")
    return expected


@contextmanager
def _collection(directory):
    # Do not resolve symlinks under a path chosen in the desktop. Pin each directory.
    path = os.fspath(directory)
    if type(path) is not str or not path.startswith("/") or any(
            part in ("", ".", "..") for part in path[1:].split("/")):
        raise ValueError("invalid_model_directory")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    parent = os.open("/", flags)
    try:
        for part in path[1:].split("/"):
            child = os.open(part, flags, dir_fd=parent)
            os.close(parent)
            parent = child
        yield parent
    finally:
        os.close(parent)


def _label(name):
    # Display only. Never return a selectable path or interpret a filename as metadata.
    label = []
    for char in name:
        if char in "<>&":
            label.append(f"\\u{ord(char):04x}")
        elif not char.isprintable():
            label.append(ascii(char)[1:-1])
        else:
            label.append(char)
    return "".join(label)


def _inspect(folder, name, remaining):
    result = {"name": _label(name), "size_bytes": None, "sha256": None, "status": "invalid",
              "quantization": None, "profiles": []}
    seen = 0
    try:
        entry = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1:
            return result, seen
        fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=folder)
        with os.fdopen(fd, "rb", buffering=0) as stream:
            info = os.fstat(fd)
            if not os.path.samestat(info, entry) or not stat.S_ISREG(info.st_mode):
                return result, seen
            result["size_bytes"] = info.st_size
            if info.st_size > remaining:
                result["status"] = "over_limit"
                return result, seen
            header = stream.read(24)
            seen = len(header)
            if seen != 24:
                return result, seen
            magic, version, tensors, metadata = struct.unpack("<4sIQQ", header)
            if magic != b"GGUF" or version not in (2, 3) or not tensors or not metadata:
                return result, seen
            digest = hashlib.sha256(header)
            while seen < info.st_size:
                block = stream.read(min(1024**2, info.st_size - seen))
                if not block:
                    return result, seen
                seen += len(block)
                digest.update(block)
            after = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if (not os.path.samestat(info, after) or info.st_ctime_ns != after.st_ctime_ns
                    or info.st_size != after.st_size):
                return result, seen
            result.update(sha256=digest.hexdigest(), status="unapproved")
            if result["sha256"] == MODEL_SHA256:
                result.update(status="matched", quantization=get()["quantization"], profiles=list(THREADS))
    except OSError:
        # A raced, unreadable or unsafe file is never associated with a profile.
        result["status"] = "invalid"
    return result, seen


def discover(directory):
    """Scan one desktop collection. No recursion, model loading or coordinator access."""
    names = []
    with _collection(directory) as folder:
        with os.scandir(folder) as entries:
            for index, entry in enumerate(entries):
                if index >= 4096:
                    raise ValueError("model_collection_too_large")
                if entry.name.lower().endswith(".gguf"):
                    names.append(entry.name)
                    if len(names) > 64:
                        raise ValueError("too_many_model_candidates")
        remaining = MAX_SCAN_BYTES
        results = []
        for name in sorted(names):
            result, seen = _inspect(folder, name, remaining)
            results.append(result)
            remaining -= seen
        return results
