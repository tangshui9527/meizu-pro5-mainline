# 资料来源与证据

本文件记录调研时实际使用的公开资料、关键结论，以及本地仓库里的证据位置。所有链接均为外部资料；本地路径相对于仓库根目录。

## 一、U-Boot 链式引导与手机目标

### 1. Samsung Exynos Generic ARMv8 Boards（exynos-mobile）

- URL: https://docs.u-boot.org/en/latest/board/samsung/exynos-mobile.html
- 关键结论：
  - 该目标是给手机用的通用 ARMv8 Exynos 板级支持；
  - 明确写“Boards are expected to boot with a primary bootloader, such as S-BOOT or S-LK, which hands off control to U-Boot”；
  - U-Boot 镜像用 FIT 打包所有 DTB，启动时按板级 compatible 选 FDT；
  - 构建方式 `make exynos-mobile_defconfig` + `DEVICE_TREE=<dtb>`，产物 `.output/u-boot.bin`。
- 用途：证明“原厂 S-BOOT/S-LK -> U-Boot”的链式模型是主线支持的方向，不是野路子。

### 2. Samsung 2017 A series phones（axy17lte）

- URL: https://docs.u-boot.org/en/latest/board/samsung/axy17lte.html
- 关键结论：
  - “U-Boot can be used as a chain-loaded bootloader to replace Samsung’s original SBOOT bootloader. It is loaded as an Android boot image through SBOOT.”
  - payload 可以是“纯 U-Boot”，也可以是“U-Boot + U-Boot 的 payload”；
  - 给了 `mkbootimg` 的示例：`--kernel u-boot.bin --ramdisk <FIT payload>`；
  - 提醒 SBOOT 会修改 payload 的某段内存（示例范围 `0x401f8550-0x401f9280`），payload 里这段会被破坏。
- 用途：链式引导的直接先例；也提醒 Pro5 要确认原厂 u-boot 是否修改 payload。

### 3. Samsung Exynos 7870 Boards（v2026.04）

- URL: https://docs.u-boot.org/en/v2026.04/board/samsung/exynos-mobile/exynos7870.html
- 关键结论：
  - 用 `dtbTool-exynos` 把 `u-boot.dtb` 打成 QCDT；
  - 用 `mkbootimg` 打包：`--kernel .output/u-boot-nodtb.bin --dt stub-dt.img`；
  - 文档明确写“Offsets are not provided to mkbootimg as S-BOOT ignores them”；
  - 首次刷入用 Odin/Heimdall；已有 U-Boot 后可按音量下进 bootmenu，再进 fastboot。
- 用途：最接近 Pro5 的打包模板；QCDT + `u-boot-nodtb.bin` 是第一版首选。

### 4. QCDT 格式说明

- URL: https://wiki.postmarketos.org/wiki/QCDT
- 用途：理解 QCDT 是 Samsung 手机 boot image 里存放多个 DTB 的容器；Exynos 7870 文档用它。

### 5. dtbTool-exynos

- URL: https://github.com/dsankouski/dtbtool-exynos
- 用途：把 U-Boot 的 `.dtb` 打成 QCDT `dt.img`。

### 6. osm0sis/mkbootimg

- URL: https://github.com/osm0sis/mkbootimg
- 用途：Exynos 7870 文档指定的 `mkbootimg` 实现，支持 `--dt`。

### 7. postmarketOS U-Boot porting

- URL: https://wiki.postmarketos.org/wiki/U-Boot_porting
- 关键结论：
  - 移植前先拿到原厂 bootloader 的 UART 口；
  - 需要熟悉 RAM map；
  - 文中有 “Add exynos7420 espresso board”“Add exynos7420 SOC support” 的示例链接。
- 用途：说明“没有 UART”是链式 U-Boot 的最大现实障碍；也说明 Exynos7420 的 U-Boot 支持历史。

### 8. postmarketOS Exynos 4412 链式引导

