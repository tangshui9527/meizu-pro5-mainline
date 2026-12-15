# SMP / Wi-Fi / 定时器 / 温控耦合记录

> **状态：历史分析，操作步骤已由 2026-12-15 的真机证据修订。** 本文前半部分记录 r57 之前的假设和配置快照；不要按旧 S0–S4 阶梯或旧的合并刷机建议操作。当前单变量验证顺序、TMU 驱动限制和测得的 CPU 映射见 [最新 TMU/SMP 评估](thermal-smp-plan-2026-12-15.md)。

当前顺序是：先完成 r57 物理冷启动验收；再单独验证只读 TMU；然后启用 `HOTPLUG_CPU`、保持 `maxcpus=1`，运行时只上线 A53 的 cpu5。确认稳定后再分别试 cpu6、cpu7。A57 的 cpu1–cpu4 保持 offline。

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
                    │  L1  每核计数器一致性         │  ★ 最大未知量，无补丁可救
                    │      CNTVOFF / arch timer    │
                    └──────────────┬──────────────┘
                                   │ 不一致 → 时间跳、RCU 停 = 假死
                    ┌──────────────▼──────────────┐
                    │  L2  PSCI 副核拉起           │  已确认 v0.1 可用
                    └──────────────┬──────────────┘
                                   │
        ┌──────────────────────────┼──────────────────────────┐
        │                          │                          │
