# Ubuntu 生命周期修复与回归（2026-12-15）

本文件记录 r52–r55 生命周期回归；其后 r55 Wi-Fi Oops 与 r57 驱动修复、
普通重启及 Fastboot 往返结果见 [Wi-Fi 修复记录](wifi-recovery-2026-12-15.md)。

## 范围与判据

接手基线为 r52，内核 source id `308ca7a`，镜像 15,904,768 B，
SHA-256 `e9c68799e3cc19125a5fdbcba4ae9691f9a993f9c64a18a3bc11119ea9d5694d`。
运行中 UFS 为 running、systemd 为 running；sda26 大小 25,165,824 B，
按镜像实际长度回读与本地 r52 一致。

1. r53 仅改变控制台：`console=ttyGS0 console=tty0 systemd.log_target=kmsg`。
   保留单核、Wi-Fi、看门狗和原 r52 initramfs。先验证 `/dev/console`
   落到虚拟终端，再在 **没有 USB ACM 读者** 的条件下执行普通
   `systemctl reboot`。启动 ID 必须变化，SSH、UFS、Wi-Fi、systemd
   必须恢复；若仍卡在 tty write，控制台假设不充分，停止重试并取证。
2. r54 只修复 initramfs 的 userdata bind 目标；r55 单独修复 helper 在
   switch_root 后的可执行性。之后分别收口 systemctl 命令入口和 keepalive
   单元。HOTPLUG_CPU/KEXEC 配置另行核对；启用配置不等于 CPU 热插拔或
   kexec 已真机通过。
3. 从 Ubuntu 完成 Linux → Fastboot → Linux；主机只轮询 `fastboot devices`，
   识别指定目标后立即 reboot，不执行 getvar。以 Fastboot 实际枚举、
   reboot 响应和新的 Linux 启动 ID 为通过判据。
4. 在 Ubuntu 的 /data/pro5 新建 stay-init.flag 后普通重启，自动检查新启动
   ID、PID 1 为 init、uptime 超过 50 秒、旗标存在且内核日志记录留在
   initramfs。随后清除本工具创建的旗标，触发 /run/boot-ubuntu，验证
   同一启动内 systemd 接管并恢复 UFS/SSH。已有旗标时拒绝覆盖。

固件镜像写入仅限 sda26，写前核对运行版本、UFS、分区大小、候选大小和摘要，
写后按实际镜像长度回读。sda27 与 misc 不写入。软件热重启结果与
断电冷启动结果分别记录；本轮软件验收不冒充冷启动验收。
Ubuntu 命令入口和 unit 配置的修复位于 sda44 用户数据中的 rootfs，
不改变其他固件分区；unit 改动前在设备 userdata 中保留备份。

原始输出放在忽略的 `out/lifecycle-20261215/`，文档只引用不含本机唯一
数据的结果。当前不推送或发布。

## 基线观测

r52 本次 `systemd-analyze time` 为 38.333 s kernel + 3.517 s userspace，
总计 41.851 s。零 failed units，`/sys/class/tty/console/active` 为 ttyGS0。
这次没有复现交接文档 D6 的 3–4 分钟启动耗时；不据单次读数改启动逻辑。

## 结果

### r53

- 镜像 out/pro5-auto-r53-console.img，内核 source id aca3a38，
  15,904,768 B，SHA-256
  952ca10d54d8cf08322f3b5cc40f9d7197383879af7d2b9f25bb3ea74b590b60。
  仅更改控制台启动参数；DTS 检查通过，镜像内核、DTB、initramfs 回读
  一致，initramfs 六种 dash 场景全部通过。
- 写入前确认 r52、UFS running、sda26 为 25,165,824 B；写入后按镜像
  长度回读 SHA-256 一致。只写 sda26。
- 不打开 USB ACM 串口执行 systemctl reboot，boot ID 已变化。新内核为
  7.3.8+aca3a38-dirty，活动控制台包含 tty0，systemd 与 UFS 均正常。
- 用直接 USB Fastboot 访问识别设备并执行 fastboot reboot，返回
  OKAY。再次启动后内核、systemd、UFS 和 Wi-Fi/USB 网络正常。
  sda26 回读与 r53 候选一致。
