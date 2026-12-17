#!/usr/bin/env python3
"""Verify pinned KernelSU/SUSFS inputs, kernel config, and build AnyKernel3/Raw ZIPs."""
import argparse
import hashlib
import json
import os
import re
import stat
import struct
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_REQUIRED_CONFIG = ("CONFIG_ARM64=y", "CONFIG_ARCH_QCOM=y", "CONFIG_ARCH_KONA=y", "CONFIG_KSU=y")
SUSFS_REQUIRED_CONFIG = (
    "CONFIG_KSU_SUSFS=y",
    "CONFIG_KSU_SUSFS_SUS_PATH=y",
    "CONFIG_KSU_SUSFS_SUS_MOUNT=y",
    "CONFIG_KSU_SUSFS_SUS_KSTAT=y",
    "CONFIG_KSU_SUSFS_SPOOF_UNAME=y",
    "CONFIG_KSU_SUSFS_ENABLE_LOG=y",
    "CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS=y",
    "CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG=y",
    "CONFIG_KSU_SUSFS_OPEN_REDIRECT=y",
    "CONFIG_KSU_SUSFS_SUS_MAP=y",
)
KSUN_LEGACY_REQUIRED_CONFIG = ("CONFIG_KSU_SYSCALL_TABLE_HOOK=y",)
DEVICE_NAMES = ("instantnoodle", "instantnoodlep", "kebab", "lemonades")
AK3_DEVICE_NAMES = (
    "instantnoodle",
    "instantnoodlep",
    "kebab",
    "lemonades",
    "OnePlus8",
    "OnePlus8Pro",
    "OnePlus8T",
    "OnePlus9R",
)
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_lock(root: Path = ROOT) -> dict:
    lock = json.loads((root / "oneplus-susfs-v21.lock.json").read_text())
    expected_top = {"schema", "kernel", "toolchain", "anykernel3", "devices", "susfs", "drivers"}
    if set(lock) != expected_top or type(lock["schema"]) is not int or lock["schema"] != 1:
        raise ValueError("Unexpected susfs lock schema")
    sources = {
        "kernel": {
            "repository": "https://github.com/LineageOS/android_kernel_oneplus_sm8250.git",
            "branch": "lineage-24.0",
            "version": "4.19.325",
            "defconfigs": ["vendor/kona-perf_defconfig", "vendor/oplus.config"],
        },
        "toolchain": {
            "repository": "https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86",
            "clang": "clang-r547379",
        },
        "anykernel3": {
            "repository": "https://github.com/osm0sis/AnyKernel3.git",
        },
    }
    for part, expected in sources.items():
        obj = lock[part]
        pins = {"commit", "tree"} if part == "toolchain" else {"commit"}
        if (
            not isinstance(obj, dict)
            or set(obj) != set(expected) | pins
            or any(obj[k] != v for k, v in expected.items())
            or any(not isinstance(obj[k], str) or not HEX40.fullmatch(obj[k]) for k in pins)
        ):
            raise ValueError("Invalid locked source: " + part)
    if lock["devices"] != list(DEVICE_NAMES):
        raise ValueError("Unexpected device list")

    susfs = lock["susfs"]
    if (
        not isinstance(susfs, dict)
        or set(susfs) != {"version", "patches"}
        or not isinstance(susfs["version"], str)
        or not susfs["version"].startswith("v")
        or not isinstance(susfs["patches"], list)
        or not susfs["patches"]
    ):
        raise ValueError("Invalid susfs section")
    for entry in susfs["patches"]:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"path", "sha256"}
            or not isinstance(entry["path"], str)
            or not entry["path"].startswith("patches-v21/")
            or not isinstance(entry["sha256"], str)
            or not HEX64.fullmatch(entry["sha256"])
        ):
            raise ValueError("Invalid patch lock entry")

    drivers = lock["drivers"]
    if not isinstance(drivers, dict) or not drivers:
        raise ValueError("Invalid drivers section")
    for key, drv in drivers.items():
        if (
            not isinstance(drv, dict)
            or set(drv) != {"name", "repository", "ref", "commit", "dir", "susfs", "manager_url", "driver_patches"}
            or not isinstance(drv["name"], str)
            or not isinstance(drv["repository"], str)
            or not drv["repository"].startswith("https://")
            or not isinstance(drv["ref"], str)
            or not isinstance(drv["commit"], str)
            or not HEX40.fullmatch(drv["commit"])
            or not isinstance(drv["dir"], str)
            or type(drv["susfs"]) is not bool
            or not isinstance(drv["manager_url"], str)
            or not isinstance(drv["driver_patches"], list)
        ):
            raise ValueError("Invalid driver lock entry: " + key)
        for entry in drv["driver_patches"]:
            if (
                not isinstance(entry, dict)
                or set(entry) != {"path", "sha256"}
                or not isinstance(entry["path"], str)
                or not entry["path"].startswith("patches-v21/")
                or not isinstance(entry["sha256"], str)
                or not HEX64.fullmatch(entry["sha256"])
            ):
                raise ValueError("Invalid driver patch entry: " + key)
    return lock


