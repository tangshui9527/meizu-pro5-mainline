# 链式 U-Boot 可行性评估

## 1. 评估范围

**目标**：判断能否让 Pro 5 的原厂 u-boot 作为一级引导，把主线 U-Boot 作为二级引导装进 `sda27`（或 `sda26`），从而获得：

- 完整的 U-Boot fastboot 命令集（尤其是 `fastboot boot`、`oem run`）；
- 音量键进入 bootmenu / fastboot 的第二个硬件入口；
- 从 microSD 启动或刷写一个救援 Linux；
- 将来可能直接刷 `sda26/sda27/sda3`。

**非目标**：本文件不包含代码、不包含刷机步骤、不做设备操作。所有“可行”判断都需要后续实机验证。

## 2. 现有引导链与链式引导的差别

现在 Pro 5 的启动链是：

```
原厂 S-BOOT / u-boot
  -> 读 sda3 (misc, 256 KiB) 的 BCB
  -> 正常：boota sda26 (bootimg, 24 MiB) 里的 Android boot image
  -> boot-recovery：boota sda27 (recovery, 32 MiB)，cmdline 加 androidboot.mode=recovery
```

原厂 u-boot 的 `boota` 负责加载 boot image 里的 kernel 并跳过去。本地 r26 的 header 把 kernel 放在 `0x40080000`，实际能启动，说明这个地址可用；它是否严格尊重 header 的 `kernel_addr`、还是固定地址，仍待实机确认。它不关心这个“kernel”到底是 Linux 还是另一个 bootloader。所以链式引导的本质是：

```
原厂 u-boot -> boota(sda27 里的 U-Boot 镜像) -> U-Boot -> fastboot / boot Linux
```

这不是替换原厂 u-boot，原厂 u-boot 一个字节都不改；它只是把 U-Boot 当成一个 payload 加载。`sda26` 的正常 Linux 可以完全不动。

本地 r26 镜像的 boot header 已经解析过：

| 字段 | 值 |
|---|---|
| magic | `ANDROID!` |
| page_size | 4096 |
| kernel_size | 13,963,272 |
| kernel_addr | `0x40080000` |
| ramdisk_size | 1,481,259 |
| ramdisk_addr | `0x42000000` |
| second_addr | `0x40f78000` |
| tags_addr | `0x40000100` |

这说明原厂 `boota` 至少在这台机器上使用的是 `0x40080000` 作为 kernel 装载地址。链式 U-Boot 的 `CONFIG_TEXT_BASE` 应优先对齐这个地址；U-Boot 的 `exynos-mobile` 目标又有 `POSITION_INDEPENDENT=y`，理论上可以更宽松，但不要拿“理论”当第一版。

## 3. U-Boot 侧的支持现状

### 3.1 有利条件

- 主线 U-Boot 有 `exynos-mobile` 通用 ARMv8 手机目标，文档明确写“由 S-BOOT 或 S-LK 等主引导器交给 U-Boot”，并且镜像用 FIT 打包多个 DTB，启动时按板级 compatible 选 FDT。
- `configs/exynos-mobile_defconfig` 已经包含链式引导需要的大部分开关：
  - `CONFIG_SKIP_LOWLEVEL_INIT=y`
  - `CONFIG_POSITION_INDEPENDENT=y`
  - `CONFIG_SAVE_PREV_BL_FDT_ADDR=y`
  - `CONFIG_BUTTON_CMD=y`、`CONFIG_BUTTON_REMAP_PHONE_KEYS=y`
  - `CONFIG_USB_FUNCTION_FASTBOOT=y`、`CONFIG_FASTBOOT_FLASH=y`
  - `CONFIG_USB_DWC3=y`、`CONFIG_USB_DWC3_GENERIC=y`、`CONFIG_USB_GADGET=y`
  - `CONFIG_MMC_DW=y`、`CONFIG_DFU_MMC=y`
