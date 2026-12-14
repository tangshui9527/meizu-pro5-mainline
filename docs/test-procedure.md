# 上机测试步骤（首个测试镜像）

历史记录：本文件记录 2026-12-13 首个镜像的测试步骤和当时结果，不代表当前设备状态。当前 Linux/Fastboot 验收、救援模式和 Wi-Fi 状态分别见 docs/boot-mode.md、docs/rescue.md 和 docs/wifi-pcie.md。

## 0. 这个实验要回答的问题

只回答一个问题：**主线内核能否启动到 `/init`，并把 USB 设备模式立起来。**
为此首版镜像 deliberately 保守：单核、不动 UFS、不动温控、时钟和电源域一律不关。每一项的来由与还清办法见 `docs/tech-debt.md`。

## 1. 镜像

| 项 | 值 |
|---|---|
| 文件 | `out/pro5-7.3.8-test.hostclang.img` |
| 大小 | 11,894,784 字节 = 11.34 MiB（bootimg 分区 24 MiB） |
| SHA-256 | `da75f769d4e95f158abedf385aa6c3b1f6eb85da75a481200966f0baae42f852` |
| 内核 | v7.3.8（`5c9866169944`）+ `patches/` 里的 4 个补丁，裸 `Image`，10,852,360 字节 |
| 源码标识 | `99ec13c`，由补丁清单的哈希推导；设备上 `uname -a` 会显示 `7.3.8+99ec13c-dirty … (builder@pro5-build) … #1 … 2026-12-06 09:19:17 +0900` |
| 编译器 | 本机 Homebrew clang 23.1.7（见 TD-26；沙箱 GCC 版尚未构建） |
| ramdisk | BusyBox 1.37.0 静态版，gzip 后 1,035,694 字节 |
| 设备树 | 编在内核里（`arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts`），镜像里没有单独的 dtb |

同一份源码在本机重建得到逐字节相同的内核（已验证：无改动重建、删目录从零重建）。构建记录在 `out/host-build/BUILD-INFO.txt`。

## 1.1 首次上机结果（2026-12-13，历史记录）

第一版镜像（源码标识 `3f4147c`）刷入后内核跑到 `samsung_serial_init` 即死，未达 USB。死因通过 ramoops 黑匣子闭环定位（方法见 TD-12/TD-29，日志 `docs/first-boot-ramoops-extract.log`）：**bootloader 没有使能架构系统计数器**，时间戳全部冻结、第一个依赖 jiffies 的调用挂死。第二版镜像（本文件所述，`99ec13c`）已改为 MCT 供时钟源与时钟事件（补丁③扩为"本板所需时钟门控"：`pclk_mct` 门控 + PERIC 两路 CRITICAL），设备树禁用架构定时器节点并新增 MCT 节点。`fastboot boot` 路径同日已两度验证不可用（`usb_read` 失败），故本版仍需刷入测试。

已在本机验证的：头部各地址与原厂镜像一致；kernel、ramdisk 与源文件逐字节相同；打包工具用原厂镜像做过正对照（重打包结果与原厂文件逐字节一致）；设备树在内核里恰好一份；initramfs 归档结构合法；`/init` 的控制流在主机上用 dash 跑过 6 个场景。

没有验证的（只能上机回答）：内核在这块板子上能否启动；USB 设备模式；BusyBox 在真机上的行为；bootloader 对镜像的实际处理。

## 2. 第一步：不写分区的内存启动

用户此前反馈 `fastboot boot` 不可用。bootloader 里有 `boot` 命令，而当时的失败发生在传输一个 32 MB 镜像时；这个镜像只有 11.34 MiB，所以值得再试一次。这一步**不写任何分区**。

```sh
cd ~/test/meizu-pro5-mainline-workspace

# 手机按你平时进 fastboot 的方式进入 fastboot，然后：
fastboot devices
fastboot getvar unlocked          # 应为 yes

# 提前开一个窗口看 USB 枚举（另一条命令行）
watch -n 1 'system_profiler SPUSBDataType | grep -A14 -i -E "Pro 5|1d6b"'

# 临时启动（不刷写）
fastboot boot out/pro5-7.3.8-test.hostclang.img
```

两种结果：

- `OKAY` 且之后 fastboot 设备消失 → 镜像已被 bootloader 接受并启动，进入第 3 节。
- `FAILED …` 或设备仍停在 fastboot → 这条路在本机确实不通，进入第 6 节（需要你确认后才刷）。

回到 Android：长按电源键强制重启即可（内存启动不会保留）。

## 3. 主机侧（macOS）

内核起来后，`/init` 最多等 60 秒让 USB 控制器就绪，然后绑定 gadget。Mac 上应出现一个名为 “Pro 5 mainline Linux” 的 USB 设备（`idVendor 0x1d6b`，`idProduct 0x0104`），带一个 NCM 网卡和一个串口。

### 3.1 串口控制台（最先出现的通道）

```sh
ls /dev/cu.usbmodem*                    # 出现即说明 gadget 已绑定
screen /dev/cu.usbmodemXXXX 115200      # 回车几次，应出现 “Meizu Pro 5 (M576) mainline Linux: root shell”
```

这里直接是 root shell，不需要密码。退出 screen：`Ctrl-A` 再按 `K`，确认 `y`。

