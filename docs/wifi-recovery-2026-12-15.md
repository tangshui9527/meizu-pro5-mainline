# Wi-Fi 故障与驱动生命周期修复（2026-12-15）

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
