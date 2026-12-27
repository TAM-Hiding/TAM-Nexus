"""Stage a reviewed operator-only overlay. Switch just the existing desktop entry."""
from hashlib import sha256
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

BASE = "b4698422832e307f39f54b99ccb5c31d6e993550"
ARC = "f97da3affc0494b72289ec83226d48f8b4ba2901"
OLD_ENTRY = "f537d2188e1817cc05808d073254f6012742cb1499ed683b19f26966bfbd85a0"
HOME = Path("/home/strgzr")
APP = Path(".local/share/tam-nexus/nx014")
ENTRY = Path(".local/share/applications/tam-nexus.desktop")
QT = Path(".local/share/tam-nexus/qt-6.8.3/bin/python")


def check(ok):
    if not ok:
        raise SystemExit("Unexpected installation state. Preserve both versions and inspect before continuing.")


def regular(path):
    info = path.lstat()
    check(path.is_file() and not path.is_symlink() and info.st_nlink == 1
          and info.st_uid == os.getuid() and not info.st_mode & 0o022)
    return path.read_bytes()


def switch(entry, old, new):
    # A crash can leave a staged tree. Never overwrite an unexpected launcher.
    with tempfile.NamedTemporaryFile(dir=entry.parent, delete=False) as f:
        f.write(new)
        os.fchmod(f.fileno(), 0o644)
        f.flush()
        os.fsync(f.fileno())
    check(regular(entry) == old)
    os.replace(f.name, entry)
    check(regular(entry) == new)


def export(repo, revision, destination, paths):
    data = subprocess.check_output(["/usr/bin/git", "archive", "--format=tar", revision, *paths], cwd=repo)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        check(all(m.isfile() or m.isdir() for m in archive))
        archive.extractall(destination, filter="data")


def stage_candidate(repo, candidate, app):
    export(repo, candidate, app, ["nexus", "examples/nx-008/engineering-handoff.json",
                                  "examples/nx-014/notes", "deploy/tam-nexus.desktop",
                                  "deploy/desktop-nx014.py", "LICENSE"])
    export(repo.parent / "archive-v0", ARC, app / "arc001",
           ["retrieval.py", "retrieval_sources.py", "LICENSE"])


def install(home, stage):
    entry, app = home / ENTRY, home / APP
    before = regular(entry)
    check(sha256(before).hexdigest() == OLD_ENTRY)
    app.mkdir(mode=0o700)  # Refuse even a partial previous attempt.
    (app / "previous.desktop").write_bytes(before)
    stage(app)
    current = regular(app / "deploy/tam-nexus.desktop")
    check((app / "nexus/tam-nexus.svg").is_file())
    subprocess.run([home / QT, "-IB", app / "deploy/desktop-nx014.py", "--check"],
                   cwd="/", env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, check=True)
    switch(entry, before, current)


def rollback(home):
    entry, app = home / ENTRY, home / APP
    previous = regular(app / "previous.desktop")
    check(sha256(previous).hexdigest() == OLD_ENTRY)
    switch(entry, regular(app / "deploy/tam-nexus.desktop"), previous)


def main():
    check(os.getuid() == os.geteuid() and os.getuid() not in (0, 999, 1001)
          and Path.home() == HOME and sys.flags.isolated and len(sys.argv) == 2)
    os.umask(0o077)
    for folder in (HOME / APP.parent, HOME / ENTRY.parent):
        check(folder.resolve(strict=True) == folder and folder.stat().st_uid == os.getuid()
              and not folder.stat().st_mode & 0o022)
    if sys.argv[1] == "rollback":
        rollback(HOME)
        print("Prior launcher restored. Keep both versions and all audit history.")
        return
    repo = Path(__file__).resolve().parents[1]
    candidate = sys.argv[1]
    check(subprocess.check_output(["/usr/bin/git", "rev-parse", "HEAD"], cwd=repo).decode().strip() == candidate)
    subprocess.run(["/usr/bin/git", "merge-base", "--is-ancestor", BASE, candidate], cwd=repo, check=True)
    check(not subprocess.check_output(["/usr/bin/git", "status", "--porcelain"], cwd=repo))

    install(HOME, lambda app: stage_candidate(repo, candidate, app))
    print("Launcher switched. No runner, service, Qt environment or existing database changed.")


if __name__ == "__main__":
    main()
