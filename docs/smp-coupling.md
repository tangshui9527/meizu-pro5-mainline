# 八核 × WiFi × 定时器 × 温控：耦合关系与开核实验计划

本文回答一个具体问题：**把这台 Pro 5 从 1 核开到 8 核，会牵动哪些东西，按什么顺序动才不至于白折腾或变砖。**

结论先放前面：开核在硬件和固件层面**有戏**（PSCI v0.1 已在设备树上被内核识别），但真正的拦路虎不是"能不能拉起副核"，而是**每核虚拟计数器是否一致**——这条链路我们没有修复手段，只能实测；而它一旦不对，表现就是时间乱跳、RCU 停摆，整个系统假死。所以开核必须当成一次独立实验，且要先补温控这条命。

---

## 1. 现状事实（2026-12-14 实测）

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

设备树侧：`exynos7.dtsi` 描述 A57 簇 4 核，板级 DTS 追加 A53 簇 4 核（`cpu@100`–`cpu@103`，`arm,cortex-a53`），**8 个节点全是 `enable-method = "psci"`**。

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

### L1 每核计数器一致性（真正的未知量，★）

这是整件事的核心风险，也是"8 核与 WiFi 错综复杂"里最容易被忽略的一环。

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

## 3. 实验阶梯（每级独立镜像、独立回滚）

| 级 | 镜像 | 改动 | 通过标准 | 失败对策 |
|---|---|---|---|---|
| S0 | `pro5-tmu-r54.img` | 仅打开 TMU（仍 `maxcpus=1`） | 温度读数落在 20–70 °C 且随负载上升 | 关回 TMU，改外部测温 |
| S1 | `pro5-smp-r55.img` | 去掉 `maxcpus=1`，其余不动 | `nproc`=8、无 RCU stall、60 秒满载稳定 | 回滚单核；记录 dmesg 定位 |
| S2 | `pro5-smp-wifi-r56.img` | S1 + 观察 WiFi（不改代码） | IRQ41 仍被掐死、ping 0% 丢包、`iw link` 稳定 10 分钟 | 回滚 S1；按 L4 分析中断行为 |
| S3 | 可选 | 8 核下开 `nohz`（TD-07 还清） | 无 stall、功耗/温度可接受 | 保持 `nohz=off` |
| S4 | 可选 | 逐个摘 `clk_ignore_unused` / `pd_ignore_unused` | 不挂死 | 恢复参数 |

顺序不能乱：**S0 必须最先**（没有温控的开核等于蒙眼跑）；S1 与 S2 要分开，否则分不清"8 核本身有问题"还是"8 核把 WiFi 搞坏了"。

---

## 4. 最坏情况与兜底

S1 最坏的表现是**内核在 init 之前挂死**（副核拉起时总线挂起）——那时没有 USB、没有 telnet、没有 WiFi，设备"看起来死了"。兜底三条，动手前先确认可用：

1. **按键进 fastboot**（音量下 + 电源；组合以 `docs/boot-mode.md` 为准），`fastboot flash boot` 刷回 r53 镜像。TD-16 已验证过软件往返，按键路径是物理保险。
2. **BCB 走 recovery 分区**：misc 写入 `boot-recovery` → u-boot 引导救援镜像（原始 misc 备份 `/r3-misc-backup.img`）。注意：这条需要能进系统写 misc，挂死时用不上，属于"半砖"场景的兜底。
3. **ramoops**：固定 `0x60000000`，1 MiB。死前内核日志在下次启动后可从 `/sys/fs/pstore` 取回——这是唯一能告诉我们"死在副核拉起的哪一步"的证据。

**做 S1 之前**：确认 r53 的镜像在手边（能一键刷回）、USB 线在手边、音量键好使。

---

## 5. 为什么这件事现在不做

1. **D1（console 死锁）没修**：任何一次重启都要靠 `sysrq` 硬复位。在"重启不可靠"的状态下做开核实验，失败后连干净重启都做不到，排查会被污染。
2. **D2/D3（逃生舱与 helper）没修**：留在 initramfs 的手段目前是假的，实验失败后少一条退路。
3. 温控（S0）还没验证，8 核满载的热量未知。

所以正确顺序是：**r53 修完 4 个硬伤 → S0 验温控 → S1 开核**。跳步的代价是"分不清是谁的锅"。

---

## 6. 一句话备忘

开核不是"删掉 `maxcpus=1`"这么简单，它同时押上**定时器一致性**（无解，只能实测）、**温控**（当前为零）、**WiFi 中断风暴**（当前靠单核被动掐死）三样东西。先补刹车（TMU），再换引擎（SMP），最后才谈省油（nohz）——顺序错了，车会飞出去。

