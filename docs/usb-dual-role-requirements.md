# USB 双角色需求：默认 gadget，手动切 host，重启自动回到 gadget

状态：**已决策不做（2026-12-14 关闭，全文保留作参考）**｜提出：2026-12-14｜关联：`docs/HANDOFF-2026-12-14.md` D10、`docs/tech-debt.md` TD-09

---

## 0. 决策记录：不做

**2026-12-14，用户决定：ECM 已经能承担救援通道的角色，host 模式不再推进。**

理由（成立，不是妥协）：

- ECM 已经是"不依赖 WiFi 固件"的有线通道：`usb0 = 172.16.44.1`，Mac 侧 `172.16.44.15`，SSH 直达。修 WiFi、开 SMP 时把网络弄挂，这条路照样进得去——这恰好就是当初提 host 模式的唯一动机（见 §1.1）。
- 两者差距只剩一点：ECM 只给"到手机的链路"，手机自己没有互联网出口，要 `apt` 得在 Mac 上开"互联网共享"做 NAT。多一次点击，但零内核改动、零风险。
- 代价对比悬殊：host 模式要改内核 config（xhci / dwc3-host / usbnet 一串）、改 DTS `dr_mode`、接角色切换，还要先解决 U1 那个可能根本无解的 VBUS 问题；换来的只是"少点一次互联网共享"。
- 另一个不该动的理由：ECM 依赖 gadget 角色，而 gadget 正是默认态——救援通道长在"什么都不用做"的那一侧。为了 host 去改动这个默认态，是拿最结实的资产换最边际的收益。

因此 §2–§10 冻结为**参考材料**，不施工。将来真需要（要在手机上接 U 盘/键鼠，或要脱离 Mac 独立上网）再从 §5 方案骨架起重读，但**必须先做 §4 U1 的实测**，否则一切白搭。

留一个更值得花时间的替代项：ECM 这条通道自身还有两处毛刺——D10（USB SSH 有时连上即断）和 30 秒 telnet 窗口。修它们比造 host 模式便宜一个数量级，收益却直接落在"救援可靠性"上。

---

## 1. 一句话需求

把 USB 口从"只会当设备"升级成"**默认当设备、需要时手动当主机、重启必定回到设备**"，用于接 USB 网卡/键鼠/U 盘等外设，同时**绝不能弄丢现有的 USB 救援通道**。

## 1.1 真实动机（2026-12-14 用户澄清，优先级高于"网速"）

不是为了让网更快，而是**为了在"修 WiFi / 修 CPU 调度"的过程中不被自己的改动断网**：

- 改 WiFi 驱动、改中断风暴处理、开 SMP，这些操作随时可能把 WiFi 弄挂——而 WiFi 是我们现在唯一的"有互联网"的通道。
- 一旦 WiFi 挂了，就没有 apt、没有下载、没有查资料，只能靠记忆修，效率极低。
- 需要一条**不依赖 WiFi 固件**的网络，在 WiFi 实验失败时继续干活。

因此本需求的定位是**第二条救援网络**，评估标准是"断网时还能不能连上继续修"，不是吞吐量。百兆完全够用。

### 现状补充：其实已经有第一条有线通道了（ECM）

USB gadget 模式下的 ECM 网口（设备 172.16.44.1 / Mac 172.16.44.15）本身就是一条**不依赖 WiFi 的有线链路**，今天就能用：

- 它给的是"Mac ↔ 手机"的点对点网络，SSH/telnet 都走它，WiFi 挂了照样能登进去改。
- 它缺的只是"手机自己上互联网"——这一步在 Mac 上开"互联网共享"（把 Mac 的网卡共享给 USB ECM 接口）即可解决，**零内核改动**。

所以严格说：**"断网还能修"今天已经具备**；host 模式带来的是"不依赖 Mac、不依赖 WiFi 的独立互联网"，代价是占用唯一的 USB 口（ECM 与 host 互斥）。两条路都要留，按场景选。

---

## 2. 为什么现在做不到（现状证据）