- U-Boot 的 fastboot 文档明确支持 `boot`、`erase`、`flash`、`reboot`、`reboot-bootloader`、`reboot-recovery`、`oem run` 等标准命令；`fastboot boot` 可以直接从主机内存启动一个 Android boot image。
- U-Boot 有 Exynos7420 的时钟驱动（`CLK_EXYNOS7420`）、pinctrl 驱动（`PINCTRL_EXYNOS7420`）、Exynos DWMMC 驱动（支持 `samsung,exynos7-dw-mshc-smu`）。
- U-Boot 的 Samsung 2017 A 系列文档给出了“U-Boot 作为 SBOOT 的 Android boot image payload”的完整先例；Exynos7870 文档给出了 QCDT + `mkbootimg` + 音量下进 fastboot 的具体打包方式。

### 3.2 关键缺口

| 能力 | 现状 | 对目标的影响 |
|---|---|---|
| Exynos7420 UFS 主机控制器 | **没有**。`drivers/ufs/Kconfig` 无 Exynos 平台驱动；U-Boot fastboot 存储后端只列 eMMC/NAND/SPI | 不能直接读写 `sda26/sda27/sda3`，不能完整 `fastboot flash` |
| Exynos7 USB DRD PHY | **没有**。`phy-exynos-usbdrd.c` match 表只有 7870/850 | USB gadget/fastboot 起不来；这是链式 U-Boot 的唯一可观测通道 |
| Exynos7420 板级 DTS | **极度精简**。主线 `exynos7420.dtsi` 只有 clock/pinctrl/serial2 | 没有 MMC/USB/UFS/PMIC/按键节点；需要自己补 |
| `exynos-mobile` 板级初始化 | 假设 `mmc` 设备 0 存在；找不到就 `-ENODEV` | Pro5 没有 eMMC；只有 SD 时设备编号也不一定是 0，需要改板级代码 |
| 按键 | `BUTTON_REMAP_PHONE_KEYS` 需要 `gpio-keys` 或等效按键节点；Pro5 DTS 没有 | 音量下进 bootmenu 不能直接工作；需要确认按键是 GPIO 还是 PMIC |
| 显示 | `VIDEO_SIMPLE` 需要 simple-framebuffer；原厂 u-boot 不一定留 | bootmenu 可能“盲操作”；没有屏幕菜单 |
| 调试 UART | Pro5 没有引出调试串口 | 失败时只能靠 USB 枚举/按键/EUB，迭代慢 |
| PMIC | Pro5 Linux DTS 没有 PMIC 节点；原厂 u-boot 已把电拉起来 | U-Boot 可以“搭便车”，但 SD 卡供电/复位不确定 |

### 3.3 为什么 `espresso7420` 不能直接用

`espresso7420` 是 Exynos7420 的**开发/评估板**目标，不是手机目标：

- `configs/espresso7420_defconfig` 没有 `CONFIG_MMC`、没有 USB、没有 fastboot；
- `arch/arm/dts/exynos7420-espresso7420.dts` 只定义了 serial2、pinctrl、fixed clock；
- `arch/arm/dts/exynos7420.dtsi` 没有 MMC/USB/UFS 节点；
- 它的 `CONFIG_TEXT_BASE=0x43E00000` 与 Pro5 现有 boot header 的 `0x40080000` 不一致。

它可以作为“U-Boot 能在 Exynos7420 上跑”的参考，但不能作为 Pro5 的成品。

## 4. 三种可行方案

### 方案 A：U-Boot 作为 RAM fastboot 前端（推荐先做）

**做法**

- 用 `exynos-mobile_defconfig` 作为基底，改成 Exynos7420：
  - `CONFIG_CLK_EXYNOS7420=y`
  - `CONFIG_PINCTRL_EXYNOS7420=y`
  - 自定义 `exynos7420-meizu-pro5.dts`（从 Linux `exynos7.dtsi` 搬 MMC/USB 节点，补齐 U-Boot 需要的属性）
  - 补 Exynos7 USB DRD PHY 变体（参考 Linux `phy-exynos5-usbdrd.c` 的 exynos7 分支）
  - 启用 DWC3 gadget + fastboot
- 把 U-Boot 用 QCDT + `mkbootimg` 打成 Android boot image，写入 `sda27`。
- 原厂 u-boot 通过 BCB 启动 `sda27`，U-Boot 起来后提供 USB fastboot。

**能做什么**

