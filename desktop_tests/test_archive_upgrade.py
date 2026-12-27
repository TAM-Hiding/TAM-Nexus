"""Exercise the real offscreen launcher check and an atomic switch in a fake home."""
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from nexus import archive_reader as reader


class DesktopUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.deploy = runpy.run_path(str(reader.ROOT / "deploy/upgrade-desktop.py"))
        self.entry = self.home / self.deploy["ENTRY"]
        self.entry.parent.mkdir(parents=True)
        self.app = self.home / self.deploy["APP"]
        self.app.parent.mkdir()
        qt = (self.home / self.deploy["QT"]).parents[1]
        qt.symlink_to(sys.prefix, target_is_directory=True)
        self.current = (reader.ROOT / "deploy/tam-nexus.desktop").read_text()
        prior = self.current.splitlines(keepends=True)
        prior[4] = "Exec=/home/strgzr/.local/share/tam-nexus/qt-6.8.3/bin/python -IB -m nexus.desktop\n"
        prior[5] = "Icon=applications-engineering\n"
        self.prior = "".join(prior)
        self.entry.write_text(self.prior)
        self.entry.chmod(0o644)

    def stage(self, app):
        shutil.copytree(reader.ROOT / "nexus", app / "nexus", ignore=shutil.ignore_patterns("__pycache__"))
        (app / "deploy").mkdir()
        for name in ("desktop-nx014.py", "tam-nexus.desktop"):
            shutil.copyfile(reader.ROOT / "deploy" / name, app / "deploy" / name)
        (app / "arc001").mkdir()
        source = reader.ROOT / "arc001"
        if not source.exists():
            source = reader.ROOT.parent / "archive-v0"
        for name in ("retrieval.py", "retrieval_sources.py"):
            shutil.copyfile(source / name, app / "arc001" / name)

    def test_real_isolated_launcher_icon_install_and_rollback(self):
        self.deploy["install"](self.home, self.stage)
        self.assertEqual(self.entry.read_text(), self.current)
        self.assertEqual(self.app.stat().st_mode & 0o777, 0o700)
        paths = dict(line.split("=", 1) for line in self.current.splitlines() if "=" in line)
        python, flags, launcher = paths["Exec"].split()
        self.assertEqual(flags, "-IB")
        for path in (python, launcher, paths["Icon"]):
            self.assertTrue((self.home / Path(path).relative_to("/home/strgzr")).is_file())
        self.assertEqual((self.app / "previous.desktop").read_text(), self.prior)
        self.assertFalse((self.home / ".tam-nexus-archive").exists())
        self.deploy["rollback"](self.home)
        self.assertEqual(self.entry.read_text(), self.prior)
        self.assertTrue((self.app / "nexus/tam-nexus.svg").is_file())
        with self.assertRaises(FileExistsError):
            self.deploy["install"](self.home, self.stage)

    def test_customized_launcher_never_overwritten(self):
        self.entry.write_text("changed")
        with self.assertRaises(SystemExit):
            self.deploy["install"](self.home, self.stage)
        self.assertEqual(self.entry.read_text(), "changed")
        self.assertFalse(self.app.exists())
