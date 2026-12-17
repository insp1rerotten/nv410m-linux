# SPDX-License-Identifier: MIT
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parent


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.home = self.temp / "home with spaces"
        self.home.mkdir()
        self.source = self.temp / "source"
        shutil.copytree(ROOT, self.source, ignore=shutil.ignore_patterns(
            ".git", "module", "test_scratch", "__pycache__", "*.ko"
        ))
        self.data = self.home / ".local/share/nv410m-linux"
        self.launcher = self.home / ".local/bin/nv410m"
        self.commands = self.temp / "commands"
        self.commands.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), PATH=f"{self.commands}:{os.environ['PATH']}",
                        TMPDIR=str(self.temp))
        # Replace only the PCI/headers probe and kernel build. Exercise the
        # unmodified POSIX installer, including its real filesystem operations.
        (self.source / "gf119/preflight.py").write_text(
            "import os, sys\n"
            "print('fixture: ' + ' '.join(sys.argv[1:]))\n"
            "sys.exit(int(os.environ.get('FIXTURE_PREFLIGHT_RC', '0')))\n"
        )
        (self.source / "gf119/games.py").write_text("import sys\nprint('games: ' + sys.argv[1])\n")
        self.stub("make", """\
test "${FIXTURE_MAKE_RC:-0}" = 0 || exit 1
test "$1" = -C
printf 'fake module\\n' >"$2/../target/gf119/nv410m.ko"
""")

    def stub(self, name, script):
        path = self.commands / name
        path.write_text("#!/bin/sh\nset -eu\n" + script)
        path.chmod(0o700)

    def invoke(self, *args, remote=False, **env):
        script = self.source / "install.sh"
        command = ["sh", str(script)]
        if remote:
            command = ["sh", "-c", script.read_text(), "nv410m-install", "owner"]
        return subprocess.run([*command, *args], env=dict(self.env, **env),
                              check=False, capture_output=True, text=True)

    def run_ok(self, *args, **kwargs):
        result = self.invoke(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_check_is_read_only_and_respects_pci_gate(self):
        check = self.run_ok("--check", "--with-module")
        self.assertIn("--require-410m --require-build", check)
        self.assertFalse(any(self.home.iterdir()))
        self.assertNotEqual(self.invoke(FIXTURE_PREFLIGHT_RC="1").returncode, 0)
        self.assertFalse(any(self.home.iterdir()))

    def test_profile_launcher_status_and_uninstall(self):
        self.assertIn("Модуль не установлен", self.run_ok())
        self.assertTrue(self.launcher.is_symlink())
        self.assertFalse((self.data / "current/target/gf119/nv410m.ko").exists())
        result = subprocess.run([str(self.launcher), "osu"], env=self.env, check=True,
                                capture_output=True, text=True)
        self.assertIn("games: osu", result.stdout)
        foreign = self.data / "keep"
        foreign.write_text("untouched")
        self.run_ok("--uninstall")
        self.assertFalse(self.launcher.is_symlink())
        self.assertFalse((self.data / "current").is_symlink())
        self.assertEqual(foreign.read_text(), "untouched")

    def test_failed_upgrade_keeps_previous_release(self):
        self.run_ok()
        before = (self.data / "current").readlink()
        result = self.invoke("--with-module", FIXTURE_MAKE_RC="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.data / "current").readlink(), before)
        self.assertEqual(list(self.data.glob("release.*")), [self.data / before])
        self.assertFalse((self.data / ".lock").exists())
        self.assertIn("Локальный файл модуля", self.run_ok("--with-module"))
        self.assertTrue((self.data / "current/target/gf119/nv410m.ko").is_file())
        self.run_ok("--uninstall")
        self.assertFalse(self.data.exists())

    def test_foreign_launcher_is_not_overwritten(self):
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_text("other project")
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual(self.launcher.read_text(), "other project")
        self.assertFalse((self.data / "current").exists())

    def test_root_is_refused_before_download(self):
        self.stub("id", "printf '0\\n'\n")
        self.stub("curl", 'touch "$HOME/unexpected-curl"\n')
        result = self.invoke("--check", remote=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("без sudo", result.stderr)
        self.assertFalse(any(self.home.iterdir()))

    def test_remote_sh_c_downloads_the_selected_owner_and_fails_closed(self):
        archive = shutil.make_archive(str(self.temp / "repo"), "gztar", self.temp, "source")
        self.stub("curl", """\
test "$1" = -fsSL
test "$2" = https://codeload.github.com/owner/nv410m-linux/tar.gz/refs/heads/main
test "$3" = -o
test "${FIXTURE_CURL_RC:-0}" = 0 || exit 1
cp "$FIXTURE_ARCHIVE" "$4"
""")
        self.assertNotEqual(self.invoke(remote=True, FIXTURE_CURL_RC="1").returncode, 0)
        self.assertFalse(any(self.home.iterdir()))
        self.run_ok("--check", remote=True, FIXTURE_ARCHIVE=archive)
        self.assertFalse(any(self.home.iterdir()))
        self.run_ok(remote=True, FIXTURE_ARCHIVE=archive)
        self.assertIn("Профили:", self.run_ok("--status"))


if __name__ == "__main__":
    unittest.main()
