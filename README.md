# Xiaomi Mi 6 (`sagit`) — ReSukiSU (BakaSU) + SUSFS v2.4.0 内核构建仓库

面向 **小米 6 (`sagit`) MIUI 10 (`V10.3.1.0.OCACNXM`, Android 8.0.0, Linux 4.4.78, msm8998)** 的 GitHub Actions 自动构建仓库。

## 特性摘要
- **内核基线**：`MiCode/Xiaomi_Kernel_OpenSource` 分支 `sagit-o-oss`（精确匹配 `4.4.78`、`sagit_user_defconfig`）
- **Root 方案**：[Baka-SU/BakaSU](https://github.com/Baka-SU/BakaSU)（原 ReSukiSU，支持 Android 8.0 / SDK 26 与非 SAR `/init.rc`）
- **隐藏方案**：SUSFS **v2.4.0**（4.4 专用内核补丁 + BakaSU inline hooks + `CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER`）
- **4.4.78 专项适配**：
  - 移除 `include/linux/susfs_def.h` 在 4.4 不存在的 `<linux/bits.h>`
  - 移植 `fs/proc/task_mmu.c`（无 `smaps_rollup` 的 `show_smap`）与 `kernel/sys.c`（4.4 `newuname`）两处补丁差异
  - 去掉 `KernelSU/kernel/Kconfig` 对 4.4 不存在的 `THREAD_INFO_IN_TASK` 依赖（arm64 `thread_info.flags` 为 64 位）
  - 显式启用 `CONFIG_OVERLAY_FS=y`（`sagit_user_defconfig` 原生未开启）
- **内置驱动、网络与文件系统增强**：
  - 音频：`CONFIG_SND_SOC_MSM8998=y` 已原生内置于 `sagit-o-oss`
  - Wi-Fi：默认内置同版本 4.4.78（LineageOS 15.1 `msm8998` 锁定提交）的 `qcacld-3.0` + `qca-wifi-host-cmn` + `fw-api`，并启用 WCN3990 / `CONFIG_HELIUMPLUS=y`，无需替换 `/vendor/lib/modules/qca_cld3_wlan.ko`
  - **WireGuard 内核态**：默认内置 [WireGuard/wireguard-linux-compat](https://github.com/WireGuard/wireguard-linux-compat)（`v1.0.20220627`），开启 `CONFIG_WIREGUARD=y`
  - **Realtek USB 网卡（含 2.5G）**：替换 4.4 旧版 `r8152.c` 为 [wget/realtek-r8152-linux](https://github.com/wget/realtek-r8152-linux)（锁定提交 `48b2c257` + 4.4 兼容垫片），开启 `CONFIG_USB_RTL8152=y`，原生支持 **RTL8152 / RTL8153 (1G) 与 RTL8156 / RTL8156B (2.5G)** USB 网卡
  - **ZRAM LZ4**：开启 `CONFIG_ZRAM_LZ4_COMPRESS=y` 与 `CONFIG_CRYPTO_LZ4=y`
  - **exFAT**：默认内置 [namjaejeon/linux-exfat-oot](https://github.com/namjaejeon/linux-exfat-oot)（`for-kernel-version-from-4.1.0` 分支锁定提交 `68072a2dc3bf9d73e8bda9b82fa3f93a7e9ff0a5`），开启 `CONFIG_EXFAT_FS=y`、`CONFIG_EXFAT_DEFAULT_IOCHARSET="utf8"` 与 `CONFIG_NLS_UTF8=y`，完整支持 exFAT 读写与中文文件名
  - **NTFS**：默认开启内核内置 `CONFIG_NTFS_FS=y`、`CONFIG_NTFS_RW=y` 与 `CONFIG_FUSE_FS=y`、`CONFIG_NLS_UTF8=y`（内核原生支持 NTFS 完整读取及安全原地覆写；如需新建/删除文件可配合用户态 `ntfs-3g` 通过 FUSE 挂载）
  - **USB OTG 串口与镜像**：开启 `USB_ACM`、`CH341`、`CP210X`、`FTDI_SIO`、`PL2303` 与 `ISO9660_FS`（含 Joliet/ZISOFS）、`UDF_FS`
  - **Docker / Linux 容器支持**：开启全套 `PID/UTS/IPC/USER/NET_NS`、`SYSVIPC`、`POSIX_MQUEUE`、`CGROUP_DEVICE/PIDS/MEMCG/BLK_CGROUP/CFS_BANDWIDTH`、`MACVLAN/IPVLAN/DUMMY` 与 `IP_VS` 负载均衡模块

## 使用方法

### 1. 推送到 GitHub 并触发构建
```bash
git init -b main
git add .
git commit -m "Initial sagit ReSukiSU + SUSFS v2.4.0 build"
git remote add origin https://github.com/<你的用户名>/sagit-resukisu-susfs.git
git push -u origin main
```
进入 GitHub 仓库 → **Actions** → **Build ReSukiSU + SUSFS kernel for Xiaomi Mi 6 (sagit, MIUI 10 / Android 8.0)** → **Run workflow**（默认 `variant=susfs`，且 `builtin_wlan`、`builtin_exfat`、`builtin_ntfs`、`builtin_wireguard`、`builtin_r8152`、`enable_containers_and_otg` 均已默认开启）。

构建完成后可在 **Releases (`latest-susfs`)** 或 **Artifacts** 下载：
- `Image.gz-dtb-susfs`：裸内核镜像（推荐用于本地重打包测试）
- `sagit-resukisu-susfs.zip`：AnyKernel3 刷机包
- `kernel-susfs.config` / `SHA256SUMS.txt`

### 2. 重要提醒：先恢复干净的官版 Boot Ramdisk（卸载 Magisk）
> **小米 6 (Android 8.0) 为非 SAR 设备**，Magisk 30.7 会修改 `boot.img` 的 ramdisk（`magiskinit`）。
> 若直接把 KernelSU 内核打包到含 Magisk ramdisk 的 `boot.img` 中，可能导致 Magisk 与 KernelSU 冲突或无法开机！

推荐安全流程：
1. **先备份当前 `boot` 分区**（已含 Magisk，作为救砖保底）。
2. 获取 **干净的 MIUI 10 `V10.3.1.0.OCACNXM` 官方 `boot.img`**（可在 Magisk App 内点「卸载 Magisk → 还原原厂镜像」，或从 `/data/magisk_backup_*` / 官方线刷包提取 `boot.img`）。
3. 使用本仓库 `tools/repack_boot.py` 将 `Image.gz-dtb-susfs` 替换进**干净官版 `boot.img`**：
   ```bash
   python tools/repack_boot.py stock_boot.img Image.gz-dtb-susfs sagit_ksu_susfs_boot.img
   ```
4. **先用 `fastboot boot` 临时启动测试（不写入分区，重启即可恢复）**：
   ```bash
   adb reboot bootloader
   fastboot boot sagit_ksu_susfs_boot.img
   ```
5. 验证开机、Wi-Fi、声音、蓝牙正常，并安装 BakaSU / ReSukiSU 管理器确认 Root 与 SUSFS v2.4.0 生效后，再考虑正式刷入：
   ```bash
   fastboot flash boot sagit_ksu_susfs_boot.img
   ```
