# 二级引导需求（Chainloaded U-Boot）

状态：需求草案，未实现、未刷机。
日期：2026-12-14
适用设备：Meizu PRO 5（M576 / m86，Exynos 7420，UFS 2.0，bootloader 已解锁）
关联资料：`README.md`、`feasibility.md`、`bringup-plan.md`、`sources.md`

## 0. 文档目的

把“链式 U-Boot 作为 Pro 5 二级引导”的需求单独固定下来，避免以后只记得方案、不记得边界。本文只定义**要什么、不要什么、怎么验收**，不定义具体代码实现。

需求优先级：

- **MUST**：MVP 必须满足，否则不算完成；
- **SHOULD**：应该满足，失败时可降级但不能默默跳过；
- **MAY**：可选增强，不影响 MVP 验收。

## 1. 背景与边界

Pro 5 的原厂 u-boot 是唯一能加载 `sda26` / `sda27` 的引导器，但它的 fastboot 残缺：不暴露 `misc`，没有 `fastboot boot`，没有 `reboot recovery`。现在可靠的救援入口只有“正常 Linux 写 BCB + 人工断电”。

本需求要增加一个**二级引导**：原厂 u-boot 不动，把主线 U-Boot 作为 payload 放进 `sda27`，由原厂 u-boot 通过 BCB 启动。U-Boot 负责提供 USB fastboot，并把救援 Linux 拉进 RAM；UFS 的读写由 Linux 负责。

**不替换原厂 bootloader，不要求 U-Boot 自己驱动 UFS，不要求 SD 卡，不要求 Android。**

## 2. 术语

| 术语 | 含义 |
|---|---|
| 一级引导 | 原厂 u-boot / S-BOOT，负责加载 `sda26` / `sda27` |
| 二级引导 | 本需求里的主线 U-Boot，放在 `sda27`，由一级引导加载 |
| BCB | `sda3` misc 分区前 32 B 的 bootloader control block；`boot-recovery` 让一级引导启动 `sda27` |
| RAM fastboot | U-Boot 只使用 RAM，不依赖任何持久化块设备的 fastboot 模式 |
| RAM 救援 | 通过 `fastboot boot` 把 Linux 镜像下载到 RAM 并启动；Linux 再用 UFS 驱动修内部存储 |
| MVP | 最小可用版本：无 SD、无 Android、U-Boot 无 UFS 驱动，但能进 fastboot 并启动 RAM 救援 Linux |

## 3. 功能需求

### 3.1 引导链

**R1（MUST）保留一级引导。**
不修改、不替换原厂 u-boot / S-BOOT；二级引导只作为 `sda27` 的 payload 存在。一级引导仍能按原逻辑启动 `sda26` 的正常 Linux。

**R2（MUST）从 `sda27` 链式启动。**
原厂 u-boot 在 BCB 为 `boot-recovery` 时加载 `sda27`；`sda27` 内是 U-Boot 的 Android boot image（QCDT + `u-boot-nodtb.bin` 或等效格式），不是 Android recovery。

**R3（MUST）保留 BCB 入口。**
正常 Linux 里的 `rescue-enter` 仍能写 `boot-recovery`；`rescue-exit` 仍能清 BCB。二级引导不得改变 `sda3` 的语义。

**R4（MUST）MVP 不写 `sda26`。**
第一版只写 `sda27`；`sda26` 的正常 Linux 保持原样。任何测试都不得把 `sda26` 作为首次写入目标。

**R5（MUST）不依赖 microSD。**
没有 SD 卡时，二级引导仍能启动并进入 USB fastboot；板级代码不得因为找不到 MMC 0 而提前失败。SD 卡最多是可选增强，不是 MVP 条件。

**R6（MUST）不依赖 Android。**
救援链在 Android 的 `system` / `data` / `cache` 不可用、甚至被清空的情况下仍能工作。二级引导和 RAM 救援不得读取 Android 分区、不得依赖 Android recovery、不得依赖 Android 的 init/服务。

### 3.2 交互与救援

**R7（MUST）USB fastboot 可枚举。**
设备启动二级引导后，Mac 上 `fastboot devices` 必须能看到设备；USB VID/PID、产品字符串、版本号要记录在文档里。

**R8（MUST）只读 fastboot 命令可用。**
`fastboot getvar version-bootloader` 必须返回 U-Boot 版本；`fastboot getvar` 的其他变量至少能返回产品/序列号/分区信息（分区信息可为空，但不能让 fastboot 会话崩溃）。

**R9（MUST）`fastboot boot` 可用。**
Mac 能把一个 Android boot image（优先现有 `out/pro5-rescue-r26.img`）通过 `fastboot boot` 下载到 RAM 并启动；不要求 U-Boot 有 UFS 块设备。启动失败时必须能回到 fastboot，不能直接死机。

**R10（MUST）RAM 救援 Linux 能访问 UFS。**
`fastboot boot` 起来的 Linux 必须能识别 `sda`、挂载 `sda44` 的 `/data/ubuntu-root`，并能对 `sda26/sda27/sda3` 做受控读写。UFS 驱动由 Linux 提供，不由 U-Boot 提供。

**R11（MUST）可退出救援。**
救援 Linux 里能运行 `rescue-exit` 清 BCB；下一次冷启动回到 `sda26` 的正常 Linux。若 `sda26` 本身坏了，必须能通过 RAM 救援 Linux 重新写入 `sda26`。

**R12（SHOULD）`fastboot oem run` 可用。**
允许通过 `fastboot oem run` 执行有限的 U-Boot 命令（至少 `version`、`mmc list`、`part list`、`reset`），用于无 UART 时的诊断。该功能必须默认关闭或只对已解锁设备开放。