- URL: https://wiki.postmarketos.org/wiki/Exynos_4412
- 关键结论：
  - U-Boot 可以被 chainload，即打包进 boot.img，由 S-Boot 启动；
  - 也可以作为 primary bootloader，但需要签名/bl1 条件。
- 用途：链式引导的另一条先例，说明“U-Boot 放 boot.img”不是 Exynos7870 独有。

### 9. U-Boot Exynos7420 SoC 支持补丁

- URL: https://patchwork.ozlabs.org/project/uboot/patch/1460544222-5342-9-git-send-email-ta.omasab@gmail.com/
- 关键结论：2016 年 Thomas Abraham 提交了 Exynos7420 SoC 支持；`CONFIG_DEVICE_TREE_LIST` 里出现 `exynos7420-espresso7420`，`CONFIG_IRAM_BASE=0x02100000`。
- 用途：说明 Exynos7420 的 U-Boot 支持源自 Espresso7420 评估板，不是手机。

## 二、U-Boot fastboot 能力

### 10. Android Fastboot（U-Boot 文档）

- URL: https://docs.u-boot.org/en/latest/android/fastboot.html
- 关键结论：
  - 标准命令支持 `boot`、`continue`、`download`、`erase`、`flash`、`getvar`、`reboot`、`reboot-bootloader`、`reboot-recovery`、`set_active`、`ucmd`、`acmd`；
  - OEM 命令支持 `oem format`、`oem partconf`、`oem bootbus`、`oem run`、`oem console`、`oem board`；
  - “Support for eMMC, NAND and SPI flash memory devices is included.”（**没有 UFS**）；
  - `fastboot boot` 可以启动 Android boot image，或让 fastboot 客户端把 zImage 包成 Android image；
  - `fastboot_bootcmd` 可替换默认的 `bootm <CONFIG_FASTBOOT_BUF_ADDR>`。
- 用途：证明 U-Boot fastboot 能补上原厂缺的 `boot`/`reboot-recovery`/`oem run`；也证明 UFS 不在其存储后端列表里。

### 11. U-Boot UFS Kconfig

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/ufs/Kconfig
- 关键结论：UFS 主机控制器平台驱动只有 AMD Versal、Cadence、MediaTek、PCI、Qualcomm、Renesas、Rockchip、TI；**没有 Exynos**。
- 用途：UFS 缺口的直接证据。

### 12. U-Boot DWC3 Kconfig

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/usb/dwc3/Kconfig
- 关键结论：
  - `USB_DWC3_GENERIC` 依赖 `DM_USB`、`USB_DWC3`、`MISC`；
  - `USB_DWC3_PHY_SAMSUNG` 的 help 写“Exynos5 SoC series”，但当前 PHY 驱动实现只 match 7870/850（见下条）。
- 用途：USB gadget 的配置基础；注意 help 与实际 match 表的差异。

### 13. U-Boot Exynos USB DRD PHY 驱动

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/phy/phy-exynos-usbdrd.c
- 关键结论：
  - `exynos_usbdrd_phy_of_match[]` 只有 `samsung,exynos7870-usbdrd-phy` 和 `samsung,exynos850-usbdrd-phy`；
  - 驱动内部 variant 也只有 `EXYNOS7870_USBDRD_PHY`、`EXYNOS850_USBDRD_PHY`；
  - 没有 `samsung,exynos7-usbdrd-phy`。
- 用途：USB PHY 是链式 U-Boot 的关键缺口；需要新增 Exynos7 变体。

### 14. U-Boot PHY 7870 支持补丁（2026-01）

- URL: https://patchwork.ozlabs.org/project/uboot/patch/20260103-phy-usb-exynos7870-v1-1-08f3e9814b86@disroot.org/
- 关键结论：2026 年 1 月仍在给这个 PHY 驱动加 7870 变体，说明该驱动是活跃开发中的新代码，Exynos7 还没被覆盖。
- 用途：判断上游不会“顺手”支持 7420，需要自己补。

## 三、U-Boot 板级代码与配置

