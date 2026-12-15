# 步骤 1 调查记录：启动链与硬件基准

日期：2026-12-12。方式：纯在线取证（工作目录内没有原厂镜像，设备未连接）。

证据等级：**[实证]** 读过一手来源原文；**[推断]** 由实证推出，未在本机验证。
路径相对工作区根目录。

## 1. 启动镜像参数 [实证]

| 字段 | 值 | 绝对地址 | 来源 |
|---|---|---|---|
| header 版本 | v0 | — | 2015 年工具链；UBports 用 AOSP Android-5.1.0_r1 的 mkbootimg |
| pagesize | 4096 | — | UBports、TWRP、pmOS 三方一致 |
| base | `0x40078000` | — | TWRP `BoardConfig.mk`、pmOS `deviceinfo` |
| kernel_offset | `0x00008000` | `0x40080000` | 同上；UBports 写作 base `0x40000000` + offset `0x80000`，绝对地址相同 |
| ramdisk_offset | `0x01f88000` | `0x42000000` | 同上；UBports 写作 `0x2000000` |
| tags_offset | `0xfff88100` | `0x40000100`（32 位回绕） | TWRP、pmOS |
| second_offset | `0x00e88000` | `0x40F00000` | pmOS |
| cmdline | 镜像头里的 cmdline 不生效，实际来自 DTB `/chosen/bootargs` | — | TWRP 注释、下游 `CONFIG_CMDLINE_FROM_BOOTLOADER=y`、原厂 DTS |

原厂 bootargs：`console=ttyFIQ2,115200n8 no_console_suspend`。

证据：
- `ref/ubports-kernel_turbo/ubuntu.mk`
- `ref/downstream/jcadduono_android_device_meizu_PRO5-master-BoardConfig.mk`、`-bootimg.mk`、`-recovery.fstab`
- `ref/downstream/jonsnow888_android_device_meizu_pro5-cm-14.1-BoardConfig.mk`
- `ref/pmaports/device_archived_device-meizu-turbo_deviceinfo`、`device_archived_linux-meizu-turbo_APKBUILD`、`…_config-meizu-turbo.aarch64`

## 2. 分区 [实证，Ubuntu 触摸版机器的 fdisk 输出]

UBports 论坛 topic 2755（/dev/sda，4096 字节扇区，64 GB 机型）：

| 分区 | 大小 | 备注 |
|---|---|---|
| sda25 `dtb` | 4 MiB | 独立的 DTB 分区，紧挨在 bootimg 之前 |
| sda26 `bootimg` | 24 MiB | 6144 扇区；与用户给出的上限一致 |
| sda27 `recovery` | 32 MiB | |

TWRP `recovery.fstab` 用的名字是 `boot` / `recovery`（Flyme 版），按 `by-name` 定位。分区名随固件版本不同，上机时以 `fastboot getvar all` 为准。

## 3. Bootloader 行为

| 结论 | 等级 | 依据 |
|---|---|---|
| 已解锁的 Pro 5 上 `fastboot boot` 返回 `FAILED (remote failure)` | 实证（至少一台、一个固件版本） | `ubports/ubuntu-touch` issue #136，2017-06，Ubuntu 触摸版、已解锁 |
| 原厂 bootloader 锁定时拒绝标准 fastboot 命令，需签名 update.zip 解锁后 `fastboot oem unlock` | 实证 | UBports 论坛 topic 708 |
| bootloader 把 `dtb` 分区里的原厂 DTB 经 x0 交给内核 | 推断（强） | 依据四点：存在独立 `dtb` 分区；TWRP/UBports/pmOS 的镜像都不带 DTB；下游 3.10 内核在 x0 无 DTB 时死循环（`ref/downstream/meizuosc-m576/master-arch_arm64_kernel_setup.c:286`）；pmOS 记录该移植的 USB 网络可用 |
| bootloader 会解压 gzip 内核 | 推断（中） | pmOS 下游内核包用 `Image.gz` 且镜像不带 DTB |
| 进入内核时不配置 CNTVOFF，须改用物理计数器 | 实证于同 SoC 的 Galaxy S6（S-Boot）；Meizu bootloader 未验证 | `ref/community-s6/patches_drivers-clocksource.patch` |

