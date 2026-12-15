# 技术债登记表

凡是“先绕过去、以后要还”的做法都在这里登记；不在表里的临时做法不允许存在。
每条写清：是什么、为什么现在这样做（带证据）、怎样才算还清。

状态取值：`待还清`（有明确下一步）、`长期`（本板的持久性带外补丁，除非上游收编）、`待验证`（只能上机回答）、`待决定`（等用户表态）。

| # | 内容 | 类型 | 为什么现在这样做 | 还清条件 | 状态 |
|---|---|---|---|---|---|
| TD-01 | arm64 用编进内核的 DTB 顶替 bootloader 传入的原厂 DTB。带外 Kconfig 选项 `BUILTIN_DTB` / `BUILTIN_DTB_NAME`（补丁 0001）。只从原厂 DTB 取 ramdisk 位置，并把那块内存保留 | 带外补丁 | bootloader 从 `dtb` 分区读入原厂 DTB 交给内核，它描述的是 3.10 内核；v7.3.8 的 arm64 没有内建 DTB 选项（riscv/loongarch 有） | 上游接受 arm64 版 `BUILTIN_DTB`，或本板不再需要主线 DTB。副作用：`/sys/firmware/fdt` 显示的是内建树；早期 CPU 特性覆盖参数（`arm64_sw`）仍从原厂 DTB 的 bootargs 解析 | 长期 |
| TD-02 | 定时器改读物理计数器 CNTPCT，并把定时事件切到物理非安全 PPI（补丁 0002，Kconfig `ARCH_TIMER_REGISTERS_NOT_FW_CONFIGURED`，限定 `ARCH_EXYNOS`） | 带外补丁 | Exynos 7420 的固件在 EL1 进入内核且不保证各核 CNTVOFF 一致，Galaxy S6 主线项目实测时间戳乱跳、RCU 全停（`ref/community-s6/`）；原厂 DTB 也写 `use-physical-timer`。**本机 bootloader 是否配置 CNTVOFF 未验证** | 2026-12-13 起本板架构定时器节点已禁用（TD-29），该补丁在本板暂时不再生效，保留：将来若使能系统计数器并恢复架构定时器，CNTVOFF 未知的问题会回来，仍需此补丁。上游提案状态不变 | 长期（暂不生效） |
| TD-03 | `aclk_peric0_66` / `aclk_peric1_66` 标记 `CLK_IS_CRITICAL`（补丁 0003） | 带外补丁 | 7420 上 PERIC 接口时钟被关后再访问 CMU PERIC 寄存器会挂总线；Galaxy S6 项目同样修改 | 上游收编。本机上是否仍然必要由 TD-05 的还清过程回答 | 长期 |
| TD-04 | 启动参数 `maxcpus=1`：首版只开一个核 | 临时规避 | 当前 Wi-Fi 依赖轮询；r57 日志显示 IRQ 41 因 `nobody cared` 被禁用。设备映射确认 CPU0/CPU5 是同簇 A53，CPU1–4 是 A57。温度传感器尚未验证 | 先完成 TMU 单独只读验证，再启用 `HOTPLUG_CPU` 并保持 `maxcpus=1`；运行时只上线 CPU5，观察通过后逐颗试 CPU6/7。详见 [TMU 与 A53 多核评估](thermal-smp-plan-2026-12-15.md) | 待还清（r57 单核） |
| TD-05 | 启动参数 `clk_ignore_unused` | 临时规避 | late_init 关闭未使用时钟可能让某块 IP 失去时钟后挂死 AXI（S6 项目结论）；postmarketOS 的 7420 板级也带着它 | 逐类排查后去掉：先确认 TD-03 生效，再观察 `clk_summary` 里 USB/PERIC 相关时钟的 enable count | 待还清 |
| TD-06 | 启动参数 `pd_ignore_unused` | 临时规避 | 同上；7420 的通用电源域上电序列不完整，断电后未必能恢复（S6 项目的 GPU 事故） | 单独实验去掉；出问题则改为在设备树里给对应节点摘掉 `power-domains` | 待还清 |
| TD-07 | 启动参数 `nohz=off` | 临时规避 | Galaxy S6 项目记录 8 核 SMP 需要它，否则 nohz 模式挂死 | TD-04 还清后单独实验开启 NOHZ | 待还清 |
| TD-08 | UFS 控制器节点保持 `disabled`，驱动已编入（用户决策 2026-12-12） | 有意搁置 | 先把 USB 这条唯一通道跑通；S6 项目的裸机加载链上 UFS PHY 符号时钟能挂死主机 | USB 联通后，补 `vcc/vccq/vccq2-supply`，单独做一次启用 `&ufs` 的实验 | 待还清 |
| TD-09 | USB 限速 `maximum-speed = "high-speed"` | 临时规避 | 首版不碰 USB 3 PHY 的 super-speed 路径，先验证枚举与网络 | HS 联通后单独实验去掉该属性 | 待还清 |
| TD-10 | TMU 诊断启用 thermal 框架与 Exynos 驱动；仅 Pro 5 的只读路径可用，默认需 root 在启动后手动放行 probe 并绑定 | 临时诊断路径 | 上游 Exynos7 驱动会配置 critical trip；原 DTS 的阈值在校准未验证前可能误动作。诊断路径注册零 trip zone，只提供 get_temp，不申请 IRQ，并关闭硬件 trip、五组中断使能和仿真；按 7420 格式读取 P0 校准，越界即拒绝，不回退默认值；默认不 probe | r61 两次独立真机采样序列分别为 52°C 与 51°C；仍须与同环境参考对照，并确认温度可信及簇关联。完成前不得用于开核安全判断。详见 TMU 评估与诊断记录 | 待验证（读取通过，温度可信度未验） |
| TD-11 | 主线只声明 `0x40000000–0xe1000000`（长度 2.515625 GiB）；原厂 DTB 的 memory 节点长度为 `0xc0000000`（3 GiB），结束于 `0x100000000` | 保守取值 | 原厂 DTB 还定义了 modem/secure/多媒体固定保留区、动态保留请求和顶部 103 MiB `/memreserve/`；用户确认的 4+64 SKU 不能由这个 3 GiB 节点单独证实。未命名空隙也不代表可安全分配 | 逐段核对消费者与保留语义，再一次只回收一个经证据确认的区间；启动后检查 `/proc/iomem`、内存校验、DMA/UFS/网络及重启。详见 [DRAM 审计](memory-audit-2026-12-15.md) | 待验证 |
| TD-12 | ramoops 固定放在 `0x60000000`，1 MiB | 有意取值 | 该地址远离 bootloader 装载区（kernel `0x40080000`、ramdisk `0x42000000`、DTB `0x48000000`） | 2026-12-13 已实测：热复位链（panic/强制 fastboot → 刷回原厂 → Android）后从 Android `/dev/mem` 成功读出死前内核日志（`docs/first-boot-ramoops-extract.log`），缓冲区 46.8 KB 逐字可辨 | 已验证（2026-12-13） |
| TD-13 | boot 镜像头 `id` 字段按 AOSP 算法填写，原厂镜像的 id 无法复现 | 已知差异 | 原厂 id `75b1a011…` 与 AOSP 算法不符；原厂镜像是 Magisk 改过的，id 很可能是改之前留下的 → bootloader 不校验（推断）。镜像内未见相关字符串 | 2026-12-13 已实测：带 AOSP 算法 id 的测试镜像被 bootloader 正常加载执行（内核跑到了 samsung_serial_init）→ 不校验 | 已验证（2026-12-13） |
| TD-14 | `panic=10`：panic 后 10 秒热复位 | 有意取值 | 让 panic 不停在原地，且热复位能保住 pstore | 测试镜像刷进 `bootimg` 后 panic 会形成重启循环，需要按键进 fastboot 才能脱身；届时应改为直接复位进 fastboot（TD-16） | 长期 |
| TD-15 | BusyBox 用现成的 Ubuntu 静态二进制（1.37.0，`1:1.37.0-7ubuntu1`），不是从源码构建 | 临时取材 | 本机无 arm64 工具链；哈希固定为 `c2f279d1…ec02` | 在沙箱里从源码构建并固定配置 | 待还清 |
| TD-16 | Linux 软件进入 Fastboot 并返回 Linux | 带外设备树配置 | r32 只更新 INFORM4 低字节且未触发板级 SWRESET；r33/r34 加入 PMU syscon-reboot 后，已完成两次主机识别 Fastboot、自动 fastboot reboot、SSH 返回 Linux 的往返。r34 另将 INFORM4 改为整字写。详见 [软件重启往返](boot-mode.md) | 无；后续若改动重启设备树，再复验往返 | 已验证（2026-12-14，r34） |
| TD-17 | 看门狗挂死救援已启用（2026-12-13 第三轮起）：watchdog@101d0000 启用，内核参数 tmr_atboot=1 tmr_margin=30 武装，/init 喂狗保活 | 有意启用 | r29 停止 /dev/watchdog 喂狗后硬件看门狗复位成功；r34 的软件重启已由 PMU SWRESET 完成，watchdog 继续用于挂死恢复 | 无；除非后续发现看门狗影响正常运行 | 长期 |
| TD-18 | A53 簇没有 PMU 节点 | 有意省略 | 只影响 A53 核上的 perf 计数，不影响启动 | 需要性能分析时补 `arm,cortex-a53-pmu` | 待还清 |
| TD-19 | USB ACM 调试串口保留为日志旁路控制台 | 有意保留 | ttyGS0 仍接收内核日志，便于插线读取；2026-12-15 r53 起 `console=tty0` 排在最后，`/dev/console` 不再依赖没有读者的 USB 串口，systemd 日志写入 kmsg | 无；若变更控制台顺序则重做无人读取 ACM 的关机回归 | 长期 |
| TD-20 | 带外修改要求 `CONFIG_EFI` 关闭 | 约束条件 | EFI stub 改写的是内存里的那份 DTB，内建 DTB 路径下看不到 | TD-01 还清后自然解除 | 长期 |
| TD-21 | `/init` 里 `dmesg -w` 不确定该 BusyBox 是否支持，启动后检查进程，已退出就改读 `/dev/kmsg` | 待验证 | 该二进制把帮助文本压缩存放，无法从字符串判断；回退逻辑已在主机上用 dash 验证（`tools/test-init.py`） | 上机后看 `/tmp/dmesg.log` 的格式 | 待验证 |
| TD-22 | `CONFIG_VT` 仍为开 | 已知取舍 | 非 `EXPERT` 下该选项不可关闭，没有显示驱动时只是多占几十 KB | 不需要 | 长期 |
| TD-23 | USB 只提供一个配置：NCM 网络 + ACM 串口。RNDIS 需要改启动参数 `gadget=rndis`（在内建 DTB 里，需重新编译） | 临时取舍 | macOS 面对多配置设备的选择规则不确定；NCM+ACM 是这台 Mac 上另一台设备验证过的组合；macOS 没有 RNDIS 驱动 | 首版联通后，单独实验第二个配置，或改成主机可选的方案 | 待还清 |
| TD-24 | panic 日志（pstore）只有下一次仍由主线内核启动时才读得到 | 已知限制 | 原厂内核的 ramoops 用 ECC 且地址由 ION 动态分配（`stock.dts`），读不了我们的区域。内存启动（`fastboot boot`）失败后会回 Android，日志丢失 | 把测试内核刷进 `bootimg` 后可读；或拿到 UART | 待验证 |
| TD-25 | telnet 与 USB 串口都是无密码 root | 有意为之 | 调试用镜像，只在点对点线缆上使用 | 离开 bring-up 阶段前去掉 | 长期 |
| TD-26 | 内核目前只有本机 clang 构建的版本；用户定的正式环境是 instabox（GCC） | 待决定 | instabox 未登录；本机 LLVM 23 交叉编译已端到端跑通，用作补丁可编译性验证 | 用户登录 instabox 后用 `tools/sandbox-build.sh` 出 GCC 版；或用户确认直接用 clang 版上机 | 待决定 |
| TD-27 | `/init` 只在主机上用 dash 验证过控制流 | 待验证 | 主机上没有可执行 arm64 BusyBox 的环境，也没有 USB 设备控制器仿真 | 上机即为验证；出错时看 pstore（TD-24） | 待验证 |
| TD-28 | 硬挂死（如 AXI 总线挂死）不留任何痕迹，也不会自动恢复 | 已知限制 | 没有 UART；看门狗未启用（TD-17） | 2026-12-13 起有了缓解手段：ramoops 黑匣子诊断闭环（TD-12）——即使黑屏挂死，刷回原厂后也能从 Android `/dev/mem` 读出死前日志；冷断电仍会丢失 | 缓解已就位 |
| TD-29 | 架构系统计数器被 bootloader 关闭（CNTVCT/CNTPCT 恒为 0），主线内核的架构定时器（时钟源 + 时钟事件 + sched_clock）全部失效。对策：禁用架构定时器节点，改用 MCT（`samsung,exynos4210-mct`，时钟源 + 时钟事件 + sched_clock 全走它），并在主线 PERIS 时钟驱动补上缺失的 `pclk_mct` 门控（ENABLE_PCLK_PERIS bit 5，原厂 `clk-exynos7420.c` 实证）；设备树补 MCT 节点（12 路中断 SPI 112–123，原始 DTB 的 interrupt-map 逐条解码实证） | 带外补丁 | 2026-12-13 首次上机失败的根因（证据 `docs/first-boot-ramoops-extract.log`）：308 行日志时间戳全部冻结在 0.000000、random_init 熵告警（`drivers/char/random.c:916`）、死在 samsung_serial_init 之后第一个依赖 jiffies 的调用。原厂内核靠 `CONFIG_CLKSRC_EXYNOS_MCT=y`（`master-pro5_defconfig` 实证）以同样方式绕开 | 上游 exynos7.dtsi 补 MCT 节点后移回；副作用：printk 时间戳来自 MCT 32 位计数器（24 MHz，约 179 秒回绕，驱动已处理）；`random_init` 的熵告警视时序仍可能出现（无害） | 长期 |