### 15. exynos-mobile 板级代码

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/board/samsung/exynos-mobile/exynos-mobile.c
- 关键结论：
  - `misc_init_r()` 调用 `exynos_blk_env_setup()`，后者 `blk_get_dev("mmc", 0)`，找不到就 `-ENODEV`；
  - `exynos_fastboot_setup()` 也依赖 `mmc` 设备，并动态分配 fastboot buffer；
  - `board_fdt_blob_setup()` 在内部 FDT 无效时使用前一级 bootloader 的 FDT；
  - `board_early_init_f()` 从 FDT 解析 DRAM banks；
  - `CONFIG_POSITION_INDEPENDENT`、`CONFIG_SKIP_LOWLEVEL_INIT` 在 defconfig 里。
- 用途：说明 Pro5 没有 eMMC 时，板级代码会先失败；需要适配 SD 设备号或允许无 MMC。

### 16. exynos-mobile defconfig

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/configs/exynos-mobile_defconfig
- 关键结论：
  - `CONFIG_POSITION_INDEPENDENT=y`、`CONFIG_SKIP_LOWLEVEL_INIT=y`；
  - `CONFIG_BUTTON_CMD=y`、`CONFIG_BUTTON_REMAP_PHONE_KEYS=y`；
  - `CONFIG_USB_FUNCTION_FASTBOOT=y`、`CONFIG_FASTBOOT_FLASH=y`；
  - `CONFIG_USB_DWC3=y`、`CONFIG_USB_DWC3_GENERIC=y`、`CONFIG_USB_GADGET=y`；
  - `CONFIG_MMC_DW=y`、`CONFIG_DFU_MMC=y`；
  - `CONFIG_FASTBOOT_BUF_ADDR=0xdead0000`；
  - `CONFIG_FASTBOOT_FLASH_MMC_DEV=0`；
  - `CONFIG_SYS_BOOTM_LEN=0x2000000`；
  - `CONFIG_OF_UPSTREAM=y`、`CONFIG_OF_BOARD=y`。
- 用途：链式 U-Boot 的现成基底；也暴露了 `0xdead0000` 超出 3 GiB、MMC 设备号写死 0 的问题。

### 17. exynos-mobile 环境变量

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/board/samsung/exynos-mobile/exynos-mobile.env
- 关键结论：
  - `stdout=serial,vidconsole`、`stdin=serial,button-kbd`；
  - `bootcmd=bootefi bootmgr; pause; bootmenu`；
  - `fastbootcmd=echo "Fastboot Mode"; fastboot -l $fastboot_addr_r usb 0`；
  - `bootmenu_1=Enter Fastboot Mode=run fastbootcmd`；
  - `button_cmd_0_name=Volume Down Key`、`button_cmd_0=bootmenu`。
- 用途：说明“音量下进 fastboot”已有现成机制，但需要按键节点和显示/盲操作适配。

### 18. exynos7420 SoC DTS（U-Boot）

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/arch/arm/dts/exynos7420.dtsi
- 关键结论：只有 `fin_pll`、`clock_topc`、`clock_top0`、`clock_peric1`、`pinctrl@13470000`、`serial@14C30000`；没有 MMC/USB/UFS/PMIC。
- 用途：说明 `espresso7420` 目标不能直接用于 Pro5。

### 19. espresso7420 defconfig

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/configs/espresso7420_defconfig
- 关键结论：
  - `CONFIG_TEXT_BASE=0x43E00000`；
  - `CONFIG_SYS_LOAD_ADDR=0x43e00000`；
  - `CONFIG_SYS_BOOTM_LEN=0x800000`；
  - 没有 `CONFIG_MMC`、没有 USB、没有 fastboot。
- 用途：证明它是评估板串口目标，不是手机目标。

### 20. Exynos Kconfig（U-Boot）

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/arch/arm/mach-exynos/Kconfig
- 关键结论：
  - `ARCH_EXYNOS7` 覆盖 Exynos7420；
  - `TARGET_ESPRESSO7420` 仍然存在，`select SUPPORT_SPL`；
  - `TARGET_EXYNOS_MOBILE` 是通用手机目标。
