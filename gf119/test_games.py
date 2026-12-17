# SPDX-License-Identifier: MIT
import contextlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import games


class GameTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "config.json"
        self.original = b'// Sober\n\n{"use_opengl": false, "fflags":{"custom": 123}}\n'
        self.path.write_bytes(self.original)
        self.enterContext(contextlib.redirect_stdout(None))

    def test_roundtrip(self):
        games.configure(self.path)
        games.configure(self.path)
        prefix, cfg = games.parse_config(self.path.read_bytes())
        self.assertEqual(prefix, "// Sober\n\n")
        self.assertEqual(cfg["fflags"], {"custom": 123})
        self.assertTrue(cfg["use_opengl"])
        self.assertEqual(cfg["graphics_optimization_mode"], "performance")
        games.configure(self.path, restore=True)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_no_clobber(self):
        games.configure(self.path)
        changed = self.path.read_bytes().replace(b"123", b"432")
        self.path.write_bytes(changed)
        with self.assertRaises(SystemExit):
            games.configure(self.path, restore=True)
        self.assertEqual(self.path.read_bytes(), changed)
        self.path.write_bytes(b"// broken\n{")
        with self.assertRaises(ValueError):
            games.configure(self.path)
        self.assertEqual(self.path.read_bytes(), b"// broken\n{")

    def test_pci_offload(self):
        with patch.object(games.gpu_binding, "DEVICES", self.root), patch.object(games.os, "access", return_value=True):
            for idx, (vendor, device, pci_class) in enumerate([
                ("8086", "1054", "030000"), ("10de", "1055", "040300"),
                ("10de", "1056", "030000"), ("10de", "1055", "030200"),
            ]):
                dev = self.root / f"0000:0{idx}:00.0"
                dev.mkdir()
                for key, value in (("vendor", vendor), ("device", device), ("class", pci_class)):
                    (dev / key).write_text("0x" + value)
                (dev / "drm/renderD129").mkdir(parents=True)
                (dev / "nouveau").mkdir()
                (dev / "driver").symlink_to("nouveau")
            self.assertEqual(games.detect(), ("pci-0000_03_00_0", "1055"))
            (dev / "device").write_text("0x1054")
            self.assertEqual(games.detect()[1], "1054")
            (dev / "driver").unlink()
            with self.assertRaises(SystemExit):
                games.detect()

    def test_renderer(self):
        glx = ("direct rendering: Yes\n    Device: NVD9 (0x1054)\n    Accelerated: yes\n"
               "OpenGL ES profile version string: OpenGL ES 3.1 Mesa\n")
        self.assertTrue(games.check_renderer(glx, "1054"))
        with self.assertRaises(SystemExit):
            games.check_renderer(glx, "1055")
        with self.assertRaises(SystemExit):
            games.check_renderer(glx.replace("yes", "no"), "1054")


if __name__ == "__main__":
    unittest.main()
