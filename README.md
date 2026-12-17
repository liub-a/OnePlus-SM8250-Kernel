# OnePlus-SM8250-Kernel

SM8250 系列内核构建，提供一加标准 LineageOS 24.0 基线构建（`oneplus-standard.lock.json`）、一加 KernelSU + SUSFS `v2.1.0` / `v2.4.0` 构建（`oneplus-susfs-v21.lock.json`、`oneplus-susfs-v24.lock.json`）以及索尼 SM8250 KernelSU + SUSFS `v2.4.0` 构建（`sony-susfs-v24.lock.json`）。均固定 Linux 4.19.325、源码提交、Clang r547379 的 AOSP 提交和子目录 Git tree 以及 AnyKernel3 提交。构建在联网前验证锁表来源、版本及配置顺序。更新工具链时，先独立核对 [AOSP 指定提交下的目录及 tree](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+/70a12c4fe88940ab2b0e6d763492dffa2f07e15a/clang-r547379/)，同时更新锁表的 commit 与 tree。

按固定提交浅取，并通过 blob 过滤和稀疏检出获取指定目录。首次执行编译器前，用磁盘文件、可执行位和符号链接重算 Git 目录树，与锁表及检出提交逐项核对；不回退到系统 Clang。打包再次核对 `reports/toolchain.json`，将来源与 Git 身份写入清单。这不是下载归档的 SHA-256，也不是独立签名证明。离线测试用临时 Git 仓库，不代表 AOSP 实际拉取、完整编译或设备启动通过。

## 支持的设备与机型对照

本仓库所有构建线均面向 **LineageOS 24.0（Android 17，Linux 4.19.325）** 的 SM8250（Snapdragon 865 / 870）机型：

| 品牌 / 内核源 | 机型代号 | 对应型号 | 构建配置（defconfig） | AnyKernel3 机型校验值 | 对应工作流 | 真机验证状态 |
|---|---|---|---|---|---|---|
| **OnePlus SM8250**<br>（`LineageOS/android_kernel_oneplus_sm8250@9a15643e`） | `lemonades` | OnePlus 9R | `vendor/kona-perf_defconfig` + `vendor/oplus.config`（4 机型共用同一 `Image`） | `lemonades` / `OnePlus9R` | `oneplus-standard-kernel.yml`<br>`oneplus-susfs-v21-kernel.yml`<br>`oneplus-susfs-v24-kernel.yml` | **已真机验证**（`v2.1.0` & `v2.4.0` BakaSU） |
| OnePlus SM8250 | `instantnoodle` | OnePlus 8 | 同上 | `instantnoodle` / `OnePlus8` | 同上 | 未真机测试 |
| OnePlus SM8250 | `instantnoodlep` | OnePlus 8 Pro | 同上 | `instantnoodlep` / `OnePlus8Pro` | 同上 | 未真机测试 |
| OnePlus SM8250 | `kebab` | OnePlus 8T | 同上 | `kebab` / `OnePlus8T` | 同上 | 未真机测试 |
| **Sony SM8250**<br>（`LineageOS/android_kernel_sony_sm8250@45794daa`） | `pdx203` | Sony Xperia 1 II | `vendor/kona-perf_defconfig` + `vendor/edo.config` + `vendor/pdx203.config`（独立 `Image`） | `pdx203` / `XQ-AT51` / `XQ-AT52` / `XQ-AT42` / `XQ-AT72` / `SO-51A` / `SOG01` | `sony-susfs-v24-kernel.yml` | 未真机测试（CI 编译通过，Run `49972659508`） |
| Sony SM8250 | `pdx206` | Sony Xperia 5 II | `vendor/kona-perf_defconfig` + `vendor/edo.config` + `vendor/pdx206.config`（独立 `Image`） | `pdx206` / `XQ-AS52` / `XQ-AS62` / `XQ-AS72` / `XQ-AS42` / `SO-52A` / `SOG02` | `sony-susfs-v24-kernel.yml` | 未真机测试（CI 编译通过，Run `49972659508`） |

