# SMP / Wi-Fi / 定时器 / 温控耦合记录

> **状态：历史分析，操作步骤已由 2026-12-15 的真机证据修订。** 本文前半部分记录 r57 之前的假设和配置快照；不要按旧 S0–S4 阶梯或旧的合并刷机建议操作。当前单变量验证顺序、TMU 驱动限制和测得的 CPU 映射见 [最新 TMU/SMP 评估](thermal-smp-plan-2026-12-15.md)。

2026-12-16 更新：r66 的 CPU0/5/6/7 已在线完成短时 CPU 对照；相同总工作量
提速 3.63×，三轮聚合吞吐提升 4.09×。测试后四核仍在线且 Wi-Fi/UFS/systemd
健康。TMU 不可用，长期 SMP 和默认四核启动尚未验收。详见
[四核基准](smp-benchmark-2026-12-16.md)。以下保留前日历史记录。

2026-12-15 当时运行 r66（7.3.8+3492db4-dirty），启动仍带 `maxcpus=1`；
CPU0 online，其他 CPU offline。r66 只把架构计时器时钟源的读取改为 CNTPCT，
arm64 clockevent 保留原有虚拟定时器路径。镜像 `out/pro5-timer-cntpct-source-r66.img`，
17,170,432 B，SHA-256 `2965a3fc4e8f078655481f6a1e49a0da9a8aebeb6a64bbc7e55ee2c6417ee3e3`，
source id `3492db4`；已写入授权的 sda26，按镜像长度回读校验一致。
r66 单核运行约 300 秒后，cpu5 完成一次启动和三次在线/下线短循环；跨核 dmesg
时间戳与 uptime 连续，未见 journal 回拨、RCU stall、soft lockup 或 Oops。
Wi-Fi 仍关联，UFS/systemd 正常。长时间稳定性、额外 CPU 负载、TMU 热保护和
Wi-Fi 吞吐未在 r66 上验证，因此启动仍限制单核。

r66 继承 r64 Wi-Fi host IRQ 修复，提供已知可用网络基线：双向 TCP 验证约 3 MiB/s，
但距离满速还有明显差距。详情见本节下方的 r65/r66 实测、[温控/SMP 评估](thermal-smp-plan-2026-12-15.md)
和[交接](HANDOFF-2026-12-15.md)。

## 同 SoC 先例：Galaxy S6（2026-12-15 核对本地参考）

本地 `ref/community-s6/yaxiaiyuting_galaxy-s6-mainline-README.md` 记录
SM-G9209 / zeroflte 在 Linux 6.6 + Debian 12 上实现：

| 项目 | S6 记录 | 对 Pro 5 的意义与边界 |
|---|---|---|
| SMP | 4×A57 + 4×A53，需 `nohz=off` | Exynos7420 主线八核已有板级先例；Pro 5 r66 已通过 cpu5 无负载短时启停和计时一致性检查，长时与负载稳定性待验 |
| 定时器 | README 将跨核时间跳变和 RCU stall 归因于 CNTVOFF_EL2 不一致，改读 CNTPCT | Pro 5 r66 将 clocksource 改读 CNTPCT，cpu5 四次无负载短启停均保持时间连续；长期与负载稳定性待验，CNTVOFF 未直接读取 |
| Wi-Fi | BCM4358 over PCIe，关联 5 GHz / 802.11ac | 证明该 SoC 的 PCIe 无线可用；Pro 5 是 BCM43455，驱动、中断和固件需单独测 |
| 电量计/充电 | MAX77843，SOC、电压、电流、温度及充电控制 | Pro 5 使用不同的 BQ 电量计/充电链路，不能照搬器件驱动 |
| 其他 | UFS、USB ACM/ECM、GNOME 43、panfrost、触控 | 可用于对照已实现的子系统与资源初始化 |

