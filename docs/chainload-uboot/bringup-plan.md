# 链式 U-Boot 分阶段验证计划

状态：**计划，不在本轮执行。** 设备当前由其他 AI 操作；本文件只定义将来怎么做、怎么验收、怎么回滚。

需求基线见 [`requirements.md`](requirements.md)。**当前 MVP 不要求 microSD**；本文 Phase 2 的 SD 内容只作为可选增强，不是验收条件。

## 总原则

1. **先 `sda27`，后 `sda26`。** `sda27` 是 recovery，坏了不影响正常 Linux；`sda26` 是正常启动，坏了会失去 BCB 清理通道。
2. **每一阶段只改一个变量。** 不同时改 U-Boot、DTS、PHY、板级代码；失败时能定位。
3. **每阶段先备份。** 至少备份 `sda27` 原内容、当前 r26 镜像、boot header、分区表。
4. **不依赖按键作为第一入口。** 先用原厂 BCB + 人工断电进 `sda27`；按键是后续增强。
5. **没有 UART 时，USB 枚举是唯一客观信号。** 每阶段都要定义“Mac 上看到什么”作为验收。

## Phase 0：桌面构建与打包验证（不动设备）

### 目标

证明 U-Boot 能为 Exynos7420 + Pro5 编出来、能打成 Android boot image、大小和 header 正确。

### 工作项

- 选 U-Boot 版本（建议 v2026.04 或更新的 master，固定 commit）。
- 以 `exynos-mobile_defconfig` 为基底，生成 Pro5 的最小配置：
  - `CONFIG_CLK_EXYNOS7420=y`
  - `CONFIG_PINCTRL_EXYNOS7420=y`
  - `CONFIG_DEFAULT_DEVICE_TREE="exynos7420-meizu-pro5"`
  - `CONFIG_TEXT_BASE=0x40080000`
  - `CONFIG_FASTBOOT_BUF_ADDR` 改成 `0x50000000` 一类安全值
  - `CONFIG_FASTBOOT_FLASH_MMC_DEV` 暂设为 SD 对应设备（待 Phase 2 确认）
- 自定义 `exynos7420-meizu-pro5.dts`：从 Linux `exynos7.dtsi` 搬 MMC/USB 节点，先只开 serial/MMC/USB，UFS 不开。
- 编译出 `u-boot-nodtb.bin`、`u-boot.dtb`。
- 用 `dtbTool-exynos` 生成 QCDT，`mkbootimg` 打成 `u-boot.img`。
- 校验 boot header：magic、page size、kernel addr、dt_size、总大小；确认不超过 `sda27` 的 32 MiB。
- 静态检查：`strings`/`nm` 确认 fastboot、DWC3、MMC 驱动被编进去；确认没有把 `espresso7420` 的 `0x43E00000` 带进来。

### 验收

- 构建无错误；
- `u-boot.img` header 是 `ANDROID!`，page size 4096，kernel addr 与 `CONFIG_TEXT_BASE` 一致；
- 镜像总大小 < 32 MiB（最好 < 8 MiB，给后续留空间）；
- `u-boot.dtb` 里能看到 `mmc`、`usb`、`pinctrl`、`clock` 节点；
- 不产生任何设备写入。

### 失败处理

纯桌面，失败就是改配置/DTS，不涉及设备。

## Phase 1：`sda27` 链式启动 + USB fastboot

### 目标

原厂 u-boot 能通过 BCB 启动 `sda27` 里的 U-Boot；U-Boot 在 Mac 上枚举出 fastboot 设备。

### 前置条件

- Phase 0 产物通过；
- 设备当前正常 Linux 可进（用于写 BCB / 回滚）；
- 原厂 fastboot（音量下+插电）可用；
- 已备份 `sda27` 原始内容或至少保留可回刷的 r26 镜像。

### 工作项

1. 在正常 Linux 里把 Phase 0 的 `u-boot.img` 写入 `sda27`；写后回读校验 sha256。
2. 用 `rescue-enter` 写 BCB 为 `boot-recovery`。
3. 人工断电，冷启动；原厂 u-boot 应把 `sda27` 当 recovery 启动。
4. 在 Mac 上观察 USB：
   - `fastboot devices` 是否出现；
   - `system_profiler SPUSBDataType` 是否看到新的 Samsung/Google fastboot 设备；
   - 串口/telnet 不应作为本阶段验收项（U-Boot 不跑 Linux）。
5. 如果 fastboot 出现，执行只读命令：`fastboot getvar version-bootloader`、`fastboot getvar partition-size:...`（如果分区来自 SD，先确认设备号）。
6. 记录 U-Boot 版本、USB VID/PID、fastboot 变量。

