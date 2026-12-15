# Linux 与 Fastboot 软件往返

2026-12-15：r55 已在 Ubuntu 最终根目录通过自动 Fastboot 往返，持久 helper
及工具用法见 [生命周期回归](lifecycle-2026-12-15.md)。下文保留 r29–r34 的诊断过程。

最后更新：2026-12-14（CST）。验收时设备运行 r34（7.3.8+4f1a1f2-dirty），UFS 为 running；sda26 为 r34，SHA-256 fc05709f5c4db7ed4cb02c504b7521b1e0164798d7a92bfb79588a91b657a7be；sda27 仍为 r26，misc BCB 未修改。

目标是让 Linux 从软件进入 Fastboot，并能在 Fastboot 执行 `fastboot reboot` 返回 Linux。真机验收时主机使用本地 platform-tools 28.0.2；该二进制不随仓库分发。首次切换成功后，后续开发不再依赖按键。

## 设计依据

- BusyBox 1.37 的 reboot applet 不会把位置参数传给 Linux 的 LINUX_REBOOT_CMD_RESTART2，因此单独执行 reboot bootloader 不会把目标传给内核。
- 原厂 M576 的 mach-m86.c 明确区分 fastboot/fb（INFORM4 低字节 0xfc）与 bootloader/bl（0xfe）。本机 U-Boot 分支也将 0xfc 送往 “Enter fastboot mode”，而 0xfe 走 “Auto enter bootloader”。旧设备树把 bootloader 错配为 0xfe，此前测试的不是 Fastboot 请求。来源：meizuosc/m576 2d3fa1ca1fbc8b52c75b2bcc3784b7e52085768 的 arch/arm64/mach-exynos/mach-m86.c；本机 U-Boot disassembly 来自 private/stock/uboot-sdb.img。
- 板级设备树用 syscon-reboot-mode 整字写 INFORM4（PMU 0x105c0810），Fastboot 映射 0xfc，bootloader 命令行映射 0xfe；随后由 syscon-reboot 写 PMU SWRESET（偏移 +0x400，值 1），复现原厂 m86_restart() 的顺序。
- /bin/pro5-reboot 是静态 ARM64 helper，直接调用 sync(2) 后再用 reboot(2) 发送 LINUX_REBOOT_CMD_RESTART2 和目标字符串。

## r29 真机观察（2026-12-14）

- r29 镜像 out/pro5-bootmode-r29.img（SHA-256 895de300bb16c89887271b99c2dff1bf228de08b3d3286b282551c90866b1b1e）已写入 sda26，分区前 15,454,208 字节回读哈希一致。看门狗硬复位后，设备以 7.3.8+615724c-dirty 启动。
- 从 Ubuntu chroot 调用 /proc/1/root/bin/pro5-reboot bootloader 后，只读 devmem 确认 INFORM4 为 0x010000fe，且 syscon-reboot-mode 已绑定。
- kernel_restart() 随后在 ufshcd_wl_shutdown() 中进入 ufshcd_suspend()，于 exynos_ufs_setup_clocks+0xe4/0x188 发生同步外部 abort。日志显示 sda 离线、sda44 ext4 journal abort 并转只读，硬件复位没有从这次重启路径完成。
- 停止 /dev/watchdog 喂狗后，硬件看门狗复位使 UFS 恢复为 running，设备重新启动 r29；INFORM4 低字节被清成 0x00。主机没有在整个 Fastboot 超时窗口内持续监听，因此本轮不能确认 Fastboot 是否曾短暂出现。
- r29 中 chroot 的 /dev/pro5-reboot 是空文件：initramfs 先把 helper bind 到 /dev，再用非递归 bind 把 /dev 映射进 chroot，helper 子挂载没有随之传入。

## r30 候选

- 新增补丁 0010-ufs-core-skip-host-suspend-during-system-restart.patch：SCSI 块设备已同步缓存后，系统重启不再对 UFS WLUN 执行会触发 abort 的 host suspend。
- helper 在发起重启前调用 sync(2)，并由 /init 再把 helper 直接 bind 到 Ubuntu chroot 的 /dev/pro5-reboot。
- 镜像 out/pro5-bootmode-r30.img，内核版本 7.3.8+8c43a41-dirty，大小 15,454,208 字节，SHA-256 38d6a027b9be811ed10ab088322aa4eb8a8aef726351a248146ab5f5b6f4cf7f。已在用户逐次授权后写入 sda26，完整镜像范围回读哈希一致。

## r30 真机结果（2026-12-14）

- r30 正常启动，UFS 保持 running；/dev/pro5-reboot 在 Ubuntu chroot 内为可执行文件。
- 两次调用 /dev/pro5-reboot bootloader 均发生一次启动周期并重新启动 Linux。第一次之前已启动主机 Fastboot 轮询，第二次使用高频 `fastboot devices` 轮询；两次都没有观察到 Fastboot 枚举。Linux 回来后仍为 7.3.8+8c43a41-dirty，UFS 为 running。按“相同失败第二次出现就停止”的规则，不再重复调用。
- 串口启动日志显示 syscon-reboot-mode 驱动已绑定。该版本没有在重启时记录命令匹配和写入结果，尚不能确定重启 notifier 是否收到 bootloader 字符串，也不能确定 U-Boot 收到的 PMU 值。
- 诊断时打开 /sys/kernel/debug/regmap/dummy-system-controller@0x00000000105c0000/registers 会遍历无效 PMU 地址；读取在 regmap_mmio_read32le 触发同步外部 abort，grep 进程退出。完整串口日志存于 out/pro5-r30-console-20261214.log，SHA-256 1c63eaab3152aeb29f494bbd0060c6f0e4622dab0c9d793c0bec35c062f86f46。之后重新观察到 r30 Linux 和 UFS running；无法确认该 abort 与后续重启的因果关系。不要再次读取这份 debugfs registers 文件。