| 项 | 现状 | 证据 |
|---|---|---|
| 控制器角色 | 写死为从设备 | 板级 DTS `&{/soc@0/usb@15400000/usb@0} { dr_mode = "peripheral"; }` |
| 主机栈 | 未编入 | `CONFIG_USB_XHCI_HCD`、`CONFIG_USB_DWC3_HOST`、`CONFIG_USB_DWC3_DUAL_ROLE` 均未设置 |
| 角色切换框架 | 未编入 | `# CONFIG_USB_ROLE_SWITCH is not set`、`# CONFIG_EXTCON is not set` |
| USB 网卡驱动 | 全部未编入 | `USB_USBNET`、`USB_NET_CDCETHER`、`USB_RTL8152`、`USB_NET_AX88179_178A` 均无；`CONFIG_PHYLIB` 也未开 |
| USB 存储/键鼠 | 未编入 | `USB_STORAGE`、`USB_HID` 无 |
| PHY 驱动 | **已具备** | `CONFIG_PHY_EXYNOS5_USBDRD=y`，DTS 里 `phys = <&usbdrd_phy 0>, <&usbdrd_phy 1>` |
| 当前速度上限 | 高速（HS） | DTS `maximum-speed = "high-speed"`（TD-09，USB3 PHY 路径尚未验证） |

结论：**控制器和 PHY 硬件在，软件栈缺三块**（主机 HCD、角色切换、外设类驱动），另有一个硬件未知量（见第 4 节 VBUS）。

---

## 3. 功能需求

### R1 默认从设备（硬要求）

每次冷启动、热复位、sysrq 重启之后，USB 口都必须**自动处于 gadget 模式**，并提供现有的 ECM 网口（172.16.44.1/24）与 ACM 串口。

理由：这是当前唯一的有线救援通道，任何"重启后可能变成 host"的设计都不可接受。

### R2 手动切换到主机（硬要求）

提供一条命令（建议 `pro5-usb-mode host`），执行后：

1. 解绑当前的 configfs UDC（ECM/ACM 随之消失）；
2. 通过 role switch 把控制器切到 host；
3. 主机栈接管，外设可枚举（`lsusb` 能看到设备树）。

### R3 手动切回从设备（硬要求）

`pro5-usb-mode gadget`：先卸载主机侧（卸载 HCD / 解绑 xhci），再切回从设备，重新绑定 configfs gadget，恢复 ECM + ACM。

### R4 重启强制归位（硬要求）

init 在启动早期（早于 telnetd/sshd 起来之前）就要把角色显式写成 `device`，不依赖"上次留下的状态"。**不允许**出现"上次切了 host，重启后还是 host"的情况。

### R5 状态可查（应做）

`pro5-usb-mode status` 输出当前角色、UDC 绑定状态、host 侧是否有设备、ECM 网口是否存在。给脚本和排障用。

### R6 自动回退保护（应做，安全阀）

切到 host 后，如果 **120 秒内没有枚举到任何设备**（或没有出现 `usb0`/`eth*` 网口），自动切回 gadget 并记 kmsg。

理由：host 模式下有线救援通道是断的，人可能正好在这时候需要它。自动回退把"忘记切回来"的风险降到最低。

### R7 外设驱动覆盖（应做）

至少编入：

- 网络：`USB_USBNET` + `USB_NET_CDCETHER`（CDC-ECM/NCM 通用）+ `USB_RTL8152`（RTL8152/8153）+ `USB_NET_AX88179_178A`，以及 `PHYLIB`/`MII`（部分芯片需要）
- 存储：`USB_STORAGE`（U 盘、读卡器）
- 人机：`USB_HID`（键盘鼠标，虽然没屏但有串口/SSH 可配合）

### R8 不破坏现有能力（硬要求）

改动后必须回归验证：ECM 网口、ACM 串口、WiFi、systemd 直引导、pro5-keepalive 全部照旧。

### R9 有线网口固定 IP（应做）

host 模式下枚举出来的网卡必须有**可预测的地址**，不依赖路由器 DHCP 租约（租约会变，救援时找不到设备最致命）。

