# 内核层隐藏能力与检测边界说明

本文说明本仓库 **BakaSU（原 ReSukiSU）+ SUSFS `v2.4.0`（Linux 4.19 移植线）** 内核能够解决哪些风控/环境检测，以及哪些项目超出内核边界、需由用户态模块或 ROM/硬件决定。

> **测试基准**：OnePlus 9R（`lemonades`）/ LineageOS 24.0（Android 17）/ Linux 4.19.325，使用 DuckDetector（Build 1195）实测验证。

---

## 一、内核层可直接解决的检测项

### 1. 内核身份与启动参数（`Kernel Check`）
- **内核版本名伪装（`spoof_uname`）**：通过 SUSFS 拦截 `uname()` 系统调用，将自定义构建名与编译时间统一伪装为原厂风格（如 `4.19.157-perf+`），保证 `System.getProperty("os.version")`、`uname()`、`uname -r` 三源一致，规避自定义内核关键字与编译指纹扫描。
- **启动参数伪装（`spoof_cmdline_or_bootconfig`）**：清理或替换 `/proc/cmdline`（及 `bootconfig`）中的非官方启动参数。
- **内核地址隔离与漏洞防护**：保持 `kptr_restrict` 生效，且 LineageOS 4.19.325 基线已包含 CVE-2024-43093 等修复。

### 2. 挂载点、命名空间与文件痕迹（`Mount` / `Root Managers`）
- **SUSFS 挂载与路径隐藏（`sus_mount` / `sus_path` / `sus_kstat`）**：
  - 自动隐藏非官方挂载记录、OverlayFS / bind mount 痕迹与异常设备号/inode 元数据。
  - 隐藏 `/system/addon.d`、自定义 ROM 残余路径及敏感模块路径；配合 `mountify` 避免暴露 `/proc/self/mounts` 与 `/proc/self/mountinfo` 中的模块痕迹。
- **自定义 ROM 静态文件过滤（`hide_cusrom` / `hide_vendor_sepolicy` / `hide_compat_matrix`）**：
  - 通过挂载干净副本或隐藏原路径，消除 `vendor_sepolicy.cil`、`vendor_file_contexts`、`system_ext_sepolicy.cil`、`compatibility_matrix.device.xml` 中的 `lineage` 关键字。
- **KernelSU 进程隔离（`umount` / 非 Root App 卸载模块挂载）**：未授权应用默认处于卸载挂载视图中，不暴露 Root 管理与模块文件系统变更。

### 3. SELinux 策略与上下文隐藏（`SELinux` / `LSPosed`）
依赖 SUSFS `v2.4.0` 的 **`selinux_hide`（4.19 完整移植）** 及本仓库 4.19 驱动补丁（`patches-v24/driver-resukisu-419-sus-type.patch`）：
- **隐藏 Root / Hook 相关 SELinux Type（`SUS_TYPE_HLIST`）**：
  - 将 `ksu`、`ksu_file`、`magisk`、`magisk_file`、`lsposed_file`、`xposed_data`、`xposed_file`、`zygisk_file`、`yukizygisk_file`、`droidspacesd`、`msd_app`、`msd_daemon` 等类型对非特权进程返回 `EINVAL`（不存在），同时通过：
    - `app_zygote` 原始 `selinuxfs` 上下文校验（`Context validity oracle`）
    - `NETLINK_SELINUX` 套接字上下文识别
    - `app_zygote` 写 `/proc/self/attr/current` 探测
    - `ksu_types` 13500 轮 A/B 写入时序侧信道检测
    - `xxksu` 同 FD 事务与尾随字节检测
- **隐藏受控访问边（`SUS_AVD_ALLOWED_HLIST`）**：
  - 屏蔽 `untrusted_app -> ksu_file`、`untrusted_app -> xposed_data` 等 DirtySepolicy 查询边，使 `LSPosed` 与 `SELinux` 相关策略探测返回 `Denied` / `INVALID`。
- **LineageOS 固有 SELinux 策略项（`59d9a46`，已实机刷入启动）**：
  - 针对 LineageOS 在 `user` 构建中保留的 `u:r:adbroot:s0` 类型及 `shell -> su (process)` 转换边，在内核策略初始化阶段纳入 `SUS_TYPE_HLIST` 与 `SUS_AVD_ALLOWED_HLIST` 隐藏。
- **AVC 日志伪装（`avc_log_spoofing`）**：阻止 `su` / `ksu` 相关 AVC 拒绝日志被侧信道采集。

### 4. `getpriority()` 跨 UID 可见性侧信道（`Dangerous Apps`）
- **SUSFS `v2.4.0` `priority_uid_filter`**：
  - 拦截普通应用通过 `getpriority(PRIO_USER, uid)` 枚举已安装的 Root 管理器或隐藏应用 UID 的侧信道（即使 HMA-OSS 已在 Java/PackageManager 层隐藏包名，旧版内核仍会因 `getpriority` 返回值差异泄露 UID 存在性）。
  - 本仓库在 `patches-v24/01-susfs-v240-core-419.patch` 中修复了上游 Linux 4.19 下 `kfree_rcu(NULL, rcu)` 导致的首次设置空指针崩溃问题，使 `ksu_susfs set_priority_uid_filter` 在 4.19 上可稳定运行。

---

## 二、需由用户态模块解决（非内核直接负责）

内核无法单独替代以下用户态机制，需要配套模块协同：