S6 的启动链为 S-Boot → uniLoader → Linux；Pro 5 是魅族 U-Boot →
Android boot image → Linux。uniLoader 能补充初始化和注入 DT 属性，
这是重要差异，但无线器件、PMIC、板级资源和固件状态也不同。S6 记录证明
同 SoC 在另一块板和引导链上可实现八核及 5 GHz Wi-Fi 关联，推翻了“Exynos 7420
主线做不到”的笼统判断；记录没有证明八核持续负载时 Wi-Fi 满速或长期稳定。
因此它提高了复现方案的可信度，但不能据此给 Pro 5 编造成功概率或认为只剩
CNTVOFF 一个未知项。

定时器材料的对应关系：

- `ref/timer-patches/0001-SUBMIT-clocksource-arm_arch_timer-honour-fw-configured-on-arm64.patch`
  是 arm64 honour `arm,cpu-registers-not-fw-configured` 的参考方案。
- r65 日志明确打印 `CPU: All CPU(s) started at EL1`；因此 Linux 的 EL2
  初始化代码没有运行，不能在内核里修正 `CNTVOFF_EL2` 或开启物理计数器访问。
  但启动早期 CPU0 的 `CNTPCT` 从 4,020,571 增至 4,026,894，间隔约 263 µs，
  与 DT 提供的 24 MHz 一致；同一时刻 `CNTVCT` 为 13,392,858,253,616,108,211。
  这直接证明 CPU0 当时能读取递增的物理计数器，不证明 CPU5 的访问或偏移。
- 旧补丁 0002 把 CNTPCT 时钟源和 physical non-secure PPI 事件路径绑在一起；
  旧候选早期挂起不能区分是哪一部分失败。r66 只把稳定 CNTVCT 时钟源回调
  重定向到 CNTPCT，arm64 clockevent 仍使用已运行的 virtual PPI；补丁不写
  `CNTHCTL_EL2`。r66 单核运行和 cpu5 无负载短测均通过，细节见下方记录。
- Linux arm64 启动协议（`linux/Documentation/arch/arm64/booting.rst`）
  要求所有 CPU 的 CNTVOFF 一致；EL1 入口的物理计数器访问控制涉及
  `CNTHCTL_EL2.EL1PCTEN`。r65 CPU0 读数与 r66 cpu5 短测表明这两个核可读物理计数器；
  仍未直接读取 `CNTVOFF_EL2`。旧文把 `EL1PCTEN` 写成 `CNTKCTL_EL1` 是错误寄存器名。

## 2026-12-15 真机复测：cpu5 启动后出现跨核计时错位

r65（内核 `7.3.8+34854f0-dirty`，镜像 `out/pro5-hotplug-cpu5-r65.img`，
17,170,432 B，SHA-256
`c0c18213937c8973c51d5766e23066c9b861d053a54454f548594e7e99ab7a7e`）只比
r64 多启用 `CONFIG_HOTPLUG_CPU=y`，启动仍带 `maxcpus=1`。单次短测时 cpu5
报告 `Booted secondary processor 0x0000000101`，随后同一份 dmesg 出现 cpu5
时间戳约 `4001.281 s`，与此前 cpu0 的 `247.052 s` 相差约 3,754 秒；
journald 报 `Time jumped backwards`，systemd-logind 与 timesyncd 随后 watchdog
超时并重启。

手动下线 cpu5 后进行了无负载计时检查，再重启到同一 r65 镜像。CPU0 online，
UFS/systemd running，TMU gate 为 N，Wi-Fi 已关联。没有运行 CPU 压力测试，也没有尝试 cpu6、cpu7
或 A57。原始证据保存在本地忽略目录：`out/r65-cpu5-dmesg.log`、
`out/r65-cpu5-journal.log`、`out/r65-cpu5-state.log`、
`out/r65-post-cpu5-reboot.log`。