**R13（SHOULD）救援模式可识别。**
U-Boot 通过 bootargs 或环境变量传递 `pro5.mode=ram-rescue`（或等效标识）；救援 Linux 的 hostname/提示符能显示救援身份，避免和正常 Linux 混淆。

### 3.3 安全与可观测性

**R14（MUST）不砖底线。**
任何阶段都保留至少一条回滚路径：原厂 fastboot（音量下+插电）能重刷 `sda27`；正常 Linux 能清 BCB；`sda26` 在 MVP 中不被写。若这些路径任一失效，停止推进。

**R15（MUST）写入可验证。**
每次写 `sda27` 后必须回读并校验 sha256；回读不一致时不得重启进入测试。

**R16（MUST）可观测。**
没有 UART 时，USB 枚举是主信号；必须记录 U-Boot 版本、USB VID/PID、`fastboot getvar` 输出、启动时间、失败现象。不能只凭“感觉启动了”。

**R17（SHOULD）构建可复现。**
U-Boot 版本、配置片段、DTS、QCDT 工具、`mkbootimg` 参数、镜像 sha256 必须记录在案；任何人能按文档重新构建同一个镜像。

**R18（SHOULD）不持久化敏感状态。**
MVP 不要求 U-Boot 保存 env；所有状态在 RAM。不得把密钥、密码、私有分区内容写进 U-Boot 环境或日志。

### 3.4 可选增强

**R19（MAY）按键入口。**
音量下键进入 bootmenu/fastboot，作为 BCB 之外的第二入口。按键硬件未确认前不得把它作为 MVP 验收条件。

**R20（MAY）UFS 主机驱动。**
让 U-Boot 自己读写 UFS，从而支持 `fastboot flash/erase` 内部署。该需求独立立项，不阻塞 MVP。

**R21（MAY）SD 救援。**
如果以后需要，U-Boot 可以从 microSD 启动/刷写救援 Linux；但当前需求明确不依赖它。

**R22（MAY）显示/菜单。**
如果以后有 simple-framebuffer 或显示驱动，bootmenu 可以有屏幕界面；MVP 接受盲操作 + USB 信号。

## 4. 非目标

以下明确不做，避免范围膨胀：

- 不替换/修补原厂 u-boot、lk、seccfg；
- 不在 MVP 里移植 Exynos UFS 主机驱动；
- 不在 MVP 里要求 SD 卡；
- 不在 MVP 里要求 Android 可启动或 Android recovery；
- 不要求 `fastboot flash misc/boot/recovery` 直接写内部 UFS；
- 不要求 `fastboot reboot-recovery`（没有 UFS/BCB 写入能力时它没有意义）；
- 不处理 EUB 自动化；EUB 只作为最后人工兜底；
- 不支持其他 Exynos7420 机型（S6/Note 5）的 bootloader/DTB 直接混用。

## 5. 约束

- `sda27` 只有 32 MiB；U-Boot + QCDT 必须远小于这个值，给后续留空间。
- `sda26` 24 MiB；MVP 不写它。
- Pro 5 内部是 UFS 2.0，不是 eMMC；U-Boot 没有 Exynos UFS 驱动。
- U-Boot 的 Exynos7 USB PHY 驱动缺失；USB gadget 必须先补，否则二级引导没有可观测通道。
- `exynos-mobile` 板级代码当前要求 `mmc` 设备 0；无 SD 时必须改板级逻辑。
- Pro 5 没有引出调试 UART；失败定位依赖 USB、按键、EUB。
- 原厂 u-boot 可能修改 payload 内存；payload 布局必须留 canary/校验。
- 设备已解锁，但仍不得依赖安全启动绕过；所有测试在已解锁状态下进行。

## 6. MVP 验收标准

MVP 必须同时满足：

1. `sda27` 写入二级引导后，原厂 u-boot 能通过 BCB 冷启动它；
2. 不插 microSD，Mac 上 `fastboot devices` 能看到设备；
3. `fastboot getvar version-bootloader` 返回 U-Boot 版本；
4. `fastboot boot out/pro5-rescue-r26.img` 能启动救援 Linux；
5. 救援 Linux 能识别 UFS、挂载 `sda44`、访问 `sda26/sda27/sda3`；
6. 救援 Linux 里 `rescue-exit` 能清 BCB，下一次冷启动回到 `sda26` 正常 Linux；
7. Android 的 `system` / `data` / `cache` 不参与上述任何一步；
8. 任一失败场景都能通过原厂 fastboot 重刷 `sda27` 回滚；
9. `sda26` 在 MVP 全程未被写入；
10. 构建参数、镜像 sha256、USB ID、测试记录齐全。

## 7. 依赖与未决问题

- 原厂 `boota` 是否严格使用 boot header 的 `kernel_addr`，还是固定 `0x40080000`？
- 原厂 u-boot 是否会修改 payload 内存？范围多大？
- Exynos7 USB DRD PHY 的寄存器时序能否直接复用 Linux `phy-exynos5-usbdrd.c` 的 exynos7 分支？
- `exynos-mobile` 板级代码在无 MMC 时如何安全跳过 block/fastboot buffer 初始化？
- U-Boot 的 DTB 从 QCDT 来，还是复用原厂 u-boot 传下来的 FDT？两者冲突时以谁为准？
- 音量键是 GPIO 还是 PMIC/ADC？这决定 R19 的工作量。
- 无 SD 时 U-Boot 不能清 BCB；R11 的退出路径是否完全够用？

## 8. 变更记录

- 2026-12-14：初稿。明确 MVP 为“无 SD、无 Android、U-Boot 无 UFS 驱动”的 RAM fastboot + RAM 救援 Linux；SD 和 UFS 驱动降为可选增强。