| 检测类别 | 负责组件 | 说明 |
|---|---|---|
| **应用列表隐藏**（`Root Managers` / `Network Risk`） | **HMA-OSS**（配合 `priority_uid_filter`） | 隐藏 Root 管理器、Xposed 模块及代理 App（如 `FlClash`）的包名查询；内核负责补齐底层 `getpriority` UID 侧信道。 |
| **Bootloader / VBMeta 属性一致性**（`System Properties` / `Bootloader`） | **TEESimulator** + **VBMeta Fixer** + `post-fs-data.d` 预置 | 同步 `ro.boot.vbmeta.digest` 与 `ro.boot.vbmeta.public_key_digest`，并保证 Zygote 启动前即写入避免 Java `Build` 缓存不一致。 |
| **Zygisk 注入痕迹**（`Zygisk`） | **Zygisk Next** / **Vector** 等注入框架本身 | 如 `pthread_key` 残留、linker/匿名内存特征取决于用户态注入框架实现，不属于内核 SUSFS 职责。 |
| **机型与 ROM 属性伪装**（`System Properties`） | **Device Faker** / `resetprop` 脚本（末尾执行 `resetprop -c`） | 伪装品牌、机型、指纹、`userdebug` / `test-keys` 等系统属性；删除属性后用 `resetprop -c` 重建异常属性区避免留下 `prop_area` 空洞。 |
| **代理与网络环境**（`Network Risk`） | **Box for Root（透明代理）** / 关闭 VPN 接口 | 检测器会检查活动 VPN transport、代理环境变量及已安装代理 App；透明代理可避开 VPN transport 标记。 |
| **ADB 调试状态**（`ADB Runtime`） | 系统设置（关闭 USB 调试 / 无线调试） | 开启 `adb` 时属于正常运行时状态提示，关闭调试开关即可消除。 |

---

## 三、内核与常规模块均无法解决的硬件/ROM 边界

以下检测项由硬件信任根或 ROM 自身框架决定，**无法靠刷内核或 SUSFS 模块消除**：

1. **TEE 硬件密钥证明与证书链（`TEE` / `Bootloader` Trust Root）**：
   - 未导入有效硬件 Keybox 时，AOSP 软件证书链会被识别为 `Trust: AOSP`（或过期证书链）；这取决于 TEE 证明密钥，而非内核。
2. **Widevine DRM L3 降级**：
   - 解锁 Bootloader 后，高通 TrustZone 内的 `widevine` TA 会返回 `SESSION_OPEN(NOT_PROVISIONED)`，导致硬件级安全解码降为 L3；不存在合法的纯内核/软件模块可恢复真 L1。
3. **LineageOS 固有框架与原生库特征（`Custom ROM`）**：
   - `ServiceManager.listServices()` 暴露的 LineageOS 专属系统服务（如 `lineage*`）、已加载的 `org.lineageos.platform-res.apk` 资源包、`libstagefright.so` 中的 ROM 编译符号等，属于 Android Framework / Bionic / 系统分区固有特征。
   - 彻底隐藏这类特征只能通过修改 AOSP/LineageOS 源码并重编整套 ROM（例如社区的 `bionic` + `frameworks/base` 源码级补丁），单靠内核或模块无法覆盖。
4. **系统自带组件触发的保守型内存提示（`Memory` Review）**：
   - 例如系统原装 `/product/app/webview/webview.apk` 在运行期产生的少量私有匿名可执行页（8 kB），因 Android 安全策略禁止普通应用读取 `/proc/self/pagemap` 导致检测器无法逐页回溯比对，从而给出 `Review` 提示；此类提示并非 Root 或 Hook 注入所致，无需也不能通过放宽 `/proc/self/pagemap` 权限去“消除”。

---

## 四、实测覆盖速查表

| 检测卡片 | 内核（BakaSU + SUSFS v2.4.0）贡献 | 最终依赖 |
|---|---|---|
| `Kernel Check` | **主导解决**（`uname` / `cmdline` / `kptr`） | 内核 + `susfs4ksu` 配置 |
| `Mount` | **主导解决**（`sus_mount` / `sus_path` / `umount`） | 内核 + `mountify` |
| `SELinux` | **主导解决**（4.19 `selinux_hide` + 驱动补丁） | 内核（`selinux_hide=1`） |
| `LSPosed`（SELinux 侧） | **协同解决**（隐藏 `xposed_data` / `lsposed_file`） | 内核 + LSPosed/Vector 作用域控制 |
| `Dangerous Apps`（UID 侧信道） | **主导解决**（`priority_uid_filter` + 4.19 修复） | 内核 + `priority_uid_filter.txt` |
| `Root Managers` | **协同解决**（`umount` + `priority_uid_filter`） | HMA-OSS + 内核 |
| `System Properties` | **辅助**（`spoof_cmdline` / `hide_cusrom`） | `resetprop` + TEESimulator + `post-fs-data.d` |
| `Custom ROM` | **部分缓解**（清 `.cil` / `compat_matrix` / `addon.d`） | 其余固有服务属 ROM 源码边界 |
| `TEE` / `Bootloader` / DRM L3 | **不可解决** | 硬件 Keybox / TrustZone / Bootloader 状态 |
| `Zygisk` / `Network Risk` / `ADB Runtime` / `Memory` | **非内核边界** | 注入框架 / 代理形态 / 调试开关 / 系统 WebView 固有行为 |