def _verify_patch_entries(entries: list, root: Path = ROOT) -> list:
    verified = []
    for entry in entries:
        p = root / entry["path"]
        if not p.is_file():
            raise ValueError("Missing patch file: " + entry["path"])
        actual = sha256(p)
        if actual != entry["sha256"]:
            raise ValueError(f"Patch SHA-256 mismatch for {entry['path']}: {actual} != {entry['sha256']}")
        verified.append({"path": entry["path"], "sha256": actual})
    return verified


def verify_patches(lock: dict, root: Path = ROOT, driver_key: str = None) -> list:
    entries = list(lock["susfs"]["patches"])
    if driver_key is None:
        for drv in lock["drivers"].values():
            entries.extend(drv["driver_patches"])
    else:
        if driver_key not in lock["drivers"]:
            raise ValueError("Unknown driver: " + driver_key)
        entries = (list(lock["susfs"]["patches"]) if lock["drivers"][driver_key]["susfs"] else []) + list(
            lock["drivers"][driver_key]["driver_patches"]
        )
    return _verify_patch_entries(entries, root)


def disk_tree(directory: Path) -> bytes:
    entries = []
    for path in directory.iterdir():
        info = path.lstat()
        name = os.fsencode(path.name)
        if stat.S_ISDIR(info.st_mode):
            mode, oid = b"40000", disk_tree(path)
        elif stat.S_ISLNK(info.st_mode):
            data = os.readlink(bytes(path))
            mode, oid = b"120000", hashlib.sha1(b"blob %d\0" % len(data) + data).digest()
        elif stat.S_ISREG(info.st_mode):
            mode = b"100755" if info.st_mode & stat.S_IXUSR else b"100644"
            digest = hashlib.sha1(b"blob %d\0" % info.st_size)
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            oid = digest.digest()
        else:
            raise ValueError("Unexpected toolchain file type")
        key = name + (b"/" if mode == b"40000" else b"")
        entries.append((key, mode + b" " + name + b"\0" + oid))
    data = b"".join(entry for _, entry in sorted(entries))
    return hashlib.sha1(b"tree %d\0" % len(data) + data).digest()


def verify_toolchain(repo: Path, toolchain: dict) -> dict:
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repo), *args], text=True).strip()

    name = toolchain["clang"]
    if (
        git("remote", "get-url", "origin") != toolchain["repository"]
        or git("rev-parse", "HEAD") != toolchain["commit"]
        or git("rev-parse", "HEAD:" + name) != toolchain["tree"]
    ):
        raise ValueError("Toolchain source mismatch")
    directory = repo / name
    if directory.is_symlink() or not directory.is_dir() or disk_tree(directory).hex() != toolchain["tree"]:
        raise ValueError("Toolchain checkout mismatch")
    for exe in ("clang", "clang.real", "ld.lld"):
        tool = directory / "bin" / exe
        if not tool.is_file() or directory.resolve() not in tool.resolve().parents or not os.access(tool, os.X_OK):
            raise ValueError("Missing or invalid executable: " + exe)
    return toolchain


