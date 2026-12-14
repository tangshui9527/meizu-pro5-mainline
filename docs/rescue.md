# 救援模式（rescue mode）

最后更新：2026-12-14（CST）｜救援模式验收基线：r25。当前 `sda26` 运行 r34，Linux/Fastboot 软件往返已验收；`sda27` 仍为未通过启动验收的 r26，misc BCB 未修改。不要通过 BCB 选择 recovery。

---

## 1. 设计

同一份 boot 镜像写进两个分区：

| 分区 | 用途 | u-boot 入口 |
|---|---|---|
| `sda26` bootimg（24 MiB） | 正常启动 | 默认 |
| `sda27` recovery（32 MiB） | 救援启动 | misc 的 BCB 命令字为 `boot-recovery` |

u-boot 启动时读 `sda3`（misc，256 KiB）开头的 bootloader control block（BCB）。命令字为 `boot-recovery` 时，它引导 recovery 分区，并在内核 cmdline 里加 `androidboot.mode=recovery`。

`initramfs/init` 用这个参数判定模式：

- `RESCUE=1`：不 chroot、不启 sshd；仍然配置 USB ECM（`172.16.44.1/24`）、`telnetd` 23、`udhcpd`、cgroup2、串口 shell；`sda44` 照常挂到 `/data`，方便修 boot 或 userdata。
- `RESCUE=0`：正常模式，bind 挂 `/proc /sys /dev /dev/pts /sys/fs/cgroup` 后 chroot 到 `/data/ubuntu-root`，拉起 sshd 22。

两个模式共用同一套守护：`telnetd`、`udhcpd`、串口 shell、`sshd` 都由 PID1 循环检查并重新拉起；watchdog 照常喂。

## 2. 进入与退出

**软件入口（已验证）：**

```sh
rescue-enter          # 往 /dev/sda3 前 32 字节写 boot-recovery
# 然后人工断电 5 秒再上电（不用按任何键）
```

串口日志出现：

```
pro5-init: mode: RESCUE (booted from the recovery partition)
```

退出：

```sh
rescue-exit           # 清零 /dev/sda3 前 512 字节
# 再断电重上电
```

BCB 是**粘性**的：设了不清，每次上电都会进救援，不是一次性的。

**按键入口：** 按住音量上键插电**未验证**；音量下键已实测进 fastboot。u-boot 字符串里只找到 BCB 路径，没有找到按键进 recovery 的判定。

**fastboot 入口：** 走不通。这台 u-boot 的 fastboot 不暴露 misc（`fastboot erase misc` 返回 `partition does not exist`），`fastboot boot` 也不支持。

只剩 fastboot 时的恢复链：

```sh
fastboot flash bootimg out/pro5-rescue-r25.img
# 正常上电 → 系统起来后执行 rescue-enter → 再断电上电
```

## 3. 验收（2026-12-14，r25）

| 项目 | 实测结果 |
|---|---|
| 正常模式判定 | `/proc/cmdline` 无 `androidboot.mode`；日志 `mode: normal` |
| 串口 shell | `echo SERIAL_SHELL_OK; tty` → `SERIAL_SHELL_OK` / `/dev/ttyGS0`；`exit` 后自动重挂，`RESPAWNED_OK` |
| telnetd | root shell 可登录；`kill` 后 3 秒重建，PID `105 → 426`，日志 `telnetd started on port 23` |
| udhcpd | 单实例，`ps` 计数 1；`kill` 后重建，PID `102 → 400`，`/tmp/udhcpd.pid` 同步更新 |
| cgroup2 | `/sys/fs/cgroup` 与 chroot 内均为 `cgroup2 rw` |
| sshd | `SSH-2.0-OpenSSH_10.2p1 Ubuntu-2ubuntu3.8`；listener PID `117 → 555`，`/proc/<pid>/root → /data/ubuntu-root` |
| 端口 | `0.0.0.0:22`、`:::22`、`:::23` 均在 LISTEN |
| userdata | `/dev/sda44` 挂 `/data`，53.5 G 容量，25% 使用 |
| rescue 辅助脚本 | `/bin/rescue-enter`（640 B）、`/bin/rescue-exit`（374 B）可执行 |
| BCB 写入/清除 | 写入后 hexdump 为 `62 6f 6f 74 2d 72 65 63 6f 76 65 72 79`（`boot-recovery`）；清除后全零 |

**尚未验收：** 真正冷启动进入 `RESCUE=1`（需要人工断电一次）。BCB 写入、u-boot 读取路径和 recovery 分区内容都已验证，但 `androidboot.mode=recovery` 的实际传递只差这一次上电。

## 4. 构建与刷写

```sh
sh tools/build-initramfs.sh out/busybox-static initramfs
sh tools/build-test-image.sh \
  out/host-build/Image \
  out/host-build/exynos7420-meizu-pro5.dtb \
  out/pro5-rescue-r25.img
```

r25：15,454,208 B，SHA-256 `12038fec3bde6270a7088df9858705408ccb2c1f77a848cb0a971435c3154905`。

设备侧写入两个分区并回读校验：

```sh
dd if=/r25.img of=/dev/sda26 bs=4096 conv=fsync
dd if=/r25.img of=/dev/sda27 bs=4096 conv=fsync
dd if=/dev/sda26 bs=4096 count=3773 | sha256sum
dd if=/dev/sda27 bs=4096 count=3773 | sha256sum
```

两个分区回读的 sha256 均与镜像一致。

fastboot 刷写注意：现代 fastboot 37 会在 `getvar` 阶段挂住；本机已验证 platform-tools 28.0.2，在干净上电后的 fastboot 状态直接 `flash`，不要先跑 `getvar`。同一次会话里连续刷第二个大包可能在 Sending 阶段挂住，挂住后只能断电重来。

## 5. 注意

- 救援模式没有 Ubuntu 用户态，也没有 sshd。要修 rootfs，可在救援 shell 里手动 bind 挂 `/proc /sys /dev` 后 `chroot /data/ubuntu-root`。
- 救援模式仍喂 watchdog（30 秒），不会因为空闲被复位。
- 设备侧 misc 备份：`/r3-misc-backup.img`（262,144 B，原始内容全零）。