- `fastboot devices`、`fastboot getvar`；
- `fastboot boot` 从 Mac 直接启动现有 r26 救援镜像（不需要 UFS 块设备）；
- `fastboot oem run` 执行 U-Boot 命令（`mmc list`、`part list`、`bootm`、`reset` 等）；
- 如果 SD 卡被 U-Boot 识别，`fastboot flash` 可以刷 SD 卡分区，把救援系统装到 SD。

**不能做什么**

- 不能 `fastboot flash misc/boot/recovery` 到内部 UFS；
- 不能 `fastboot erase misc`；
- 不能靠 U-Boot 自己写 BCB（没有 UFS，也没有 `fastboot_set_reboot_flag` 实现）。

**判断**：这是投入产出比最高的第一步。它把“原厂 fastboot 没有 `fastboot boot`”这个痛点直接解决，而且不需要碰 UFS。

### 方案 B：U-Boot + 内嵌 Linux FIT payload（可自动启动）

**做法**

- 在方案 A 的基础上，把 Linux kernel + initramfs + DTB 打成 FIT，作为 Android boot image 的 ramdisk；U-Boot 的 `bootcmd` 用 `bootm` 从 ramdisk 地址启动。
- 这是 U-Boot A 系列文档里“U-Boot + U-Boot's payload”的做法。

**优点**

- 如果 U-Boot 放在 `sda26`，正常启动可以完全不依赖 UFS：原厂 u-boot -> U-Boot -> FIT payload（Linux 在 RAM 里跑）。
- 适合做“完全自包含”的救援镜像。

**缺点**

- 镜像变大：r26 已经 15.45 MB，再加 U-Boot/QCDT，`sda26` 24 MiB 会比较紧；
- 更新内核/initramfs 要重打整个 boot image；
- 如果 U-Boot 放在 `sda27`，正常 Linux 还在 `sda26`，这个 payload 只用于救援，价值没有方案 A 大。

**判断**：可以作为方案 A 的后续增强，但不建议第一版就做。

### 方案 C：移植 Exynos UFS 主机驱动，做完整 fastboot

**做法**

- 在 U-Boot 的 `drivers/ufs/` 里增加 Exynos UFS 主机控制器驱动（参考 Linux `drivers/ufs/host/ufs-exynos.c` 和 `drivers/phy/samsung/phy-samsung-ufs.c`）。
- 让 U-Boot 的 UFS 设备挂到 `blk`/SCSI 子系统，fastboot 的 `flash`/`erase` 后端才能工作。
- 同时补 UFS PHY、PMU、时钟、电源域。

**难点**

- Linux 的 `ufs-exynos.c` 是围绕 Linux UFSHCD 框架写的，U-Boot 的 UFS 框架是另一套；不是“复制文件”就能跑；
- UFS 初始化时序、PHY 校准、电源/时钟门控都需要实机调试；
- 没有 UART，失败时只能看 USB 枚举或 EUB；
- 工作量和风险都远高于方案 A。

**判断**：这是“完整 fastboot 刷内部”的唯一正解，但应作为独立工程，不能和第一版链式 U-Boot 绑在一起。

## 5. 关键技术细节

### 5.1 镜像打包

Exynos7870 的 U-Boot 文档给了一个很接近的打包方式：

```
dtbTool-exynos -o stub-dt.img .output/u-boot.dtb
mkbootimg -o u-boot.img \
        --kernel .output/u-boot-nodtb.bin \
        --dt stub-dt.img
```

文档特别说明：**S-BOOT 会忽略 offset**。所以第一版不要自己猜 `kernel_addr`；先用 QCDT + `u-boot-nodtb.bin`，让原厂 u-boot 按它自己的规则装载。Pro5 的原厂 u-boot 是否也忽略 offset，需要实测；如果它使用 header 地址，则把 `kernel_addr` 设为 U-Boot 的 `CONFIG_TEXT_BASE`（建议 `0x40080000`）。

U-Boot 的 A 系列文档则给了另一种做法：`mkbootimg` 把 U-Boot 当 kernel、把 FIT payload 当 ramdisk。两种方式不冲突，第一版用 QCDT 纯 U-Boot，第二版再加 FIT。

