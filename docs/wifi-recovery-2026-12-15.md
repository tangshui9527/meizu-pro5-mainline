# Wi-Fi 故障与驱动生命周期修复（2026-12-15）

## r63 吞吐基线与 r64 中断候选

r63（7.3.8+e4a5da6-dirty）关联 2.4 GHz channel 3、HT20，信号约
-47 至 -56 dBm。PCIe 端点链路是 Gen1 x1；IRQ 41 的计数仍停在
100000，Wi-Fi 由 50 ms 的 D2H 轮询维持。用户报告约 1.08 GB /
7 分钟、平均约 2.4 MB/s，但测试时间和方向未明确。

另做局域网原始 TCP 测试，控制连接经 USB SSH，数据经无线 AP；每方向
32 MiB，设备 Python socket 为服务端，主机为客户端。下面“上行”指
Pro 5 → 主机，“下行”指主机 → Pro 5；单位 MiB/s。它绕开磁盘和 SSH
加密，但两端均经 AP，单次结果受无线占用和速率调整影响。

| r63 power save | 上行 | 下行 | 设备 CPU busy（上行/下行） |
|---|---:|---:|---:|
| off（首次） | 1.725 | 2.463 | 1.7% / 0.9% |
| on | 1.808 | 1.972 | 0.8% / 0.9% |
| off（再次） | 1.876 | 4.669 | 1.2% / 2.0% |

关闭省电有改善下行的迹象，但两次 off 的差异很大，尚不能把增益全部
归于省电。测试后已恢复 on；没有持久化网络配置。此测试不支持 CPU
饱和解释，也不能据此声称已经达到无线极限。

代码对照发现：本项目 `pci-exynos7420.c` 未注册主控制器 IRQ handler，
也未确认 ELBI 中断锁存；现有主线 `pci-exynos.c` 与魅族下游
`pci-exynos.c` 都有共享 IRQ handler，回写 W1C 状态并只启用 INTx
assert pulse。r63 只读取得 ELBI status pulse/level/special 为
`0x3 / 0x18 / 0x60028`，enable 为 `0x3fffff / 0x1f / 0xfc`，
说明主控制器仍沿用宽泛的固件掩码。它是待验证的根因线索。

r64 候选仅改变主控制器中断管理：屏蔽并清理旧状态，注册共享
handler，只启用 INTA–INTD assert pulse，在 handler 中确认已启用的
锁存位；保留 brcmfmac 轮询和 r63 其他配置。另修正文档与 DTS 的
定时器注释，不改变定时器属性。上机只写 sda26，核对状态、分区、容量、
镜像摘要并回读。通过判据是 IRQ 不再因 nobody cared 被禁用、传输时
计数继续增长、双向校验通过、日志无 Oops/RCU stall，再用同一 TCP
方法比较吞吐。失败保留日志后回退 r63；不据单次吞吐宣称根治。

实际验证：r64 source `4fc1bac`，镜像 17,104,896 B，SHA-256
`b3a9d234312356927cbfabb34f31362155cc14b155699ad6b052951a4671c12a`。
从 r63 核对运行内核、UFS、根分区、sda26 名称/容量与候选摘要后刷写；
整镜像长度回读摘要一致。普通重启返回 r64，boot ID 改变，UFS 与
systemd running，Wi-Fi 关联，CPU 仍只有 0 online。启动日志确认
“INTx pulse acknowledgment enabled on IRQ 41”；IRQ 41 与
`brcmf_pcie_intr` 共享计数从启动初期 1,358 增至测试后 67,676，未见
`nobody cared`、Oops、RCU stall 或 soft lockup。IRQ 持续计数说明共享
线已被确认处理；根控制器锁存是否是 r63 spurious 计数的唯一根因，仍需
更长观察。

r64 使用同一 32 MiB TCP 方法且 power save 开启：Pro 5 → 主机
3.413 MiB/s，主机 → Pro 5 3.042 MiB/s，长度与 SHA-256 校验通过。
同次 r63 power save 开启为 1.808 / 1.972 MiB/s。r64 关闭 power save
的一次结果为 0.332 / 4.102 MiB/s；随后 8 MiB 脚本自检（power save
已恢复开启）为 2.069 / 3.427 MiB/s。速率波动明显，关闭省电时关联
发送 PHY 速率曾为 24 Mbit/s；因此现有数据支持 r64 双向可用和 IRQ 恢复，
尚不能证明无线已满速或关闭省电的效果。脚本验证后把省电恢复为开启，
没有修改持久化网络配置。日志与测量保存在本地忽略目录 `out/`。

## r55 故障证据

r55（7.3.8+aca3a38-dirty）在约 40 分钟后失去 Wi-Fi，USB ECM SSH
仍可连接，systemd 和 UFS 仍为 running，单看生命周期状态会误以为正常。
Ubuntu 接管后 telnet 23 关闭属于既有设计，连接应使用 SSH 22。