---

## 7. 刷机次数账本（2026-12-14 核查内核配置后新增）

问题：修 WiFi 和开八核，各自要不要刷 boot.img？如果不用刷，就能放开手折腾。

查 `out/host-build/config` 得到三个决定性事实：

- `# CONFIG_MODULES is not set` —— **内核没有模块机制**，所有驱动都是编进去的。没有"换个 .ko"这种便宜路，任何内核侧改动都必须重编 + 刷 boot.img。
- `# CONFIG_HOTPLUG_CPU is not set` —— **CPU 热插拔没编**。`maxcpus=1` 限制了启动时拉起几颗核，正常该用 `echo 1 > /sys/devices/system/cpu/cpuN/online` 补上，但没有 HOTPLUG_CPU 就没有这个文件。**所以开核至少要刷一次**，没有纯运行时的做法。
- `# CONFIG_KEXEC is not set` —— **不能 kexec 引导新内核**。这意味着每试一个内核都要覆盖 sda26 里的 boot.img。
- 另：`CONFIG_CMDLINE=""`、`CONFIG_CMDLINE_FROM_BOOTLOADER` 未设，观测到的长 cmdline（含 `maxcpus=1`）来自 boot.img 内建 DTB 的 `/chosen/bootargs` —— 改 cmdline 等于改镜像，也要刷。

### 结论：一次刷机，换永久免刷

**把三件事塞进同一次构建（r53）：**

1. `CONFIG_HOTPLUG_CPU=y` —— 之后所有开核实验变成运行时操作：`echo 1 > /sys/devices/system/cpu/cpu1/online`。崩了就断电重启，`maxcpus=1` 自动把系统带回单核，**镜像不用动，实验零成本**。
2. `CONFIG_KEXEC=y` —— 之后所有内核实验都可以"内存里试"，坏了断电回到闪存里的老内核，**boot.img 不用再刷**。这是单笔收益最高的一个开关。
3. D1 的 cmdline 修正（`console=tty0` 等）反正要改镜像，顺手一起。

刷完这一次，S0–S4 整个开核阶梯都变成"敲一行 echo"的成本；将来换内核也可以走 kexec。**这是唯一值得的一次刷机。**

### WiFi 则大概率不用刷

按修复位置分三类，只有第三类要刷：

- `/lib/firmware/brcm/*`（固件与 NVRAM）在 rootfs `sda44` 上 —— 换文件即可，**不刷**。
- `iw dev wlan0 set power_save off`、NetworkManager 配置、systemd 服务 —— 纯用户态，**不刷**。
- 驱动源码补丁（IRQ 41 的 spurious 计数、INTx 标志、PCIe 电源管理）—— 编进内核，**要刷**。

D9（空闲掉链）到底属于哪一类，现在还没定论，但**判定过程本身零成本**：读 dmesg、看 `power_save` 现状、关掉省电跑一晚观察。先诊断，再决定要不要动用"最后一次刷机额度"。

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

### 8.3 保留的风险（没变）

- **CNTVOFF 一致性**：新上线的核若与 cpu0 的虚拟计数器偏移不一致，表现是时间乱跳 + RCU 停摆。这是唯一无法用补丁兜底的未知量，只能实测（见 §L1）
- **温控为零**：TMU 没编，4 核满载时没有任何温度读数。A53 比 A57 凉，但不等于安全
- **无 cpufreq**：4 个核都跑在固件留下的固定频率，没有调频，也就没有"降频保命"
- **IRQ 41 的 spurious 计数**：单核时靠"只有一个核处理中断"被动压住了风暴，多核之后行为未知，可能变好也可能变坏

### 8.4 落地步骤

1. r53 那次构建里加 `CONFIG_HOTPLUG_CPU=y`（和 `CONFIG_KEXEC`、D1 的 cmdline 一起，一次刷机）
2. 保持 `maxcpus=1` 不动——它是安全网：任何一次崩机，断电重启自动回到单核
3. 运行时逐级：cpu5 → 观察 → cpu6 → 观察 → cpu7。每加一个核看 `dmesg` 有没有 RCU stall、`date` 有没有跳变
4. 全程不碰 cpu1–cpu4

**备选方案（不推荐）**：直接从 DT 里删掉 A57 的四个节点，内核就只认 4 个 A53。这样连热插拔都不用，但失去了回头开 A57 的可能，而且改 DT 同样要刷机——灵活性还不如补一个 config 开关。
