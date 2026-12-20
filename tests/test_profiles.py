"""Desktop model inventory is informational. Only fixed approved profiles can run."""

import hashlib
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from nexus import profiles


class ModelProfileTests(unittest.TestCase):
    def test_presets_are_closed_and_exact(self):
        for threads in (2, 4):
            for deadline in (1, 120, 300):
                profile = profiles.get(f"cpu-{threads}", deadline)
                self.assertEqual(profiles.validate(profile), profile)
                self.assertEqual(profile["threads"], threads)
                self.assertEqual(profile["deadline_seconds"], deadline)
                self.assertEqual(profile["memory_bytes"], 4 * 1024**3)
                self.assertEqual(profile["context_tokens"], 4096)
        good = profiles.get()
        for changes in ({"version": True}, {"version": 1.0}, {"threads": 2}, {"backend": "cuda"},
                        {"engine_path": "/bin/sh"}, {"model_sha256": "0" * 64}, {"args": ["--host"]},
                        {"context_tokens": 4097}, {"max_tokens": 2048}, {"tasks": ["publish"]},
                        {"deadline_seconds": False}, {"deadline_seconds": 301}, {"memory_bytes": -1},
                        {"id": ["cpu-4"]}, {"id": "cpu-4;reboot"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                profiles.validate({**good, **changes})
        good["tasks"].append("tools")
        self.assertNotIn("tools", profiles.get()["tasks"])

    def test_only_pinned_bytes_match(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            blob = struct.pack("<4sIQQ", b"GGUF", 3, 1, 2) + b"fixture"
            (root / "arbitrary.GGUF").write_bytes(blob)
            (root / "Qwen2.5-Q4_K_M.gguf").write_bytes(blob + b"x")
            (root / "invalid.gguf").write_bytes(b"not a model")
            (root / "notes.txt").write_text("private")
            with patch.object(profiles, "MODEL_SHA256", hashlib.sha256(blob).hexdigest()):
                found = {item["name"]: item for item in profiles.discover(root)}
            self.assertEqual(len(found), 3)
            self.assertEqual(found["arbitrary.GGUF"]["profiles"], ["cpu-2", "cpu-4"])
            self.assertEqual(found["arbitrary.GGUF"]["status"], "matched")
            self.assertEqual(found["Qwen2.5-Q4_K_M.gguf"]["status"], "unapproved")
            self.assertIsNone(found["Qwen2.5-Q4_K_M.gguf"]["quantization"])
            self.assertEqual(found["invalid.gguf"]["status"], "invalid")

    def test_links_traversal_special_files_and_display_text(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "models"
            folder.mkdir()
            private = root / "secret"
            private.write_bytes(b"unrelated")
            (folder / "alias.gguf").symlink_to(private)
            os.link(private, folder / "hard.gguf")
            os.mkfifo(folder / "pipe.gguf")
            (folder / "<img>\n\u202e.gguf").write_bytes(b"bad")
            found = profiles.discover(folder)
            self.assertEqual(len(found), 4)
            for item in found:
                self.assertEqual(item["status"], "invalid")
                self.assertIsNone(item["sha256"])
                self.assertTrue(item["name"].isprintable())
                self.assertNotIn("<", item["name"])
            (root / "link").symlink_to(folder)
            for path in ("models", str(folder) + "/../models", root / "link", root / "link" / "nested"):
                with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                    profiles.discover(path)

    def test_bounded_scan_skips_large_files_and_rejects_excess_candidates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "full.gguf").write_bytes(b"x" * 128)
            with patch.object(profiles, "MAX_SCAN_BYTES", 64):
                self.assertEqual(profiles.discover(root)[0]["status"], "over_limit")
            for index in range(64):
                (root / f"{index}.gguf").touch()
            with self.assertRaisesRegex(ValueError, "too_many_model_candidates"):
                profiles.discover(root)
