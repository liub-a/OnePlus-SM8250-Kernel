#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
root="$(pwd)"
DRIVER="${1:-${DRIVER:-resukisu}}"

mkdir -p reports
get_lock() { python3 scripts/package_oneplus_susfs_v21.py lock "$1"; }

kernel_repo="$(get_lock kernel.repository)"
kernel_sha="$(get_lock kernel.commit)"
clang_ref="$(get_lock toolchain.clang)"
clang_repo="$(get_lock toolchain.repository)"
clang_commit="$(get_lock toolchain.commit)"
config_names="$(get_lock kernel.defconfigs)"
mapfile -t defconfigs <<< "$config_names"

driver_repo="$(get_lock "drivers.${DRIVER}.repository")"
driver_ref="$(get_lock "drivers.${DRIVER}.ref")"
driver_sha="$(get_lock "drivers.${DRIVER}.commit")"
driver_dir="$(get_lock "drivers.${DRIVER}.dir")"
driver_susfs="$(get_lock "drivers.${DRIVER}.susfs")"

test "$(uname -s)" = Linux
test "$(uname -m)" = x86_64

if [[ -e .build/kernel || -e dist ]]; then
  echo "Existing .build/kernel or dist directory; use a clean checkout." >&2
  exit 1
fi

mkdir -p .build/kernel

echo "=== [1/6] Fetching pinned kernel source ==="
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

echo "=== [2/6] Preparing pinned AOSP Clang toolchain ==="
if [[ ! -d .build/clang/.git ]]; then
  mkdir -p .build/clang
  git -C .build/clang init
  git -C .build/clang remote add origin "$clang_repo"
  git -C .build/clang config remote.origin.promisor true
  git -C .build/clang config remote.origin.partialclonefilter blob:none
  git -C .build/clang fetch --depth=1 --filter=blob:none origin "$clang_commit"
  git -C .build/clang sparse-checkout set --no-cone "/$clang_ref/"
  git -C .build/clang checkout --detach FETCH_HEAD
fi
python3 scripts/package_oneplus_susfs_v21.py verify-toolchain
clang_bin="$root/.build/clang/$clang_ref/bin"
export PATH="$clang_bin:$PATH"
export ARCH=arm64 SUBARCH=arm64
export KBUILD_BUILD_HOST=github-actions
export KBUILD_BUILD_USER="${DRIVER}"
"$clang_bin/clang" --version | tee reports/clang-version.txt

echo "=== [3/6] Integrating pinned KernelSU driver: ${DRIVER} (${driver_ref}) ==="
# Clone full git history for the driver repo so KSU version calculation (git rev-list --count HEAD) works
git clone --single-branch --branch "$driver_ref" "$driver_repo" ".build/kernel/${driver_dir}" || {
  rm -rf ".build/kernel/${driver_dir}"
  git clone "$driver_repo" ".build/kernel/${driver_dir}"
}
git -C ".build/kernel/${driver_dir}" checkout --detach "$driver_sha"
test "$(git -C ".build/kernel/${driver_dir}" rev-parse HEAD)" = "$driver_sha"
git -C ".build/kernel/${driver_dir}" rev-parse HEAD > reports/driver-commit.txt
echo "$DRIVER" > reports/driver-key.txt

python3 scripts/package_oneplus_susfs_v21.py verify-patches > reports/patches-verified.json
driver_patch_list="$(get_lock "drivers.${DRIVER}.driver_patches")"
if [[ -n "$driver_patch_list" ]]; then
  mapfile -t drv_patches <<< "$driver_patch_list"
  for p in "${drv_patches[@]}"; do
    echo "Applying driver compat patch $p (zero-fuzz)..."
    patch -d ".build/kernel/${driver_dir}" -p1 -F 0 -i "$root/$p" | tee -a reports/patch-apply.log
  done
fi

ln -sfn "../${driver_dir}/kernel" .build/kernel/drivers/kernelsu
if ! grep -q "kernelsu" .build/kernel/drivers/Makefile; then
  printf '\nobj-$(CONFIG_KSU) += kernelsu/\n' >> .build/kernel/drivers/Makefile
