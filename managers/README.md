# Matched KernelSU Manager APKs

Each APK in this directory matches the pinned driver revision in `../susfs.lock.json`:

| Driver Key | Kernel Version Code | Manager APK | Upstream Release |
|---|---|---|---|
| `resukisu` | `35171` (`v4.2.0-rc3`) | `ReSukiSU_v4.2.0-rc3_35171-arm64-v8a-release.apk` | https://github.com/ReSukiSU/ReSukiSU/releases/tag/v4.2.0-rc3 |
| `sukisu` | `35000` (`v3.0.0`, SukiSU-Nova) | `SukiSU_Nova_v3.0.0_35000-arm64-v8a-release.apk` | https://github.com/SukiSU-Nova/SukiSU-Nova/releases/tag/v3.0.0 |
| `ksun_legacy` | `v3.4.2` (`legacy`) | `KernelSU_Next_v3.4.2_33355-release.apk` | https://github.com/KernelSU-Next/KernelSU-Next/releases/tag/v3.4.2 |

Verify integrity before installing:

```bash
cd managers && shasum -a 256 -c SHA256SUMS
```