这与各核 CNTVOFF 不一致造成虚拟计数器错位的机制高度吻合，但没有读取
CNTVOFF_EL2，故尚不能把寄存器值认定为已证实根因。CPU5 能打印 secondary
booted，说明该次 PSCI/簇内启动路径至少已执行到内核副核入口；这不代表
副核 SMP 可用。S6 的 CNTPCT workaround 是待研究的修复线索，不是可直接套用的
现成修复：本板早期“物理计数器 + 物理定时事件”组合曾在首个依赖 jiffies
的调用挂起；CPU0 早期日志后来证明 CNTPCT 读数本身可用，因此不能把旧失败归因
到计数器读取。MCT 节点此前启用时也在 `time_init` 阶段挂死（rounds 2–4，原因
尚未隔离）。r66 已把时钟源和事件路径拆开，单核及 cpu5 无负载短测通过；详见下节。

## 2026-12-15 r66 真机复测：CNTPCT 时钟源下 cpu5 短测通过

r66 内核 7.3.8+3492db4-dirty 使用 CNTPCT clocksource-only 候选，虚拟定时器
仍负责 clockevent。单核启动后观察约 300 秒，/proc/uptime 连续递增；current
clocksource 为 arch_sys_counter；未见 journal 回拨、时钟源不稳定、RCU stall、
soft lockup 或 Oops。systemd 为 running、failed units 为空，UFS running，Wi-Fi
仍关联且网关 ping 3/3 成功。

cpu5（MPIDR 0x101，A53）完成一次短时启动及三次额外 online/offline 循环，每次
在线约 2–3 秒，没有施加 CPU 负载。cpu5 的 printk 时间戳与全局 uptime 连续；
绑核到 cpu5 读取的 /proc/uptime 也连续递增。四次启动后 cpu5 均成功下线，
最终 CPU0 online，systemd、UFS、Wi-Fi 保持正常。原始日志在本机忽略目录
out/r66-cpu5-smoke.log。

这证明 CNTPCT clocksource + virtual PPI 在本板单核启动和 cpu5 短时无负载切换
可用，并消除了 r65 观察到的即时跨核时间戳跳变。它不是长期 SMP 验收：没有
持续运行、CPU 压力、CPU6/7、A57、Wi-Fi 吞吐或热保护测试；CNTVOFF_EL2 也没有
直接读取。启动继续保持 maxcpus=1，不做持续负载。

下一步是继续积累 idle 稳定性并解决 TMU/供电验证。之后任何负载实验都需单独
记录 CPU online/offline 返回值、跨核时间、RCU、IRQ、网络和温度。无故障也不能
直接证明 CNTVOFF 为零。

---

## 1. 历史配置快照（2026-12-14；不是当前设备状态）

```
possible : 0-7          present : 0-7          online : 0
dmesg    : psci: probing for conduit method from DT.
           psci: Using PSCI v0.1 Function IDs from DT
           smp: Brought up 1 node, 1 CPU
clocksource : arch_sys_counter（唯一可用，即虚拟计数器 CNTVCT）
cpufreq     : 不存在（没有 DVFS，频率由 bootloader 设定后固定）
thermal     : 不存在（/sys/class/thermal 空，TMU 关闭 = TD-10）
IRQ 41      : brcmf_pcie_intr，计数正好 100000（spurious 上限，已被内核自动禁用）
cmdline     : maxcpus=1  clk_ignore_unused  pd_ignore_unused  nohz=off  pci=nomsi  pcie_aspm=off
```

设备树侧：`exynos7.dtsi` 描述 A57 簇 4 核，板级 DTS 追加 A53 簇 4 核（`cpu@100`–`cpu@103`，`arm,cortex-a53`），**8 个节点全是 `enable-method = "psci"`**。r57 的运行中逻辑 CPU 映射已实测，见第 8 节。

---

## 2. 依赖图：谁卡着谁

