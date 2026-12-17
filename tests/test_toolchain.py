import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import package_oneplus_standard as pkg


class ToolchainTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / ".build/clang"
        self.lock = pkg.load_lock()
        self.toolchain = self.lock["toolchain"]
        self.bin = self.repo / self.toolchain["clang"] / "bin"
        self.bin.mkdir(parents=True)
        self.cli = self.root / "scripts/package_oneplus_standard.py"
        self.cli.parent.mkdir()
        shutil.copyfile(pkg.__file__, self.cli)
        self.receipt = self.root / "reports/toolchain.json"
        self.receipt.parent.mkdir()
        for name in ("clang", "clang-20", "lld"):
            tool = self.bin / name
            tool.write_text("#!/bin/sh\nexit 1\n")
            tool.chmod(0o755)
        (self.bin / "clang.real").symlink_to("clang-20")
        (self.bin / "ld.lld").symlink_to("lld")
        (self.bin.parent / "bin.txt").write_bytes(b"test\0fixture")
        self.git("init", "-q")
        self.git("remote", "add", "origin", self.toolchain["repository"])
        self.pin_fixture()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def pin_fixture(self):
        self.git("add", "-f", "--", self.toolchain["clang"])
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "-q", "--no-gpg-sign", "-m", "fixture")
        self.toolchain["commit"] = self.git("rev-parse", "HEAD")
        self.toolchain["tree"] = self.git("rev-parse", "HEAD:" + self.toolchain["clang"])

    def run_cli(self, *args):
        (self.root / "oneplus-standard.lock.json").write_text(json.dumps(self.lock))
        return subprocess.run([sys.executable, str(self.cli), *args], capture_output=True, text=True)

    def rejected(self, error):
        result = self.run_cli("verify-toolchain")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(error, result.stderr)
        self.assertFalse(self.receipt.exists())

    def test_verified_tree_and_defconfigs(self):
        result = self.run_cli("verify-toolchain")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.receipt.read_text()), self.toolchain)
        self.assertEqual(self.run_cli("lock", "kernel.defconfigs").stdout.splitlines(),
                         ["vendor/kona-perf_defconfig", "vendor/oplus.config"])

    def test_invalid_lock_before_download(self):
        for part, key, value in [
            ("kernel", "defconfigs", list(reversed(self.lock["kernel"]["defconfigs"]))),
            ("kernel", "defconfigs", ["vendor/kona-perf_defconfig", "extra"]),
            ("kernel", "version", "4.19.0"), ("toolchain", "repository", "file:///tmp"),
            ("toolchain", "tree", "main"), ("toolchain", "clang", "../clang"),
        ]:
            with self.subTest(key=key):
                original = self.lock[part][key]
                self.lock[part][key] = value
                self.assertNotEqual(self.run_cli("lock", "kernel.repository").returncode, 0)
                self.lock[part][key] = original

    def test_wrong_commit_or_tree(self):
        for key in ("commit", "tree"):
            original = self.toolchain[key]
            self.toolchain[key] = "0" * 40
            self.rejected("Toolchain source mismatch")
            self.toolchain[key] = original

    def test_wrong_origin(self):
        self.git("remote", "set-url", "origin", "https://example.invalid/toolchain")
        self.rejected("Toolchain source mismatch")

    def test_modified_file(self):
        (self.bin / "clang").write_text("altered")
        self.rejected("Toolchain checkout mismatch")

    def test_untracked_file(self):
        (self.bin / ".extra").write_text("unexpected")
        self.rejected("Toolchain checkout mismatch")

    def test_mode_change(self):
        (self.bin / "clang").chmod(0o644)
        self.rejected("Toolchain checkout mismatch")

    def test_redirected_link(self):
        (self.bin / "ld.lld").unlink()
        (self.bin / "ld.lld").symlink_to("clang")
        self.rejected("Toolchain checkout mismatch")

    def test_even_pinned_tree_must_have_required_tools(self):
        (self.bin / "lld").unlink()
        self.pin_fixture()
        self.rejected("Missing or invalid executable")
