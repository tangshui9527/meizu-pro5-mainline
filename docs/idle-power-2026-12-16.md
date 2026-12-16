# Pro 5 空闲发热调查（2026-12-16）

## 当前结论

r73 空闲时 TMU 在室温约 14°C 的条件下读到 50–51°C；用户也摸到机身发热。这个现象不能靠提高热关机阈值解决。去掉 `nohz=off`、正确地切换 Apollo `PWR_CTRL` bit 14、以及临时把 A53 从四核降到双核，都没有观察到可见降温。r75/r76 的 PSCI idle 计数虽增长，但 PMU 只读采样表明其状态 0 并未关闭 A53 核：2 秒内对 cpu5–7 状态寄存器采样 90,664 次，低四位始终为 `0xf`。当前 TMU0 挂在 Atlas/A57 热区，不能当成 A53 核心温度。

之前 r73 配置没有 `CONFIG_CPU_IDLE`、没有 `CONFIG_CPU_FREQ`；Pro 5 DTS 没有 CPU idle states 或 OPP。r75 启用了 PSCI CPU idle 驱动，但将 A53 idle state 传参设成 `0`。usage/time 增长只能证明该入口被调用，不证明 CPU 实际进入断电态；PMU 快照里 A53 仍全部上电。r76 仍无 `CONFIG_CPU_FREQ`、CPU OPP 或电压调节。

定位到的固件差异现已用于候选：主线 `exynos7.dtsi` 原先只声明 PSCI `cpu_on` / `cpu_off`；原厂 M576 DTS 声明 `cpu_suspend = <0xC4000001>`，并描述 C1、C2、LPM 三类 idle 状态。r75 仅采用 per-core C2 参数 0；未采用带 PMU、时钟和唤醒掩码切换的 cluster/system LPM。

此外，r75 保留 `clk_ignore_unused pd_ignore_unused`；只读 PMU 快照里多个媒体域为上电，debugfs 也显示 PCIe Wi-Fi、UFS PHY、MFC PLL 等时钟处于使能状态。19 分钟现场复查中 MFC PLL 为 468 MHz 且 prepare/enable count 为 1；PCIe Wi-Fi 与 UFS PHY 时钟也有活跃引用。这些是可继续追踪的功耗线索，状态快照本身不能证明哪个设备造成多少热。此前 r74 单独移除 `clk_ignore_unused` 后失联，恢复 r73；不能再全局删参碰运气。

当前不能承诺 SoC 会降到 30°C：没有板上功耗遥测，TMU 输出为整摄氏度，且 TMU0 对应 Atlas/A57 区域；用户摸到的机身发热仍需通过功耗路径改善。r76 只读 Apollo PLL 快照为 1.2 GHz，主线没有 CPUFreq/OPP 控制，故 A53 不能动态降频。

## 设备基线

最近一次 Linux 基线为 r76：内核 `7.3.8+3a729c3-dirty`，boot ID `f40ad339-67bb-48ab-b739-14d4a0ff49c8`，CPU `0,5-7` 在线，UFS 与 Wi-Fi SSH 正常，温度 51°C；`user@1000.service` 因 systemd-user SIGSEGV failed。随后 r77 实验结束后已将 r76 重新写回 sda26，回读校验通过。之后两次 `fastboot reboot` 都未让设备保持启动到 Linux，主机再次检测到 fastboot；USB 串口未枚举，SSH 超时。`fastboot fetch bootimg` 读取无响应后中断，当前没有新的分区读回校验。r76 bootimg 为 17,502,208 字节，SHA-256 `88f27fa8af48b3f7c4e0667e2adf54293b8051c0ee2e5dd181e4be461870572b`。

## 有效对照

### `nohz=off`

r73 删除该参数后，每核架构定时器中断从约 250 次/秒降到约 21–42 次/秒，但空闲温度仍约 50–53°C。它不是本次高温的主要原因。

### Apollo A53 idle-clock 位

只读确认 Apollo CMU `0x11901020` 的 PWR_CTRL 为 `0x3fff`。原厂代码在 idle 路径设置 bit 14（`USE_L2QACTIVE`）。通过新写的原生 AArch64 MMIO accessor 做了 120 秒基线、300 秒置位、120 秒恢复：读回依次为 `0x3fff → 0x7fff → 0x3fff`，温度全程 50°C，四核在线。这次宽度正确、恢复已验证，但该位单独启用没有可见降温，不应把它单独作为修复。