```
                    ┌─────────────────────────────┐
                    │  L0  温控（TD-10，当前关闭）  │  没有它 = 没有刹车
                    └──────────────┬──────────────┘
                                   │ 必须先能读温度
                    ┌──────────────▼──────────────┐
                    │  L1  每核计数器一致性         │  副核时钟错位已实测
                    │      CNTVOFF / arch timer    │
                    └──────────────┬──────────────┘
                                   │ 不一致 → 时间跳、RCU 停 = 假死
                    ┌──────────────▼──────────────┐
│  L2  PSCI 副核拉起           │  r65 错位；r66 cpu5 短测连续，长测未验
                    └──────────────┬──────────────┘
                                   │
        ┌──────────────────────────┼──────────────────────────┐
        │                          │                          │
┌───────▼────────┐      ┌──────────▼──────────┐    ┌──────────▼─────────┐
│ L3 调度/tick   │      │ L4 中断风暴与 WiFi   │    │ L5 时钟与电源域     │
│ nohz=off(TD-07)│      │ IRQ41 / INTx / 轮询  │    │ clk/pd_ignore_unused│
└────────────────┘      └─────────────────────┘    └────────────────────┘
```

### L0 温控（持续负载前置）

当前没有已经验证的 Linux 温度降频或关机策略；这不代表硬件没有任何保护。多核持续负载前要确认温度读数和受控停止方式。免电池直流供电下，电池连接器附近的 NTC 不能代替 SoC 结温。

**动作**：r66 已通过短时、无负载的 cpu5 启停测试；TMU 可信之前仍不做持续 CPU 负载。温度传感器不是此次计时故障的诊断手段。读数异常时保持 TMU 关闭，不能据此增加负载。

### L1 每核计数器一致性（r65 已观察到跨核错位）

r65 已实测副核启动后的跨核计时错位；r66 使用 CNTPCT 时钟源后，cpu5 短时启停及绑核 uptime 检查通过。CNTVOFF 不一致仍是与 r65 现象吻合的解释，寄存器值尚未读取。

- sysfs 当前 clocksource 名仍是 `arch_sys_counter`；r65 读取 CNTVCT，r66 将该源的稳定读取回调改到 CNTPCT。r66 cpu5 短测时间戳连续，但不能代替长时间运行验证。
- 虚拟计数器 = 物理计数器 − `CNTVOFF`。`CNTVOFF` 是每核独立的寄存器，由 EL2/EL3 固件在拉起每个核时设置。
- CPU0 的早期日志已显示 CNTPCT 可读且按 24 MHz 递增；r66 再证明 cpu5 的 CNTPCT clocksource 路径可短时工作，并保留 virtual PPI。
- 未直接读取 `CNTVOFF_EL2`，所以“CNTVOFF 不一致”仍是根因推断；r66 的结果与该机制相符，但仍需更长时间、多次重启及其他核的验证。

**后果推演**：如果固件给 8 个核设的 CNTVOFF 不一致，每个核看到的时间就不同 → 调度器时间戳乱跳、RCU grace period 永远算不完、watchdog 误报 → 表现为"起来几秒就假死"。这正是 Galaxy S6 主线项目踩过的坑（`ref/community-s6/`：时间戳乱跳、RCU 全停），也是他们为什么留着 `nohz=off`。

**后续验证方法**：先让计时器修复候选通过跨核时间戳、journal、systemd、
RCU 与 Wi-Fi 健康检查，再决定是否短时增加 CPU。不得按旧版流程直接做
`stress-ng --cpu 8`；MCT 也不是可立即回退的已验证路径。

### L2 PSCI 副核拉起

r65 确认 cpu5 能进入内核入口；r66 又完成四次无负载短时启停且时间连续，说明 A53 簇内 CPU_ON 路径通过了 smoke test。PSCI 仍为 v0.1，没有 CPU_SUSPEND 语义，cpuidle 不可用；cpu6/7 与 A57 路径尚未测试。

风险点：副核上电需要对应的**电源域与时钟**就绪。我们现在带着 `pd_ignore_unused`（TD-06）和 `clk_ignore_unused`（TD-05）——这两个参数的作用是"别在 late_init 关掉看起来没人用的时钟/电源域"，恰好可能掩盖"副核所需资源被误关"的问题，也可能反而帮了忙。**开核时先原样保留这两个参数**，等 8 核稳定后再逐个摘。