| TD-30 | USB 段挂点定位到 PHY 的 PLL 使能之后：第八轮插桩（37 条标记）最后一条是 `phy_init PHYCLKRST written, settling`，挂在其后的第二次写 PHYCLKRST（清 PORTRESET）。已排除 `fsleep(10)`：arm64 未定义 `ARCH_HAS_READ_CURRENT_TIMER`，`__delay` 用 `loops_per_jiffy` 忙等，与恒 0 的架构计数器无关，且 `calibrate_delay()` 在引导早期已通过 | 待验证假设 | 第八轮 ramoops（`out/pro5-ramoops-raw-8.bin`，27 条标记全序见 `notes/usb-probe-instrumentation.md`） | 假设根治因：PHY 模拟部分仍被 PMU 隔离（`0x105c0704` bit0），PLL 锁不住、后续寄存器访问被硬件扣住；主线只在 `phy_power_on` 解隔离，`phy_init` 不解（假设引导器放手，S6 的 uniLoader 正是如此）。第九轮在 `phy_init` 开头解隔离并打印 PMU 前后值与三个时钟频率 | 待验证 |
| TD-31 | 补丁 0006（插桩）里混进了实验性的行为改动（`phy_init` 开头的隔离解除 + 时钟频率打印） | 有意为之 | 插桩与实验必须同一轮上机才省得起一轮；同一文件的两处改动无法按主题拆到两个补丁文件（`git diff` 按路径切分） | 隔离假设证实后，把隔离解除迁到独立补丁、剥掉 0006 的插桩 | 待还清 |
| TD-32 | PCIe1 bring-up 暂时把 `sclk_phy_fsys1_gated` 标记为 `CLK_IS_CRITICAL`，使 FSYS1 PHY 参考时钟保持开启 | 临时规避 | Exynos7420 的该时钟路径可能由 UFS 与 PCIe1 共用；相关 Exynos7420 设备的社区移植记录也要求谨慎处理共享 FSYS1 时钟（`ref/community-s6/`）。Pro 5 上具体依赖尚未测量 | 建立 UFS 与 PCIe1 的完整时钟/电源域模型；确认冷启动 PCIe 枚举和 UFS 长时读写稳定后，评估改为按需门控 | 待验证 |