> 注意：OnePlus 4 个 SM8250 机型共享同一份 `Image` 与 AK3 包；Sony `pdx203` 与 `pdx206` 因机型配置片（`CONFIG_MACH_SONY_PDX203` / `CONFIG_MACH_SONY_PDX206`）不同，分别产出独立的 `Image` 与 AK3 包，**不可混刷**。

## CI 与工作流触发说明

推送 `main` 分支的构建相关文件仅自动执行 `preflight`（Bash 语法检查、锁表/补丁校验及 Python 打包单元测试，不执行内核编译），避免消耗无关 CI 资源。**完整内核编译必须手动触发 `workflow_dispatch`**，通过预检后才开始编译，输出包含源码版本、最终配置、日志、校验和及两个 ZIP：

- Raw: 普通归档，不可刷入，`Image` 不是 `boot.img`。
- AK3 TEST: 使用固定 AnyKernel3 提交、启用机型检查、仅替换标准内核、不主动修改 vbmeta 标志。不包含示例 ramdisk、patch、modules；仅为编译测试候选，未验证 ROM/boot/vendor 模块兼容性，不应直接刷入生产手机。

打包测试使用合成文件验证格式和失败路径，不代表实际内核已经编译或设备已经启动。工作流不创建 Release、不自动刷机。

### 各个 GitHub Actions 工作流与参数

网页端触发方式：打开仓库 **Actions** → 左侧选择对应工作流 → 点击 **Run workflow** → 保持分支 `main` → 选择 `driver` 参数（如适用）→ 确认运行。

| 工作流文件 / 名称 | 用途 | 参数（`inputs`）与默认值 | CLI 触发示例（`gh`） |
|---|---|---|---|
| `.github/workflows/oneplus-standard-kernel.yml`<br>（`OnePlus SM8250 - Standard Kernel`） | 一加 SM8250 标准 LineageOS 24.0 对照基线（不含 KernelSU / SUSFS） | 无参数 | `gh workflow run oneplus-standard-kernel.yml --ref main` |
| `.github/workflows/oneplus-susfs-v21-kernel.yml`<br>（`OnePlus SM8250 - KernelSU + SUSFS v2.1.0`） | 一加 SM8250 KernelSU + SUSFS `v2.1.0` 稳态线 | `driver`（必填，默认 `resukisu`）：<br>- `resukisu`：BakaSU/ReSukiSU `v4.2.0-rc3` + SUSFS `v2.1.0`<br>- `sukisu`：SukiSU-Nova `v3.0.0` + SUSFS `v2.1.0`<br>- `ksun_legacy`：KernelSU-Next-Legacy（不含 SUSFS）<br>- `all`：同时编译以上 3 个变体 | `gh workflow run oneplus-susfs-v21-kernel.yml --ref main -f driver=resukisu` |
| `.github/workflows/oneplus-susfs-v24-kernel.yml`<br>（`OnePlus SM8250 - KernelSU + SUSFS v2.4.0`） | 一加 SM8250 KernelSU + SUSFS `v2.4.0`（含 4.19 `selinux_hide` 与 `priority_uid_filter` 移植线） | `driver`（必填，默认 `all`）：<br>- `resukisu_main`：BakaSU `main@963810b7` + SUSFS `v2.4.0`（推荐）<br>- `sukisu`：SukiSU-Nova `v3.0.0` + SUSFS `v2.4.0`<br>- `all`：同时编译以上 2 个变体 | `gh workflow run oneplus-susfs-v24-kernel.yml --ref main -f driver=resukisu_main` |
| `.github/workflows/sony-susfs-v24-kernel.yml`<br>（`Sony SM8250 - KernelSU + SUSFS v2.4.0`） | 索尼 SM8250（`pdx203` Xperia 1 II / `pdx206` Xperia 5 II）LineageOS 24.0 KernelSU + SUSFS `v2.4.0` | `device`（必填，默认 `all`：`pdx203` / `pdx206` / `all`）<br>`driver`（必填，默认 `all`：`resukisu_main` / `sukisu` / `all`） | `gh workflow run sony-susfs-v24-kernel.yml --ref main -f device=all -f driver=resukisu_main` |

