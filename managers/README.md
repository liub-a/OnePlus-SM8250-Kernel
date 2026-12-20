# Matched KernelSU Manager APKs

Each APK in this directory matches the pinned driver revisions in `../oneplus-susfs-v21.lock.json`, `../oneplus-susfs-v24.lock.json`, and `../sony-susfs-v24.lock.json`:

| Driver Key | Lockfile / SUSFS | Kernel Version / UAPI | Manager APK | Upstream Release |
|---|---|---|---|---|
| `resukisu` | `oneplus-susfs-v21.lock.json` (`v2.1.0`) | `35171` (`v4.2.0-rc3`, `uapi: 4`) | `ReSukiSU_v4.2.0-rc3_35171-arm64-v8a-release.apk` | https://github.com/Baka-SU/BakaSU/releases/tag/v4.2.0-rc3 |
| `resukisu_main` | `sony-susfs-v24.lock.json` (`v2.4.0`) | `35309` (`v4.2.0-rc3-963810b7`, `uapi: 6`) | `BakaSU_v4.2.0-rc3_35309-arm64-v8a-release.apk` | https://github.com/Baka-SU/BakaSU/actions/runs/49481745458 |
| `resukisu_main` | `oneplus-susfs-v24.lock.json` (`v2.4.0`) | `35341` (`v1.0.0-5a0e8dd6`, `uapi: 7`) | `BakaSU_v1.0.0_35341-arm64-v8a-release.apk` | https://github.com/Baka-SU/BakaSU/releases/tag/v1.0.0 |
| `sukisu` | `oneplus-susfs-v21.lock.json` / `v24` | `35000` (`v3.0.0`, SukiSU-Nova) | `SukiSU_Nova_v3.0.0_35000-arm64-v8a-release.apk` | https://github.com/SukiSU-Ultra/SukiSU-Ultra/releases/tag/v3.0.0 |
| `ksun_legacy` | `oneplus-susfs-v21.lock.json` (no SUSFS) | `v3.4.2` (`legacy`) | `KernelSU_Next_v3.4.2_33355-release.apk` | https://github.com/KernelSU-Next/KernelSU-Next/releases/tag/v3.4.2 |

Verify integrity before installing:

```bash
cd managers && shasum -a 256 -c SHA256SUMS
```
