#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root="$(pwd)"
mkdir -p reports
get_lock() { python3 scripts/package_oneplus_standard.py lock "$1"; }
kernel_repo="$(get_lock kernel.repository)"
kernel_sha="$(get_lock kernel.commit)"
clang_ref="$(get_lock toolchain.clang)"
clang_repo="$(get_lock toolchain.repository)"
clang_commit="$(get_lock toolchain.commit)"
config_names="$(get_lock kernel.defconfigs)"
mapfile -t defconfigs <<< "$config_names"
test "$(uname -s)" = Linux
test "$(uname -m)" = x86_64
if [[ -e .build || -e dist ]]; then
  echo "Existing build or dist directory; use a clean checkout." >&2
  exit 1
fi
mkdir -p .build/clang .build/kernel
git -C .build/kernel init
git -C .build/kernel remote add origin "$kernel_repo"
git -C .build/kernel fetch --depth=1 origin "$kernel_sha"
git -C .build/kernel checkout --detach FETCH_HEAD
test "$(git -C .build/kernel rev-parse HEAD)" = "$kernel_sha"
git -C .build/kernel rev-parse HEAD > reports/kernel-commit.txt
if [[ -f .build/kernel/.gitmodules ]]; then
  git -C .build/kernel submodule update --init --recursive --depth=1
  git -C .build/kernel submodule status --recursive > reports/submodules.txt
fi
git -C .build/clang init
git -C .build/clang remote add origin "$clang_repo"
git -C .build/clang config remote.origin.promisor true
git -C .build/clang config remote.origin.partialclonefilter blob:none
git -C .build/clang fetch --depth=1 --filter=blob:none origin "$clang_commit"
git -C .build/clang sparse-checkout set --no-cone "/$clang_ref/"
git -C .build/clang checkout --detach FETCH_HEAD
python3 scripts/package_oneplus_standard.py verify-toolchain
clang_bin="$root/.build/clang/$clang_ref/bin"
export PATH="$clang_bin:$PATH"
export ARCH=arm64 SUBARCH=arm64
export KBUILD_BUILD_HOST=github-actions KBUILD_BUILD_USER=standard
"$clang_bin/clang" --version | tee reports/clang-version.txt
cd .build/kernel
args=(O=out CC="$clang_bin/clang" CLANG_TRIPLE=aarch64-linux-gnu- LD="$clang_bin/ld.lld" LLVM=1)
make "${args[@]}" "${defconfigs[@]}" 2>&1 | tee "$root/reports/defconfig.log"
cp out/.config "$root/reports/kernel.config"
python3 "$root/scripts/package_oneplus_standard.py" check-config out/.config
make -j"$(nproc)" "${args[@]}" 2>&1 | tee "$root/reports/build.log"
test -s out/arch/arm64/boot/Image
test -s out/vmlinux
cat out/include/config/kernel.release > "$root/reports/kernel-release.txt"
sha256sum out/arch/arm64/boot/Image out/vmlinux out/.config > "$root/reports/image.sha256"
echo STANDARD_COMPILE_PASS_ONLY > "$root/reports/result.txt"