访问器 `tools/pro5-mmio32.c` 被反汇编确认使用 32 位 `ldr/str` 和 `dsb sy`；`tools/pro5_mmio.py` 对寄存器地址做 allowlist。旧实验不能追溯套用这个保证。

### 双核与四核空闲对照

按 `0,5-7` 四核运行 120 秒，离线 cpu6、cpu7 让 `0,5` 双核空闲 300 秒，再恢复并观察 120 秒。三个阶段温度都为 50°C，CPU 最终恢复 `0,5-7`。这说明额外两颗空闲 A53 不是当前可见热差的主要来源。

### r74 `clk_ignore_unused` 回归

r74 相对 r73 只移除 `clk_ignore_unused`，之后没有 Linux USB/SSH；经 Fastboot 恢复 r73，bootimg 回读哈希一致。现有 pstore 里有旧内核的 brcmfmac RX Oops，但不能据此断言 r74 的启动失败原因。保留该参数，查明具体父时钟与消费者后再做局部修正。

### r75 PSCI per-core C2

r75 只新增 `CONFIG_CPU_IDLE=y`、`CONFIG_ARM_PSCI_CPUIDLE=y`、PSCI v0.1 `cpu_suspend=0xC4000001`，并给所有 CPU 节点挂载原厂 per-core C2 state 0；没有添加 system LPM、CPU_FREQ 或 OPP。DTS 和 Kconfig 检查、内核构建、bootimg 回读均通过。镜像 17,174,528 字节，SHA-256 `763da3ce976f366d41b587f8ecbfc80a6939e8c47e232af9ad378809b487579e`，source id `6b9634f`。仅写入 `sda26`，写后同长度回读一致。

真机普通重启进入 `7.3.8+6b9634f-dirty`，boot ID `9277606d-448e-4fda-9143-b062c90e7205`。PSCI 与 cpuidle driver 初始化成功；`cpu5/6/7` 的 `cpu-sleep-0` usage/time 持续增长。后续 r76 只读 PMU 复核显示 Apollo 四核状态低位始终为 `0xf`，包括 2 秒内 90,664 组采样；计数增长因此不能证明 CPU 进入 power-down。r75/r76 DTS 将 A53 PSCI 参数写为 0，下一项实验应使用 power-down type + 本地 C2 state ID 1。

## A53 DVFS 原厂实现审计

本地 `out/m576-source` 是完整的原厂 Git 对象库，HEAD 为 `2d3fa1ca1fbc8b52c75b2bcc3784b7e52085768b`。原厂 `drivers/cpufreq/exynos7420-apollo-cpufreq.c` 含 A53 频率表（400 MHz 至 2 GHz）、Apollo divider、PLL 变频次序，以及 ASV 电压/EMA 接口。更正此前“本地原厂材料没有 cpufreq 实现”的说法：实现确实存在。

主线当前仍缺 Exynos7420 Apollo CPU clock provider：通用 Exynos7 clock driver 没有注册 `apollo_pll` / `mout_apollo` / Apollo dividers；主线虽然有通用 `pll_1451x` 类型，也没有该 SoC 的 Apollo CMU 描述与 CPU frequency driver。原厂 cpufreq 驱动依赖 `clk_set_rate()`、`clk_set_parent()`、PLL lock/switch 顺序、divider 状态轮询及 ASV/EMA。r76 已接入 S2MPS15/BUCK3 描述并能读真实 CPU rail，但 CPU OPP 仍未实现。因此不能只把 vendor frequency table 接到 `cpufreq-dt`，更不能在 Linux 用户态直接写 PLL。

原厂 M86 DTS 已确认 A53 rail 来自 S2MPS15 PMIC：hsi2c_5、I²C 地址 0x66，buck3 名为 `vdd_apollo`，范围 500–1200 mV；原厂还为它声明 12 mV/µs ramp。r76 按此接入节点后，PMIC/regulator probe 成功，读到 buck3 为 925 mV；该镜像没有请求调整电压。

频率路径仍要把原厂 Apollo clock sequence 与 PLL 参数逐项对应到 v7.3.8 CCF。不能照搬原厂 500–1200 mV 的全范围作为随意设置值；电压必须跟随每档频率的 ASV/原厂表，并保留切频时的升压先于升频、降频先于降压顺序。频率下降可能减少 SoC 动态功耗，但不能单凭它承诺 30°C；室温、散热结构、静态泄漏和当前外围负载也决定稳态温度。

## 无效实验，撤回之前结论

此前写出的 Python MMIO 脚本使用 `struct.pack_into()`。在设备上的 CPython 3.14 反汇编显示它对映射寄存器发出字节写，而不是单次 32 位 MMIO 写。因此：