### L3 调度与 tick

`nohz=off`（TD-07）是 S6 项目为 8 核 SMP 加的经验值。我们已经在用，开核时**先别动**。等 8 核稳定跑通，再单独做"开 nohz"的实验——那是另一张门票。

### L4 中断风暴与 WiFi（最容易被误会成"WiFi 坏了"）

这一层和开核是**双向**影响：

- **开核影响 WiFi**：r57 的 IRQ 41 曾因 `nobody cared` 被禁用；r64 增加 Exynos7420 host INTx pulse 共享 handler 后，irq 41 在传输时持续计数且未见新的 `nobody cared`。brcmfmac 仍保留 D2H 轮询，吞吐仍波动；多核恢复前仍需检查 IRQ、网络和时间行为。
- **WiFi 影响开核**：如果 8 核下风暴没被及时掐死，中断会持续抢占所有核，看起来像"8 核比单核还卡"，很容易误判成 SMP 有问题。
- `brcmf_pcie_poll_work`（50 ms 轮询 D2H doorbell）是为了绕过"启动风暴把 D2H 环拖死"的问题；多核下它的时序假设需要重新验证。

**判定方法**：开机后看 `/proc/interrupts` 里 41 号是否仍在 100000 处停住（说明 spurious 机制照常生效）、`brcmf_pcie_intr` 是否出现异常增长；然后 `iw dev wlan0 link` + 连续 ping 网关 100 包看丢包率。

### L5 时钟与电源域

`clk_ignore_unused` / `pd_ignore_unused` 见 L2。另外 A53 簇的 CMU/PMU 节点是否在 DTS 里完整（`exynos7.dtsi` 只描述 A57 簇，A53 簇是板级补的 CPU 节点，**对应的 clock/power-domain 引用可能没补**）——这是开核失败的常见原因：CPU 节点有了，但它依赖的 `clocks`/`power-domains` 没接。

**开机前检查项**：对比 `ref/downstream/`（原厂 codegen DTS）里 A53 簇的 CMU 节点与电源域写法，确认主线 DTS 没有漏。

---

## 3. r57 时的实验阶梯（历史，按最新评估推进）

| 级 | 镜像 | 改动 | 通过标准 | 失败对策 |
|---|---|---|---|---|
| S0 | 独立 TMU 候选 | 启用 thermal/TMU，只做无 critical-trip 的只读 zone；保持单核，不启用 `HOTPLUG_CPU` | 读数连续、合理、随受控负载可重复变化；无自动关机路径 | 退回 r57，分析读数/驱动；不以错误温度值作保护 |
| S1 | 独立 CPU-hotplug 候选 | 启用 `HOTPLUG_CPU`，保持 `maxcpus=1`，仅上线 cpu5（A53） | r66 已完成四次 2–3 秒无负载切换；更长运行及温控/供电门槛尚未完成 | 当前保持 CPU0 单核启动，继续 idle 观察 |
| S2 | 同一策略，单独扩展 | S1 的长时与温控/供电门槛满足后，才考虑 cpu6（A53） | 检查时间、RCU、IRQ/Wi-Fi、UFS 和服务 | 回到 CPU0 单核 |
| S3 | 同一策略，单独扩展 | S2 通过后才考虑 cpu7（A53） | A57 cpu1–cpu4 始终 offline；持续负载另设门槛 | 回到此前已验证的 CPU 集合 |
| S4 | 独立调度实验 | 以上阶段稳定后才单独检查 `nohz` 变化 | 无 stall、功耗/温度可接受 | 恢复现有 `nohz=off` |

TMU 候选需先解决主线驱动强制 critical trip 的问题；删掉 DTS 中的 critical trip 会令当前驱动 probe 失败。具体实现约束和测量方法见 [最新评估](thermal-smp-plan-2026-12-15.md)。每个候选只改一个变量。