### 验收

- **必须**：Mac 上 `fastboot devices` 能看到设备；
- **必须**：`fastboot getvar version-bootloader` 返回 U-Boot 版本；
- **可选**：`fastboot oem run:mmc list` 能看到 SD 设备；
- **不要求**：能刷内部 UFS（本阶段没有 UFS 驱动）。

### 失败处理

- 如果 USB 不枚举：
  - 先确认原厂 u-boot 是否真的跳到了 U-Boot（可以做一个“U-Boot 写特定 RAM 魔数”的 canary，或看 USB 枚举变化）；
  - 检查 PHY/DWC3 配置、DTS 节点、`dr_mode`；
  - 回滚：正常 Linux 清 BCB，或原厂 fastboot 重刷 `sda27`。
- 如果 U-Boot 起来但 fastboot 不工作：
  - 检查 `CONFIG_USB_FUNCTION_FASTBOOT`、`CONFIG_USB_GADGET_VENDOR_NUM`、`CONFIG_USB_GADGET_PRODUCT_NUM`；
  - 检查 `fastboot_addr_r` 是否被板级代码正确设置；
  - 回滚同上。

### 回滚

- 正常 Linux 可进：`rescue-exit` 清 BCB；把备份的 `sda27` 写回。
- 正常 Linux 不可进：原厂 fastboot（音量下+插电）刷回 `sda27`。
- 不要在本阶段动 `sda26`。

## Phase 1b：`fastboot boot` 启动现有 r26

### 目标

证明 U-Boot 的 `fastboot boot` 能从 Mac 的内存直接启动 Linux，不需要 UFS 块设备。

### 工作项

- 在 Mac 上 `fastboot boot out/pro5-rescue-r26.img`；
- 观察设备是否出现 ECM 网卡、telnet 23、sshd 22；
- 如果启动失败，检查 U-Boot 的 `bootm`/`booti` 支持、Android boot image 解析、DTB 传递、`CONFIG_SYS_BOOTM_LEN`。

### 验收

- 设备启动到 r26 救援 Linux；
- Mac 能 telnet 或 ssh；
- `rescue-enter`/`rescue-exit` 仍可用（说明 U-Boot 没有破坏 BCB 逻辑）。

### 意义

这是“没有 UFS 也能救援”的核心能力：即使 `sda26` 坏了，只要原厂 u-boot 能进 `sda27`，就能从 Mac 内存启动救援 Linux。

## Phase 2：microSD 救援

### 目标

U-Boot 能识别 microSD，能通过 fastboot 刷 SD 分区，能从 SD 启动一个救援 Linux；不依赖 UFS。

### 前置条件

- Phase 1/1b 通过；
- 一张 microSD（建议 8 GB 以上，Class 10）；
- 确认 Pro5 的 SD 控制器在 U-Boot 里对应哪个 mmc 设备号。

### 工作项

1. 在 U-Boot 里 `mmc list`、`mmc dev <n>`、`part list`，确认 SD 设备号和分区表。
2. 在 Mac 上给 SD 建 GPT：至少 `boot`（放 kernel/FIT）和 `root`（放 rootfs/救援数据）。
3. 通过 U-Boot fastboot 刷 SD 的 `boot` 分区，验证 `fastboot flash` 后端工作。
4. 写一个最小启动脚本（extlinux.conf 或 FIT），让 U-Boot 从 SD 启动 Linux。
5. 启动 SD 上的救援 Linux，确认它能挂载/修复 UFS（UFS 驱动在 Linux 侧是成熟的）。

### 验收

- U-Boot 能看到 SD 的容量和分区；
- `fastboot flash` 能写 SD 分区并回读一致；
- U-Boot 能从 SD 启动 Linux；
- SD 上的 Linux 能识别 `sda26/sda27/sda44`，能执行救援脚本。

### 失败处理

- SD 不识别：检查 `mmc_2` DTS、`non-removable`、bus-width、卡供电、`MMC_BROKEN_CD`；
- fastboot flash 失败：检查 `FASTBOOT_FLASH_MMC_DEV`、分区表类型、分区名 alias；
- 启动失败：检查 `bootcmd`、FIT/extlinux、DTB、`bootm` 地址。

## Phase 3：按键入口与 bootmenu

### 目标

按住音量下键（或组合键）进入 U-Boot bootmenu/fastboot，作为不依赖 BCB 的第二个入口。

### 前置条件

- Phase 1/1b 通过；
- 确认音量键硬件接法（GPIO 还是 PMIC）。

