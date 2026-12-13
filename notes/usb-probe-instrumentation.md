# USB 探测路径插桩（第八轮）

来源：`patches/0006-usb-pro5-instrument-the-dwc3-and-phy-probe-path.patch`（37 条
`pr_info("PRO5DBG: …")`）。第七轮死在 `dwc3_driver_init`，日志停在
`exynos-dwc3 soc@0:usb@15400000`（vdd33 dummy regulator 之后）。这些标记把
探针路径切成逐段可判的步骤；诊断完成后整条 0006 删除。

镜像：`out/pro5-7.3.8-test.hostclang.img`，源码标识 `1183a06`，
SHA-256 `e3a2874dcdd006ae31f42cf073e5648dd8f18f5f3aec5cc63f450477b4849fd6`。

## 标记顺序（正常启动应依次出现）

dwc3-exynos 胶水层（`drivers/usb/dwc3/dwc3-exynos.c`）：

1. `dwc3-exynos probe enter, N clocks`
2. `dwc3-exynos clocks resolved`
3. `dwc3-exynos clocks enabled`
4. `dwc3-exynos vdd33 on`
5. `dwc3-exynos vdd10 on, populating core`

DWC3 核心探测（`drivers/usb/dwc3/core.c`）：

6. `dwc3 regs mapped at …`（devm_ioremap_resource 之后）
7. `dwc3 core clocks enabled`
8. `reading GHWPARAMS0 (first core register access)` — 第一条真正读控制器寄存器的语句
9. `hwparams0=…`
10. `dwc3_probe reached core init stage`
11. `dwc3_core_init enter`
12. `phy_setup enter ss_ports=… hs_ports=…` — 开始写 GUSB3PIPECTL/GUSB2PHYCFG
13. `phy_setup SS done`
14. `phy_setup HS done`
15. `dwc3_phy_setup done`
16. `dwc3_phy_init next (PHY registers from here)`
17. `dwc3_phy_init done`
18. `dwc3_core_soft_reset next`
19. `soft_reset writing DCTL=…`
20. `soft_reset DCTL written, polling CSRST`
21. `soft_reset completed` / `soft_reset timed out, DCTL=…`

PHY 驱动（`drivers/phy/samsung/phy-exynos5-usbdrd.c`，exynos5 变体）：

22. `phy_init enter`
23. `phy_init clks enabled, touching registers`
24. `phy_init PHYREG0/RESUME written`
25. `phy_init LINKSYSTEM written`
26. `phy_init reading PHYPARAM0`
27. `phy_init PHYPARAM0 written`
28. `phy_init base registers written, calling cfg`
29. `utmi_init enter` 或 `pipe3_init enter`
30. `phy_init cfg returned`
31. `phy_init enabling refclk/PLL (PHYCLKRST)`
32. `phy_init PHYCLKRST written, settling`

## 判读规则

最后一条标记就是挂点，按所在段落区分：

- 停在 1–5：exynos 胶水层，时钟/稳压器路径。3 之前 = 时钟使能；4 之前 =
  vdd33 使能；5 之前 = vdd10。稳压器都是 dummy，这里挂住说明问题不在稳压器本身。
- 停在 6–9：控制器寄存器访问（AXI 从口没时钟/没解复位）。
- 停在 10–17：`dwc3_core_init` 前半段，寄存器写但 PHY 还没初始化。
- 停在 19–21：core soft reset 轮询不进位（PHY 没出时钟或 DCTL 写不进去）。
- 停在 22–32：PHY 真实硬件初始化，看具体是哪个寄存器写。

只打印、不改任何行为，所以镜像与第七轮的内核行为一致；差异只在日志密度。

## 第八轮实测结果（2026-12-13，源码标识 `1183a06`）

镜像 `out/pro5-7.3.8-test.hostclang.img`（SHA-256 `e3a2874d…b4849fd6`）刷入后
USB 仍无枚举，看门狗复位循环，取回 ramoops（`out/pro5-ramoops-raw-8.bin`），
console 区解析出 **27 条**标记，最后一条：

```
PRO5DBG: phy_init PHYCLKRST written, settling
```

即停在 32（第 32 条）之后。按上表逐条核对：1–31 全部出现，
`utmi_init enter` 有、`pipe3_init enter` 无——先走 usb2 实例，卡在它里面。

关键事实：

- `dwc3 regs mapped at 15400000 size 3f00`、`hwparams0=4020400a`：控制器是
  DWC3 DRD（USB3.0 能力），AXI 从口通。
- PHY 寄存器读写全部成功（PHYREG0/PHPARAM0/LINKSYSTEM 皆是先读后写），
  说明 PHY 的 APB 时钟与总线通路正常，不是"寄存器访问不了"。
- 32 与 17 之间只有四步：`fsleep(10)` → 清 PORTRESET 的第二次写 →
  `clk_bulk_disable_unprepare` → 返回。
  - `fsleep(10)` 走 `udelay`：arm64 未定义 `ARCH_HAS_READ_CURRENT_TIMER`，
    `__delay` 用 `loops_per_jiffy` 忙等，与已废的架构计数器无关；且
    `calibrate_delay()` 在引导早期已经跑通，故延时可用。**排除延时挂死。**
  - 因此挂点是**第二次写 PHYCLKRST（清 PORTRESET）**：PLL 使能后 PHY 的
    从口不再应答。
- 合理解释：PHY 模拟部分仍被 PMU 隔离（`0x105c0704` bit0），PLL 起不来，
  后续寄存器访问被硬件扣住。主线驱动只在 `phy_power_on` 里解除隔离
  （`exynos5_usbdrd_phy_isol(inst, false)`），`phy_init` 里不解除——它假设
  引导器已经把 PHY 放出来了（S6 的 uniLoader 正是这么做的）。Pro 5 的
  引导器不放，于是 init 阶段写 PLL 就撞墙。

