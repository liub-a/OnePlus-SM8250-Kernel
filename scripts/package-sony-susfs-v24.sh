#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
DEVICE="${1:-${DEVICE:-pdx203}}"
DRIVER="${2:-${DRIVER:-resukisu_main}}"

test "$(cat reports/result.txt)" = "SONY_SUSFS_V24_COMPILE_PASS_${DEVICE}_${DRIVER}"
test ! -e .build/AnyKernel3

repo="$(python3 scripts/package_sony_susfs_v24.py lock anykernel3.repository)"
sha="$(python3 scripts/package_sony_susfs_v24.py lock anykernel3.commit)"

git init .build/AnyKernel3
git -C .build/AnyKernel3 remote add origin "$repo"
git -C .build/AnyKernel3 fetch --depth=1 origin "$sha"
git -C .build/AnyKernel3 checkout --detach FETCH_HEAD
test "$(git -C .build/AnyKernel3 rev-parse HEAD)" = "$sha"
git -C .build/AnyKernel3 rev-parse HEAD > reports/ak3-commit.txt

python3 scripts/package_sony_susfs_v24.py package \
  --device "$DEVICE" \
  --driver "$DRIVER" \
  --image .build/kernel/out/arch/arm64/boot/Image \
  --vmlinux .build/kernel/out/vmlinux \
  --config .build/kernel/out/.config \
  --reports reports \
  --ak3 .build/AnyKernel3 \
  --dest dist
