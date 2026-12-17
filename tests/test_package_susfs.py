#!/usr/bin/env python3
"""Offline unit tests for SUSFS lock verification, config gating, and packaging."""
import hashlib
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import package_oneplus_susfs_v21 as package_susfs


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PackageSusfsTests(unittest.TestCase):
    def setUp(self):
        self.lock = package_susfs.load_lock()

    def test_lock_and_patches_verify(self):
        verified = package_susfs.verify_patches(self.lock)
        self.assertEqual(len(verified), 5)
        for item in verified:
            self.assertTrue((package_susfs.ROOT / item["path"]).is_file())

    def test_config_gate_susfs_accepts_valid_and_rejects_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / ".config"
            lines = list(package_susfs.BASE_REQUIRED_CONFIG) + list(package_susfs.SUSFS_REQUIRED_CONFIG)
            cfg.write_text("\n".join(lines) + "\n")
            package_susfs.check_config(cfg, "resukisu", self.lock)
            package_susfs.check_config(cfg, "sukisu", self.lock)

            # Unsupported v2.4 flag on v2.1.0 patch must fail
            cfg.write_text("\n".join(lines + ["CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER=y"]) + "\n")
            with self.assertRaises(ValueError):
                package_susfs.check_config(cfg, "sukisu", self.lock)

            # Missing SUSFS flag must fail
            cfg.write_text("\n".join(package_susfs.BASE_REQUIRED_CONFIG) + "\n")
            with self.assertRaises(ValueError):
                package_susfs.check_config(cfg, "resukisu", self.lock)

    def test_config_gate_ksun_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / ".config"
            lines = list(package_susfs.BASE_REQUIRED_CONFIG) + list(package_susfs.KSUN_LEGACY_REQUIRED_CONFIG)
            cfg.write_text("\n".join(lines) + "\n")
            package_susfs.check_config(cfg, "ksun_legacy", self.lock)

            cfg.write_text("\n".join(lines + ["CONFIG_KSU_SUSFS=y"]) + "\n")
            with self.assertRaises(ValueError):
                package_susfs.check_config(cfg, "ksun_legacy", self.lock)

    def _make_fixture(self, root: Path, driver_key: str):
        image = root / "Image"
        img_data = b"\x00" * 56 + b"ARM\x64" + b"\x00" * 4 + b"FAKE_KERNEL_PAYLOAD"
        image.write_bytes(img_data)

        vmlinux = root / "vmlinux"
        elf_head = b"\x7fELF\x02\x01" + b"\x00" * 12 + struct.pack("<H", 183) + b"\x00" * 44
        vmlinux.write_bytes(elf_head)

        config = root / ".config"
        drv = self.lock["drivers"][driver_key]
        cfg_lines = list(package_susfs.BASE_REQUIRED_CONFIG)
        if drv["susfs"]:
            cfg_lines += list(package_susfs.SUSFS_REQUIRED_CONFIG)
        else:
            cfg_lines += list(package_susfs.KSUN_LEGACY_REQUIRED_CONFIG)
        config.write_text("\n".join(cfg_lines) + "\n")

        reports = root / "reports"
        reports.mkdir()
        (reports / "kernel-release.txt").write_text("4.19.325-lineage-g9a15643e7397\n")
        (reports / "kernel-commit.txt").write_text(self.lock["kernel"]["commit"] + "\n")
        (reports / "driver-commit.txt").write_text(drv["commit"] + "\n")
        (reports / "ak3-commit.txt").write_text(self.lock["anykernel3"]["commit"] + "\n")
        (reports / "clang-version.txt").write_text("Android clang version 20.0.0\n")
        (reports / "toolchain.json").write_text(json.dumps(self.lock["toolchain"]) + "\n")
        (reports / "image.sha256").write_text(
            f"{sha256_bytes(img_data)}  out/arch/arm64/boot/Image\n"
            f"{sha256_bytes(elf_head)}  out/vmlinux\n"
            f"{sha256_bytes(config.read_bytes())}  out/.config\n"
        )

        ak3 = root / "ak3"
        for rel in (
            "LICENSE",
            "META-INF/com/google/android/update-binary",
            "META-INF/com/google/android/updater-script",
            "tools/ak3-core.sh",
            "tools/magiskboot",
            "tools/busybox",
        ):
            p = ak3 / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("dummy-" + rel)

        return image, vmlinux, config, reports, ak3, root / "dist"

    def test_package_resukisu_and_ksun_legacy(self):
        for driver_key in ("resukisu", "sukisu", "ksun_legacy"):
            with tempfile.TemporaryDirectory() as tmp:
                image, vmlinux, config, reports, ak3, dest = self._make_fixture(Path(tmp), driver_key)
                manifest = package_susfs.package(
                    image, vmlinux, config, reports, ak3, dest, driver_key, self.lock
                )
                self.assertEqual(manifest["driver_key"], driver_key)
                zips = sorted(dest.glob("*.zip"))
                self.assertEqual(len(zips), 2)
                ak3_zip = [z for z in zips if z.name.endswith("-AK3.zip")][0]
                with zipfile.ZipFile(ak3_zip) as z:
                    names = set(z.namelist())
                    self.assertIn("Image", names)
                    self.assertIn("anykernel.sh", names)
                    self.assertIn("BUILD-MANIFEST.json", names)
                    sh = z.read("anykernel.sh").decode()
                    self.assertIn("do.devicecheck=1", sh)
                    self.assertIn("device.name1=instantnoodle", sh)
                    self.assertIn("PATCH_VBMETA_FLAG=0;", sh)

    def test_package_rejects_driver_commit_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, vmlinux, config, reports, ak3, dest = self._make_fixture(Path(tmp), "resukisu")
            (reports / "driver-commit.txt").write_text("0" * 40 + "\n")
            with self.assertRaises(ValueError):
                package_susfs.package(image, vmlinux, config, reports, ak3, dest, "resukisu", self.lock)


if __name__ == "__main__":
    unittest.main()