## KernelSU + SUSFS 工作流与真机测试状态

除标准对照基线外，仓库另提供三套独立的 KernelSU + SUSFS 编译工作流（均固定 Linux 4.19.325 + Clang r547379）：

- `oneplus-susfs-v21-kernel.yml`（锁表 `oneplus-susfs-v21.lock.json`，补丁 `patches-v21/`）：一加 SM8250 SUSFS `v2.1.0` 稳态线。
- `oneplus-susfs-v24-kernel.yml`（锁表 `oneplus-susfs-v24.lock.json`，补丁 `patches-v24/`）：一加 SM8250 SUSFS `v2.4.0`（含 4.19 `selinux_hide`、`priority_uid_filter` 空指针保护修复与 `adbroot` / `shell -> su` 隐藏）。
- `sony-susfs-v24-kernel.yml`（锁表 `sony-susfs-v24.lock.json`，复用补丁 `patches-v24/`）：索尼 SM8250（`LineageOS/android_kernel_sony_sm8250@45794daa`，Linux 4.19.325）SUSFS `v2.4.0` 线，支持 `pdx203`（Xperia 1 II）与 `pdx206`（Xperia 5 II），共用相同 `resukisu_main` / `sukisu` 驱动与对应 Manager APK。
- 关于内核层可解决哪些风控/环境检测以及与用户态模块、ROM、硬件的边界，详见 [docs/detection-capabilities.md](docs/detection-capabilities.md)。

