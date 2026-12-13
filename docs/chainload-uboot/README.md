# Pro 5 链式 U-Boot：资料与可行性评估

状态：**只做调研和评估，没有写代码、没有构建、没有刷机。**
日期：2026-12-14
适用设备：Meizu PRO 5（M576 / m86，Exynos 7420，UFS 2.0，bootloader 已解锁）

## 一句话结论

链式 U-Boot **在 Pro 5 上可行**，而且 U-Boot 自带的 fastboot 确实补上了原厂 u-boot 缺少的 `fastboot boot`、`reboot-recovery`、`oem run` 等能力；但**“完整 fastboot 直接刷内部分区”目前还做不到**，因为主线 U-Boot 没有 Exynos 7420 的 UFS 主机控制器驱动，现有 `exynos-mobile` 板级代码还默认要求一个 MMC 设备。

最短、最有价值的目标不是一步到位替换原厂引导，而是：

1. 把 U-Boot 作为**二级引导**放进 `sda27`（recovery 分区），`sda26` 的正常 Linux 保持不动；
2. 先让 U-Boot 通过 USB 提供 **RAM fastboot**：`fastboot boot` 从 Mac 直接启动内核/救援镜像，不需要读写 UFS；
3. **不依赖 microSD**：救援 Linux 由 `fastboot boot` 直接进 RAM，用它访问 UFS 并修复；SD 只作为可选增强；
4. UFS 主机驱动作为独立工程，成功后再谈“完整 fastboot 刷 sda26/sda27/sda3”。

## 为什么值得做

原厂 u-boot 的 fastboot 是残缺的：不暴露 `misc`，没有 `fastboot boot`，没有 `reboot recovery`，`fastboot oem` 只回 unknown。现在可靠的救援入口实际上只有“正常 Linux 里写 BCB，然后人工断电”这一条。

U-Boot 的 fastboot 标准命令包含 `boot`、`erase`、`flash`、`reboot`、`reboot-bootloader`、`reboot-recovery`、`oem run` 等，且主线 U-Boot 明确支持“由 S-BOOT/S-LK 交给 U-Boot”的链式引导模型。对 Pro 5 来说，这正好是原厂 u-boot 的上一级。

更关键的是，U-Boot 的 `exynos-mobile` 通用板级目标就是为手机链式引导设计的：`POSITION_INDEPENDENT=y`、`SKIP_LOWLEVEL_INIT=y`、`BUTTON_REMAP_PHONE_KEYS=y`、DWC3 gadget、fastboot、MMC、DFU 都已经在 defconfig 里。它比 `espresso7420` 那个只剩串口/时钟/引脚控制的评估板目标更接近我们的需求。

## 主要阻塞

按重要性排序：

1. **没有 UFS 驱动。** U-Boot 的 `drivers/ufs/Kconfig` 只有 AMD、Cadence、MediaTek、PCI、Qualcomm、Renesas、Rockchip、TI 这些平台，没有 Exynos。U-Boot fastboot 的存储后端也只列了 eMMC、NAND、SPI flash。没有 UFS，就没有 `sda26/sda27/sda3` 的块设备，`fastboot flash` 无从谈起。
2. **USB PHY 没有 Exynos 7 变体。** 当前 `phy-exynos-usbdrd.c` 的 match 表只有 `samsung,exynos7870-usbdrd-phy` 和 `samsung,exynos850-usbdrd-phy`，没有 `samsung,exynos7-usbdrd-phy`。而 USB gadget 是链式 U-Boot 唯一可观测的调试/交互通道（Pro 5 的调试 UART 没有引出），所以这是必须先补的。
3. **板级代码假设 MMC 0 存在。** `board/samsung/exynos-mobile/exynos-mobile.c` 在 `misc_init_r()` 里先找 `mmc` 设备 0，找不到就返回 `-ENODEV`；后面的 fastboot buffer/partition alias 初始化也依赖它。Pro 5 内部是 UFS，不是 eMMC；只有插 microSD 时才有 MMC 设备，而且它更可能是 `mmc_2`（SD 控制器），不是 0。
4. **U-Boot 的 Exynos7420 DTS 极其精简。** 主线 `arch/arm/dts/exynos7420.dtsi` 只有 fixed clock、topc/top0/peric1 时钟、pinctrl 和 serial2；没有 MMC、USB、UFS、PMIC、按键。Linux 的 `exynos7.dtsi` 里有这些节点，可以搬，但 U-Boot 的驱动绑定属性需要另加。
5. **没有可用 UART。** postmarketOS 的 U-Boot 移植指南第一条就是“先拿到原厂 bootloader 的 UART”；Pro 5 没引出调试串口。链式 U-Boot 起不来时，只能靠 USB 枚举、按键/led 或 EUB 兜底，迭代成本高。

## 推荐路线

| 阶段 | 内容 | 是否动 UFS | 风险 |
|---|---|---|---|
| 0 | 桌面构建/打包验证：U-Boot + QCDT + Android boot image | 否 | 低 |
| 1 | 写入 `sda27`，链式启动，USB fastboot 可枚举 | 否 | 中 |
| 2 | `fastboot boot` 现有 r26 镜像；无 SD 进入 RAM 救援 Linux | 否 | 中 |
| 3 | 音量下键进 bootmenu/fastboot，作为第二个硬件入口 | 否 | 中 |
| 4 | 移植 Exynos UFS 主机驱动，完整 fastboot 刷内部 | 是 | 高 |

阶段 1 之前不要碰 `sda26`。`sda27` 坏了，原厂 fastboot（音量下+插电）还能重新刷回；`sda26` 坏了，正常 Linux 没了，BCB 也不容易清。

## 文件夹内容

- [`requirements.md`](requirements.md)：二级引导的 MVP 需求、验收标准与非目标。
- [`feasibility.md`](feasibility.md)：完整的可行性分析、U-Boot 支持矩阵、三种方案对比、风险和工作量。
- [`bringup-plan.md`](bringup-plan.md)：不写代码前提下的分阶段验证计划、验收标准和回滚办法。
- [`sources.md`](sources.md)：所有外部资料的链接、关键结论和本地证据位置。

## 明确不建议现在做的事

- 不要用 U-Boot 直接替换 `sda26` 的正常 Linux；先把 `sda27` 跑通。
- 不要指望 U-Boot 一上来就能 `fastboot flash misc/boot/recovery`；没有 UFS 驱动时它连块设备都没有。
- 不要把 `espresso7420` 的 `u-boot.bin` 直接塞进去；那个目标的 DTS 只有串口，USB/MMC 都没配。
- 不要把其他 Exynos 7420 机型（S6/Note 5）的 bootloader 或 U-Boot DTB 直接拿来用；LCM/PMIC/按键配置不同。