┌───────▼────────┐      ┌──────────▼──────────┐    ┌──────────▼─────────┐
│ L3 调度/tick   │      │ L4 中断风暴与 WiFi   │    │ L5 时钟与电源域     │
│ nohz=off(TD-07)│      │ IRQ41 / INTx / 轮询  │    │ clk/pd_ignore_unused│
└────────────────┘      └─────────────────────┘    └────────────────────┘
```

### L0 温控（前置，不能跳）

TMU 关闭（TD-10）意味着**没有任何温度保护**：过热不会降频、不会关机，只会烧。单核跑 apt 已经能把 CPU 打满，8 核并行编译时热量是另一个量级。而且这台机器是免电池直流供电，没有电池温度这条间接线索。

**动作**：先用一张"仍单核 + 打开 TMU"的镜像确认读数合理（能读出 30–60 °C 区间、随负载上升），再谈开核。读数异常（比如恒定 0 或 200 °C）就退回关闭状态，改从外部手段（手摸/红外）评估。

### L1 每核计数器一致性（历史假设，须按当前内核重新核验）

以下是早期对每核计时器的风险推演，不能当作 r57 当前 clocksource 或副核计时器状态的实测结论。开核前应记录当前 clocksource、每核计时行为和 RCU 状态。

- 当前 clocksource 只有一个：`arch_sys_counter`，即各核自己的**虚拟计数器 CNTVCT**。
- 虚拟计数器 = 物理计数器 − `CNTVOFF`。`CNTVOFF` 是每核独立的寄存器，由 EL2/EL3 固件在拉起每个核时设置。
- 三星固件把内核丢在 EL1 进入，`CNTKCTL_EL1.EL1PCTEN` 从未被设置 → **EL1 读物理计数器返回 0**（这就是 TD-29 绕开 MCT 路线的原因）。
- 于是我们**没法**用"改读物理计数器"的补丁（TD-02）来绕开 CNTVOFF 不一致的问题——那条路被固件焊死了。

**后果推演**：如果固件给 8 个核设的 CNTVOFF 不一致，每个核看到的时间就不同 → 调度器时间戳乱跳、RCU grace period 永远算不完、watchdog 误报 → 表现为"起来几秒就假死"。这正是 Galaxy S6 主线项目踩过的坑（`ref/community-s6/`：时间戳乱跳、RCU 全停），也是他们为什么留着 `nohz=off`。

**判定方法（实验时必做）**：
1. 起来后立刻看 `dmesg | grep -i "rcu\|clocksource\|stall"`；
2. 比较各核时间一致性：连续读 `/proc/uptime` 与 `cat /sys/devices/system/clocksource/clocksource0/current_clocksource` 无异常抖动；
3. 跑 60 秒 `stress-ng --cpu 8`（或 8 个 `yes > /dev/null`）观察是否出现 RCU stall；
4. 若乱跳 → 尝试 `clocksource=mct` 之类回退（TD-29 的 MCT 路线），或接受单核。

### L2 PSCI 副核拉起

好消息：`psci: Using PSCI v0.1 Function IDs from DT` —— 固件提供了 PSCI 接口，`CPU_ON` 大概率能用。注意 v0.1 的局限：没有 `CPU_SUSPEND` 语义，cpuidle 基本别想，`arm,psci-0.2`/`1.0` 才有的特性都没有。

风险点：副核上电需要对应的**电源域与时钟**就绪。我们现在带着 `pd_ignore_unused`（TD-06）和 `clk_ignore_unused`（TD-05）——这两个参数的作用是"别在 late_init 关掉看起来没人用的时钟/电源域"，恰好可能掩盖"副核所需资源被误关"的问题，也可能反而帮了忙。**开核时先原样保留这两个参数**，等 8 核稳定后再逐个摘。

### L3 调度与 tick

`nohz=off`（TD-07）是 S6 项目为 8 核 SMP 加的经验值。我们已经在用，开核时**先别动**。等 8 核稳定跑通，再单独做"开 nohz"的实验——那是另一张门票。

### L4 中断风暴与 WiFi（最容易被误会成"WiFi 坏了"）

这一层和开核是**双向**影响：

- **开核影响 WiFi**：BCM43455 在启动阶段会无 flag 强拉 INTx（`pci=nomsi`，只有共享的 legacy 中断线）。单核时，内核的 spurious 计数器在 10 万次后把 IRQ 41 自动禁用，风暴就此被掐死——这是目前最稳的配置。**8 核会让 threaded handler 并行跑在多个 CPU 上**，风暴的吞吐和排队行为都变，spurious 计数到达上限的时间点、以及到达之前的 CPU 饥饿程度都会变。
- **WiFi 影响开核**：如果 8 核下风暴没被及时掐死，中断会持续抢占所有核，看起来像"8 核比单核还卡"，很容易误判成 SMP 有问题。
- `brcmf_pcie_poll_work`（50 ms 轮询 D2H doorbell）是为了绕过"启动风暴把 D2H 环拖死"的问题；多核下它的时序假设需要重新验证。

**判定方法**：开机后看 `/proc/interrupts` 里 41 号是否仍在 100000 处停住（说明 spurious 机制照常生效）、`brcmf_pcie_intr` 是否出现异常增长；然后 `iw dev wlan0 link` + 连续 ping 网关 100 包看丢包率。

### L5 时钟与电源域

`clk_ignore_unused` / `pd_ignore_unused` 见 L2。另外 A53 簇的 CMU/PMU 节点是否在 DTS 里完整（`exynos7.dtsi` 只描述 A57 簇，A53 簇是板级补的 CPU 节点，**对应的 clock/power-domain 引用可能没补**）——这是开核失败的常见原因：CPU 节点有了，但它依赖的 `clocks`/`power-domains` 没接。

**开机前检查项**：对比 `ref/downstream/`（原厂 codegen DTS）里 A53 簇的 CMU 节点与电源域写法，确认主线 DTS 没有漏。

---

## 3. 当前实验阶梯

| 级 | 镜像 | 改动 | 通过标准 | 失败对策 |
|---|---|---|---|---|
| S0 | 独立 TMU 候选 | 启用 thermal/TMU，只做无 critical-trip 的只读 zone；保持单核，不启用 `HOTPLUG_CPU` | 读数连续、合理、随受控负载可重复变化；无自动关机路径 | 退回 r57，分析读数/驱动；不以错误温度值作保护 |
| S1 | 独立 CPU-hotplug 候选 | 启用 `HOTPLUG_CPU`，保持 `maxcpus=1`，仅上线 cpu5（A53） | 先观察温度、IRQ/Wi-Fi、RCU、时钟、UFS 和服务；再进行 24 小时观察 | 下线 cpu5；若系统失联则 Fastboot 回退到已知 r57 |
| S2 | 同一策略，单独扩展 | 在 S1 通过后只上线 cpu6（A53） | 同上，先短测再长测 | 退回此前通过的 CPU 集合 |
| S3 | 同一策略，单独扩展 | 在 S2 通过后只上线 cpu7（A53） | 同上；A57 cpu1–cpu4 始终 offline | 退回此前通过的 CPU 集合 |
| S4 | 独立调度实验 | 以上阶段稳定后才单独检查 `nohz` 变化 | 无 stall、功耗/温度可接受 | 恢复现有 `nohz=off` |

TMU 候选需先解决主线驱动强制 critical trip 的问题；删掉 DTS 中的 critical trip 会令当前驱动 probe 失败。具体实现约束和测量方法见 [最新评估](thermal-smp-plan-2026-12-15.md)。每个候选只改一个变量。

---

## 4. 回退边界

副核实验可能导致 Linux 不启动或网络不可达。当前已验证 Linux → Fastboot → Linux 往返，回退应使用已知 r57 镜像，只写授权的 `sda26`。

物理按键进 Fastboot 的恢复路径仍需独立确认。`sda27` 和 `sda3` 不在既有写入授权中，本计划不使用 recovery 或修改 misc。不要把旧版本的 recovery/BCB 建议当作授权。

副核 bring-up 若发生硬挂死，保存可取得的 ramoops，并先分析；不要在原因未知时重复相同实验。

---

## 5. 当前状态

截至 r57，普通重启和 Linux/Fastboot 往返已通过，Wi-Fi 驱动修复已通过约 41 分钟健康采样；物理冷启动仍待验收。TMU、`HOTPLUG_CPU` 和额外 CPU 均未启用。温度传感器、在线 A53 功耗和长时温升仍需测量。

设备现状和下一步记录见 [最新交接](HANDOFF-2026-12-15.md)。

---

## 6. 开核原则

不移除 `maxcpus=1` 来选核，因为逻辑 CPU 编号混有 A57。先证实温度监测有效，再用 `HOTPLUG_CPU` 显式上线 cpu5、cpu6、cpu7；每步单独观察并保留已验证的回退镜像。CPUFreq 与功耗估算也需单独验证。

---

## 7. 构建和配置记录

问题：修 WiFi 和开八核，各自要不要刷 boot.img？如果不用刷，就能放开手折腾。

查 `out/host-build/config` 得到三个决定性事实：

- `# CONFIG_MODULES is not set` —— **内核没有模块机制**，所有驱动都是编进去的。没有"换个 .ko"这种便宜路，任何内核侧改动都必须重编 + 刷 boot.img。
- `# CONFIG_HOTPLUG_CPU is not set` —— **CPU 热插拔没编**。`maxcpus=1` 限制了启动时拉起几颗核，正常该用 `echo 1 > /sys/devices/system/cpu/cpuN/online` 补上，但没有 HOTPLUG_CPU 就没有这个文件。**所以开核至少要刷一次**，没有纯运行时的做法。
- `# CONFIG_KEXEC is not set` —— **不能 kexec 引导新内核**。这意味着每试一个内核都要覆盖 sda26 里的 boot.img。
- 另：`CONFIG_CMDLINE=""`、`CONFIG_CMDLINE_FROM_BOOTLOADER` 未设，观测到的长 cmdline（含 `maxcpus=1`）来自 boot.img 内建 DTB 的 `/chosen/bootargs` —— 改 cmdline 等于改镜像，也要刷。