## 4. v7.3.8 内核侧事实 [实证，源码 gregkh/linux v7.3.8]

- `arch/arm64/boot/dts/exynos/` 没有 `7420` 文件；Exynos 7420 在主线叫 `exynos7.dtsi`（另有 `exynos7-espresso.dts`、`exynos7-pinctrl.dtsi`、`exynos7-trip-points.dtsi`）。
- 已有的符号：`USB_DWC3_EXYNOS`、`PHY_EXYNOS5_USBDRD`、`SCSI_UFS_EXYNOS`（`ufs-exynos.o`）、`EXYNOS_ARM64_COMMON_CLK`（`clk-exynos7.o`）。
- `exynos7.dtsi` 已含：CMU topc/top0/top1/ccore/peric0/peric1/peris/fsys0/fsys1、uart0–3、hsi2c0–11、pinctrl、`usbdrd`（`samsung,exynos7-dwusb3` + `snps,dwc3`）、`usbdrd_phy`、`ufs` + `ufs_phy`、PMU syscon、wdt、tmu、rtc，以及 `arm/samsung/exynos-syscon-restart.dtsi`。
- 温控：只有 SoC TMU 一个温区，没有电池 NTC；critical 阈值 115°C。
- arm64 **没有** `CONFIG_ARM64_APPENDED_DTB`，也没有 `BUILTIN_DTB` 选项（只有 riscv 等架构有）；`setup_machine_fdt()` 对 x0 的 DTB 校验失败即停机，不回退。
- `early_map_kernel()` 用 `kaslr_offset = pa_base % MIN_KIMG_ALIGN`，支持内核被放在非 2 MiB 对齐地址（`0x40080000` 可行）。
- `arm_arch_timer.c` 只在 `CONFIG_ARM` 下识别 `arm,cpu-registers-not-fw-configured`。

证据：`ref/mainline-v7.3.8/`。

## 5. 社区与下游参考

| 来源 | 内容 | 位置 |
|---|---|---|
| meizuosc/m576 | 原厂下游内核（3.10），板级 DTS `exynos7420-m86-codegen.dts` 及 SoC dtsi | `ref/downstream/meizuosc-m576/` |
| PabloPL/linux `exynos7420` | 基于 6.3.0，领先上游 11 个提交（2020–2021）；只有 Galaxy S6 的 `exynos7420-zeroflte.dts` | `ref/pablopl-exynos7420/` |
| yaxiaiyuting/galaxy-s6-mainline-debian13 | 同 SoC，主线 7.4-rc5，真机跑通；启动链 S-Boot → uniLoader → mainline | `ref/community-s6/` |

从原厂 DTS 读到的板级事实：
- 原厂 `memory@40000000` 的 `reg` 长度是 `0xC0000000`（3 GiB），从
  `0x40000000` 开始并结束于 `0x100000000`；这不等于节点声明了 4 GiB。
  `0xE1000000` 起有 modem/ION/secure 等保留区，细节见
  [DRAM 审计](memory-audit-2026-12-15.md)。
- PSCI：`smc`，`cpu_off 0x84000002`，`cpu_on 0xC4000003`。
- 调试串口是 UART2 `0x14C30000`（SPI 457，FIQ debugger）；Pro 5 未引出。
- USB：DWC3 `0x15400000`（SPI 223），PHY `0x15500000`，`dr_mode = "otg"`。
- UFS：`0x15570000`。
- 电量计 `bq27x00`（下游配置）。

从 Galaxy S6 项目读到的 7420 主线问题（GPL-2.0 补丁，CC BY-SA 文档，可借鉴，需保留作者与来源）：
- PERIC 总线时钟必须保持常开，否则关掉 UART 门控后下一次访问 CMU 寄存器会挂总线。
- UFS PHY 的符号时钟使能会让主机挂死；UFSP 由固件接管，要走 `SMC 0xC2001810/0xC2001820`。该项目最终把 UFS 探测推迟。
- `nokaslr` 在他们的启动链上会导致 PID 1 被杀。
- CMU_TOP0/TOPC1 的部分寄存器在该板上访问会挂 AXI 总线。

