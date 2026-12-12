# 技术债登记表

凡是“先绕过去、以后要还”的做法都在这里登记；不在表里的临时做法不允许存在。
每条写清：是什么、为什么现在这样做（带证据）、怎样才算还清。

状态取值：`待还清`（有明确下一步）、`长期`（本板的持久性带外补丁，除非上游收编）、`待验证`（只能上机回答）、`待决定`（等用户表态）。

| # | 内容 | 类型 | 为什么现在这样做 | 还清条件 | 状态 |
|---|---|---|---|---|---|
| TD-01 | arm64 用编进内核的 DTB 顶替 bootloader 传入的原厂 DTB。带外 Kconfig 选项 `BUILTIN_DTB` / `BUILTIN_DTB_NAME`（补丁 0001）。只从原厂 DTB 取 ramdisk 位置，并把那块内存保留 | 带外补丁 | bootloader 从 `dtb` 分区读入原厂 DTB 交给内核，它描述的是 3.10 内核；v7.3.8 的 arm64 没有内建 DTB 选项（riscv/loongarch 有） | 上游接受 arm64 版 `BUILTIN_DTB`，或本板不再需要主线 DTB。副作用：`/sys/firmware/fdt` 显示的是内建树；早期 CPU 特性覆盖参数（`arm64_sw`）仍从原厂 DTB 的 bootargs 解析 | 长期 |
| TD-02 | 定时器改读物理计数器 CNTPCT，并把定时事件切到物理非安全 PPI（补丁 0002，Kconfig `ARCH_TIMER_REGISTERS_NOT_FW_CONFIGURED`，限定 `ARCH_EXYNOS`） | 带外补丁 | Exynos 7420 的固件在 EL1 进入内核且不保证各核 CNTVOFF 一致，Galaxy S6 主线项目实测时间戳乱跳、RCU 全停（`ref/community-s6/`）；原厂 DTB 也写 `use-physical-timer`。**本机 bootloader 是否配置 CNTVOFF 未验证** | 上游收下“arm64 也识别 `arm,cpu-registers-not-fw-configured`”的提案（`ref/timer-patches/`）并补上 CNTPCT 读取条目。代价：vDSO 时钟走系统调用 | 长期 |
| TD-03 | `aclk_peric0_66` / `aclk_peric1_66` 标记 `CLK_IS_CRITICAL`（补丁 0003） | 带外补丁 | 7420 上 PERIC 接口时钟被关后再访问 CMU PERIC 寄存器会挂总线；Galaxy S6 项目同样修改 | 上游收编。本机上是否仍然必要由 TD-05 的还清过程回答 | 长期 |
| TD-04 | 启动参数 `maxcpus=1`：首版只开一个核 | 临时规避 | 没有 UART、屏幕不可用，首个实验只回答“USB 设备模式能否起来”；经固件 PSCI 拉起其余 7 核（含 A53 簇）是另一组未知量 | 第一次 USB 联通后，单独做一次“去掉 `maxcpus=1`”的实验，应看到 8 个 CPU | 待还清 |
| TD-05 | 启动参数 `clk_ignore_unused` | 临时规避 | late_init 关闭未使用时钟可能让某块 IP 失去时钟后挂死 AXI（S6 项目结论）；postmarketOS 的 7420 板级也带着它 | 逐类排查后去掉：先确认 TD-03 生效，再观察 `clk_summary` 里 USB/PERIC 相关时钟的 enable count | 待还清 |
| TD-06 | 启动参数 `pd_ignore_unused` | 临时规避 | 同上；7420 的通用电源域上电序列不完整，断电后未必能恢复（S6 项目的 GPU 事故） | 单独实验去掉；出问题则改为在设备树里给对应节点摘掉 `power-domains` | 待还清 |
| TD-07 | 启动参数 `nohz=off` | 临时规避 | Galaxy S6 项目记录 8 核 SMP 需要它，否则 nohz 模式挂死 | TD-04 还清后单独实验开启 NOHZ | 待还清 |
| TD-08 | UFS 控制器节点保持 `disabled`，驱动已编入（用户决策 2026-12-12） | 有意搁置 | 先把 USB 这条唯一通道跑通；S6 项目的裸机加载链上 UFS PHY 符号时钟能挂死主机 | USB 联通后，补 `vcc/vccq/vccq2-supply`，单独做一次启用 `&ufs` 的实验 | 待还清 |
| TD-09 | USB 限速 `maximum-speed = "high-speed"` | 临时规避 | 首版不碰 USB 3 PHY 的 super-speed 路径，先验证枚举与网络 | HS 联通后单独实验去掉该属性 | 待还清 |
| TD-10 | TMU 节点 `disabled`，`CONFIG_EXYNOS_THERMAL` 关闭 | 临时规避 | 温区 critical 阈值 115 °C；读数异常会直接关机，而本板看不到任何提示 | 单独实验启用 TMU，读数合理后再开温控 | 待还清 |
| TD-11 | 内存只声明到 `0xe1000000`（约 2.51 GiB） | 保守取值 | 原厂 DTB 在顶部划分了一串堆：`0xe1000000` 的 `mipi_lli`（与基带共享）、`0xe1f00000` 的 secure 堆、`0xe2000000` 的 `common` 等，并 memreserve `0xf9900000` 以上 | 上机后逐个实验把非 secure 且不用的堆收回 | 待验证 |
| TD-12 | ramoops 固定放在 `0x60000000`，1 MiB | 有意取值 | 该地址远离 bootloader 装载区（kernel `0x40080000`、ramdisk `0x42000000`、DTB `0x48000000`） | 热复位后 `/sys/fs/pstore` 能读到上一次的 console 才算成立；冷上电丢失是预期行为 | 待验证 |
| TD-13 | boot 镜像头 `id` 字段按 AOSP 算法填写，原厂镜像的 id 无法复现 | 已知差异 | 原厂 id `75b1a011…` 与 AOSP 算法不符；原厂镜像是 Magisk 改过的，id 很可能是改之前留下的 → bootloader 不校验（推断）。镜像内未见相关字符串 | 上机启动成功即证明不校验 | 待验证 |
| TD-14 | `panic=10`：panic 后 10 秒热复位 | 有意取值 | 让 panic 不停在原地，且热复位能保住 pstore | 测试镜像刷进 `bootimg` 后 panic 会形成重启循环，需要按键进 fastboot 才能脱身；届时应改为直接复位进 fastboot（TD-16） | 长期 |
| TD-15 | BusyBox 用现成的 Ubuntu 静态二进制（1.37.0，`1:1.37.0-7ubuntu1`），不是从源码构建 | 临时取材 | 本机无 arm64 工具链；哈希固定为 `c2f279d1…ec02` | 在沙箱里从源码构建并固定配置 | 待还清 |
| TD-16 | 主线内核无法让设备直接回到 fastboot（`reboot bootloader`） | 缺失能力 | bootloader 有 `boot_mode` 寄存器路径（`Auto enter bootloader`），但取值未知；原厂 3.10 内核源码未取得 | 读出 uboot 里的判定值或取得下游内核源码后，在设备树里加 `syscon-reboot-mode` | 待还清 |
| TD-17 | 看门狗未启用 | 有意搁置 | 原厂看门狗在 `0x10020000`（`samsung,s3c2410-wdt`），主线 `exynos7.dtsi` 的在 `0x101d0000` 且默认禁用；时钟配错会变成复位循环。U-Boot 镜像里没有运行看门狗的迹象（推断） | 需要挂死自动复位时再启用，先确认地址、时钟与复位类型 | 待还清 |
| TD-18 | A53 簇没有 PMU 节点 | 有意省略 | 只影响 A53 核上的 perf 计数，不影响启动 | 需要性能分析时补 `arm,cortex-a53-pmu` | 待还清 |
| TD-19 | 调试串口保留为控制台，但本板没有引出 | 有意保留 | 作为 `/dev/console` 的落点，并让同一镜像可用于焊了测试点的板子 | 不需要 | 长期 |
| TD-20 | 带外修改要求 `CONFIG_EFI` 关闭 | 约束条件 | EFI stub 改写的是内存里的那份 DTB，内建 DTB 路径下看不到 | TD-01 还清后自然解除 | 长期 |
| TD-21 | `/init` 里 `dmesg -w` 不确定该 BusyBox 是否支持，启动后检查进程，已退出就改读 `/dev/kmsg` | 待验证 | 该二进制把帮助文本压缩存放，无法从字符串判断；回退逻辑已在主机上用 dash 验证（`tools/test-init.py`） | 上机后看 `/tmp/dmesg.log` 的格式 | 待验证 |
| TD-22 | `CONFIG_VT` 仍为开 | 已知取舍 | 非 `EXPERT` 下该选项不可关闭，没有显示驱动时只是多占几十 KB | 不需要 | 长期 |
| TD-23 | USB 只提供一个配置：NCM 网络 + ACM 串口。RNDIS 需要改启动参数 `gadget=rndis`（在内建 DTB 里，需重新编译） | 临时取舍 | macOS 面对多配置设备的选择规则不确定；NCM+ACM 是这台 Mac 上另一台设备验证过的组合；macOS 没有 RNDIS 驱动 | 首版联通后，单独实验第二个配置，或改成主机可选的方案 | 待还清 |
| TD-24 | panic 日志（pstore）只有下一次仍由主线内核启动时才读得到 | 已知限制 | 原厂内核的 ramoops 用 ECC 且地址由 ION 动态分配（`stock.dts`），读不了我们的区域。内存启动（`fastboot boot`）失败后会回 Android，日志丢失 | 把测试内核刷进 `bootimg` 后可读；或拿到 UART | 待验证 |
| TD-25 | telnet 与 USB 串口都是无密码 root | 有意为之 | 调试用镜像，只在点对点线缆上使用 | 离开 bring-up 阶段前去掉 | 长期 |
| TD-26 | 内核目前只有本机 clang 构建的版本；用户定的正式环境是 instabox（GCC） | 待决定 | instabox 未登录；本机 LLVM 23 交叉编译已端到端跑通，用作补丁可编译性验证 | 用户登录 instabox 后用 `tools/sandbox-build.sh` 出 GCC 版；或用户确认直接用 clang 版上机 | 待决定 |
| TD-27 | `/init` 只在主机上用 dash 验证过控制流 | 待验证 | 主机上没有可执行 arm64 BusyBox 的环境，也没有 USB 设备控制器仿真 | 上机即为验证；出错时看 pstore（TD-24） | 待验证 |
| TD-28 | 硬挂死（如 AXI 总线挂死）不留任何痕迹，也不会自动恢复 | 已知限制 | 没有 UART；看门狗未启用（TD-17） | 启用看门狗，或拿到 UART | 待还清 |

## 登记规则

- 新增一条技术债时同时写明证据位置；结论只写在一处，别处引用编号。
- 还清一条时在本表保留记录，状态改为 `已还清（日期，证据）`，不要删行。
