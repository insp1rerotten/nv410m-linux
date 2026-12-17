# SPDX-License-Identifier: MIT
import contextlib
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from check_module import HEADER_FILES, build_release
import preflight


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(preflight, "SYS", self.root))
        self.output = StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))

    def test_inventory_without_driver_or_graphical_session(self):
        dmi = self.root / "class/dmi/id"
        dmi.mkdir(parents=True)
        for field, value in (("sys_vendor", "LENOVO"), ("product_name", "20173"),
                             ("product_serial", "private-serial")):
            (dmi / field).write_text(value)
        pci = self.root / "bus/pci/devices"
        for bdf, vendor, device, pci_class in (
            ("0000:00:02.0", "8086", "0116", "030000"),
            ("0000:01:00.0", "10de", "1055", "030200"),
            ("0000:01:00.1", "10de", "1055", "040300"),
        ):
            dev = pci / bdf
            dev.mkdir(parents=True)
            for key, value in (("vendor", vendor), ("device", device), ("class", pci_class)):
                (dev / key).write_text("0x" + value)
        with patch.object(preflight.gpu_binding, "DEVICES", pci):
            preflight.report_machine()
        report = self.output.getvalue()
        self.assertIn("Модель: 20173", report)
        self.assertIn("Intel + NVIDIA: возможен Optimus", report)
        self.assertIn("10de:1055  драйвер: не привязан", report)
        self.assertNotIn("0000:01:00.1", report)
        self.assertNotIn("private-serial", report)

    def test_stale_module(self):
        with patch.object(preflight, "modinfo", side_effect=["6.12.121+deb13-amd64 SMP", ""]):
            preflight.report_module(self.root / "nv410m.ko", "6.12.48+deb13-amd64", "x86_64")
        self.assertIn("Релиз vermagic отличается", self.output.getvalue())

    def test_same_release_different_flags(self):
        release = "6.12.48+deb13-amd64"
        with patch.object(preflight, "modinfo", side_effect=[f"{release} SMP", "", f"{release} SMP modversions"]):
            preflight.report_module(self.root / "nv410m.ko", release, "x86_64")
        self.assertIn("Флаги vermagic отличаются", self.output.getvalue())

    def test_headers_are_checked_against_exact_release(self):
        release = "6.12.48+deb13-amd64"
        for name in HEADER_FILES:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.root / "include/config/kernel.release").write_text(release + "\n")
        (self.root / "include/config/auto.conf").write_text("CONFIG_DRM_NOUVEAU=m\n")
        self.assertEqual(build_release(self.root, release), release)
        with self.assertRaisesRegex(ValueError, "ожидались"):
            build_release(self.root, "6.12.121+deb13-amd64")
        (self.root / "Module.symvers").unlink()
        with self.assertRaisesRegex(ValueError, "нет Module.symvers"):
            build_release(self.root, release)

    def test_secure_boot_unknown_is_not_disabled(self):
        (self.root / "firmware/efi").mkdir(parents=True)
        with patch.object(preflight.subprocess, "check_output", side_effect=FileNotFoundError):
            self.assertIn("неизвестно", preflight.secure_boot_status())
        with patch.object(preflight.subprocess, "check_output", return_value="SecureBoot enabled\n"):
            self.assertIn("включён", preflight.secure_boot_status())