- 用途：说明 Exynos7420 仍在上游树里，但只有评估板目标 + 通用手机目标，没有 Pro5 板级。

### 21. Exynos DWMMC 驱动

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/mmc/exynos_dw_mmc.c
- 关键结论：`exynos_dwmmc_ids[]` 支持 `samsung,exynos7-dw-mshc-smu`、`samsung,exynos7-dw-mshc` 等；非 removable 节点默认 `dev_index=0`（eMMC），removable 默认 `dev_index=2`（SD）。
- 用途：说明 MMC/SD 驱动本身可用，主要缺 DTS 节点和板级设备号适配。

### 22. Exynos7420 时钟与 pinctrl Kconfig

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/clk/exynos/Kconfig
- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/pinctrl/exynos/Kconfig
- 关键结论：`CLK_EXYNOS7420`、`PINCTRL_EXYNOS7420` 都存在。
- 用途：说明 SoC 基础驱动不是瓶颈。

### 23. U-Boot PMIC Kconfig

- URL: https://raw.githubusercontent.com/u-boot/u-boot/master/drivers/power/pmic/Kconfig
- 关键结论：有 `PMIC_S2MPS11`，但没有明确的 S2MPS15/Pro5 PMIC 支持。
- 用途：PMIC 可能需要另补；第一版可以依赖原厂 u-boot 已上电。

## 四、Pro5 硬件与本地证据

### 24. Pro5 规格（GSMArena）

- URL: https://m.gsmarena.com/meizu_pro_5_handson-review-1309.php
- 关键结论：
  - 32/64 GB UFS 2.0；
  - microSD 扩展在第二 SIM 卡槽；
  - USB Type-C；
  - Exynos 7420。
- 用途：确认“内部是 UFS、外部有 microSD”，这是方案 A/B 的硬件基础。

### 25. 本地 Linux DTS（Exynos7）

- 本地路径：`linux/arch/arm64/boot/dts/exynos/exynos7.dtsi`
- 关键结论：
  - `mmc_0: mmc@15740000`（`samsung,exynos7-dw-mshc-smu`）；
  - `mmc_1: mmc@15750000`（`samsung,exynos7-dw-mshc`）；
  - `mmc_2: mmc@15560000`（`samsung,exynos7-dw-mshc-smu`）；
  - `ufs: ufs@15570000`（`samsung,exynos7-ufs`），`ufs_phy: ufs-phy@15571800`；
  - `usbdrd_phy: phy@15500000`（`samsung,exynos7-usbdrd-phy`）；
  - `usbdrd: usb@15400000`（`samsung,exynos7-dwusb3`），子节点 `usb@0`（`snps,dwc3`）。
- 用途：U-Boot 自定义 DTS 可以直接参考这些节点；也说明 USB PHY 的 compatible 是 `samsung,exynos7-usbdrd-phy`，正是 U-Boot 驱动缺的那个。

### 26. 本地 Pro5 板级 DTS

- 本地路径：`linux/arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts`
- 关键结论：
  - 只覆盖了 `/soc@0/usb@15400000/usb@0`，没有定义 `gpio-keys`、PMIC；
  - `chosen/bootargs` 里包含 `console=ttyGS0`、`maxcpus=1` 等；
  - memory 节点 3 GiB，起始 `0x40000000`。
- 用途：说明按键/PMIC 节点缺失，U-Boot 需要另补；也说明当前 Linux 依赖原厂 u-boot 的 FDT/bootargs。

### 27. 本地 r26 镜像 header

- 本地路径：`out/pro5-rescue-r26.img`
- 解析结果：`ANDROID!`、page 4096、kernel 13,963,272 B @ `0x40080000`、ramdisk 1,481,259 B @ `0x42000000`、tags `0x40000100`。
- 用途：链式 U-Boot 的 `CONFIG_TEXT_BASE` 对齐依据。

### 28. 本地分区事实