- 早先 Apollo bit 14 温度对照不具备有效性；上面记录的是随后用原生 32 位 accessor 重做的结果。
- MFC 断电序列和 Apollo PLL 频率序列也使用了同类错误写法。它们期间设备各出现一次 watchdog 复位；不能据此判断 MFC/PLL 序列本身安全、危险或是否改变温度。
- 两次复位后都自动回到 r73；当时没有写 bootimg。MFC 与 PLL 旧脚本已从受支持工具移除，MFC 仅保留只读快照工具。

不再执行旧 MFC 电源域断电序列或直接写 PLL 的半频试验。MMIO 访问宽度错误已解释为什么早先结果不可采信，但无法还原每一条写入瞬间的寄存器状态。

## 下一步

TMU0 在主线 DTS 中挂在 `atlas_thermal`，对应 A57 cluster0；r76 在线的是 A53（CPU0、5–7），而 A57 未上线。当前 51°C 读数不能直接证明 A53 核心温度。PMU 只读状态显示 Atlas 核心已关闭，但 Atlas cluster/non-CPU 与 L2 状态仍有效；这可能是共享簇保留状态，尚不能归因其热功耗。Apollo PLL 只读快照解码为 1.2 GHz，且 Linux 没有 CPUFreq 接口。r77 首先验证 A53 PSCI idle 是否真的 power-down；之后再处理 CPUFreq 与 Atlas/domain clock gating。

### r77 单变量实验：A53 PSCI C2 power-down 编码（未达标）

只将 A53 `apollo_c2` 的 `arm,psci-suspend-param` 从 `0` 改为 `0x00010001`；Atlas idle 参数、CPU 数量、PLL、电压和外围时钟保持不变。真机 r77 `7.3.8+b1616f7-dirty` 已从串口确认启动，四核在线，TMU 52°C。PMU 仍显示 Apollo 四核、Apollo/Atlas nonCPU 均为 on；短采样结果 `0x1005000f`（低位 `0xf`）及 L2 `0x7`，没有证明 CPU power-down。串口日志同时确认 Ubuntu PID 1 在 34.78 秒 SIGSEGV 并冻结，网络 SSH 不可用；与状态参数之间的因果关系未证实。

后来核对原厂代码发现，vendor PSCI DTS 将本地 C2 原始参数设为 `0`；真正的每核掉电请求来自 `exynos_cpu.power_down()` 在 `cpu_suspend()` 前清除本核 `LOCAL_PWR_CFG`，恢复后再 `power_up()`。原厂启动还配置 Apollo L2 option 和 CPU duration。故 `0x10001` 试验不能验证原厂 C2 路径，之前把失败归因于参数编码也不成立。r78 只实现受限 Apollo per-core 准备/恢复，默认关闭 C2，独立验证方案见 [C2 trial](idle-power-c2-trial-2026-12-16.md)。

实验不达标：状态仍为 `0xf`，不再更换 state ID 碰运气。r77 已从 sda26 回退为 r76；随后两次重启都返回 fastboot，主机未取得 USB 串口或 Linux 运行时数据。下一步先弄清为何没有启动到 r76；再分析 PSCI firmware 对该 state encoding 的实现/固件返回值及 Ubuntu PID1 SIGSEGV。在此之前不进行 CPUFreq、PLL 或电源域写寄存器试验。

### r76 单变量实验：PMIC 只读探测

只新增 HSI2C5 上的 S2MPS15 节点和 BUCK3 `vdd_apollo` 描述，并内建现有主线 PMIC/regulator 驱动；不加入 CPUFreq/OPP，不更改热管理、CPU 数量或时钟参数。结果：PMIC/regulator probe 成功，BUCK3 为 925 mV；TMU 校准接受为 two-point，温度仍为 53°C。r76 内核为 `7.3.8+3a729c3-dirty`，boot ID `f40ad339-67bb-48ab-b739-14d4a0ff49c8`，镜像 SHA-256 `88f27fa8af48b3f7c4e0667e2adf54293b8051c0ee2e5dd181e4be461870572b`、17,502,208 字节，写入 `sda26` 并同长度回读一致。UFS、四 A53 与 Wi-Fi SSH 正常；`user@1000.service` 因 systemd-user SIGSEGV 失败。

每次新镜像继续只写 `sda26`：刷前核对设备版本、UFS、分区容量和候选镜像哈希，刷后回读。先保持现有四核、Wi-Fi 和温度读数接口，验证 idle 功耗变化与网络/时钟稳定性，再决定是否启用额外状态。