---

## 4. 回退边界

副核实验可能导致 Linux 不启动或网络不可达。当前已验证 Linux → Fastboot → Linux 往返；r64 是已测试的 Wi-Fi/单核回退镜像，只写授权的 `sda26`。

物理按键进 Fastboot 的恢复路径仍需独立确认。`sda27` 和 `sda3` 不在既有写入授权中，本计划不使用 recovery 或修改 misc。不要把旧版本的 recovery/BCB 建议当作授权。

副核 bring-up 若发生硬挂死，保存可取得的 ramoops，并先分析；不要在原因未知时重复相同实验。

---

## 5. 当前状态

当前 r66 沿用已通过物理冷启动的生命周期路径；CNTPCT clocksource 下 cpu5 四次
无负载短启停通过，当前仍以 maxcpus=1 启动。TMU gate 关闭且没有热保护；Wi-Fi
host IRQ 已持续计数，D2H 轮询仍在。长时间 SMP、CPU 负载、温度精度、在线 A53
功耗和长时温升待测。

设备现状和下一步记录见 [最新交接](HANDOFF-2026-12-15.md)。

---

## 6. 开核原则

不移除 `maxcpus=1` 来选核，因为逻辑 CPU 编号混有 A57。r66 的 cpu5 空载短测已通过，但这不足以支持持续 SMP 或负载测试；先积累更长 idle 运行证据，并解决 TMU 与供电验证，再分阶段考虑 cpu6、cpu7。保留已验证回退镜像；持续负载还需可信温度、供电电流和温升数据，CPUFreq 与功耗估算也需单独验证。

---

## 7. 构建和配置记录（包含 r64/r65 配置差异）

问题：修 WiFi 和开八核，各自要不要刷 boot.img？如果不用刷，就能放开手折腾。

查 `out/host-build/config` 得到三个决定性事实：

- `# CONFIG_MODULES is not set` —— **内核没有模块机制**，所有驱动都是编进去的。没有"换个 .ko"这种便宜路，任何内核侧改动都必须重编 + 刷 boot.img。
- r64 的基线配置未启用 HOTPLUG_CPU，因此当时没有在线核控制文件。r65 已启用该配置；r66 的 cpu5 空载短启停通过，但长时与负载稳定性未验。
- `# CONFIG_KEXEC is not set` —— **不能 kexec 引导新内核**。这意味着每试一个内核都要覆盖 sda26 里的 boot.img。
- 另：`CONFIG_CMDLINE=""`、`CONFIG_CMDLINE_FROM_BOOTLOADER` 未设，观测到的长 cmdline（含 `maxcpus=1`）来自 boot.img 内建 DTB 的 `/chosen/bootargs` —— 改 cmdline 等于改镜像，也要刷。

### 当前结论

r66 已启用 CONFIG_HOTPLUG_CPU=y，CONFIG_KEXEC 仍关闭；驱动以 built-in 方式编译。CNTPCT clocksource 下 cpu5 四次无负载短启停通过，但尚未长测。当前保持 maxcpus=1；在线 CPU5 的 smoke test 已完成，后续增加 CPU 或负载前先满足更长时间稳定性及温控/供电门槛。cpu1–cpu4 是 A57，不用于当前阶段。



### Wi-Fi 当前状态

按修复位置分三类，只有第三类要刷：

- `/lib/firmware/brcm/*`（固件与 NVRAM）在 rootfs `sda44` 上 —— 换文件即可，**不刷**。
- `iw dev wlan0 set power_save off`、NetworkManager 配置、systemd 服务 —— 纯用户态，**不刷**。
- 驱动源码补丁（IRQ 41 的 spurious 计数、INTx 标志、PCIe 电源管理和 r64 host INTx pulse 确认）—— 编进内核，**要刷**。

轮询生命周期修复在 r57，host INTx pulse 确认在 r64；周期扫描保活仍启用，稳定性和是否能移除保活继续作为独立实验，见 TD-39。