### 3.2 USB 网卡

设备端地址 `172.16.42.1/24`，并运行 DHCP 服务；主机应自动拿到 `172.16.42.10–20` 里的地址。若主机没有自动配置，手动设成 `172.16.42.2`：

```sh
networksetup -listallhardwareports | grep -B1 -A1 -i "USB"     # 找到这个 USB 网卡的设备名，例如 en7
sudo ifconfig en7 172.16.42.2 netmask 255.255.255.0 up        # 把 en7 换成上一步的名字

ping 172.16.42.1
telnet 172.16.42.1                     # root shell，无密码
```

进 shell 之后第一件事：

```sh
pro5-info
```

它一次打印：系统信息、USB 控制器与 gadget 状态、网络、相关时钟、没探测成功的设备、中断、本次启动的内核日志、上一次启动留在 pstore 里的日志。

常用文件：`/tmp/dmesg.log`（实时内核日志）、`/tmp/dmesg.boot.log`（`/init` 启动前的日志）、`/tmp/pstore/`（热复位后保留的上一次日志）。

## 4. 成功判据（本阶段）

主机能 `ping` 通 `172.16.42.1`，并能经 telnet 或 USB 串口执行命令、拿到 `dmesg`。把 `pro5-info` 的完整输出保存到 `docs/` 下作为证据。

## 5. 失败时怎么判断停在哪一步

| 现象 | 含义 | 下一步 |
|---|---|---|
| `fastboot boot` 被拒绝，设备仍在 fastboot | 内存启动不可用 | 第 6 节 |
| 命令返回 OKAY，但 Mac 上 90 秒内没有任何新 USB 设备 | 内核没起来，或起来了但 USB 控制器没探测成功 | 无信息可取。长按电源键强制重启回 Android。然后走第 6 节（刷入后 panic 日志才有机会读到，见 TD-24） |
| 出现 USB 设备但没有串口设备 | 内核到了 `/init`，gadget 建起来了，ACM 有问题 | 看 Mac 上的 `system_profiler SPUSBDataType` 输出里的接口列表 |
| 有串口设备，敲回车没有 shell | `/init` 在串口循环之前出了问题 | 接上串口看内核日志；或 ping/telnet |
| 串口、telnet 都通，但 ping 不通 | NCM 功能或主机侧网卡配置问题 | 在串口 shell 里执行 `ifconfig -a`、`cat /sys/kernel/config/usb_gadget/pro5/UDC` |
| 设备反复重启 | 内核 panic（`panic=10`） | 仅在已刷入时能形成循环：按住进 fastboot 的组合键中断循环，刷回原厂（6.1） |

规则：同样的失败出现第二次就停下来分析，不要连续重试。

## 6. 需要你明确确认后才执行：刷入 bootimg

`fastboot boot` 不通时的下一步。**这一步会写 `bootimg` 分区（sda26），执行前必须得到你的确认。** 不碰 `recovery`、`dtb`、`misc`，更不碰 `private`/`efs`/`proinfo`/`param`/`pnv`/`mnv`/`sdb`/`sdc`/`ldfw`。

```sh
fastboot flash bootimg out/pro5-7.3.8-test.hostclang.img
fastboot reboot
```

刷入后的行为与内存启动相同，区别是失败时会重启循环（内核 panic 后 10 秒热复位，又回到这个内核）。中断循环：在它重启时按住进 fastboot 的组合键；不行就长按电源键关机，再按组合键开机。

### 6.1 回退

```sh
fastboot flash bootimg ~/test/meizu-pro5-mainline-workspace/private/stock/bootimg.img
fastboot reboot
```

`private/stock/bootimg.img` 是你备份里的原厂镜像副本（SHA-256 `999dc1e5…afe926`），刷回后与测试前一致。

## 7. 重新构建

```sh
cd ~/test/meizu-pro5-mainline-workspace

sh tools/check-kconfig.sh        # defconfig 用内核自带的 Kconfig 展开，逐项核对
sh tools/check-dts.sh            # 板级 dts 编译与节点核对
sh tools/export-patches.sh       # 改动导出为 patches/，并确认覆盖整棵树的差异
sh tools/build-kernel-host.sh ~/r11build/linux/scripts/elf.h    # 本机 LLVM 交叉编译，从零约 70 秒，无改动几秒；结果可复现
sh tools/build-initramfs.sh ~/test/sagit-audit-work/k23-artifacts/busybox-aarch64-static
python3 -I tools/test-init.py initramfs/init /bin/dash          # /init 的 6 个场景
sh tools/build-test-image.sh out/host-build/Image out/host-build/exynos7420-meizu-pro5.dtb \
    out/pro5-7.3.8-test.hostclang.img                            # 打包并回读核对
sh tools/check-mkbootimg.sh private/stock/bootimg.img            # 打包工具的正对照
```

沙箱（GCC）构建：登录 instabox 后，把 `patches/` 与 `tools/sandbox-build.sh` 推进沙箱执行，产物为 `Image`、`dtb`、`config`、`build.log`、`BUILD-INFO.txt`；再用 `tools/build-test-image.sh` 打包成 `pro5-7.3.8-test.img`。这一条尚未实际跑过。
