# TMU 与 A53 多核分阶段评估（2026-12-15）

## 当前真机基线

- r57：Linux 7.3.8+cc972b4-dirty，物理冷启动已通过，启动参数仍为 maxcpus=1；可能 CPU 为
  0–7，目前仅 CPU0 online。
- sysfs 的 DT 映射确认 CPU0 为 MPIDR 0x100（Cortex-A53），CPU5 为
  MPIDR 0x101（同簇 A53）；CPU1–4 对应 Cortex-A57，CPU6–7 是另外两个
  A53。以后只试一个额外 A53 时应显式上线 CPU5；maxcpus=2 会按逻辑
  编号选中 CPU1，也就是 A57。
- /sys/class/thermal 当前不存在；最终 .config 中 THERMAL、
  EXYNOS_THERMAL 均关闭。板级 DTS 主动禁用了 tmuctrl_0。
- 当前内核可见 MemTotal=2,556,248 kB（约 2.44 GiB）。原厂 DTB 的
  memory 节点长度是 3 GiB，r57 只声明 2.515625 GiB；用户确认的 4+64
  SKU 容量尚未从这份 DTB 得到证明。内存区间与保留区审计见
  [DRAM 审计](memory-audit-2026-12-15.md)。
- r57 启动日志在 2.707949 秒报告 irq 41: nobody cared，随后禁用
  brcmf_pcie_intr；当前 Wi-Fi 通过轮询维持。增加 CPU 前后必须检查该
  IRQ 状态、网络和内核日志。

## 上游与下游差异

上游 exynos7.dtsi 只提供一个 samsung,exynos7-tmu 实例：寄存器
0x10060000、IRQ 108，并把该传感器接到 cluster0-thermal；上游 CPU
节点将 cluster0 描述为 Cortex-A57。魅族下游 DTS 则使用主线没有的
samsung,exynos7420-tmu，一个节点包含四组寄存器和四个 IRQ。下游属性
gain=<9 8 9 9>、reference_voltage=<17 16 17 17>、cal_type=<1>、
efuse_value=<75> 是设备相关线索，不能直接给主线单传感器驱动照搬成
四路支持。

主线 Exynos7 驱动本身硬编码 TMU0 的单点校准：gain 9、reference voltage
17、efuse 75，和下游第一路相同。这个匹配增加了 TMU0 的可信度，但不
能证明板上当前读数正确，也不能证明它能代表 A53 簇。主线驱动还要求
thermal zone 有 critical trip；删除 critical 会令 probe 失败，并且
critical 会被写入 TMU 阈值寄存器。故障排查不能只删 DTS trip，也不应
未经测量就把阈值提高到 125°C。

下游的 90°C/85°C 热插拔策略不是主线 TMU 驱动支持的设备树接口；主线
当前也没有相应的 Pro 5 cooling map。直接加这两个属性不会产生热插拔
保护。若要实现温控，先证实传感器，再设计可验证的 Linux cooling
device 或独立受监控的策略。

下游参考 DTS 在 BQ27532 fuel gauge 节点上描述了电池温度通路；本项目
主线板级 DTS 没有该节点，当前 BQ27xxx 驱动也未启用。即使后续恢复这条
读数，电芯移除后它只能反映附近小板与环境，且热惯性与 SoC 结温不同，
不能代替 TMU。电阻随手温变化只能验证热敏电阻连通性。headless DC
供电目标也不需要把充电器接入内核来实现 CPU 温控。

当前 CONFIG_CPU_FREQ 和 CONFIG_ENERGY_MODEL 均关闭，DTS 也没有
capacity-dmips-mhz。因此内核不能依赖 CPUFreq 调低在线 CPU 的频率，
调度器没有可用的大小核容量标注；但 MPIDR cluster 拓扑仍可识别，不能
据此说任务一定随机调度。四核 A53 的功耗估算尚无本机测量，持续负载前
应在实际 DC 供电路径上测输入电流和温升。

## 推进顺序

1. r57 Wi-Fi 约 41 分钟检查和物理冷启动验收均已通过，固定单核基线。
2. 独立做 TMU0 只读候选：启用 thermal 框架与 Exynos 驱动，保持
   maxcpus=1、关闭 HOTPLUG_CPU，只启用 TMU0。由于现有驱动强制
   critical trip，先验证一个最小驱动改动能让无 critical 的 sensor zone
   注册并只报告温度；在此之前不刷带 TMU 的候选。此阶段不以 thermal
   自动关机或降核作保护。
3. 在低负载条件下记录室温基线和温度变化，并用独立温度计记录机壳/SoC
   附近温度；对 CPU0（A53）运行有时限的单核负载，检查温度变化方向、
   斜率和恢复。只有读数连续合理且可重复，才把 TMU0 当作有效监测值；
   这项相关性测试本身不能证明传感器物理上属于 A53。若无法关联，先
   调查 TMU1 映射及主线多通道支持，不用错误的 sensor 做开核安全依据。
4. 温度测量可信后，单独启用 HOTPLUG_CPU，启动仍保持
   maxcpus=1，手动 echo 1 > /sys/devices/system/cpu/cpu5/online，先只
   测两颗 A53。观察 Wi-Fi、IRQ 41、Oops/RCU stall、单调时钟、温度、
   UFS 与系统服务；确认退出方式后再进行 24 小时观察。
5. 两核通过后再逐颗上线 CPU6、CPU7，分别回归后再做四核长测。逻辑
   CPU1–4（A57）保持 offline；不以 maxcpus=2 作为“第二颗 A53”的
   方法。先测出 DC 供电电流和温升，再决定四核持续负载边界。

温度和多核实验保持分离；每个固件候选继续只写已授权的 sda26，并按
项目规则核对运行态、分区、容量、镜像摘要及写后回读。当前没有对设备
启用 TMU 或额外 CPU。