---

## 8. 只开 4 个 A53 的可行性（2026-12-15 实测调研）

目标：4×Cortex-A53 常开，4×Cortex-A57 完全不上电。

### 8.1 先纠正一个致命误解：逻辑编号不等于簇顺序

设备上直接读每个逻辑核的 `of_node/reg`（MPIDR）得到真实映射：

| 逻辑核 | MPIDR | 簇 | 核心 |
|---|---|---|---|
| cpu0 | 0x100 | 1 | **A53 #0** |
| cpu1 | 0x0 | 0 | A57 #0 |
| cpu2 | 0x1 | 0 | A57 #1 |
| cpu3 | 0x2 | 0 | A57 #2 |
| cpu4 | 0x3 | 0 | A57 #3 |
| cpu5 | 0x101 | 1 | **A53 #1** |
| cpu6 | 0x102 | 1 | **A53 #2** |
| cpu7 | 0x103 | 1 | **A53 #3** |

所以：**4 个能效核是 cpu0、cpu5、cpu6、cpu7，不是 cpu0–cpu3。**

原因：arm64 把"启动核"强制放在 logical 0，而这次启动核恰好是 A53（MPIDR 0x100），于是编号被打乱了。DT 里节点是按 unit address 字符串排序的（`cpu@0, cpu@1, cpu@100, ...`），本来 A57 在前，但运行核的强制归零把顺序整个错开。

**直接后果：`maxcpus=4` 会拉起 cpu0–cpu3 = 1 个 A53 + 3 个 A57，跟目标正好相反。** `maxcpus=2` 也一样（A53+A57）。用 `maxcpus` 选簇这条路是死的。

### 8.2 当前热插拔状态

r66 已启用 CONFIG_HOTPLUG_CPU=y。CNTPCT clocksource 下 cpu5 短时启停通过，但长时 SMP、额外 CPU 和负载能力仍未验证。

maxcpus=1 保证冷启动只启用 CPU0；r66 已完成 cpu5 空载 smoke test，但不代表长时稳定。继续保持 CPU6/7 和 A57（cpu1–4）offline；长时间 idle 稳定性与 TMU/供电门槛满足后，再设计下一阶段。

### 8.3 尚未验证的风险

- **每核计时**：上线新核后需验证单调时间、clocksource 和 RCU；不能只凭旧的 CNTVOFF 假设判断当前状态。
- **温控**：TMU 仍未启用；可信只读温度尚未建立前，不做多核持续负载。
- **无 cpufreq**：4 个核都跑在固件留下的固定频率，没有调频，也就没有"降频保命"
- **IRQ 41 与轮询**：r57 曾记录 nobody cared 并禁用该 IRQ；r64 host handler 已使 IRQ 41 在传输时持续计数，但 brcmfmac 仍使用 D2H 轮询，双向吞吐约 3 MiB/s 且波动。cpu5 试验期间没有做吞吐测试。

### 8.4 落地步骤

1. r57 物理冷启动已通过；r64/r65 的 PCIe host IRQ 修复已验证启动、计数和双向传输。
2. r66 的 CNTPCT clocksource + virtual PPI 已通过单核运行和 cpu5 四次无负载短启停；继续观察 idle 稳定性，不能据此推断长期 SMP。
3. 另行修复/验证 TMU 只读路径并确认供电余量；可信温度与受控停止方案建立前不做持续 CPU 负载。
4. 满足稳定性和温控门槛后，再按 [最新评估](thermal-smp-plan-2026-12-15.md) 分阶段设计 cpu5、cpu6/7 验证。
5. 全程保持 cpu1–cpu4（A57）offline，并为每阶段保留已验证 r57 回退路径。

**备选方案（不推荐）**：直接从 DT 里删掉 A57 的四个节点，内核就只认 4 个 A53。这样连热插拔都不用，但失去了回头开 A57 的可能，而且改 DT 同样要刷机——灵活性还不如补一个 config 开关。