建议：init 里给宿主侧网卡配置固定地址（例如 192.168.31.6/24，与 WiFi 同网段不同 IP），或者固定 hostname + mDNS。验收标准：拔插网卡、重启后地址不变。

### R10 启动绝不依赖 USB（硬要求）

必须保证：**USB 子系统（无论 gadget 还是 host）出任何问题，都不能阻止内核启动、不能阻止 init 完成、不能阻止 WiFi 起来。**

具体：init 里所有 USB 相关步骤都是 best-effort（失败只记 kmsg 不阻塞），systemd 的 `usb-gadget` 类单元失败不得拖累 `multi-user.target`。验收方式：故意把 gadget 配置写坏，设备仍应能从 WiFi 连进去修。

---

## 4. 关键未知量（决定可行性的三条）

### U1 · VBUS 5V 从哪来（最大拦路虎）

USB 主机必须给外设供电（标准 5V，网卡一般 100–200 mA）。手机当主机时，这 5V 由充电 PMIC 的 boost 提供。**主线内核里没有这颗 PMIC 的 boost 驱动**（原厂是闭源充电 IC 驱动），所以大概率出现"能枚举但网卡不上电"或"根本没电"。

**原厂链路已从下游 DTS 查出（两颗芯片配合）**：

| 角色 | 型号 | 在链路里的作用 | 证据 |
|---|---|---|---|
| MUIC（多功能接口控制器） | **TI TSU6721** | 检测 ID/附件类型，决定 D+/D− 走 USB 还是 UART/音频，并通知充电 IC 进入 OTG | `master-m86-i2c-codegen.dtsi:154` `tsu6721_muic@25`，中断接 `gpa0 1` |
| 充电 IC | **TI BQ25892** | 内置 boost，把电池电压升到 5V 送到 VBUS | 下游 DTS `bq2589x` / `bq25892_charger1` |
| 主控 USB | dwc3，原厂 `dr_mode = "otg"`、`maximum-speed = "super-speed"` | 角色由 MUIC 的 ID 检测驱动 | `master-exynos7420-m86-codegen.dts:269` |

也就是说原厂的 OTG 上电顺序是：**ID 脚被拉低 → TSU6721 判定"这是主机" → 通过 I2C/中断通知 BQ25892 → BQ25892 开 boost → VBUS 出 5V**。主线两者都没有驱动，所以即便硬件有能力，也没人去按这个开关。

**直供电改造带来的额外不确定性（重要）**：

BQ25892 的 boost 输入是**电池电压（VBAT）**，不是 USB 输入。所以"直供电还能不能出 5V"完全取决于改造时把电灌在哪里：

- **灌在电池正负极（BAT+/BAT−，最常见做法）**→ IC 认为有电池，boost 具备工作条件，**大概率能出 5V**；但还要过两道检测：电池检测（Battery Detection）与 TS 脚温度检测（NTC）。改造时常需要给 TS 脚接固定电阻伪装常温，否则 IC 可能报电池故障而拒绝 boost。
- **灌在 VBUS / USB 输入侧，或绕过电池检测**→ boost 没有输入源，**基本不可能出 5V**。
- **DC 电源容量不足**→ 5V/200 mA 输出约需 1 W，折算到 4 V 输入约 300 mA 以上；电源偏弱会在插网卡瞬间掉压、重启。

**结论：这件事不能靠推断，必须实测。**

三步验证法（不动内核）：
1. 刷回原厂 Android，插一个 OTG 转接头（或直接插网卡），用 **USB 电压电流表**量 VBUS 是否有 5 V；
2. 若无输出，再看是否与电池检测/TS 有关（部分改造需要加假 NTC）；
3. 若原厂能出 5 V → 说明硬件链路完好，主线只需补"极简驱动"：TSU6721 写 OTG 模式 + BQ25892 写 OTG_EN 与限流，约几百行；
4. 若原厂也出不来 → 直接放弃板载 VBUS，改用**自带供电的网卡/带电源的 Hub**。

