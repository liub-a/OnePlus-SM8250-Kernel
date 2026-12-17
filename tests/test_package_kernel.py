import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import package_oneplus_standard as pkg

class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lock = pkg.load_lock()
        self.image = self.root / "Image"
        self.image.write_bytes(bytes(56) + b"ARM\x64" + bytes(4) + b"synthetic")
        self.vmlinux = self.root / "vmlinux"
        self.vmlinux.write_bytes(b"\x7fELF\x02\x01" + bytes(12) + struct.pack("<H", 183))
        self.cfg = self.root / "config"
        self.cfg.write_text("\n".join(pkg.REQUIRED_CONFIG) + "\n")
        self.reports = self.root / "reports"
        self.reports.mkdir()
        for name, value in {
            "kernel-release.txt": "4.19.325-perf",
            "kernel-commit.txt": self.lock["kernel"]["commit"],
            "ak3-commit.txt": self.lock["anykernel3"]["commit"],
            "toolchain.json": json.dumps(self.lock["toolchain"]),
            "clang-version.txt": "synthetic"
        }.items():
            (self.reports / name).write_text(value + "\n")
        self.write_hashes()
        self.ak3 = self.root / "ak3"
        for name in ("LICENSE", "META-INF/com/google/android/update-binary",
                     "META-INF/com/google/android/updater-script", "tools/ak3-core.sh",
                     "tools/magiskboot", "tools/busybox", "ramdisk/example"):
            f = self.ak3 / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("synthetic test fixture")
        self.dest = self.root / "dist"

    def write_hashes(self):
        files = {"out/arch/arm64/boot/Image": self.image,
                 "out/vmlinux": self.vmlinux, "out/.config": self.cfg}
        (self.reports / "image.sha256").write_text(
            "".join(f"{pkg.sha256(p)}  {name}\n" for name, p in files.items()))

    def test_changed_image_rejected(self):
        with self.image.open("ab") as f:
            f.write(b"changed after build")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.run_package()

    def test_changed_config_rejected(self):
        with self.cfg.open("a") as f:
            f.write("CONFIG_EXAMPLE=y\n")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.run_package()

    def test_missing_checksum_rejected(self):
        p = self.reports / "image.sha256"
        p.write_text("\n".join(p.read_text().splitlines()[:2]) + "\n")
        with self.assertRaisesRegex(ValueError, "Missing build checksum"):
            self.run_package()

    def run_package(self):
        return pkg.package(self.image, self.vmlinux, self.cfg, self.reports,
                           self.ak3, self.dest, self.lock)

    def test_missing_toolchain_receipt(self):
        (self.reports / "toolchain.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_package()

    def test_mismatched_toolchain_receipt(self):
        for key in self.lock["toolchain"]:
            with self.subTest(key=key):
                receipt = {**self.lock["toolchain"], key: "incorrect"}
                (self.reports / "toolchain.json").write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError, "Toolchain receipt"):
                    self.run_package()
                self.assertFalse(self.dest.exists())

    def test_packages(self):
        m = self.run_package()
        self.assertEqual(m["toolchain"], self.lock["toolchain"])
        self.assertNotIn("toolchain_archive", m)
        self.assertEqual(m["image_sha256"], pkg.sha256(self.image))
        with zipfile.ZipFile(self.dest / "SM8250-standard-AK3-TEST-UNVERIFIED.zip") as z:
            self.assertIsNone(z.testzip())
            self.assertIn("tools/magiskboot", z.namelist())
            self.assertNotIn("ramdisk/example", z.namelist())
            script = z.read("anykernel.sh").decode()
            self.assertIn("do.devicecheck=1", script)
            self.assertIn("PATCH_VBMETA_FLAG=0;", script)
            for device in pkg.DEVICE_NAMES:
                self.assertIn("=" + device, script)
        with zipfile.ZipFile(self.dest / "SM8250-standard-raw-NOT-FLASHABLE.zip") as z:
            self.assertNotIn("anykernel.sh", z.namelist())
            self.assertIn("kernel.config", z.namelist())
        self.assertTrue((self.dest / "SHA256SUMS").is_file())

    def test_invalid_image_rejected(self):
        self.image.write_bytes(b"ANDROID!" + bytes(100))
        with self.assertRaises(ValueError):
            self.run_package()

    def test_wrong_config_rejected(self):
        self.cfg.write_text("CONFIG_ARM64=y\n")
        with self.assertRaises(ValueError):
            self.run_package()

    def test_nonstandard_config_rejected(self):
        with self.cfg.open("a") as f:
            f.write("CONFIG_KSU=y\n")
        with self.assertRaises(ValueError):
            self.run_package()

    def test_bad_elf_rejected(self):
        self.vmlinux.write_bytes(b"not ELF")
        with self.assertRaises(ValueError):
            self.run_package()

    def test_wrong_commit_rejected(self):
        (self.reports / "kernel-commit.txt").write_text("0" * 40)
        with self.assertRaises(ValueError):
            self.run_package()

    def test_missing_installer_rejected(self):
        (self.ak3 / "tools/magiskboot").unlink()
        with self.assertRaises(ValueError):
            self.run_package()

    def test_old_dist_rejected(self):
        self.dest.mkdir()
        with self.assertRaises(FileExistsError):
            self.run_package()

if __name__ == "__main__":
    unittest.main()