- 来源：仓库文档 `docs/rescue.md`、`docs/HANDOFF-2026-12-13.md`、`AGENTS.md`，以及设备分区表。
- 关键结论：
  - `sda3` misc 256 KiB（BCB）；
  - `sda26` bootimg 24 MiB；
  - `sda27` recovery 32 MiB；
  - `sda41` system、`sda42/43` custom/cache、`sda44` userdata 57 GiB；
  - 原厂 u-boot 读 `sda3` 前 32 B 的 `boot-recovery`，引导 `sda27` 并加 `androidboot.mode=recovery`。
- 用途：阶段划分和回滚方案的基础。

### 29. 原厂 u-boot 证据

- 本地路径：`private/stock/uboot-sdb.img`
- 关键结论：
  - 分区表字符串 `index=3,name=misc,size=256KiB`、`26 bootimg 24MiB`、`27 recovery 32MiB`；
  - BCB 字符串 `boot-recovery`、`retry recovery...`；
  - fastboot 字符串有 `reboot`，没有 `reboot-recovery`；
  - 实机 `fastboot erase misc` 报 `partition does not exist`；
  - `fastboot boot` 不可用。
- 用途：原厂 fastboot 残缺的直接证据；链式 U-Boot 的价值来源。

### 30. EUB / Exynos7420 低层模式

- URL: http://www.shturl.cc/38c0cdc0ea6848218334bd04240cce7a
- URL: https://chimeratool.com/es/docs/samsung-exynos-boot-repair
- 关键结论：
  - XDA 帖描述 Pro5 硬砖恢复：同时按住音量上+音量下，再按一次电源键，并保持两个音量键，PC 识别 `Exynos7420`；
  - 用 Samsung USB Download Tool / Multidownloader 载入 bootloader 后可进 fastboot；
  - Chimera 文档说明 EUB 是 Exynos 的底层 USB 启动/修复模式。
- 用途：链式 U-Boot 刷坏后的最后兜底；但需要 Windows 工具、Pro5 sboot 文件，且直流改装下按键时序未实测。

## 五、Linux UFS 驱动参考（方案 C）

### 31. Linux ufs-exynos 主机驱动

- URL: https://github.com/torvalds/linux/blob/master/drivers/ufs/host/ufs-exynos.c
- 用途：方案 C 的主要参考；包含 Exynos UFS HCI、UNIPRO、PHY 校准、时钟/电源序列。

### 32. Linux Samsung UFS PHY 驱动

- URL: https://github.com/torvalds/linux/blob/master/drivers/phy/samsung/phy-samsung-ufs.c
- 用途：UFS PHY 初始化/校准参考；U-Boot 需要类似的 PHY 驱动。

### 33. Linux exynos7 UFS 设备树

- 本地路径：`linux/arch/arm64/boot/dts/exynos/exynos7.dtsi`
- 关键结论：`ufs@15570000` 的 reg 分为 `hci`、`vs_hci`、`unipro`、`ufsp` 四段；`ufs-phy@15571800` 用 `samsung,pmu-syscon` 和四路时钟。
- 用途：方案 C 的寄存器/时钟/PHY 地址来源。

## 六、结论性引用

以下句子在 `README.md` / `feasibility.md` 中反复出现，证据对应：

- “主线 U-Boot 支持 S-BOOT/S-LK 链式引导” → 来源 1、2、8。
- “U-Boot fastboot 支持 `boot`/`reboot-recovery`/`oem run`” → 来源 10。
- “U-Boot fastboot 存储后端没有 UFS” → 来源 10、11。
- “U-Boot 没有 Exynos7 USB PHY 变体” → 来源 13、14。
- “exynos-mobile 板级代码要求 MMC 0” → 来源 15。
- “Exynos7420 DTS 只有串口/时钟/pinctrl” → 来源 18、19。
- “Pro5 内部 UFS 2.0、外部 microSD” → 来源 24、25、26。
- “原厂 fastboot 没有 misc/boot/reboot-recovery” → 来源 29。
- “EUB 是最后兜底但未实测” → 来源 30。
