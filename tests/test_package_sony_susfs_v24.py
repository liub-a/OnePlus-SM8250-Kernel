#!/usr/bin/env python3
"""Offline unit tests for Sony SM8250 SUSFS v2.4.0 lock, config gating, and packaging."""
import hashlib
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import package_sony_susfs_v24 as pkg


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PackageSonySusfsV24Tests(unittest.TestCase):
    def setUp(self):
        self.lock = pkg.load_lock()

    def test_lock_and_all_v24_patches_verify(self):
        verified = pkg.verify_patches(self.lock)
        self.assertEqual(len(verified), 5)
        for item in verified:
            self.assertTrue((pkg.ROOT / item["path"]).is_file())

    def test_config_gate_requires_device_and_priority_uid_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / ".config"
            for dev_key, mach_cfg in (
                ("pdx203", "CONFIG_MACH_SONY_PDX203=y"),
                ("pdx206", "CONFIG_MACH_SONY_PDX206=y"),
            ):
                valid = list(pkg.BASE_REQUIRED_CONFIG) + [mach_cfg] + list(pkg.SUSFS_V24_REQUIRED_CONFIG)
                cfg.write_text("\n".join(valid) + "\n")
                pkg.check_config(cfg, dev_key, "resukisu_main", self.lock)
                pkg.check_config(cfg, dev_key, "sukisu", self.lock)

                other = "pdx206" if dev_key == "pdx203" else "pdx203"
                with self.assertRaises(ValueError):
                    pkg.check_config(cfg, other, "resukisu_main", self.lock)

                missing = [x for x in valid if x != "CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER=y"]
                cfg.write_text("\n".join(missing) + "\n")
                with self.assertRaises(ValueError):
                    pkg.check_config(cfg, dev_key, "resukisu_main", self.lock)

    def test_package_sony_devices_and_drivers(self):
        for device_key in ("pdx203", "pdx206"):
            mach_cfg = self.lock["devices"][device_key]["required_config"]
            for driver_key in ("resukisu_main", "sukisu"):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    image = root / "Image"
                    img_data = b"\x00" * 56 + b"ARM\x64" + b"\x00" * 4 + b"FAKE_SONY_V24_PAYLOAD"
                    image.write_bytes(img_data)

                    vmlinux = root / "vmlinux"
                    elf_head = b"\x7fELF\x02\x01" + b"\x00" * 12 + struct.pack("<H", 183) + b"\x00" * 44
                    vmlinux.write_bytes(elf_head)

                    config = root / ".config"
                    config.write_text(
                        "\n".join(list(pkg.BASE_REQUIRED_CONFIG) + [mach_cfg] + list(pkg.SUSFS_V24_REQUIRED_CONFIG))
                        + "\n"
                    )

                    drv = self.lock["drivers"][driver_key]
                    reports = root / "reports"
                    reports.mkdir()
                    (reports / "kernel-release.txt").write_text("4.19.325-perf-g45794daae536\n")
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

                    dest = root / "dist"
                    manifest = pkg.package(
                        image, vmlinux, config, reports, ak3, dest, device_key, driver_key, self.lock
                    )
                    self.assertEqual(manifest["platform"], "sony_sm8250")
                    self.assertEqual(manifest["device_key"], device_key)
                    self.assertEqual(manifest["susfs_version"], "v2.4.0")
                    ak3_zip = dest / f"Sony-SM8250-{device_key}-lineage24-{driver_key}-susfs-v2.4.0-AK3.zip"
                    self.assertTrue(ak3_zip.is_file())
                    with zipfile.ZipFile(ak3_zip) as z:
                        sh = z.read("anykernel.sh").decode()
                        self.assertIn(f"device.name1={device_key}", sh)


if __name__ == "__main__":
    unittest.main()