## 6. 宿主机环境 [实证]

- macOS 15.8.3 arm64，10 核 16 GB，磁盘可用约 10 GiB（96% 已用）。
- 缺：`aarch64-linux-gnu-gcc`、`mkbootimg`、`unpackbootimg`、`magiskboot`、docker/podman/colima/lima/qemu、ccache、pahole、elfutils。
- 有：Homebrew LLVM 23.1.7（clang、lld、llvm-ar 等，`/opt/homebrew/opt/llvm/bin` 未入 PATH）、dtc 1.8.1、gmake 4.4.1、bison 3.8.2（keg-only）、libelf 0.8.13、openssl@3、pkgconf、cpio、python3 3.15、fastboot 37.0.3、adb、`gh`（已登录）、`instabox`。
- 本机从未本地交叉编译过内核；既有项目的 arm64 内核走 GitHub Actions 或 instabox（Debian 13 沙箱）。
- 可复用的现成件：
  - AOSP 派生的纯 Python mkbootimg：`~/test/m20-t-mainline-workspace/sources/lk2nd/lk2nd/scripts/mkbootimg`
  - 静态 arm64 BusyBox 1.37.0（含 telnetd/udhcpd/httpd）：`~/test/sagit-audit-work/k23-artifacts/busybox-aarch64-static`，SHA-256 `c2f279d1d5640a0f327890d41cad594c0f059f3fed3f96dd72fdcc4f5e18ec02`
  - configfs gadget + telnetd 的 init 参考：`~/test/meizu16sp-mainline-workspace/initramfs/init`

## 7. 未决问题（步骤 1 时只能上机回答）

现状见第 9 节：备份到手后其中三条已由实物回答。

1. 本机 `fastboot boot` 是否可用。
2. bootloader 是否解压 gzip 内核，还是只接受裸 `Image`。
3. bootloader 是否改写 `/chosen/bootargs`，以及是否通过 `/chosen/linux,initrd-*` 传递 ramdisk 位置。
4. 本机是 3 GB 还是 4 GB 内存，固件如何描述高于 4 GB 的那 1 GB。
5. 本机 `dtb` 分区里原厂 DTB 的真实内容（所有板级数值的最终依据）。

---

## 8. 备份实物取证（2026-12-12 晚；与上文冲突处以本节为准）

来源：用户的全分区备份 `~/Desktop/MeizuPro5-Android-Backup-20261212`。用到的镜像已复制到 `private/stock/`，SHA-256 与备份内的 `manifest.tsv` 一致。设备唯一分区（`private`、`efs`、`proinfo`、`param`、`pnv`、`mnv`）没有复制。

### 8.1 boot 镜像头 [实证]

`private/stock/bootimg.img`，25,165,824 字节（恰好 24 MiB），SHA-256 `999dc1e5fe5bddf77382e9b2a00f1b85f30c64d1b76b926bf061eb8c28afe926`。

| 字段 | 值 | 备注 |
|---|---|---|
| 魔数 / 版本 | `ANDROID!`，头版本 0，头长 1632 字节 | 偏移 0x28、0x2c 均为 0 |
| pagesize | 4096 | |
| kernel | 大小 17,132,904，地址 `0x40080000` | 裸 arm64 `Image`（偏移 56 处为 `ARMd`），不含 DTB |
| ramdisk | 大小 2,893,555，地址 `0x42000000` | gzip |
| second | 大小 0，地址 `0x40f78000` | |
| tags | `0x40000100` | |
| cmdline / name | 空 | |
| id | `75b1a0115a86f69140113db16d0db5aee0afc06f` + 12 字节 0 | 用 AOSP 算法（kernel、长度、ramdisk、长度的 SHA-1）算不出来 |
| 最后区段之后 | 全为 0（0x4e590d 字节） | 没有隐藏内容 |

