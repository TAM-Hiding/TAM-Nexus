"""Operator-only adapter for the two hash-pinned ARC-001 Python sources."""
from hashlib import sha256
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import os
from pathlib import Path
import stat
import subprocess
import sys
from threading import Lock

from .profiles import _collection
from .storage import digest

ROOT = Path(__file__).absolute().parents[1]
NOTES = ROOT / "examples/nx-014/notes"
ARC_REVISION = "f97da3affc0494b72289ec83226d48f8b4ba2901"
PINS = {
    "retrieval_sources": "d5e476b935f9c76cdec7681e4c5899a79dedcec17cd7324c722f31d9f23854fc",
    "retrieval": "be01d757eead14351a27750f0d5de92bb9550272f08cd8e18f65845eccd4c2d7",
}
FILES = ("metadata.json", "source.pdf", "cleaned_text.txt", "structural_index.json", "table_layout.json")
SNAPSHOT = "1baed4bbc96223aff047cfda68dcbfc6154f365264f312085300590a0aca1c34"
PDF_HASH = "7f5f60633278cd21c60c34d7c72389b700648d3e307f8d662a48939add48adf0"
PREFIX = "orbit:5df035fd56b061d32b809c242ce5cd144096fc19d16286833312db0da8d29ec6:"
PRINTED = {1: "i", 2: "ii", 3: "K-7", 4: "R-2"}  # Reviewed only for this exact PDF.
_IMPORT = Lock()


def require(ok, code):
    if not ok:
        raise ValueError(code)


def _read(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
    with os.fdopen(fd, "rb") as src:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                info.st_size <= 1024 * 1024, "invalid_archive_file")
        data = src.read(info.st_size + 1)
        require(len(data) == info.st_size, "invalid_archive_file")
        return data


class _PinnedSource(SourceFileLoader):
    """Load only the checked source bytes, never a cached .pyc or a namesake on sys.path."""
    def get_code(self, fullname):
        with _collection(Path(self.path).parent) as directory:
            source = _read(directory, fullname + ".py")
        require(sha256(source).hexdigest() == PINS[fullname], "archive_reader_changed")
        return self.source_to_code(source, self.path)


def _module(directory, name):
    loader = _PinnedSource(name, str(directory / (name + ".py")))
    module = module_from_spec(spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


def index_class():
    # The installed distribution stages just the two readers. In development use
    # a separate checkout, never an Archive web application or a notes directory.
    directory = ROOT / "arc001"
    if not directory.exists():
        directory = ROOT.parent / "archive-v0"
    try:
        with _IMPORT:
            require("retrieval_sources" not in sys.modules, "archive_reader_collision")
            # ARC-001 uses one absolute import. Keep its alias local to initialization.
            sys.modules["retrieval_sources"] = _module(directory, "retrieval_sources")
            try:
                return _module(directory, "retrieval").ArchiveIndex
            finally:
                del sys.modules["retrieval_sources"]
    except OSError:
        raise ValueError("archive_reader_unavailable") from None


def snapshot():
    # Do not enumerate sibling documents. Verify all inputs before ARC parses
    # its fixed inline manifest and again before exposing an approved result.
    with _collection(NOTES / "_archive_data/documents/orbit") as directory:
        data = {name: _read(directory, name) for name in FILES}
    hashes = {name: sha256(raw).hexdigest() for name, raw in data.items()}
    require(digest(hashes) == SNAPSHOT and hashes["source.pdf"] == PDF_HASH, "archive_snapshot_changed")
    return data["source.pdf"]


def render(pdf, physical):
    require(type(physical) is int and physical in PRINTED and sha256(pdf).hexdigest() == PDF_HASH,
            "archive_page_unavailable")
    try:
        # A reviewed, size-limited PDF over stdin. No URL, file argument or
        # link activation. Only one physical page is emitted to stdout.
        proc = subprocess.run(
            ["/usr/bin/pdftoppm", "-f", str(physical), "-l", str(physical),
             "-singlefile", "-scale-to", "1300", "-png", "-"],
            input=pdf, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
            timeout=5, cwd="/", env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    except (OSError, subprocess.SubprocessError):
        raise ValueError("archive_page_unavailable") from None
    require(proc.stdout.startswith(b"\x89PNG\r\n\x1a\n") and len(proc.stdout) <= 8 * 1024**2,
            "archive_page_unavailable")
    return proc.stdout