### 5.2 地址与大小

- Pro5 DRAM 起点 `0x40000000`，3 GiB，可用到约 `0xC1000000`（实际 DTS 保留区更保守）。
- 现有 r26 boot header 的 kernel/ramdisk 地址分别是 `0x40080000` / `0x42000000`。
- U-Boot 建议 `CONFIG_TEXT_BASE=0x40080000`，与现有 header 对齐；`POSITION_INDEPENDENT=y` 可以降低“装错地址”的风险，但不要作为唯一保障。
- `CONFIG_SYS_LOAD_ADDR=0x80000000` 在 3 GiB 内，可用。
- `exynos-mobile_defconfig` 里的 `CONFIG_FASTBOOT_BUF_ADDR=0xdead0000` 约为 **3.48 GiB（十进制约 3.74 GB），超出 3 GiB**。板级代码会通过 LMB 动态分配 `fastboot_addr_r`，但一旦板级初始化失败，fallback 地址不可用。第一版应改成 `0x50000000` 一类安全地址，或确保动态分配路径成功。
- `CONFIG_SYS_BOOTM_LEN=0x2000000`（32 MiB）足够容纳 15.45 MB 的 r26 镜像；如果加 U-Boot + FIT，仍在 32 MiB 内。
- `sda27` 32 MiB 放纯 U-Boot + QCDT 很宽松；`sda26` 24 MiB 放 U-Boot + r26 FIT 会比较紧，建议第一版只放 `sda27`。

### 5.3 启动菜单与按键

`exynos-mobile.env` 里已经有：

```
bootmenu_0=Continue Boot=boot
bootmenu_1=Enter Fastboot Mode=run fastbootcmd
button_cmd_0_name=Volume Down Key
button_cmd_0=bootmenu
```

这说明“按住音量下键进 bootmenu”在 U-Boot 侧是有现成机制的。但 Pro5 的按键节点没有在 Linux DTS 里定义，U-Boot 也没有 `gpio-keys`；需要确认：

- 音量键是 SoC GPIO，还是 PMIC/ADC 按键；
- 如果是 GPIO，补 `gpio-keys` 节点即可；
- 如果是 PMIC，需要 PMIC 按键驱动或 board code 轮询，工作量更大。

在按键没跑通前，仍然可以用“原厂 BCB + 人工断电”进入 U-Boot；U-Boot 起来后通过 USB fastboot 操作，不需要按键。

### 5.4 显示

`exynos-mobile.env` 的 `stdout=serial,vidconsole` 需要 `vidconsole` 有输出设备。Pro5 没有 simple-framebuffer，U-Boot 也没有 Exynos Display 驱动。所以：

- bootmenu 可能是“盲菜单”：按住音量下键，U-Boot 进入 bootmenu，默认项继续启动，第二项进入 fastboot；用户看不到屏幕；
- 更实际的做法是把 `fastbootcmd` 设为默认（或加一个 LED/振动提示），不依赖屏幕。

### 5.5 回滚与兜底

- `sda27` 写坏：原厂 fastboot（音量下 + 插电）重新刷 `sda27`，或者正常 Linux 里 `dd` 回 r26；
- `sda26` 不动，所以正常 Linux 始终可用；
- 如果 BCB 被写成 `boot-recovery` 且 U-Boot 起不来：正常 Linux 里运行 `rescue-exit` 清 BCB；如果 `sda26` 也坏了，原厂 fastboot 刷回；
- EUB（Exynos7420 USB 下载模式）是最后兜底，但 Pro5 的按键时序、Windows 工具、sboot 文件都未实测，不能当作第一道保险。

