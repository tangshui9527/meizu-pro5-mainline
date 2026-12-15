# TMU 与 A53 多核分阶段评估（2026-12-15）

## 当前真机基线

- 当前 r63：Linux 7.3.8+e4a5da6-dirty，保持 maxcpus=1；CPU0 online，额外 CPU 未启用。r62/r63 未更改 TMU 驱动或 DTS。
- r61 的 TMU0 只读诊断已真机绑定；两次独立读取序列分别稳定在 52°C 与 51°C。解绑后默认 gate 关闭，未自动访问 TMU。尚无同一环境下的外部参考，不能作为热安全或开核依据。
- 当前启动 gate 为 N，无 thermal zone；UFS、systemd、Wi-Fi 正常。诊断 zone 没有 trips 和 IRQ handler，且未提供热保护。
- sysfs 的 DT 映射确认 CPU0 为 MPIDR 0x100（Cortex-A53），CPU5 为 MPIDR 0x101（同簇 A53）；CPU1–4 对应 Cortex-A57，CPU6–7 是另外两个 A53。以后只试一个额外 A53 时应显式上线 CPU5；maxcpus=2 会按逻辑编号选中 CPU1，也就是 A57。
- 当前内核可见 MemTotal=2,556,248 kB（约 2.44 GiB）。原厂 DTB 的 memory 节点长度是 3 GiB；主线声明和保留区审计见 [DRAM 审计](memory-audit-2026-12-15.md)。
- Wi-Fi 仍依赖轮询；r57 日志记录 irq 41 nobody cared，随后禁用 brcmf_pcie_intr。增加 CPU 前后必须检查 IRQ 状态、网络和内核日志。

## 上游与下游差异

上游 exynos7.dtsi 只提供一个 samsung,exynos7-tmu 实例：寄存器
0x10060000、IRQ 108，并把该传感器接到 cluster0-thermal；上游 CPU
节点将 cluster0 描述为 Cortex-A57。魅族下游 DTS 则使用主线没有的
samsung,exynos7420-tmu，一个节点包含四组寄存器和四个 IRQ。下游属性
gain=<9 8 9 9>、reference_voltage=<17 16 17 17>、cal_type=<1>、
efuse_value=<75> 是设备相关线索，不能直接给主线单传感器驱动照搬成
四路支持。

主线 Exynos7 驱动本身硬编码 TMU0 的单点校准：gain 9、reference voltage
17、efuse 75，和下游第一路初始参数相同，但实际厂商驱动会从熔丝选择
单点/双点校准，并给 TMU0 覆盖非零 VREF；不能只按 DTS 默认值换算。
通用 sanitize_temp_error 还会把零或不在 15–100 内的第一校准点替换为
75，因此“读数看起来合理”不足以证明校准有效。

诊断路径单独按 Exynos7420 厂商格式读取：趁原感测状态仍在运行，要求
读取 TRIMINFO 前后的 current probe 都是 P0，并且记录非零；最多重试
20 次。bit 23 选择单点/双点，两个校准点均为 9 bit（第二点右移 9），
TMU0 的非零 VREF 使用 bits 18–22。第一校准点不在主线该实例的
15–100 范围内、或双点差不为正时拒绝探测，禁止回退到默认 75；该
保守范围可能拒绝厂商原先接受的校准，需单独分析，不能自动放宽。
日志不输出设备独有的原始校准值。
之后关闭 core 并有界等待 STATUS-ready，才允许配置与启用感测；成功、
失败和解绑清理都尝试屏蔽全部五组中断、trip 和仿真。这个流程仍不能
证明板上温度准确，也不能证明它能代表 A53 簇。

主线驱动默认要求
thermal zone 有 critical trip，并会将阈值写入硬件；单独删除 DTS trip
会令 probe 失败。因此诊断候选使用专门的 `samsung,read-only` 路径：绕过
继承自 SoC DTS 的 trips，注册零 trip 的 thermal zone，只提供 get_temp；
不运行 critical 配置、不申请 TMU IRQ，并关闭 Exynos7 的 trip enable
位和五组 interrupt-enable 寄存器。该路径只允许 Pro 5 的 Exynos7，检查状态寄存器
的 P0-valid 位，温度超出厂商定义的 15–125°C 范围时报告无数据。
`/sys/class/thermal/.../temp` 由用户读取时才采样，不做自动轮询、关机、
降频或热插拔；验证这条路径并不等于验证传感器精度。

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

1. 固定单核基线，保持 CPU0 online、其余 CPU offline；当前 r63 已完成普通重启，r61 已完成 TMU 诊断绑定/解绑及默认关闭检查。
2. 先获取设备旁另一台手机的型号、温度读数、传感器标签、读取时间和充电/负载状态。Pro 5 的 TMU 读数曾为 52°C、复测 51°C；手机读数只能作环境参考，差异未解释前不运行 CPU 负载或上线额外 CPU。
3. 若温度对照有合理解释，再安排短时、可中止的 CPU0 单核 A53 相关性试验，观察温度变化方向和恢复，并持续检查 Wi-Fi、UFS、systemd、oops 与 RCU stall。相关性仍不能证明 TMU0 的物理簇归属。
4. 只有传感器可信且有独立过温保护方案后，才评估单独启用 HOTPLUG_CPU；启动仍保持 maxcpus=1，手动上线 CPU5 测两颗 A53。检查 IRQ 41、Wi-Fi、时钟、温度、UFS 与系统服务，通过后再安排长测。
5. 两核通过后逐颗上线 CPU6、CPU7；逻辑 CPU1–4（A57）保持 offline。先测 DC 供电电流和温升，再决定四核持续负载边界。

温度与多核实验分开执行；每个固件候选仅写已授权的 bootimg 分区，并按项目规则核对运行态、分区、容量、镜像摘要及写后回读。当前 TMU gate 关闭且没有额外 CPU online。
