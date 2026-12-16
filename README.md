# OnePlus-SM8250-Kernel

一加 SM8250 系列内核构建。当前工作流仅编译标准 LineageOS 24.0 内核作为对照基线，不含 KernelSU 或 SUSFS。固定 Linux 4.19.325、源码提交、Clang r547379 版本标签和 AnyKernel3 提交，详见 `sources.lock.json`。编译器归档哈希在构建时记录，尚未固定为预期哈希。

## CI

推送 main 的构建相关文件仅执行 Bash 语法检查及 Python 打包单元测试。完整标准内核编译必须手动触发，并通过预检后才开始，避免消耗无关 CI 资源。最终配置须包含 ARM64/KONA，且不能含 KernelSU。编译和打包输出包含源码版本、最终配置、日志、校验和及两个 ZIP。

- Raw: 普通归档，不可刷入，Image 不是 boot.img。
- AK3 TEST: 使用固定 AnyKernel3 提交、启用机型检查、仅替换标准内核、不主动修改 vbmeta 标志。不包含示例 ramdisk、patch、modules；仅为编译测试候选，未验证 ROM/boot/vendor 模块兼容性，不应直接刷入生产手机。

机型候选为 instantnoodle、instantnoodlep、kebab、lemonades。打包测试使用合成文件验证格式和失败路径，不代表实际内核已经编译或设备已经启动。工作流不创建 Release、不自动刷机。

历史研究在本地 `history/2026-12-16-preflight/`，不纳入此次公开 CI 提交。原仓库保留：https://github.com/liub-a/KernelSU_Build_Test 和 https://github.com/liub-a/oneplus8-kernelsu-susfs。