- 最终 Ubuntu 根目录中 /dev/pro5-reboot 是 0 字节普通文件，
  /bin/pro5-reboot 与 /usr/local/sbin/pro5-reboot 均不存在。当前
  Fastboot 往返使用已校验的临时 helper，因此持久入口仍需修复。

原始构建日志和串口归档只保存在忽略的 out/lifecycle-20261215/。

### r54

- 只改 initramfs：把 userdata bind 目标从原根树路径改为即将成为新根的
  /mnt/ubuntu/data。内核 source id 仍为 aca3a38，initramfs SHA-256
  6f22afb30e29e710e35bfa47ef6e884b904ebe10765da8244129e30475848709。
- 设备端隔离 mount namespace 对照证明旧目标不会出现在已 bind 的根目录视图，
  新目标可见 userdata；dash init 控制流 6/6 通过，boot image 回读通过。
- 镜像 out/pro5-auto-r54-data-bind.img，15,904,768 B，SHA-256
  1253755168f8fab54fe927bdccfb199cffda5406ff235f0b3da50a901708ecbb。
  写前确认 r53、UFS running、sda26 容量和候选大小/摘要；只写 sda26，
  写后按镜像长度回读一致。
- 不打开 USB ACM 串口执行自动化 normal-reboot 检查，boot ID 已变化；
  systemd 与 UFS 正常。最终系统中
  /data 是 /dev/sda44 的 ext4 挂载点，54 GiB 总量、40 GiB 可用，时钟锚点
  和 boot.log 可见。
- r54 启动日志确认 initramfs 曾成功 bind helper，但 switch_root 后
  /dev/pro5-reboot 仍是 0 字节文件。这是下一轮独立修复项。

### r55

- 只改 helper 暴露方式：将二进制复制到持久的 devtmpfs 路径
  /dev/pro5-reboot 并 chmod 755，最终根目录检查该文件可执行。
  initramfs SHA-256 为
  2c767cb3b0fa67f713fe6f98e167d35cd7b878bba1ddf64d38540af579a85b3c；
  dash 控制流 6/6 通过，镜像回读通过。
- 镜像 out/pro5-auto-r55-pro5-reboot.img，内核 source id aca3a38，
  15,904,768 B，SHA-256
  bd766fefc77c3393041378e8724a342f039e76016a260fad5a71eb0ba94a6a83。
  写前核对 r54、UFS running、sda26 大小和候选摘要，写后按实际长度
  回读一致。只写 sda26。
- 自动 normal-reboot 通过，boot ID 已变化，UFS 与 systemd 均为 running。
- 最终系统的 /dev/pro5-reboot 为 1048 B 可执行文件，SHA-256
  fcbcf19352fc1e63bfde6721ff2daf8261b20184c50d9c73d95aa2ff473b634b，
  与构建产物一致；日志确认复制到 devtmpfs，且在 Ubuntu /dev 中可见。
- 使用 tools/lifecycle-check.py 自动运行 /dev/pro5-reboot fastboot，
  主机识别指定设备后立即 fastboot reboot，返回 OKAY，脚本退出码为 0。
  设备以新的 boot ID 返回；内核版本正确，UFS/systemd
  running，根目录来自 sda44，活动控制台为 ttyGS0 和 tty0。
  全程未打开 USB ACM 串口。

### Ubuntu 用户态与逃生入口

- tools/configure-ubuntu-lifecycle.sh 提供三个分离动作：aliases 补齐
  reboot/shutdown/poweroff/halt → /usr/bin/systemctl；helper 提供
  /usr/local/sbin/pro5-reboot → /dev/pro5-reboot 的 PATH 入口；keepalive
  只将 unit 中错误的 2>\&1 改为 2>&1。已有不同文件时拒绝替换；
  unit 写入前 systemd-analyze verify 通过，原 unit 和误创建的空文件
  /&1 保存在设备 /data/pro5/lifecycle-backups/ 下。
- 四个 systemd 命令别名分别显示正确 usage；实际运行 /usr/sbin/reboot
  后 boot ID 变化，UFS/systemd 恢复 running。