| TD-33 | Pro 5 诊断内核暂缓 PCIe1 自动探测，需管理员经 sysfs 手动触发。枚举试验用 `pci=nomsi` 绕过通用 MSI 注册 | 临时诊断 | r26 的 `42af95e` 曾出现 IRQ 类型告警和软锁死；r27 单次手动绑定记录到 Gen1 x1 链路和端点 `14e4:43ab`，但 host probe 未完成，设备随后重启。证据见 [Wi-Fi 记录](wifi-pcie.md) 和 `out/r27-pcie-manual-20261214-console-ramoops-0.log` | 用 r28 阶段标记定位停点；确认 host probe 可返回、端点持续可见且 UFS 稳定后，再移除临时参数和手动入口并恢复自动探测 | 待定位 |
| TD-34 | 通用 PCI 核心暂加 PRO5PCI 日志，标记每个总线/设备槽扫描及 host probe 的扫描、资源分配、设备注册阶段 | 临时诊断 | r27 pstore 最后停在 endpoint ASPM 初始化后，未出现 host probe 完成或复位原因。r28 候选已加入阶段标记，尚未上机验证 | 定位并修复实际挂点后移除临时标记；记录在 pstore 的信息量足够后不保留逐槽日志 | 待验证 |
| TD-35 | Ubuntu 最终根目录中的 /dev/pro5-reboot helper 可用性 | 已验证修复 | r53/r54 的嵌套 bind 在 switch_root 后仅剩 0 字节占位文件；r55 把 helper 复制到 devtmpfs，最终根目录中为可执行的 1048 B 文件，并由该路径自动完成 Linux → Fastboot → Linux | 后续变更 /dev 或 switch_root 时重验 | 已验证（2026-12-15，r55，[生命周期回归](lifecycle-2026-12-15.md)） |
| TD-36 | syscon reboot-mode 插桩记录 notifier 命令、magic 和 INFORM4 写入/读回；PMU debugfs registers 文件遍历地址会触发同步外部 abort | 临时诊断 | r34 已串口确认 0xfc 整字写入、读回 0x000000fc，且完成 Linux/Fastboot 往返。对 /sys/kernel/debug/regmap/dummy-system-controller@0x00000000105c0000/registers 执行 grep 曾在 regmap_mmio_read32le 发生 abort，证据 out/pro5-r30-console-20261214.log | 本轮诊断结束后移除通用插桩；永不再读取整份 PMU registers | 待还清 |