def check_config(path: Path, driver_key: str, lock: dict) -> None:
    if driver_key not in lock["drivers"]:
        raise ValueError("Unknown driver: " + driver_key)
    driver = lock["drivers"][driver_key]
    lines = set(path.read_text().splitlines())
    for key in BASE_REQUIRED_CONFIG:
        if key not in lines:
            raise ValueError("Missing expected kernel config: " + key)
    if driver["susfs"]:
        for key in SUSFS_REQUIRED_CONFIG:
            if key not in lines:
                raise ValueError("Missing expected SUSFS kernel config: " + key)
        if "CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER=y" in lines:
            raise ValueError("Unsupported CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER=y for SUSFS v2.1.0")
    else:
        if any(re.fullmatch(r"CONFIG_KSU_SUSFS(?:_\w+)?=[ym]", x) for x in lines):
            raise ValueError("Unexpected SUSFS config in non-SUSFS driver build")
        for key in KSUN_LEGACY_REQUIRED_CONFIG:
            if key not in lines:
                raise ValueError("Missing expected KernelSU-Next legacy config: " + key)


def check_image(path: Path) -> None:
    with path.open("rb") as f:
        header = f.read(64)
    if len(header) != 64 or header[56:60] != b"ARM\x64":
        raise ValueError("Not an uncompressed ARM64 kernel Image")
    if path.stat().st_size <= 64:
        raise ValueError("Kernel Image has no payload")