三条出路，按成本排序：
1. **外接供电的网卡/带电源的 Hub**（Y 型线或自带电源的 hub）——绕开 VBUS，零驱动工作，推荐先走这条验证协议栈；
2. 找 PMIC 的 boost 寄存器，用一个极简 regulator 驱动点起来（需要原厂内核源码或寄存器手册，属中等工程）；
3. 从外部 5V 直接灌到 Type-C 的 VBUS 脚（硬件改造，有风险，不推荐）。

### U2 · 角色热切换在 exynos7420 上是否可靠

dwc3 的 dual-role 在别的 SoC 上很成熟，但 exynos7420 + 主线 dwc3 + exynos5-usbdrd PHY 的组合没在本板验证过。风险点是 PHY 重新初始化（host/device 的 PHY 配置不同）可能失败，表现为切过去没反应、或切不回来。

**缓解**：R4 保证重启必回 gadget，最坏情况一次断电即可恢复；测试时人在设备旁边。

### U3 · USB3 PHY 路径能不能用（可选，非阻塞）

当前 `maximum-speed = "high-speed"`（TD-09）。即使打通 host，也先按 HS（480 Mbps）跑，实际吞吐约 30–35 MB/s。想上 USB3 要单独验证 SS PHY，另开一张门票。

---

## 5. 方案骨架（实现时参考，不是承诺）

**内核配置（增量）**
```
CONFIG_USB_XHCI_HCD=y
CONFIG_USB_DWC3_DUAL_ROLE=y      # 或 USB_DWC3_HOST=y + USB_ROLE_SWITCH
CONFIG_USB_ROLE_SWITCH=y
CONFIG_USB_USBNET=y
CONFIG_USB_NET_CDCETHER=y
CONFIG_USB_RTL8152=y
CONFIG_USB_NET_AX88179_178A=y
CONFIG_PHYLIB=y
CONFIG_USB_STORAGE=y
CONFIG_USB_HID=y
```

**设备树**
```
&{/soc@0/usb@15400000/usb@0} {
    dr_mode = "otg";
    usb-role-switch;
    role-switch-default-mode = "peripheral";   /* R1：默认从设备 */
    maximum-speed = "high-speed";              /* 先不碰 USB3 */
};
```
不依赖 ID 引脚（本机 Type-C 无 CC 逻辑接入），角色完全由软件写 sysfs 决定。

**运行时接口**
- 角色节点：`/sys/class/usb_role/*/role`（写 `host` / `device`）
- 切换脚本 `pro5-usb-mode`（放 rootfs `/usr/local/sbin/`，与 D3 的 helper 一起落地）：
  - `host`：`echo "" > /sys/kernel/config/usb_gadget/pro5/UDC` → `echo host > .../role` → 等 2 s → `lsusb`
  - `gadget`：`echo device > .../role` → 重新按现有 init 逻辑建 configfs 并绑 UDC
  - `status`：读角色 + UDC + `lsusb` + `ip link`
- **启动归位**：init 在建立 gadget 之前先 `echo device > role`（失败只记日志，不阻塞启动）。

---

## 6. 风险与边界

1. **host 模式下没有有线救援**：ECM/telnet 全断。此时只有 WiFi 可用；若 WiFi 也挂，只能断电重启（重启必回 gadget，所以能救）。
2. **切换失败可能两头空**：既没 host 也没 gadget。R6 的自动回退 + R4 的启动归位是唯一保险，必须一起实现。
3. **百兆网卡不会更快**：HLY-601 是 `ASIX88772C/RTL8152B`、10/100 Mbps、USB 2.0，物理上限 12.5 MB/s。接它的意义是"稳定、可预测、不吃 WiFi 固件"，不是"提速"。
4. **USB3 不在本期范围**（TD-09 未还清）。
5. **不动 fastboot 链路**：`syscon-reboot-mode` 与 host/gadget 无关，互不影响。

### 6.1 会不会导致开不了机（专门回答）

**不会。** 逐层拆开看：

