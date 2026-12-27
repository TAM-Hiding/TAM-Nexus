"""Private, removable raw responses. Separate from the evidence store and ledger."""

from contextlib import contextmanager
import fcntl
import hashlib
import os
import re
import stat

from .model_adapter import MAX_RESPONSE
from .storage import private_directory

MAX_ENTRIES = 64
KEY = re.compile(r"[A-Za-z0-9_-]{1,80}")
CLASSIFICATIONS = ("validated", "rejected", "unvalidated")


def _name(key):
    if type(key) is not str or not KEY.fullmatch(key):
        raise ValueError("invalid_capture_key")
    return key + ".capture"


def _private(info, kind):
    if (not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
        raise ValueError("unsafe_capture_store")


@contextmanager
def _directory(root, *, create=False):
    folder = private_directory(root, create=False) / "diagnostic-captures"
    if create:
        folder.mkdir(mode=0o700, exist_ok=True)
    try:
        fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    except FileNotFoundError:
        if create:
            raise
        yield None
        return
    try:
        _private(os.fstat(fd), stat.S_ISDIR)
        # Serialize quota, publication and deletion across independent bridge calls.
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            os.unlink(".pending", dir_fd=fd)
        except FileNotFoundError:
            pass
        yield fd
    finally:
        os.close(fd)


def _keys(folder):
    with os.scandir(folder) as items:
        for item in items:
            if item.name.endswith(".capture"):
                yield item.name.removesuffix(".capture")


def _load(folder, key, *, include_text=False):
    if folder is None:
        raise FileNotFoundError("capture_missing")
    name = _name(key)
    _private(os.stat(name, dir_fd=folder, follow_symlinks=False), stat.S_ISREG)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        _private(info, stat.S_ISREG)
        header = stream.readline(128).decode("ascii").split()
        raw = stream.read(MAX_RESPONSE + 1)
    if (len(header) != 3 or header[0] != "NX1" or header[1] not in CLASSIFICATIONS
            or len(raw) > MAX_RESPONSE or hashlib.sha256(raw).hexdigest() != header[2]):
        raise ValueError("corrupt_capture")
    entry = {"key": key, "classification": header[1], "size_bytes": len(raw),
             "sha256": header[2], "created_ns": info.st_mtime_ns}
    if include_text:
        # Preserve bytes on disk. Escape control and direction-changing characters in the viewer.
        text = raw.decode("utf-8", errors="backslashreplace")
        entry["text"] = "".join(c if c.isprintable() or c in "\n\t" else ascii(c)[1:-1] for c in text)
    return entry


def save(root, key, raw, classification):
    """Caller must check the exact request's capture opt-in before supplying bytes."""
    name = _name(key)
    if type(raw) is not bytes or len(raw) > MAX_RESPONSE or classification not in CLASSIFICATIONS:
        raise ValueError("invalid_capture")
    with _directory(root, create=True) as folder:
        for count, previous in enumerate(_keys(folder), 1):
            if previous == key:
                raise ValueError("capture_exists")
            if count >= MAX_ENTRIES:
                raise ValueError("capture_store_full")
        header = f"NX1 {classification} {hashlib.sha256(raw).hexdigest()}\n".encode("ascii")
        fd = os.open(".pending", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(header)
                stream.write(raw)
                stream.flush()
                os.fsync(fd)
            os.rename(".pending", name, src_dir_fd=folder, dst_dir_fd=folder)
            os.fsync(folder)
        except BaseException:
            try:
                os.unlink(".pending", dir_fd=folder)
            except FileNotFoundError:
                pass
            raise
        return _load(folder, key)


def list_entries(root):
    with _directory(root) as folder:
        if folder is None:
            return []
        entries = []
        for key in _keys(folder):
            if len(entries) >= MAX_ENTRIES:
                raise ValueError("capture_store_over_limit")
            try:
                entries.append(_load(folder, key))
            except ValueError:
                # Keep a damaged record visible for deletion. Do not read or follow unsafe files.
                info = os.stat(_name(key), dir_fd=folder, follow_symlinks=False)
                _private(info, stat.S_ISREG)
                entries.append({"key": key, "classification": "corrupt", "size_bytes": info.st_size,
                                "sha256": None, "created_ns": info.st_mtime_ns})
        return sorted(entries, key=lambda row: row["created_ns"], reverse=True)


def read(root, key):
    with _directory(root) as folder:
        return _load(folder, key, include_text=True)


def delete(root, key):
    name = _name(key)
    with _directory(root) as folder:
        if folder is not None:
            try:
                _private(os.stat(name, dir_fd=folder, follow_symlinks=False), stat.S_ISREG)
                os.unlink(name, dir_fd=folder)
                os.fsync(folder)
                return {"key": key, "deleted": True}
            except FileNotFoundError:
                pass
        return {"key": key, "deleted": False}
