# Ubuntu 直引导（hand-over）机制

从 r51 引入、r52 起成为默认行为的 initramfs → systemd 直引导机制。本文记录设计、验收数据与踩坑。

## 机制

initramfs 的 init（PID 1）在完成 USB gadget、telnetd/sshd、WiFi 三段监督器启动后，进入主循环。r51（手动）与 r52（自动）的区别只在主循环的触发条件：

- **r51**：轮询 `/run/boot-ubuntu`，旗标存在才 pivot。
- **r52**：开机宽限期 `GRACE=30s`（从主循环启动计时，`/proc/uptime` 差值）到期后自动 pivot；`/run/boot-ubuntu` 手动旗标仍可立即触发；rescue 镜像（cmdline `androidboot.mode=recovery`）永不 pivot。

pivot 动作（`do_pivot`）：

1. `: > /run/halt-supervisors` 通知 telnetd / sshd 监督循环退出（防孤儿重生抢端口）；
2. `killall telnetd sshd udhcpc` 释放 22/23 端口给 systemd 的 ssh.socket；
3. 看门狗 timeout 拉到 120s；
4. `mount --bind $ROOT /mnt/ubuntu` 后 `exec switch_root /mnt/ubuntu /lib/systemd/systemd`；
5. 同时把 userdata 分区 bind 回 rootfs 的 `/data`，让 Ubuntu 能种植持久逃生旗标。

失败路径：bind 失败 → 记 kmsg、清旗标、退避 5s 后回到主循环（留在 initramfs，可 telnet）。

## 逃生舱（三层）

1. **rescue 镜像**：BCB 指到 recovery 分区时 init 以 RESCUE=1 运行，永不 pivot，busybox 环境完全独立。
2. **持久旗标 `/data/pro5/stay-init.flag`**：存在时本机这次开机留在 initramfs。两个世界路径一致：init 视角 `/data/pro5/...` = userdata 根；Ubuntu 视角经 bind 后同样是 `/data/pro5/...`。
3. **手动旗标 `/run/boot-ubuntu`**：telnet 里 touch 即立即 pivot（跳过宽限期）。

## 看门狗

- 驱动 probe 时经内核 cmdline 武装（30s）。
- init 在 pivot 前 fork 的喂狗循环（fd 3 > /dev/watchdog，5s 一次）**随 exec 存活**，以孤儿身份被 systemd 收养，持续喂狗——这是刻意设计。
- 副作用：systemd 自己的 `RuntimeWatchdogSec=120s` 打不开 `/dev/watchdog0`（EBUSY），journal 周期性报错，无害；狗始终有人喂，任何用户态僵死最终触发热复位回 initramfs。

## r51 验收记录（2026-12-14）

触发方式：telnet `touch /run/boot-ubuntu` → 3s 轮询命中 → pivot。验收结果：

- PID 1 = systemd；`systemctl is-system-running` 最终 **running**，零 failed 单元。
- ssh.socket / ssh.service / pro5-keepalive 全部 active；wlan0 保持 192.168.31.5（工厂 MAC 静态租约），USB ECM 172.16.44.1 存活。
- systemd 启动总耗时 **3min26s**（kernel 1min55s + userspace 1min31s）。

踩坑与修复（均已固化到 r52）：

1. **旧 sshd 霸占 22 端口**：initramfs 时代的 chroot sshd 随 switch_root 存活，systemd 的 ssh.socket 绑定失败（EADDRINUSE → ssh.service "Dependency failed"）。修复：杀旧 sshd 后 systemd 立即接管（新 sshd `-D` 前台模式、PPID=1）。r52 在 pivot 前统一清场。
2. **chroot 旧视角假象**：pivot 后经由旧 sshd 会话进入的 shell，chroot 根指向磁盘上昨天的陈旧 `/run`（含昨天测试的 socket 文件），`systemctl` 报 "not booted with systemd as PID 1"，纯属视角问题。真相查看技巧：`chroot /proc/1/root systemctl ...` 借 PID 1 的真实根目录。
3. **serial-getty@ttyGS0**：ECM gadget 无串口功能，设备单元等 90s 超时拖慢开机并贡献 degraded。已 mask。
4. **孤儿喂狗**：见上文看门狗一节。

## r52 变更清单

- 主循环：宽限期 30s 自动 pivot；rescue 模式、持久旗标、手动旗标三路分流。
- telnetd / sshd 监督循环支持 `/run/halt-supervisors` 退役旗标。
- pivot 前 killall telnetd/sshd/udhcpc，端口干净移交。
- userdata bind 回 rootfs `/data`（含 clock.epoch 锚点，两世界同路径）。
- pivot 失败退避 5s。

镜像：`out/pro5-auto-r52.img`，15904768 字节，sha256 `e9c68799e3cc19125a5fdbcba4ae9691f9a993f9c64a18a3bc11119ea9d5694d`，已刷 sda26 并按实际尺寸读回校验一致。

## 已知待改进

- 孤儿喂狗让"systemd 僵死"不复位（狗被喂着）——若要 systemd 拥有看门狗，需喂狗循环检测 `/proc/1/comm` 为 systemd 后退出并触发一次 daemon-reexec，暂缓。
- systemd 启动 3 分半偏慢，后续可分析 userspace 慢点（udev coldplug 嫌疑最大）。
- WiFi 空闲掉链根因未修，仍靠 5s 扫描保活压制（systemd 侧 pro5-keepalive.service）。