## 第九轮实测结果（2026-12-13，源码标识 `f1b1799`）

镜像 `out/pro5-7.3.8-test.hostclang.img`（SHA-256 `c3508941…992a5f0e`）刷入后
45 秒无 USB 枚举，挂点与第八轮相同（最后一条仍是 `PHYCLKRST written, settling`）。
ramoops 见 `out/pro5-ramoops-raw-9.bin`。

新增的两条信息：

```
PRO5DBG: phy_init clk rates phy=100000000 ref=0 itp=0
PRO5DBG: PMU phy ctrl before isol=00000000
PRO5DBG: PMU phy ctrl after isol=00000001
```

- PMU 那一行是**真结论**：隔离在 init 时确实是置位的（before=0），解除写入成功
  （after=1）。也就是说引导器确实没放 PHY，但解隔离本身并不能救这一轮。
- `ref=0 itp=0` 是**插桩的假象**，不是硬件事实：exynos7 的
  `exynos7_usbdrd_phy` 把 `clk_names` 定成只有 `{"phy"}`（n_clks=1），`ref`
  等四个时钟在 `core_clks` 里（n_core_clks=4）。`clks[1]`、`clks[2]` 越界读到
  kcalloc 的零，`clk_get_rate(NULL)` 返回 0。

## 由此得到的真因（第十轮）

`exynos5_usbdrd_phy_init()` 只使能 `clks`（就是那一个 aclk），
`ref / phy_pipe / phy_utmi / itp` 四个 `core_clks` 是**在 `phy_power_on()` 里**
才使能的，而 dwc3 的调用顺序是 `phy_init()` 在前、`phy_power_on()` 在后。

于是 `phy_init` 里写 PHYCLKRST（REF_SSP_EN，打开 SS PLL）时**参考时钟是关着的**，
PLL 锁不住，第二次写 PHYCLKRST 就被 PHY 从口扣住。这与"PHY 寄存器能读能写、
一开 PLL 就死"的观测完全一致；也解释了 S6 为什么没事——uniLoader 早就把
PHY 的时钟都开着交班了。

第十轮改动：`phy_init` 里在碰寄存器之前先把 `core_clks` 使能、退出时关掉，
并打印四个 core clock 的真实频率。


## 第十轮到第十六轮：延时、MCT、外部中止、枚举成功

- r10：`phy_init` 里先使能 `core_clks`，四个时钟频率全部正常（ref 24M / pipe 125M / utmi 60M / itp 24M，aclk 100M），但 `fsleep(10)` 仍未返回。
- r11：`fsleep` 换 `msleep(1)`，同样不返回 —— clockevent 也不可用。
- r12：改成纯 `cpu_relax` 忙等并打印系统寄存器：`cntfrq=0 cntvct=常数 cntpct=0 cntkctl=166`。ARM 通用计数器在早期启动就是死的，`udelay` 的 `__delay_cycles` 因此死等。第八轮"PHY 从口被扣住"的判断就此推翻。
- r13：ioremap MCT 读自由计数器，`frc=0`，即 MCT 可读但没人启动。同时确认日志里 `Calibrating delay loop (skipped)`，说明 `__delay` 此前从未真正执行。
- r14：`exynos_mct.c` 增加 `early_initcall` 启动 G_TCON.START 并做写握手，`arch/arm64/lib/delay.c` 改为读 MCT FRC。验证：`mct frc=0000000005248bec then=0000000005248cc9`（在动），内核时间戳恢复为真实值，走到 4.18s 后在 `dwc3_core_init+0x480` 报 `Internal error: synchronous external abort`，`Attempted to kill init`。
- 定位方法：无 `CONFIG_DEBUG_INFO` 时用 `llvm-nm` 取 `dwc3_core_init` 运行时地址 `ffff80008001fa24`，加 0x480 后用 `llvm-objdump` 反汇编，命中 `ldr x11,[x19,#0x418]` + `ldr w11,[x11]` + `dmb oshld`（`readl()` 的标准展开），回查 `core.c` 即 `dwc3_enable_susphy()` 读 `DWC3_GUSB3PIPECTL(i)`，恰好是 `dwc3_phy_init()` 里两个 `phy_init` 成功返回后的第一条语句。真因：`phy_init` 结尾把 `core_clks` / `clks` 全关，USB 块不再应答总线。
- r15：成功路径保留时钟。内核走到用户态（`gadget bound to UDC 15400000.usb`、`telnetd listening`），但 NCM 在 macOS 上没成网卡；运行到 216 秒时复位。
- r16：`/init` 默认改 `ecm`（`f_ecm`，配置项 `CONFIG_USB_CONFIGFS_ECM=y`），绑定后等 `/sys/class/net/usb0` 再配 IP，并打印 `/proc/net/dev`；喂狗改成长期持有 `exec 3>/dev/watchdog`。结果：macOS 出现 `en16`（MAC `02:4d:45:49:5a:56`，ECM 驱动直接认），`usb0: 172.16.44.1/24` 配置成功，`telnet 172.16.44.1:23` 拿到 root shell，uptime > 6 分钟无复位。
- 主机侧的坑：Mac 上 `utun1024`（198.18.0.1）用 `0.0.0.0/1` + `128.0.0.0/1` 接管全部流量，`route get 172.16.44.1` 会指到它，`nc -vz` 会出现"假成功"；必须 `sudo route add -net 172.16.44.0/24 -interface en16` 才能直连。
