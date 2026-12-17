#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(cat reports/result.txt)" = STANDARD_COMPILE_PASS_ONLY
test ! -e .build/AnyKernel3
repo="$(python3 scripts/package_oneplus_standard.py lock anykernel3.repository)"
sha="$(python3 scripts/package_oneplus_standard.py lock anykernel3.commit)"
git init .build/AnyKernel3
git -C .build/AnyKernel3 remote add origin "$repo"
git -C .build/AnyKernel3 fetch --depth=1 origin "$sha"
git -C .build/AnyKernel3 checkout --detach FETCH_HEAD
test "$(git -C .build/AnyKernel3 rev-parse HEAD)" = "$sha"
git -C .build/AnyKernel3 rev-parse HEAD > reports/ak3-commit.txt
python3 scripts/package_oneplus_standard.py package \
  --image .build/kernel/out/arch/arm64/boot/Image \
  --vmlinux .build/kernel/out/vmlinux \
  --config .build/kernel/out/.config \
  --reports reports --ak3 .build/AnyKernel3 --dest dist