### 工作项

- 若为 GPIO：补 `gpio-keys` 节点，键名与 `button_cmd_0_name=Volume Down Key` 对齐；测试 `button` 命令。
- 若为 PMIC/ADC：补 PMIC 按键驱动或 board code 轮询；工作量和风险更高。
- 设置 `bootdelay`/`bootmenu_delay`，保证按住键时能停在 bootmenu；默认项可设为 “Enter Fastboot Mode” 或 “Continue Boot”。
- 没有显示时，用 LED/振动或固定延时做提示；不要依赖屏幕菜单。

### 验收

- 冷启动按住音量下键，Mac 上出现 fastboot 设备；
- 不按键时，按默认路径启动（U-Boot 在 `sda27` 时默认退出/重启回正常 Linux，或启动 SD payload）。

### 失败处理

- 按键无效：先回到 BCB 入口；不要为了按键改坏 `sda26`。
- 按键误触发：调整 `button_cmd` 或延时。

## Phase 4：Exynos UFS 驱动（独立工程）

### 目标

U-Boot 能读写 UFS，`fastboot flash/erase` 能操作 `sda26/sda27/sda3`，实现“完整 fastboot”。

### 前置条件

- Phase 1–3 稳定；
- 有 UFS 初始化时序资料（Linux `ufs-exynos.c`、`phy-samsung-ufs.c`、Exynos7420 TRM）；
- 有 EUB 或原厂 fastboot 兜底。

### 工作项

- 在 U-Boot `drivers/ufs/` 增加 Exynos UFS 主机驱动；
- 接 U-Boot 的 SCSI/blk 子系统，使 `blk_get_dev("ufs", ...)` 或等效设备可用；
- 补 UFS PHY、PMU、时钟、电源域；
- 用 `fastboot getvar partition-size`、`fastboot flash` 在 `sda27` 上做只读/可回滚测试；
- 最后才考虑 `sda26`。

### 验收

- U-Boot 能看到 UFS 容量、分区表；
- `fastboot flash recovery` 能写 `sda27` 并回读一致；
- `fastboot erase misc` 能清 BCB；
- `fastboot reboot-recovery` 能回到 recovery（需要 `fastboot_set_reboot_flag` 实现）。

### 失败处理

- UFS 初始化失败：回退到方案 A/B，不碰 `sda26`；
- 写坏 `sda27`：原厂 fastboot 刷回；
- 写坏 `sda26`：原厂 fastboot 刷回 r26 或已知好镜像；EUB 最后兜底。

## 测试矩阵

| 测试 | 期望 | 失败时优先检查 |
|---|---|---|
| 原厂 BCB 进 `sda27` | 原厂 u-boot 启动 U-Boot | BCB 字节、sda27 镜像、boot header |
| U-Boot USB 枚举 | Mac 看到 fastboot 设备 | PHY、DWC3、DTS、`dr_mode`、VBUS |
| `fastboot getvar` | 返回 U-Boot 版本 | fastboot 配置、buffer 地址 |
| `fastboot boot r26` | 启动救援 Linux | `bootm`/`booti`、Android image、DTB、内存地址 |
| `fastboot oem run:mmc list` | 看到 SD | MMC DTS、SD 供电、设备号 |
| `fastboot flash` 到 SD | 写入并回读一致 | `FASTBOOT_FLASH_MMC_DEV`、分区表、alias |
| SD 启动 Linux | 救援 Linux 起来 | `bootcmd`、FIT/extlinux、DTB |
| 音量下进 bootmenu | fastboot 设备出现 | 按键节点、`button_cmd`、bootdelay |
| BCB 清理 | 回到正常 Linux | `rescue-exit`、`sda3` 前 512 B |
| UFS 读写（Phase 4） | 看到分区并读写 | UFS 驱动、PHY、时钟、PMU |

## 停止条件

出现以下任一情况，停止并回滚，不要继续加变量：

- 原厂 u-boot 不再进入 fastboot（音量下+插电失效）；
- 正常 Linux 无法启动，且 BCB 无法清理；
- U-Boot 每次启动都卡死，无法通过 USB 枚举；
- `sda27` 写入后回读不一致（说明写入/落盘有问题，先解决存储可靠性）；
- 设备出现异常发热、反复重启、USB 供电异常。

## 本阶段明确不做

- 不写 `sda26`；
- 不尝试 `fastboot flash misc`；
- 不替换原厂 u-boot / lk；
- 不刷其他 Exynos7420 机型的 bootloader；
- 不在没有备份的情况下做 UFS 写入。