## r31 诊断候选

- 新增补丁 0011-power-reset-log-reboot-mode-selection-and-readback.patch：重启 notifier 记录命令是否匹配及 magic；syscon 驱动记录 offset、mask、写入值、regmap 更新返回值及寄存器读回值。下一轮串口日志可区分命令映射错误、写入失败、PMU 标记正确但 U-Boot 未进 Fastboot。
- 镜像 out/pro5-bootmode-r31.img，source id a6c83b9，内核版本 7.3.8+a6c83b9-dirty，大小 15,454,208 字节，SHA-256 747ad47cf373db124e4bdf05a670b388bce487dc560afc00768008f1584e78a3。内核构建、DTB 检查、initramfs 重建及镜像封装回读通过。
- sh tools/check-kconfig.sh 未通过：报告 CONFIG_CGROUP_BLKIO、CONFIG_CGROUP_BPF、CONFIG_IP_NF_FILTER、CONFIG_IP_NF_NAT、CONFIG_IP_NF_TARGET_MASQUERADE、CONFIG_IP_NF_MANGLE 六项不匹配。本次重启诊断内核本身已构建，下一轮应记录并另行核对这些选项是否影响服务器目标。
- r31 已于 2026-12-14 写入 sda26；写前确认 r30 与 UFS running，写后分区前 15,454,208 字节 SHA-256 与镜像一致。

## r31 真机结果（2026-12-14）

- /dev/pro5-reboot bootloader 触发重启；串口确认 notifier 选择 0xfe，并从 INFORM4 读回 0x010000fe。U-Boot 未枚举 Fastboot，约 23 秒后 r31 Linux USB 返回，UFS 为 running。主机 watcher 完成 139 次 Fastboot 轮询。
- 重启后 PMU reset-status 为 0x00800000；Exynos7420 reset-reason 定义将 bit 23 标为 Atlas watchdog reset。本次请求经硬件看门狗复位，错误的 0xfe 目标随后让 U-Boot 继续启动 Linux。
- 串口记录：out/r31-mode.serial，SHA-256 34a0da440cb8f36460e73ace29b8b42f505c4ded5c511d5e63acde784a8e9ce2；Fastboot watcher 事件：out/r31-mode.events，SHA-256 b06585b915e7880ed44f3f3cbe6fa42a179ad92194828a4535c5195c82ad6b5e。
- 根因是模式值选错：Fastboot 必须写 0xfc，bootloader 才是 0xfe。

## r32 真机结果

- r32 镜像（source id 42230c7，SHA-256 0bfd3fa2cb39dcdc99c4c71e097602dccc8804f2b20ab3fadc27aca036ea0d8a）已从 r31 Linux 写入 sda26，写后回读一致。运行 r32 时 /dev/pro5-reboot fastboot 选择 0xfc，但仅用 mask=0xff 更新 INFORM4，读回 0x010000fc；主机未见 Fastboot，设备回到 Linux。证据：out/r32-mode2.serial、out/r32-mode2.events。

## r33 / r34 软件往返验收

- r33 加入 PMU syscon-reboot，偏移 0x400、mask/value 为 1，对应原厂重启函数写入 SWRESET。r33 镜像写入后，第一次重启请求仍由当时运行的 r32 内核处理；该次请求没有进入 Fastboot，设备随后启动 r33（source id 7961f03）。
- 从运行中的 r33 发出 Fastboot 请求时，串口选择 0xfc、读回 0x010000fc，主机识别 Fastboot；`fastboot reboot` 返回 OKAY，随后启动到 r34。证据：out/r34-mode.serial 与 out/r34-mode.events，SHA-256 分别为 f11c9e4648644ba59e6261c8c5d448f0a12da15e38d0820bc3c28b68effde2de、14ae6ee2314c42da929f00d180fac41f9b85eae0a276d3b89c729518107b9ac8。
- r34 把 reboot-mode 掩码改为 0xffffffff，让 INFORM4 整字写成 0x000000fc，与原厂 __raw_writel() 一致。运行 r34 再次完成完整往返：主机在 17.76 秒识别 Fastboot，自动执行 fastboot reboot 并收到 OKAY；Linux ACM 随后返回。SSH 验证 kernel 7.3.8+4f1a1f2-dirty、UFS running，sda26 回读 SHA-256 与 r34 镜像相同。证据：out/r34-mode2.serial 与 out/r34-mode2.events，SHA-256 分别为 ed029676a20202049f192efd0b070ba931d8d1b464d62076ac77dde2823a7489、1371ae27ab48dd5095d8471414006e6323b846ccc067cdf5f3fae5d1220a84a1。
- 结论：r34 已实测 Linux → Fastboot → Linux，无需手动按键；主机 watcher 通过 `fastboot devices` 轮询，没有调用 `getvar`。Linux 中可经 SSH 把后续项目开发镜像写入 sda26，刷写前仍按项目规则逐次确认。
- tools/check-kconfig.sh 仍报告 6 项既有差异：CONFIG_CGROUP_BLKIO、CONFIG_CGROUP_BPF、CONFIG_IP_NF_FILTER、CONFIG_IP_NF_NAT、CONFIG_IP_NF_TARGET_MASQUERADE、CONFIG_IP_NF_MANGLE；这不影响本轮镜像构建与启动验证。
