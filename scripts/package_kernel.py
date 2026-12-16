#!/usr/bin/env python3
"""Build a standard-kernel ZIP and verify its content. Never flashes a device."""
import argparse
import hashlib
import json
import re
import struct
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_CONFIG = ("CONFIG_ARM64=y", "CONFIG_ARCH_QCOM=y", "CONFIG_ARCH_KONA=y")
DEVICE_NAMES = ("instantnoodle", "instantnoodlep", "kebab", "lemonades")

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def load_lock(root=ROOT):
    lock = json.loads((root / "sources.lock.json").read_text())
    for part in ("kernel", "anykernel3"):
        if not re.fullmatch(r"[0-9a-f]{40}", lock[part]["commit"]):
            raise ValueError("Invalid source commit: " + part)
    if tuple(lock["devices"]) != DEVICE_NAMES:
        raise ValueError("Unexpected device list")
    return lock

def check_config(path):
    lines = set(path.read_text().splitlines())
    for key in REQUIRED_CONFIG:
        if key not in lines:
            raise ValueError("Missing expected kernel config: " + key)
    if any(re.fullmatch(r"CONFIG_KSU(?:_\w+)?=[ym]", x) for x in lines):
        raise ValueError("Nonstandard KernelSU configuration in standard build")

def check_image(path):
    with path.open("rb") as f:
        header = f.read(64)
    if len(header) != 64 or header[56:60] != b"ARM\x64":
        raise ValueError("Not an uncompressed ARM64 kernel Image")
    if path.stat().st_size <= 64:
        raise ValueError("Kernel Image has no payload")

def check_vmlinux(path):
    with path.open("rb") as f:
        head = f.read(20)
    if len(head) < 20 or head[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", head, 18)[0] != 183:
        raise ValueError("vmlinux is not a little-endian AArch64 ELF")

def check_build_hashes(image, vmlinux, config, reports):
    expected = {
        "out/arch/arm64/boot/Image": image,
        "out/vmlinux": vmlinux,
        "out/.config": config,
    }
    seen = set()
    for line in (reports / "image.sha256").read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            raise ValueError("Invalid build checksum record")
        digest, name = match.groups()
        if name not in expected or name in seen:
            raise ValueError("Unexpected or duplicate build checksum entry")
        if sha256(expected[name]) != digest:
            raise ValueError("Build artifact checksum mismatch: " + name)
        seen.add(name)
    if seen != set(expected):
        raise ValueError("Missing build checksum entry")

def installer(devices):
    names = "\n".join(f"device.name{i}={device}" for i, device in enumerate(devices, 1))
    return """### OnePlus SM8250 standard kernel - TEST CANDIDATE
properties() { '
kernel.string=OnePlus SM8250 LineageOS standard kernel (test)
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=1
""" + names + """
supported.versions=
supported.patchlevels=
supported.vendorpatchlevels=
'; }
BLOCK=boot;
IS_SLOT_DEVICE=auto;
RAMDISK_COMPRESSION=auto;
PATCH_VBMETA_FLAG=0;
. tools/ak3-core.sh;
split_boot;
flash_boot;
"""

def package(image, vmlinux, config, reports, ak3, dest, lock):
    check_config(config)
    check_image(image)
    check_vmlinux(vmlinux)
    check_build_hashes(image, vmlinux, config, reports)
    release = (reports / "kernel-release.txt").read_text().strip()
    if not (release == lock["kernel"]["version"] or release.startswith(lock["kernel"]["version"] + "-")):
        raise ValueError("Kernel release differs from locked version")
    if (reports / "kernel-commit.txt").read_text().strip() != lock["kernel"]["commit"]:
        raise ValueError("Kernel commit mismatch")
    if (reports / "ak3-commit.txt").read_text().strip() != lock["anykernel3"]["commit"]:
        raise ValueError("AnyKernel3 commit mismatch")
    entries = {"LICENSE": ak3 / "LICENSE"}
    for folder in ("META-INF", "tools"):
        for p in sorted((ak3 / folder).rglob("*")):
            if p.is_symlink():
                raise ValueError("Unexpected symlink in installer template")
            if p.is_file():
                entries[p.relative_to(ak3).as_posix()] = p
    for required in ("LICENSE", "META-INF/com/google/android/update-binary",
                     "META-INF/com/google/android/updater-script", "tools/ak3-core.sh",
                     "tools/magiskboot", "tools/busybox"):
        if required not in entries or not entries[required].is_file() or entries[required].stat().st_size == 0:
            raise ValueError("Missing AnyKernel3 file: " + required)
    manifest = {
        "status": "COMPILED_TEST_CANDIDATE_NOT_DEVICE_VALIDATED",
        "kernel_commit": lock["kernel"]["commit"],
        "kernel_release": release,
        "anykernel3_commit": lock["anykernel3"]["commit"],
        "devices": list(DEVICE_NAMES),
        "image_sha256": sha256(image),
        "config_sha256": sha256(config),
        "vmlinux_sha256": sha256(vmlinux),
        "toolchain_archive": (reports / "toolchain-archive.sha256").read_text().strip(),
        "compiler": (reports / "clang-version.txt").read_text().strip(),
        "warning": "Not boot-tested. Raw Image is not boot.img; no device flashing is performed."
    }
    dest.mkdir(parents=True, exist_ok=False)
    raw = dest / "SM8250-standard-raw-NOT-FLASHABLE.zip"
    candidate = dest / "SM8250-standard-AK3-TEST-UNVERIFIED.zip"
    manifest_text = json.dumps(manifest, indent=2) + "\n"
    for target, is_ak3 in ((raw, False), (candidate, True)):
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(image, "Image")
            z.writestr("BUILD-MANIFEST.json", manifest_text)
            if is_ak3:
                for name, path in sorted(entries.items()):
                    z.write(path, name)
                z.writestr("anykernel.sh", installer(DEVICE_NAMES))
            else:
                z.write(config, "kernel.config")
                z.writestr("README.txt", "Raw kernel Image, NOT a boot.img or a flashable ZIP.\n")
        with zipfile.ZipFile(target) as z:
            if z.testzip() is not None or hashlib.sha256(z.read("Image")).hexdigest() != manifest["image_sha256"]:
                raise ValueError("ZIP verification failed")
            if is_ak3 and z.read("anykernel.sh").decode() != installer(DEVICE_NAMES):
                raise ValueError("Installer mismatch")
    (dest / "manifest.json").write_text(manifest_text)
    (dest / "SHA256SUMS").write_text("".join(f"{sha256(p)}  {p.name}\n" for p in (raw, candidate, dest / "manifest.json")))
    return manifest

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("lock"); q.add_argument("key")
    q = sub.add_parser("check-config"); q.add_argument("config", type=Path)
    q = sub.add_parser("package")
    for key in ("image", "vmlinux", "config", "reports", "ak3", "dest"):
        q.add_argument("--" + key, type=Path, required=True)
    a = p.parse_args()
    if a.cmd == "lock":
        obj = load_lock()
        for key in a.key.split("."):
            obj = obj[key]
        print(obj)
    elif a.cmd == "check-config":
        check_config(a.config)
    else:
        print(json.dumps(package(a.image, a.vmlinux, a.config, a.reports, a.ak3, a.dest, load_lock()), indent=2))

if __name__ == "__main__":
    main()