### 当前结论

当前 `CONFIG_HOTPLUG_CPU` 与 `CONFIG_KEXEC` 均未启用，驱动以 built-in 方式编译。启用 CPU 热插拔需要单独构建并刷入一个候选；DTB、thermal、hotplug 不合并试验。`KEXEC` 暂不纳入温度或开核候选。

启用后第一颗额外 A53 应为 cpu5：`echo 1 > /sys/devices/system/cpu/cpu5/online`。cpu1–cpu4 是 A57，不用于本阶段。

### Wi-Fi 当前状态

按修复位置分三类，只有第三类要刷：

- `/lib/firmware/brcm/*`（固件与 NVRAM）在 rootfs `sda44` 上 —— 换文件即可，**不刷**。
- `iw dev wlan0 set power_save off`、NetworkManager 配置、systemd 服务 —— 纯用户态，**不刷**。
- 驱动源码补丁（IRQ 41 的 spurious 计数、INTx 标志、PCIe 电源管理）—— 编进内核，**要刷**。

驱动修复已在 r57 中，周期扫描保活仍启用；稳定性和是否能移除保活继续作为独立实验，见 TD-39。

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

### 8.2 能走的路只有一条：补 HOTPLUG_CPU

- `# CONFIG_HOTPLUG_CPU is not set` —— 所以 `/sys/devices/system/cpu/cpuN/online` 这个文件根本不存在（cpu1/5/6/7 全查过，均无）
- 没有热插拔，就没有任何运行时的选核手段
- 补上之后：`echo 1 > /sys/devices/system/cpu/cpu5/online`，依次 5、6、7，**A57 的 cpu1–cpu4 一次都不碰**

这条路还有个额外好处：**A57 簇的 PSCI 上电路径永远不会被触发**。真正有风险的"拉起另一个簇"的动作根本不用做，只在自己这一簇里加点。

### 8.3 尚未验证的风险

- **每核计时**：上线新核后需验证单调时间、clocksource 和 RCU；不能只凭旧的 CNTVOFF 假设判断当前状态。
- **温控**：TMU 仍未启用；可信只读温度尚未建立前，不做多核持续负载。
- **无 cpufreq**：4 个核都跑在固件留下的固定频率，没有调频，也就没有"降频保命"
- **IRQ 41 与轮询**：r57 启动时记录 `nobody cared` 并禁用该 IRQ；Wi-Fi 当前由驱动轮询维持。多核后的中断和网络表现未知。

### 8.4 落地步骤

1. 完成当前 r57 物理冷启动验收。
2. 按 [最新评估](thermal-smp-plan-2026-12-15.md) 单独验证只读 TMU。
3. 另建只增加 `HOTPLUG_CPU` 的候选，保持 `maxcpus=1`。
4. 温度验证通过后只上线 cpu5；阶段通过后再分别试 cpu6、cpu7。
5. 全程保持 cpu1–cpu4（A57）offline，并为每阶段保留已验证 r57 回退路径。

**备选方案（不推荐）**：直接从 DT 里删掉 A57 的四个节点，内核就只认 4 个 A53。这样连热插拔都不用，但失去了回头开 A57 的可能，而且改 DT 同样要刷机——灵活性还不如补一个 config 开关。