## 6. 风险清单

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| Exynos7 USB PHY 移植失败 | 中 | U-Boot 无法交互，链式引导变成“黑盒” | 先只做 PHY + DWC3 + fastboot 的最小镜像；用 USB 枚举验证 |
| `exynos-mobile` 板级代码因无 MMC 0 提前失败 | 高 | fastboot buffer/partition alias 不初始化 | 改 board code：找第一个可用 MMC，或允许无 MMC 启动；SD 作为 mmc 设备 |
| 原厂 u-boot 修改 payload 内存 | 未知 | U-Boot 代码被改坏，随机崩溃 | 用 QCDT/固定地址；先放一个可识别的 canary；必要时换 load address |
| UFS 驱动缺失 | 确定 | 不能直接刷内部 | 方案 A/B 不依赖 UFS；方案 C 单独做 |
| 没有 UART | 确定 | 失败时难定位 | USB fastboot 枚举、EUB、最小化改动、分阶段 |
| 按键不是 GPIO | 中 | 音量下进 bootmenu 不成立 | 先不依赖按键；用 BCB 进入；后续再补 |
| 显示无输出 | 高 | bootmenu 盲操作 | 默认进 fastboot 或固定延时；用 LED/振动做提示 |
| PMIC/ regulator 未初始化 | 中 | SD 不识别、USB 不枚举 | 依赖原厂 u-boot 已上电；必要时补 S2MPS15/PMIC 驱动 |
| 镜像超 `sda26` 24 MiB | 低 | 写入失败/截断 | 第一版只放 `sda27`；纯 U-Boot 很小 |
| Secure boot 校验 | 低 | payload 被拒 | Pro5 已解锁，现有 unsigned Linux 可启动；实测确认 |

## 7. 工作量估计

以下为有经验开发者的粗略估计，不是承诺：

| 阶段 | 工作 | 估计 |
|---|---|---|
| 0 | 构建环境、U-Boot 配置、QCDT、mkbootimg、镜像校验 | 2–4 天 |
| 1 | Exynos7 USB PHY + DWC3 gadget + fastboot + 自定义 DTS + 板级 MMC 适配 | 1–2 周 |
| 2 | SD 卡识别、分区、`fastboot flash` 到 SD、SD 启动脚本、DFU/UMS | 3–7 天 |
| 3 | 按键/ bootmenu / 提示 | 2–4 天（取决于按键硬件） |
| 4 | Exynos UFS 主机驱动 + PHY + 实机调试 | 3–6 周 |

**最短有价值版本（阶段 0–1）**：约 2–3 周；**完整内部刷写（阶段 4）**：约 2–3 个月，且不保证。

## 8. 结论与建议

- **值得做，但要把目标拆开。** 链式 U-Boot 的第一价值是“第二个 fastboot 入口 + `fastboot boot`”，不是“马上替代原厂 fastboot 刷所有分区”。
- **第一版只动 `sda27`，不动 `sda26`。** 原厂 fastboot 作为回滚通道；正常 Linux 作为 BCB 清理通道。
- **先做方案 A，不碰 UFS。** 把 USB PHY / DWC3 / fastboot 跑通，能 `fastboot devices` 和 `fastboot boot` 就是阶段性成功。
- **方案 C 单独立项。** 如果最终目标必须是“完整 fastboot 刷 sda26/sda27/sda3”，那 UFS 驱动是硬门槛；不要把它和第一版混在一起。
- **如果只需要 `fastboot boot` / UMS 这类能力，先评估 kexec + USB mass-storage gadget。** 当前内核没开 `CONFIG_KEXEC` 和 `CONFIG_USB_CONFIGFS_MASS_STORAGE`，但重编内核的风险明显低于链式 U-Boot + UFS 驱动；这是另一条低风险路线。

## 9. 待实机确认的问题

1. 原厂 u-boot 的 `boota` 是否尊重 boot header 的 `kernel_addr`，还是固定 `0x40080000`？
2. 原厂 u-boot 是否会在加载后修改 payload 的某段内存？修改范围是多少？
3. Pro5 的 microSD 控制器是 `mmc_2` 吗？U-Boot 枚举后设备号是 0 还是 2？
4. 音量键是 GPIO 还是 PMIC/ADC？U-Boot 能否读到？
5. Exynos7 USB DRD PHY 的寄存器时序是否与 Exynos7870 驱动相同？Linux `phy-exynos5-usbdrd.c` 的 exynos7 分支能否直接搬？
6. 原厂 u-boot 的 USB fastboot 在 `sda27` 被写坏时是否仍可用（音量下+插电）？
7. EUB 组合键在直流改装供电下是否还能成立？

这些问题不解决，就不要把 `sda26` 写进链式引导。
