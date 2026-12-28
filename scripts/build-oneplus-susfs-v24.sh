#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
root="$(pwd)"
DRIVER="${1:-${DRIVER:-resukisu_main}}"

mkdir -p reports
get_lock() { python3 scripts/package_oneplus_susfs_v24.py lock "$1"; }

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
nomount_repo="$(get_lock nomount.repository)"
nomount_ref="$(get_lock nomount.ref)"
nomount_sha="$(get_lock nomount.commit)"
bbg_repo="$(get_lock baseband_guard.repository)"
bbg_ref="$(get_lock baseband_guard.ref)"
bbg_sha="$(get_lock baseband_guard.commit)"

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
python3 scripts/package_oneplus_susfs_v24.py verify-toolchain
clang_bin="$root/.build/clang/$clang_ref/bin"
export PATH="$clang_bin:$PATH"
export ARCH=arm64 SUBARCH=arm64
export KBUILD_BUILD_HOST=github-actions
export KBUILD_BUILD_USER="${DRIVER}_v24"
"$clang_bin/clang" --version | tee reports/clang-version.txt

echo "=== [3/6] Integrating pinned KernelSU driver: ${DRIVER} (${driver_ref}) ==="
git clone --single-branch --branch "$driver_ref" "$driver_repo" ".build/kernel/${driver_dir}" || {
  rm -rf ".build/kernel/${driver_dir}"
  git clone "$driver_repo" ".build/kernel/${driver_dir}"
}
git -C ".build/kernel/${driver_dir}" checkout --detach "$driver_sha"
test "$(git -C ".build/kernel/${driver_dir}" rev-parse HEAD)" = "$driver_sha"
git -C ".build/kernel/${driver_dir}" rev-parse HEAD > reports/driver-commit.txt
echo "$DRIVER" > reports/driver-key.txt

python3 scripts/package_oneplus_susfs_v24.py verify-patches > reports/patches-verified.json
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

echo "=== [4/6] Applying verified SUSFS v2.4.0 patches & NoMount built-in ==="
mapfile -t patch_list <<< "$(get_lock susfs.patches)"
for p in "${patch_list[@]}"; do
  echo "Applying $p (zero-fuzz)..."
  patch -d .build/kernel -p1 -F 0 -i "$root/$p" | tee -a reports/patch-apply.log
done

echo "Integrating pinned NoMount (${nomount_ref} @ ${nomount_sha})..."
git clone --depth=1 --branch "$nomount_ref" "$nomount_repo" .build/kernel/NoMount || {
  rm -rf .build/kernel/NoMount
  git clone "$nomount_repo" .build/kernel/NoMount
}
git -C .build/kernel/NoMount checkout --detach "$nomount_sha"
test "$(git -C .build/kernel/NoMount rev-parse HEAD)" = "$nomount_sha"
git -C .build/kernel/NoMount rev-parse HEAD > reports/nomount-commit.txt
ln -sfn "../NoMount/kernel/src" .build/kernel/fs/nomount
if ! grep -q "nomount" .build/kernel/fs/Makefile; then
  printf '\nobj-$(CONFIG_NOMOUNT) += nomount/\n' >> .build/kernel/fs/Makefile
fi
if ! grep -q 'fs/nomount/Kconfig' .build/kernel/fs/Kconfig; then
  sed -i '$i source "fs/nomount/Kconfig"' .build/kernel/fs/Kconfig
fi

echo "Integrating pinned Baseband-guard (${bbg_ref} @ ${bbg_sha})..."
git clone --single-branch --branch "$bbg_ref" "$bbg_repo" .build/kernel/Baseband-guard || {
  rm -rf .build/kernel/Baseband-guard
  git clone "$bbg_repo" .build/kernel/Baseband-guard
}
git -C .build/kernel/Baseband-guard checkout --detach "$bbg_sha"
test "$(git -C .build/kernel/Baseband-guard rev-parse HEAD)" = "$bbg_sha"
git -C .build/kernel/Baseband-guard rev-parse HEAD > reports/bbg-commit.txt
ln -sfn "../Baseband-guard" .build/kernel/security/baseband-guard
if ! grep -q "baseband-guard" .build/kernel/security/Makefile; then
  printf '\nobj-$(CONFIG_BBG) += baseband-guard/\n' >> .build/kernel/security/Makefile
fi
if ! grep -q 'security/baseband-guard/Kconfig' .build/kernel/security/Kconfig; then
  awk '
    { a[NR]=$0 } END {
      last=0; for(i=1;i<=NR;i++) if(a[i] ~ /^endmenu[[:space:]]*$/) last=i;
      for(i=1;i<=NR;i++) {
        if(i==last) print "source \"security/baseband-guard/Kconfig\"";
        print a[i];
      }
    }' .build/kernel/security/Kconfig > .build/kernel/security/Kconfig.tmp
  mv .build/kernel/security/Kconfig.tmp .build/kernel/security/Kconfig