- 以 `0x40000000` 为基址：kernel `+0x80000`、ramdisk `+0x2000000`、second `+0xf78000`、tags `+0x100`。
- **修正第 1 节**：实物的 second 地址是 `0x40f78000`（pmOS 写的 `0x00e88000` 对不上；second 大小为 0，不影响启动）；tags 就是 `base + 0x100`，`0xfff88100` 只是另一种写法。
- **正对照**：`tools/check-mkbootimg.sh` 用以上参数把原厂的 kernel 和 ramdisk 重新打包、补零到 24 MiB，结果与原厂文件逐字节一致。
- 原厂内核：`Linux version 3.10.61-user … #342 SMP PREEMPT Sat May 13 2017`（社区 ROM，Android 7.1.2，带 Magisk）。
- id 对不上的解释 [推断]：镜像被 Magisk 改过而 id 没有重算；改过的原厂镜像能正常启动，说明 bootloader 不校验 id。镜像里也没有搜到任何 id / sha 校验字符串。

### 8.2 分区 [实证，本机 GPT 备份]

`ref/stock/gpt-sda.txt`。UFS，逻辑扇区 4096 字节，可用范围 LBA 6–15267834（58.24 GiB）。

| 分区 | 名称 | 大小 | 备注 |
|---|---|---|---|
| sda1 | private | 1 MiB | 设备唯一数据，禁碰 |
| sda2 | proinfo | 256 KiB | 设备唯一数据，禁碰 |
| sda3 | misc | 256 KiB | 启动控制块所在 |
| sda21 | param | 4 MiB | 禁碰 |
| sda22 | efs | 8 MiB | 设备唯一数据，禁碰 |
| sda23 | pnv | 2 MiB | 禁碰 |
| sda24 | ldfw | 4 MiB | BL1/BL2 与 EL3 monitor，禁碰 |
| sda25 | dtb | 4 MiB | 原厂 DTB，146,260 字节 |
| sda26 | bootimg | 24 MiB | LBA 7680–13823 |
| sda27 | recovery | 32 MiB | 现为 TWRP |
| sda28 | bootlogo | 32 MiB | |
| sda29–33 | rstinfo、mnv、reserved1–3 | 各 20 MiB | |
| sda41 | system | 2560 MiB | |
| sda42 | custom | 512 MiB | |
| sda43 | cache | 512 MiB | |
| sda44 | userdata | 约 54.5 GiB | |

sda 编号按 GPT 条目序号（从 1 起）。U-Boot 另在 `sdb`、`sdc` 两个 LUN 上，备份里的 `uboot-sdb.img` 即它。

### 8.3 bootloader 行为 [字符串为实证，行为为推断]

证据：`private/stock/uboot-sdb.img`（U-Boot 2012.07 的三星分支，"for M86 oversea"，2016-01；工具链 `aarch64-linux-android-gcc 4.9`）与 `ldfw.img`。用 `tools/find-strings.py` 检索。

| 结论 | 依据（镜像内字符串） | 等级 |
|---|---|---|
| 默认启动：bootimg 读到 `0x4007F000`，`dtb` 分区读到 `0x48000000`，再 `boota` | `bootcmd=movi read bootimg 0x4007F000;movi read dtb 48000000;boota 0x4007F000 - 0x48000000` | 实证 |
| recovery 用同一格式，从 recovery 分区读 | `movi read recovery 0x4007F000;movi read dtb 48000000;boota …` | 实证 |
| ramdisk 位置写进设备树 `/chosen` 交给内核 | `linux,initrd-start`、`linux,initrd-end`、`fdt_chosen`、`bootargs`、`could not set bootargs` | 实证（存在）；具体写法推断 |
| 还会往设备树里写 `/bootinfo`：`board_version`、`uboot_version`、`uboot_git_version`、`machine_type`、`bootloader_unlock` | 同名字符串 | 实证 |
| 启动前校验：魔数、kernel、ramdisk、设备树 | `Bad Android Boot Image magic!`、`Kernel image is corrupt or invalid`、`Ramdisk image is corrupt or invalid`、`Could not find a valid device tree` | 实证 |
| Android 路径按未压缩内核处理 | 解压相关字符串（`GUNZIP: …`、`Unimplemented compression type`）夹在传统 uImage 的消息之间（`## Loading init Ramdisk from Legacy Image`） | 推断（中）→ 用裸 `Image` |
| 启动模式判定：misc 分区的 `boot-recovery`、`boot_mode` 寄存器、按键 | `Checking Boot Mode …`、`misc`、`boot-recovery`、`retry recovery...`、`Enter fastboot mode`、`Auto enter bootloader`、`boot_mode: 0x%x` | 实证（存在）；寄存器取值未知 |
| fastboot 命令集 | `download:`、`erase:`、`flash:`、`getvar:`、`reboot`、`boot`、`Fastboot inactivity timeout` | 实证 |
| 不校验 boot 镜像的 id | 全镜像没有 id / sha 相关字符串 | 推断（中） |