> **品牌更名说明**：上游 `ReSukiSU/ReSukiSU` 已正式更名为 [`Baka-SU/BakaSU`](https://github.com/Baka-SU/BakaSU)（包名仍为 `com.resukisu.resukisu`，官方发布签名不变；仓库驱动键沿用 `resukisu` / `resukisu_main` 以保持工作流兼容）。

### 实机测试与管理器（Manager）对照矩阵

| 工作流 / 驱动键 | 驱动与 SUSFS 版本 | 对应 Manager 版本 / 包名 / UAPI | Manager 获取来源 | 真机测试状态 |
|---|---|---|---|---|
| `oneplus-susfs-v21-kernel.yml` / `resukisu` | **BakaSU（原 ReSukiSU `v4.2.0-rc3@239e1e88`）+ SUSFS `v2.1.0`** | `ReSukiSU v4.2.0-rc3`（`versionCode: 35171`、`uapi: 4`、`com.resukisu.resukisu`，仓库内置 `managers/ReSukiSU_v4.2.0-rc3_35171-arm64-v8a-release.apk`） | [Releases `v4.2.0-rc3`](https://github.com/Baka-SU/BakaSU/releases/tag/v4.2.0-rc3) | **真机通过**（OnePlus 9R `lemonades` / LineageOS 24.0） |
| `oneplus-susfs-v24-kernel.yml` / `resukisu_main` | **BakaSU（`main@963810b7`）+ SUSFS `v2.4.0`（含 4.19 `selinux_hide`）** | `BakaSU v4.2.0-rc3-963810b7`（`versionCode: 35309`、`uapi: 6`、`com.resukisu.resukisu`，仓库内置 `managers/BakaSU_v4.2.0-rc3_35309-arm64-v8a-release.apk`；**不可与 `uapi: 4` 旧版 `ksud` 混用**） | [Actions Run `49481745458`](https://github.com/Baka-SU/BakaSU/actions/runs/49481745458)（已归档至 `managers/`） | **真机通过**（OnePlus 9R `lemonades` / LineageOS 24.0，含 4.19 `selinux_hide`、`priority_uid_filter` 修复、`adbroot` / `shell -> su` 隐藏及全栈模块） |
| `oneplus-susfs-v21-kernel.yml` / `sukisu` | SukiSU-Nova（`builtin@4bec532d`）+ SUSFS `v2.1.0` | `SukiSU-Nova v3.0.0`（`versionCode: 35000`、`com.sukisu.nova`，仓库内置 `managers/SukiSU_Nova_v3.0.0_35000-arm64-v8a-release.apk`；不兼容旧 `com.sukisu.ultra`） | [SukiSU-Ultra Releases `v3.0.0`](https://github.com/SukiSU-Ultra/SukiSU-Ultra/releases/tag/v3.0.0) | **未真机测试**（仅 CI 编译通过） |
| `oneplus-susfs-v21-kernel.yml` / `ksun_legacy` | KernelSU-Next-Legacy（`legacy@e5f5ec99`，不含 SUSFS） | `KernelSU-Next v3.4.2`（`versionCode: 33355`、`com.rifsxd.ksunext`，仓库内置 `managers/KernelSU_Next_v3.4.2_33355-release.apk`） | [KernelSU-Next Releases `v3.4.2`](https://github.com/KernelSU-Next/KernelSU-Next/releases/tag/v3.4.2) | **未真机测试**（仅 CI 编译通过） |
| `oneplus-susfs-v24-kernel.yml` / `sukisu` | SukiSU-Nova（`builtin@4bec532d`）+ SUSFS `v2.4.0` | `SukiSU-Nova v3.0.0`（`versionCode: 35000`、`com.sukisu.nova`，仓库内置 `managers/SukiSU_Nova_v3.0.0_35000-arm64-v8a-release.apk`） | [SukiSU-Ultra Releases `v3.0.0`](https://github.com/SukiSU-Ultra/SukiSU-Ultra/releases/tag/v3.0.0) | **未真机测试**（仅 CI 编译通过） |
| `sony-susfs-v24-kernel.yml` / `resukisu_main`（`pdx203` / `pdx206`） | **BakaSU（`main@963810b7`）+ SUSFS `v2.4.0`** | `BakaSU v4.2.0-rc3-963810b7`（`versionCode: 35309`、`uapi: 6`，仓库内置 `managers/BakaSU_v4.2.0-rc3_35309-arm64-v8a-release.apk`） | [Actions Run `49481745458`](https://github.com/Baka-SU/BakaSU/actions/runs/49481745458)（已归档至 `managers/`） | **未真机测试**（仅 CI 编译通过） |
| `sony-susfs-v24-kernel.yml` / `sukisu`（`pdx203` / `pdx206`） | SukiSU-Nova（`builtin@4bec532d`）+ SUSFS `v2.4.0` | `SukiSU-Nova v3.0.0`（`versionCode: 35000`、`com.sukisu.nova`，仓库内置 `managers/SukiSU_Nova_v3.0.0_35000-arm64-v8a-release.apk`） | [SukiSU-Ultra Releases `v3.0.0`](https://github.com/SukiSU-Ultra/SukiSU-Ultra/releases/tag/v3.0.0) | **未真机测试**（仅 CI 编译通过） |

### 机型与刷写注意

- 以上真机验证目前仅覆盖 **OnePlus 9R（`lemonades`）+ LineageOS 24.0（Android 17）**；其余 OnePlus 候选机型（`instantnoodle`、`instantnoodlep`、`kebab`）与 Sony 候选机型（`pdx203`、`pdx206`）**均尚未真机测试**。
- 刷写任何变体前务必保留同版本官方原厂 `boot.img` 备份，先用 `fastboot boot` 无损试启验证，再决定是否永久刷入。
- BakaSU `ksud` 默认会将 `/data/adb/ksu/bin/ksu_susfs` 硬/软链接到 `/data/adb/ksud`；安装第三方 `susfs4ksu` 模块写入 `ksu_susfs` 前务必先 `rm -f /data/adb/ksu/bin/ksu_susfs` 断链，避免覆盖 `/data/adb/ksud` 导致丢失 Root。