fi

sed -i 's/ -dirty//g' .build/kernel/scripts/setlocalversion
git -C .build/kernel diff --stat > reports/kernel-diffstat.txt || true

echo "=== [5/6] Configuring kernel (SUSFS v2.4.0) ==="
cd .build/kernel
args=(O=out CC="$clang_bin/clang" CLANG_TRIPLE=aarch64-linux-gnu- LD="$clang_bin/ld.lld" LLVM=1)
make "${args[@]}" "${defconfigs[@]}" 2>&1 | tee "$root/reports/defconfig.log"

if [[ "$DRIVER" = "resukisu_main" ]]; then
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
    -e KSU_SUSFS_SUS_MAP \
    -e KSU_SUSFS_PRIORITY_UID_FILTER \
    -e NOMOUNT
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
    -e KSU_SUSFS_PRIORITY_UID_FILTER \
    -e NOMOUNT
else
  echo "Unsupported SUSFS v2.4.0 driver: $DRIVER" >&2
  exit 1
fi

scripts/config --file out/.config \
  -e TCP_CONG_ADVANCED \
  -e TCP_CONG_CUBIC \
  -e TCP_CONG_BBR \
  -e NET_SCH_FQ \
  -d DEFAULT_CUBIC \
  -e DEFAULT_BBR \
  --set-str DEFAULT_TCP_CONG "bbr" \
  -e IP_SET \
  -e IP_SET_BITMAP_IP \
  -e IP_SET_BITMAP_IPMAC \
  -e IP_SET_BITMAP_PORT \
  -e IP_SET_HASH_IP \
  -e IP_SET_HASH_IPMARK \
  -e IP_SET_HASH_IPPORT \
  -e IP_SET_HASH_IPPORTIP \
  -e IP_SET_HASH_IPPORTNET \
  -e IP_SET_HASH_IPMAC \
  -e IP_SET_HASH_MAC \
  -e IP_SET_HASH_NET \
  -e IP_SET_HASH_NETNET \
  -e IP_SET_HASH_NETPORT \
  -e IP_SET_HASH_NETPORTNET \
  -e IP_SET_HASH_NETIFACE \
  -e IP_SET_LIST_SET \
  -e NETFILTER_XT_SET \
  -e NF_NAT_IPV6 \
  -e IP6_NF_NAT \
  -e IP6_NF_TARGET_MASQUERADE \
  -e NF_NAT_MASQUERADE_IPV6 \
  -e NETFILTER_XT_TARGET_HL \
  -e IP_NF_TARGET_TTL \
  -e IP6_NF_TARGET_HL \
  -e BBG \
  -d BBG_BLOCK_BOOT \
  -d BBG_BLOCK_RECOVERY \
  --set-str LSM "lockdown,yama,loadpin,safesetid,integrity,selinux,smack,tomoyo,apparmor,bpf,baseband_guard"

make "${args[@]}" olddefconfig 2>&1 | tee -a "$root/reports/defconfig.log"
cp out/.config "$root/reports/kernel.config"
grep -E 'CONFIG_KSU|CONFIG_KPROBES|CONFIG_NOMOUNT|CONFIG_TCP_CONG|CONFIG_DEFAULT_TCP_CONG|CONFIG_NET_SCH_FQ|CONFIG_IP_SET|CONFIG_NETFILTER_XT_SET|CONFIG_NF_NAT_IPV6|CONFIG_IP6_NF_NAT|CONFIG_IP6_NF_TARGET_MASQUERADE|CONFIG_NETFILTER_XT_TARGET_HL|CONFIG_IP_NF_TARGET_TTL|CONFIG_IP6_NF_TARGET_HL|CONFIG_BBG|CONFIG_LSM=' out/.config | sort | tee "$root/reports/ksu-config.txt"
python3 "$root/scripts/package_oneplus_susfs_v24.py" check-config out/.config --driver "$DRIVER"

echo "=== [6/6] Compiling kernel ==="
make -j"$(nproc)" "${args[@]}" 2>&1 | tee "$root/reports/build.log"
test -s out/arch/arm64/boot/Image
test -s out/vmlinux
cat out/include/config/kernel.release > "$root/reports/kernel-release.txt"
sha256sum out/arch/arm64/boot/Image out/vmlinux out/.config > "$root/reports/image.sha256"
echo "SUSFS_V24_COMPILE_PASS_${DRIVER}" > "$root/reports/result.txt"