fi
if ! grep -q 'drivers/kernelsu/Kconfig' .build/kernel/drivers/Kconfig; then
  sed -i '$i source "drivers/kernelsu/Kconfig"' .build/kernel/drivers/Kconfig
fi

echo "=== [4/6] Applying verified SUSFS patches (if enabled) ==="
if [[ "$driver_susfs" = "true" ]]; then
  mapfile -t patch_list <<< "$(get_lock susfs.patches)"
  for p in "${patch_list[@]}"; do
    echo "Applying $p (zero-fuzz)..."
    patch -d .build/kernel -p1 -F 0 -i "$root/$p" | tee -a reports/patch-apply.log
  done
fi

sed -i 's/ -dirty//g' .build/kernel/scripts/setlocalversion
git -C .build/kernel diff --stat > reports/kernel-diffstat.txt || true

echo "=== [5/6] Configuring kernel ==="
cd .build/kernel
args=(O=out CC="$clang_bin/clang" CLANG_TRIPLE=aarch64-linux-gnu- LD="$clang_bin/ld.lld" LLVM=1)
make "${args[@]}" "${defconfigs[@]}" 2>&1 | tee "$root/reports/defconfig.log"

if [[ "$DRIVER" = "resukisu" ]]; then
  scripts/config --file out/.config \
    -e KSU \
    -d KSU_TRACEPOINT_HOOK \
    -d KSU_MANUAL_HOOK \
    -e KSU_SUSFS \
    -e KSU_SUSFS_SUS_PATH \
    -e KSU_SUSFS_SUS_MOUNT \
    -e KSU_SUSFS_SUS_KSTAT \
    -e KSU_SUSFS_SPOOF_UNAME \
    -e KSU_SUSFS_ENABLE_LOG \
    -e KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS \
    -e KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG \
    -e KSU_SUSFS_OPEN_REDIRECT \
    -e KSU_SUSFS_SUS_MAP
elif [[ "$DRIVER" = "sukisu" ]]; then
  scripts/config --file out/.config \
    -e KSU \
    -d KPM \
    -e KSU_SUSFS \
    -e KSU_SUSFS_SUS_PATH \
    -e KSU_SUSFS_SUS_MOUNT \
    -e KSU_SUSFS_SUS_KSTAT \
    -e KSU_SUSFS_SPOOF_UNAME \
    -e KSU_SUSFS_ENABLE_LOG \
    -e KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS \
    -e KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG \
    -e KSU_SUSFS_OPEN_REDIRECT \
    -e KSU_SUSFS_SUS_MAP \
    -d KSU_SUSFS_PRIORITY_UID_FILTER
elif [[ "$DRIVER" = "ksun_legacy" ]]; then
  scripts/config --file out/.config \
    -e KSU \
    -d KSU_MANUAL_HOOK \
    -d KSU_KPROBES_HOOK \
    -e KSU_SYSCALL_TABLE_HOOK
else
  echo "Unsupported driver: $DRIVER" >&2
  exit 1
fi

make "${args[@]}" olddefconfig 2>&1 | tee -a "$root/reports/defconfig.log"
cp out/.config "$root/reports/kernel.config"
grep -E 'CONFIG_KSU|CONFIG_KPROBES' out/.config | sort | tee "$root/reports/ksu-config.txt"
python3 "$root/scripts/package_oneplus_susfs_v21.py" check-config out/.config --driver "$DRIVER"

echo "=== [6/6] Compiling kernel ==="
make -j"$(nproc)" "${args[@]}" 2>&1 | tee "$root/reports/build.log"
test -s out/arch/arm64/boot/Image
test -s out/vmlinux
cat out/include/config/kernel.release > "$root/reports/kernel-release.txt"
sha256sum out/arch/arm64/boot/Image out/vmlinux out/.config > "$root/reports/image.sha256"
echo "SUSFS_COMPILE_PASS_${DRIVER}" > "$root/reports/result.txt"