### 8.4 原厂 DTB [实证]

`ref/stock/stock.dts`（由 `dtb.img` 反编译，7121 行）。根兼容串 `"Meizu, M86"`，`#address-cells = <1>`。

- `memory@40000000` 的 `reg` 长度 `0xC0000000`（3 GiB），地址范围
  `[0x40000000, 0x100000000)`；`/memreserve/ 0xf9900000 0x6700000`；
  `0xe1000000` 起的保留区详见 [DRAM 审计](memory-audit-2026-12-15.md)。
- PSCI：`smc`，`cpu_off 0x84000002`，`cpu_on 0xC4000003`，与主线 `exynos7.dtsi` 一致。
- `timer`：`clock-frequency 24000000`、`use-physical-timer`、`use-clocksource-only`。
- GIC：`0x11001000` 起，与主线一致。
- USB：DWC3 `0x15400000`（SPI 223，`otg`），PHY `0x15500000`，PMU 隔离寄存器 `0x105C0704`。引脚 gph1-5 / gpg2-4 复用功能 2，与主线一致。
- UFS：`0x15570000`，PHY `0x15571800`。
- 调试串口 UART2 `0x14C30000`（gpd1-4/5），与主线 `uart2_data` 一致；板上未引出。
- 看门狗在 `0x10020000`（`samsung,s3c2410-wdt`，30 秒），**与主线 `exynos7.dtsi` 的 `0x101d0000` 不同**。
- PMIC s2mps15；电量计 `bq2753x` @0x55；充电器 `ti,bq2589x-1/-2` @0x6b；MUIC `ti,tsu6721-muic` @0x25。
- 主线 `exynos7.dtsi` 里没有任何电池、电量计、充电器节点，所以“免电池”不需要在设备树里另做处理。

### 8.5 同款 SoC 的实机经验（Galaxy S6，`ref/community-s6/`）

yaxiaiyuting/galaxy-s6-mainline，主线 6.6 与 7.4-rc5，真机跑通 8 核、UFS、USB 网络。启动链是 S-Boot → uniLoader → mainline，与本机的 U-Boot 链不同，可借鉴但须验证：

- CNTVOFF 未配置 → 改读 CNTPCT，做法与补丁 0002 相同。
- “未上电或时钟被关的 IP，一访问就静默挂死 AXI 总线”。
- `aclk_peric0_66` / `aclk_peric1_66` 标 `CLK_IS_CRITICAL`，做法与补丁 0003 相同。
- 8 核 SMP 需要 `nohz=off`；GPU 的电源域不能断电（靠 `pd_ignore_unused` 保持）。
- postmarketOS 的 7420 板（S-Boot 链）启动参数带 `clk_ignore_unused`，USB 节点直接用主线 `exynos7.dtsi`。

## 9. 第 7 节未决问题的现状

| 原问题 | 现状 |
|---|---|
| 1. `fastboot boot` | 用户实测不支持（2026-12-12）；bootloader 里有 `boot` 命令，可留作一次零写入的尝试 |
| 2. gzip 还是裸 Image | 裸 `Image`（8.3，推断中） |
| 3. initrd 与 bootargs 的传递 | initrd 经 `/chosen/linux,initrd-*`（实证存在）；bootargs 来自 `dtb` 分区里的 DTB（`console=ttyFIQ2,115200n8 no_console_suspend ro.hardware=m86 ess_setup=0x46000000`）。本移植改用内建 DTB，只从原厂 DTB 里取 initrd 位置 |
| 4. 内存 | 原厂 DTB 声明 3 GiB；当前 r57 DTS 声明到 `0xe1000000`，长度 2.515625 GiB（TD-11） |
| 5. 原厂 DTB 内容 | 已取得（8.4） |