def check_vmlinux(path: Path) -> None:
    with path.open("rb") as f:
        head = f.read(20)
    if len(head) < 20 or head[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", head, 18)[0] != 183:
        raise ValueError("vmlinux is not a little-endian AArch64 ELF")


def check_build_hashes(image: Path, vmlinux: Path, config: Path, reports: Path) -> None:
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


def installer(devices, label: str) -> str:
    names = "\n".join(f"device.name{i}={device}" for i, device in enumerate(devices, 1))
    return (
        f"### OnePlus SM8250 {label} - TEST CANDIDATE\n"
        "properties() { '\n"
        f"kernel.string=OnePlus SM8250 LineageOS 24.0 {label}\n"
        "do.devicecheck=1\n"
        "do.modules=0\n"
        "do.systemless=0\n"
        "do.cleanup=1\n"
        "do.cleanuponabort=1\n"
        + names
        + "\n"
        "supported.versions=\n"
        "supported.patchlevels=\n"
        "supported.vendorpatchlevels=\n"
        "'; }\n"
        "BLOCK=boot;\n"
        "IS_SLOT_DEVICE=auto;\n"
        "RAMDISK_COMPRESSION=auto;\n"
        "PATCH_VBMETA_FLAG=0;\n"
        ". tools/ak3-core.sh;\n"
        "split_boot;\n"
        "flash_boot;\n"
    )


def package(image: Path, vmlinux: Path, config: Path, reports: Path, ak3: Path, dest: Path, driver_key: str, lock: dict, root: Path = ROOT) -> dict:
    check_config(config, driver_key, lock)
    check_image(image)
    check_vmlinux(vmlinux)
    check_build_hashes(image, vmlinux, config, reports)
    driver = lock["drivers"][driver_key]
    patches = _verify_patch_entries(lock["susfs"]["patches"], root) if driver["susfs"] else []
    driver_patches = _verify_patch_entries(driver["driver_patches"], root)

    release = (reports / "kernel-release.txt").read_text().strip()
    if not (release == lock["kernel"]["version"] or release.startswith(lock["kernel"]["version"] + "-")):
        raise ValueError("Kernel release differs from locked version")
    if (reports / "kernel-commit.txt").read_text().strip() != lock["kernel"]["commit"]:
        raise ValueError("Kernel commit mismatch")
    if (reports / "driver-commit.txt").read_text().strip() != driver["commit"]:
        raise ValueError("Driver commit mismatch")
    if (reports / "ak3-commit.txt").read_text().strip() != lock["anykernel3"]["commit"]:
        raise ValueError("AnyKernel3 commit mismatch")
    toolchain = json.loads((reports / "toolchain.json").read_text())
    if toolchain != lock["toolchain"]:
        raise ValueError("Toolchain receipt mismatch")

    entries = {"LICENSE": ak3 / "LICENSE"}
    for folder in ("META-INF", "tools"):
        for p in sorted((ak3 / folder).rglob("*")):
            if p.is_symlink():
                raise ValueError("Unexpected symlink in installer template")
            if p.is_file():
                entries[p.relative_to(ak3).as_posix()] = p
    for required in (
        "LICENSE",
        "META-INF/com/google/android/update-binary",
        "META-INF/com/google/android/updater-script",
        "tools/ak3-core.sh",
        "tools/magiskboot",
        "tools/busybox",
    ):
        if required not in entries or not entries[required].is_file() or entries[required].stat().st_size == 0:
            raise ValueError("Missing AnyKernel3 file: " + required)

    tag = f"{driver_key}-susfs-{lock['susfs']['version']}" if driver["susfs"] else driver_key
    label = f"{driver['name']} + SUSFS {lock['susfs']['version']}" if driver["susfs"] else driver["name"]
    manifest = {
        "status": "COMPILED_TEST_CANDIDATE_NOT_DEVICE_VALIDATED",
        "driver_key": driver_key,
        "driver": driver,
        "susfs_version": lock["susfs"]["version"] if driver["susfs"] else None,
        "patches": patches,
        "driver_patches": driver_patches,
        "kernel_commit": lock["kernel"]["commit"],
        "kernel_release": release,
        "anykernel3_commit": lock["anykernel3"]["commit"],
        "devices": list(DEVICE_NAMES),
        "image_sha256": sha256(image),
        "config_sha256": sha256(config),
        "vmlinux_sha256": sha256(vmlinux),
        "toolchain": toolchain,
        "compiler": (reports / "clang-version.txt").read_text().strip(),
        "warning": "Not boot-tested. Raw Image is not boot.img; verify with stock boot backup before flashing.",
    }

    dest.mkdir(parents=True, exist_ok=False)
    raw = dest / f"SM8250-lineage24-{tag}-raw-NOT-FLASHABLE.zip"
    candidate = dest / f"SM8250-lineage24-{tag}-AK3.zip"
    manifest_text = json.dumps(manifest, indent=2) + "\n"
    ak3_script = installer(AK3_DEVICE_NAMES, label)
    for target, is_ak3 in ((raw, False), (candidate, True)):
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(image, "Image")
            z.writestr("BUILD-MANIFEST.json", manifest_text)
            if is_ak3:
                for name, path in sorted(entries.items()):
                    z.write(path, name)
                z.writestr("anykernel.sh", ak3_script)
            else:
                z.write(config, "kernel.config")
                z.writestr("README.txt", "Raw kernel Image, NOT a boot.img or a flashable ZIP.\n")
        with zipfile.ZipFile(target) as z:
            if z.testzip() is not None or hashlib.sha256(z.read("Image")).hexdigest() != manifest["image_sha256"]:
                raise ValueError("ZIP verification failed")
            if is_ak3 and z.read("anykernel.sh").decode() != ak3_script:
                raise ValueError("Installer mismatch")
    (dest / "manifest.json").write_text(manifest_text)
    (dest / "SHA256SUMS").write_text(
        "".join(f"{sha256(p)}  {p.name}\n" for p in (raw, candidate, dest / "manifest.json"))
    )
    return manifest


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("lock")
    q.add_argument("key")
    sub.add_parser("verify-patches")
    sub.add_parser("verify-toolchain")
    q = sub.add_parser("check-config")
    q.add_argument("config", type=Path)
    q.add_argument("--driver", required=True)
    q = sub.add_parser("package")
    q.add_argument("--driver", required=True)
    for key in ("image", "vmlinux", "config", "reports", "ak3", "dest"):
        q.add_argument("--" + key, type=Path, required=True)
    a = p.parse_args()

    lock = load_lock()
    if a.cmd == "lock":
        obj = lock
        for key in a.key.split("."):
            obj = obj[key]
        if isinstance(obj, list):
            for item in obj:
                print(item["path"] if isinstance(item, dict) and "path" in item else item)
        elif isinstance(obj, bool):
            print("true" if obj else "false")
        else:
            print(obj)
    elif a.cmd == "verify-patches":
        print(json.dumps(verify_patches(lock), indent=2))
    elif a.cmd == "verify-toolchain":
        receipt = verify_toolchain(ROOT / ".build/clang", lock["toolchain"])
        (ROOT / "reports/toolchain.json").write_text(json.dumps(receipt, indent=2) + "\n")
    elif a.cmd == "check-config":
        check_config(a.config, a.driver, lock)
    else:
        print(
            json.dumps(
                package(a.image, a.vmlinux, a.config, a.reports, a.ak3, a.dest, a.driver, lock),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