- keepalive 修正前 SHA-256
  3879e9b385ff810cfb72408483a095b7287442a8d656d09a5f2a0576c2a09e0e，
  修正后为 777c0b027cafc38646d81a3609275a43db86a9d6053191597b7d381e73e2fbd5。
  daemon-reload 与 restart 通过，ExecStart 中的重定向为 2>&1，
  原误生成的 /&1 已归档，后续启动后未再出现。
- tools/lifecycle-check.py initramfs-roundtrip 自动从 Ubuntu 创建
  stay-init.flag、普通重启、检查旗标实际生效，然后清旗标并触发交接。
  boot ID 变化；uptime 51 秒时 PID 1 仍为 init，dmesg 持续报告
  stay-init.flag。清旗标后同一 boot ID 中 systemd 接管，
  SSH、UFS、最终根目录均通过检查。测试结束旗标不存在，普通开机路径恢复。
- 运行 pro5-reboot 无参数显示 usage（返回 1），PATH 入口可用；
  /dev/pro5-reboot 文件摘要未变，keepalive 在上述重启后保持 active，
  systemctl --failed 为空。sda26 末次按 15,904,768 B 回读仍与 r55 一致。

### 启动耗时与 USB SSH

- r55 的普通重启测得 32.933 s kernel + 2.880 s userspace = 35.813 s。
  systemd-analyze blame 首项为 journald（1.106 s）；关键路径为 journald、
  journal-flush、tmpfiles、dbus、wpa_supplicant、ssh，没有 90 秒等待。
  D6 的数分钟启动未复现，保持现有 30 秒人工逃生宽限，不据此缩短。
- 逃生旗标测试人为延长 initramfs 停留，本次总耗时 65.660 s，其中
  userspace 2.836 s；这个数字不能作为普通自动启动性能。
- r55 下 USB ECM SSH 与 Wi-Fi SSH 都已连通。未复现 D10 的连接即断，
  因而只记录通过的场景，不宣称历史 USB 故障根因已修复。

## 自动化复用

从工作区运行；HOST 和 SERIAL 使用操作者本地的连接信息。脚本不把这些
参数写入仓库。Fastboot 往返必须在具备直接 USB 访问权限的主机环境执行。

```sh
python3 -I tools/lifecycle-check.py status --ssh-target root@HOST
python3 -I tools/lifecycle-check.py normal-reboot --ssh-target root@HOST --kernel aca3a38
python3 -I tools/lifecycle-check.py initramfs-roundtrip --ssh-target root@HOST --kernel aca3a38
python3 -I tools/lifecycle-check.py fastboot-roundtrip --ssh-target root@HOST --kernel aca3a38 \
    --fastboot-serial SERIAL --reboot-command '/dev/pro5-reboot fastboot'
ssh root@HOST 'sh -s aliases' < tools/configure-ubuntu-lifecycle.sh
ssh root@HOST 'sh -s helper' < tools/configure-ubuntu-lifecycle.sh
ssh root@HOST 'sh -s keepalive' < tools/configure-ubuntu-lifecycle.sh
```

initramfs-roundtrip 拒绝覆盖已有的 stay-init.flag；测试后尝试清理自己的旗标
并交接。SSH 彻底不可达导致清理无法确认时，脚本报错，下一次重启前必须
通过 USB 网络检查旗标。它不修改 misc 或 recovery。

## 未完成与下一步

- 截至 r55 记录时尚未做物理断电冷启动验收。之后切换至 r57 并完成
  Wi-Fi 长时采样；当前 r57 冷启动状态见 [最新交接](HANDOFF-2026-12-15.md)。
- check-kconfig.sh 的旧 BRCMFMAC_PCIE=n 判据与当前 PCIe Wi-Fi 实现冲突，
  已改成要求启用，并补上 ECM/ACM 和 VT 判据。其余六项服务器配置差异
  未在本轮混改内核，见技术债 TD-37。
- SMP/TMU、KEXEC、HOTPLUG_CPU 尚未启用或验证；不能据配置建议宣称以后
  不必刷写。看门狗移交和 Wi-Fi 保活规避亦未还清，见 TD-38/TD-39。
  后续开核前先核对实际 clocksource 与 TMU 数据，旧耦合文档的解释不能
  替代新一轮测量。