| TD-37 | Docker 的 BPF、TUN 与 cgroup memory 配置 | 已知配置差异 | r61 缺少 BPF_SYSCALL、TUN、MEMCG_V1；旧 defconfig 还请求了不存在的 CGROUP_BLKIO 和当前构建未选中的 legacy iptables 符号。r62 修正为 BPF_SYSCALL/CGROUP_BPF、TUN、MEMCG_V1 与 nftables，并更新检查器 | Kconfig 检查 150 项通过；r63 真机创建 rootful 容器、临时 bridge 到网关、RootlessKit/slirp4netns 到虚拟网关通过；`/proc/cgroups` 显示 memory 已注册。当前 cgroup2 启动下直接挂载 v1 memory 未通过，v1 模式仍需单独验收 | 待验证（v1 模式；配置修复已通过，2026-12-15） |
| TD-38 | initramfs 喂狗进程在 switch_root 后继续运行，systemd 无法接管 watchdog | 临时实现 | r55 仍沿用 r52 的孤儿喂狗循环；能防内核停止调度，不能检测 PID 1 自身阻塞，systemd RuntimeWatchdogSec 受 EBUSY 影响 | 独立验证看门狗 fd 移交、systemd 接管和故障复位，保留 initramfs 救援模式的喂狗能力 | 待还清（交接 D7） |
| TD-39 | PCIe Wi-Fi 仍依赖驱动轮询及周期 scan 保活 | 临时规避 | r55 后续发生 Oops；r57 修复轮询与 IRQ 消费并发、reset 未停轮询和 work 初始化时机；双向传输、普通重启、Fastboot 往返及 42 次/约 41 分钟连续健康采样通过。强制 reset 注入、空闲掉链及撤除周期保活后的稳定性未验证。详见 [Wi-Fi 修复记录](wifi-recovery-2026-12-15.md) | 验证固件故障恢复，独立定位中断及省电问题，撤除重复保活后通过空闲、负载和重启回归 | 待还清（2026-12-15，r57） |
| TD-40 | Docker 用户态网络配置仍关闭默认 bridge/NAT，rootless daemon 未使用 slirp4netns | 用户态限制 | rootful `/etc/docker/daemon.json` 设置 `bridge=none`、`iptables=false`、`ip6tables=false`；rootless 启动器指定 `rootlesskit --net=host`，其 daemon config 同样关闭 bridge/iptables。临时 bridge 只能到本机网关，Docker 报告 IPv4 forwarding disabled；slirp4netns 单独测试已通过 | 获得 sda44 写入授权后调整 daemon 和 RootlessKit 配置，再验收容器外网与发布端口 | 待决定（需授权修改 sda44） |

## 登记规则

- 新增一条技术债时同时写明证据位置；结论只写在一处，别处引用编号。
- 还清一条时在本表保留记录，状态改为 `已还清（日期，证据）`，不要删行。