当日 04:13:49 出现多条 brcmf_msgbuf_get_pktid Invalid packet id；随后
04:13:50 的 Oops 显示 brcmf_pcie_poll_work 在
brcmf_proto_msgbuf_rx_trigger+0x24/0x144 访问空地址 +0x70。wlan0 消失，
PCIe 端点仍在并绑定 brcmfmac，恢复过程重新请求了固件。之后 CPU 0
events 工作队列持续报告失速，其他工作大量堆积；USB 和 systemd 存活
不能据此视为健康。原始 journal 保存在本地忽略目录
out/wifi-recovery-20261215/r55-oops.log。

源码确认：新增的轮询和线程化中断会无锁消费同一组 D2H 环；而
brcmf_pcie_reset 只停中断，没有停止轮询，就调用 brcmf_detach 释放
drvr->proto。后一缺陷与 Oops 的空指针位置吻合；前者可能解释重复
packet ID，但尚无独立实验能证明它是固件最初故障的唯一原因。

## 修复范围与候选

- 补丁 0012 给 D2H 消费入口加 mutex，串行执行中断线程和轮询。
- reset 先停固件控制台 timer，把状态设为 DOWN，取消并排空 poll_work，
  再屏蔽和同步中断，最后拆协议对象及环缓冲区。
- poll_work 提前到 probe 中初始化，失败清理和后续固件恢复均使用
  同一个有效的 work 对象。
- tools/check-wifi.py 通过 SSH 检查关联、IPv4、UFS/systemd 和
  TAINT_DIE；支持重复采样并检查 boot ID 未变化，失败返回非零。

r56（source 6ec5883）先加入锁和 reset 停止顺序，恢复双通道 SSH，
sda26 回读通过；r57 再将 poll_work 初始化提前。r57：

| 项目 | 值 |
|---|---|
| 内核 | 7.3.8+cc972b4-dirty |
| 镜像 | out/pro5-auto-r57-wifi-recovery.img |
| 字节 | 15,904,768 |
| SHA-256 | eb1761123e23076cbbdd850f6b7384ead608feb2ab0a979f7b65b0d4baa49827 |

上机判据：只写 sda26，写后按镜像实际长度回读同摘要；新启动运行
上述内核，UFS/systemd running，双通道 SSH 可连，Wi-Fi 有载波及 IPv4，
TAINT_DIE 未置位，日志无新 Oops、无效 packet ID 或工作队列失速。
随后做 Wi-Fi 双向传输和普通重启回归。

## 已完成验证

- r57 的内核编译、内嵌 DTB / initramfs / boot 镜像回读通过；使用与
  r55 相同的 initramfs，主机 /init 六个场景通过。
- 从运行中的 r56 核对内核、UFS、sda26 的 bootimg 分区身份、容量、
  候选大小及摘要，再只写 sda26。写后和启动 r57 后均按 3,883 个
  4,096 字节块回读，摘要与表中镜像一致。
- r57 自动进入 Ubuntu，USB 与 Wi-Fi SSH 均可连接；连续三次、间隔
  20 秒健康采样通过，TAINT_DIE 未置位。
- Wi-Fi 上行与下行各传输 32 MiB，长度和 SHA-256 均一致。上行
  15.67 秒（2.04 MiB/s），下行 37.53 秒（0.85 MiB/s）；这是包含
  SSH 加密开销的一次功能测试，不是无线吞吐上限。
- r57 → r57 普通重启自动回归通过，boot ID 变化，返回上述内核，
  UFS/systemd running；日志在本地 r57-normal-reboot.log。
- r57 → Fastboot → r57 自动往返通过：主机识别设备，fastboot reboot
  返回 OKAY，新 boot ID 上 SSH 恢复，内核、UFS 和 systemd 判据通过；
  日志在本地 r57-fastboot-roundtrip.log。
- 新 Wi-Fi 检查器的三个 CLI fixture 通过：Ubuntu 正常但 Oops 加
  网卡消失、单独网卡消失都返回 1；健康关联场景返回 0。
- 随后经 Wi-Fi SSH 连续采样 42 次、间隔 60 秒，覆盖约 41 分钟；
  全部通过，内核仍为 7.3.8+cc972b4-dirty，Wi-Fi 保持关联并有 IPv4，
  未见 Oops，UFS/systemd 保持 running。完整输出在忽略的
  `out/wifi-recovery-20261215/r57-41min-soak.log`。

原始故障日志和本轮回归日志均保存在忽略的
out/wifi-recovery-20261215/。长时采样已跨过 r55 已知约 40 分钟的故障窗口；
固件故障注入、强制 reset 恢复、空闲掉链及无周期扫描保活的稳定性仍待验证。

自动健康检查示例（HOST 为操作者自己的 USB 或 Wi-Fi 地址）：

    python3 tools/check-wifi.py --ssh-target root@HOST --kernel cc972b4 --samples 3 --interval 20

## 验证边界

本轮没有改变 initramfs、启动参数、Wi-Fi 固件和扫描保活策略。
Broadcom debugfs reset 入口未编入，尚未做固件崩溃注入或强制 reset
回归；不能把启动恢复视为该路径已经真机验证。空闲掉链、中断风暴、
重复保活移除后的长时稳定性仍归 TD-39；本次 41 分钟采样只验证当前
保活配置。r57 物理断电冷启动已通过，具体健康项和 boot ID 见交接文档。
