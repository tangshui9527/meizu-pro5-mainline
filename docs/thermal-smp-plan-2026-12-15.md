# TMU 与 A53 多核分阶段评估（2026-12-15）

## 当前真机基线

- 当前 r66：Linux 7.3.8+3492db4-dirty，保持 maxcpus=1；启动后 CPU0 online。CNTPCT clocksource + virtual PPI 已通过单核运行及 cpu5 四次无负载短启停；TMU 驱动/DTS 未更改，TMU gate 仍关闭。长时与负载稳定性未验。
- r61 的 TMU0 只读诊断已真机绑定；两次独立读取序列分别稳定在 52°C 与 51°C。2026-12-15 19:14:52–19:14:54 CST 在 r63 上重复读取仍为 51°C，随后解绑并关闭 gate。Mi 6 于 19:06:08 CST 的 CPU 通道为 32.3–33.9°C；两次相差 8 分 44 秒且传感器属于不同 SoC，仅提示 17.1°C 以上的差异，不能校准 Pro 5 TMU。
- 当前启动 gate 为 N，无 thermal zone；UFS、systemd、Wi-Fi 正常。r64 上一次手动绑定失败：`Read-only trim probe failed: -110, status 0x11b0`，未注册 zone、未启动 CPU 负载；gate 已恢复为 N。诊断 zone 没有 trips 和 IRQ handler，且未提供热保护。
- r65 历史测试中 cpu5 时间戳约 4001.281 秒，而此前 cpu0 日志约 247.052 秒；journald 报时间回拨，systemd 服务 watchdog 超时。r66 仅将 clocksource 读取改为 CNTPCT、保留 virtual PPI，cpu5 四次无负载短启停的时间戳连续。CNTVOFF_EL2 未直接读取，寄存器根因仍未证实；长期 SMP 未验。详情与原始日志位置见 [SMP 耦合记录](smp-coupling.md)。
- sysfs 的 DT 映射确认 CPU0 为 MPIDR 0x100（Cortex-A53），CPU5 为 MPIDR 0x101（同簇 A53）；CPU1–4 对应 Cortex-A57，CPU6–7 是另外两个 A53。以后只试一个额外 A53 时应显式上线 CPU5；maxcpus=2 会按逻辑编号选中 CPU1，也就是 A57。
- 当前内核可见 MemTotal=2,556,248 kB（约 2.44 GiB）。原厂 DTB 的 memory 节点长度是 3 GiB；主线声明和保留区审计见 [DRAM 审计](memory-audit-2026-12-15.md)。
- r57 曾因 irq 41 nobody cared 禁用 brcmf_pcie_intr；r64 加入 host INTx 共享 handler 后，测试期间 IRQ 41 持续计数，未见 nobody cared，仍依赖 D2H 轮询。r66 cpu5 短测期间没有开展吞吐或 CPU 负载测试。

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

1. 保持 maxcpus=1，CPU0 online、其余 CPU offline。r66 已写入 sda26：时钟源读取 CNTPCT，arm64 clockevent 继续用虚拟定时器；镜像和 SHA-256 记录在 [SMP 耦合记录](smp-coupling.md)。
2. r66 单核运行约 300 秒且 cpu5 四次无负载启停通过，journal、systemd、RCU、Wi-Fi、UFS 未见即时回归；这只是短时 smoke test。继续积累单核 idle 稳定性，不延长 CPU5 在线时间、不施加负载。
3. 并行继续 TMU 只读路径分析，并确认直流供电余量。需要可信温度和受控停止方案后，才能增加 CPU 负载；不同步的 Mi 6 数据不能替代 SoC 结温测量。
4. 更长时间稳定性及温控/供电门槛通过后，再评估 cpu5 的逐步验证；之后是否试 CPU6/7 取决于结果。

温度与多核实验分开执行；每个固件候选仅写已授权的 bootimg 分区，并按项目规则核对运行态、分区、容量、镜像摘要及写后回读。当前 TMU gate 关闭且没有额外 CPU online。r66 已解决 r65 中观察到的即时时间戳错位，但短测不能证明长期 SMP；当前门槛是 idle 稳定性、可信温度与供电条件。