- **内核启动不依赖 USB**：dwc3/PHY 只是普通平台设备驱动，初始化失败只会让 USB 口哑掉，内核照样跑完 initcalls。
- **init 不依赖 USB**：ECM gadget 是 init 的 best-effort 步骤，失败只写一行 kmsg 就继续往下走（现有代码就是这样，R10 把它固化成硬要求）。
- **WiFi 与 USB 完全独立**：两条不同的硬件通路（PCIe vs USB），USB 挂了 WiFi 不受影响。
- **最坏情况**：USB 口彻底哑 + WiFi 也挂着 → 这时确实"连不上"，但**重启一定回到 gadget**（R4），而 gadget 的建立又不依赖 WiFi——所以只要有电就能回到一个可登录状态。
- **唯一真正危险的操作**是"在 host 模式下改内核然后重启"，如果新内核同时搞坏了 gadget 和 WiFi，那就只能靠 initramfs 的 telnet（前提是 USB gadget 还能建起来）。这也是为什么 R4/R10 必须一起实现。

一句话：**USB 是"附加能力"，从来不是启动路径的一部分。**

---

## 7. 验收标准

| 编号 | 验收动作 | 通过标准 |
|---|---|---|
| A1 | 冷启动 3 次 | 每次 `pro5-usb-mode status` 都显示 device；ECM 网口存在；SSH over USB 可用 |
| A2 | `pro5-usb-mode host` + 插网卡 | `lsusb` 出现网卡；出现 `eth0`/`enx*`；能 `dhclient` 拿到 IP 并 ping 通 |
| A3 | `pro5-usb-mode gadget` | ECM/ACM 恢复，SSH over USB 可重连 |
| A4 | host 模式拔掉一切外设 120 s | 自动切回 device，kmsg 有记录 |
| A5 | host 模式下直接重启 | 回来后是 device（R4） |
| A6 | 全流程后 WiFi / systemd / keepalive | 与改动前一致 |
| A7 | 故意把 gadget 配置写坏再启动 | 内核正常起、WiFi 正常、能从 WiFi 登进去修（R10） |
| A8 | 反复拔插有线网卡、重启 3 次 | host 侧网卡地址始终固定（R9） |

---

## 8. 分期计划

- **P0 只加驱动不切角色**：编入主机栈与外设驱动，`dr_mode` 保持 `peripheral`。验证：能正常启动、ECM 不受影响、内核体积/启动时间可接受。（零风险，先做）
- **P1 打开 otg + role switch**：`dr_mode="otg"`、默认 peripheral，只验证"能启动且角色仍是 device"。（低风险）
- **P2 手动切 host**：实现 `pro5-usb-mode` 与 R6 自动回退，用**外接供电**的网卡/Hub 验证枚举与联网。（中风险，需要人在设备旁）
- **P3 解决 VBUS**：视 P2 结果决定是否写 PMIC boost 驱动；不解决则长期依赖外接供电方案。

**前置条件**：r53 的 D1（console 死锁）与 D2/D3（逃生舱、helper）必须先修完——在一个"重启不可靠、逃生舱是假的"系统上做 USB 角色实验，等于蒙眼走钢丝。

---

## 9. 明确不做的事

- 不为了 host 模式牺牲默认 gadget（R1 不可谈判）。
- 不在本期内碰 USB3 SuperSpeed（TD-09）。
- 不引入 ID 引脚/Type-C CC 检测（硬件未接，纯软件切换够用）。
- 不改 WiFi 任何逻辑。

---

## 10. 开放问题（实现前要回答）

1. Pro 5 的 Type-C 口在原厂固件里当主机时，VBUS 是哪颗芯片的 boost 输出的？（查 `ref/downstream` 充电驱动或 XZZ 图纸）
2. 外接供电网卡方案下，dwc3 是否仍要求 VBUS 有效才允许 host 角色？（部分控制器有 VBUS 检测）
3. exynos5-usbdrd PHY 在 host 模式下是否需要额外的 `utmi`/`pipe3` 时钟使能？
4. `maximum-speed` 保持 high-speed 时，host 侧 hub 与设备的枚举是否稳定？
5. 切换角色时是否需要先 `unbind` PHY 再 `rebind`，还是 dwc3 自己能处理？