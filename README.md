# meizu-pro5-mainline: 魅族 Pro 5（`m86` / turbo）主线 Linux 移植

把 **魅族 Pro 5（Meizu Pro 5 / `m86` / M576 / 三星 Exynos 7420）** 移植到 **上游主线 Linux（`v7.3.8`）**，最终目标是纯无头的 Ubuntu arm64 服务器。

> **当前阶段：r63 已启用 Docker 所需的 BPF、TUN、cgroup v1 memory 和 nftables 内核支持；rootful 容器、临时 bridge 到网关、RootlessKit/slirp4netns 到虚拟网关均已真机通过。** 现有 daemon 配置仍关闭默认 bridge/NAT，rootless 服务仍使用 host 网络；SoC TMU 保持默认关闭，温度对照待补。见 [最新交接](docs/HANDOFF-2026-12-15.md)、[Docker 内核配置与测试](docs/docker-kernel-config-2026-12-15.md) 和 [TMU 诊断记录](docs/tmu-readonly-2026-12-15.md)。

## 现状

- 带 BusyBox 与 USB 网卡 + USB 串口的 headless Linux 启动镜像。
- 板级设备树 `arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts` 与 `pro5_headless_defconfig`。
- 14 个内核补丁（见 `patches/`），包括 PCIe Wi-Fi、Linux/Fastboot 软件重启支持和 Pro 5 TMU 只读诊断路径。
- initramfs 管理 USB 调试与救援，默认交接 userdata 上的 Ubuntu systemd；`pro5-reboot fastboot` 可从最终系统请求进入 Fastboot。
- `tools/lifecycle-check.py` 自动检查普通重启、Fastboot 往返与 initramfs 逃生入口，判据包括启动 ID、内核、UFS 和 systemd 状态。
- `tools/check-wifi.py` 检查 Wi-Fi 关联、IPv4 和内核 Oops 状态，支持连续采样。
- `tools/check-docker-runtime.sh` 在真机检查 BPF 容器创建、bridge 网关和 slirp4netns；会清理临时网络。
- 状态、实验步骤与主机侧命令见 `docs/test-procedure.md`；临时做法及还清办法见 `docs/tech-debt.md`。

## 目录

```
patches/      对 v7.3.8（提交 5c9866169944）的补丁序列，按序号应用；MANIFEST.tsv 记录基线提交与各补丁的 SHA-256
initramfs/    BusyBox initramfs 的源文件：/init（USB gadget、服务守护、救援和 chroot）、pro5-info、etc/
tools/        检查、构建、打包脚本；全部用路径作参数，从工作区根目录调用
docs/         启动链调查记录、技术债表、上机测试步骤
```

不在仓库里的内容（只保留在本地）：

- Linux 源码树本身：用 `patches/` 在上游 tag 上重建。
- `ref/`（取证用的第三方与原厂材料的副本）与 `private/`（这台设备的分区备份）。文档中以这两个路径引用的证据不随仓库分发。
- 构建产物仍保留在本机；本仓库不分发启动镜像。

## 补丁内容

| 补丁 | 作用 | 性质 |
|---|---|---|
| 0001 | arm64 新增 `BUILTIN_DTB`：用编进内核的设备树替换 bootloader 传入的原厂设备树，只从后者读取 ramdisk 的位置 | 带外，未提交上游 |
| 0002 | `arm_arch_timer`：识别 `arm,cpu-registers-not-fw-configured` 时改读物理计数器 CNTPCT，并使用物理非安全定时中断 | 带外，未提交上游 |
| 0003 | `clk: samsung: exynos7`：`aclk_peric0_66` / `aclk_peric1_66` 标记 `CLK_IS_CRITICAL` | 带外，未提交上游 |
| 0004 | 板级设备树、Fastboot / bootloader 重启模式、`pro5_headless_defconfig` | 带外，未提交上游 |
| 0005 | 硬件重启时保留看门狗复位能力 | 带外，未提交上游 |
| 0006–0008 | USB bring-up、MCT 延时修复和 Exynos7420 PCIe 主机 | 带外，含诊断和临时规避 |
| 0009 | PCI 总线扫描阶段日志 | 临时诊断 |
| 0010 | 系统重启时让 UFS 控制器保持活动 | Pro 5 重启路径修复，待上游评估 |
| 0011 | 记录重启模式选择与 PMU 寄存器读回 | 临时诊断 |
| 0012 | BCM43455 PCIe 支持、轮询与固件重置的生命周期修复 | 带外，仍含轮询及省电规避 |
| 0013 | Exynos7 Pro 5 TMU 零 trip 只读诊断，默认需启动后手动放行 probe | 带外，临时诊断，无温控保护 |
| 0014 | 给 Exynos thermal binding 增加只读诊断属性 | 带外，配合 0013 |

## 构建

**实际跑通的只有 macOS + Homebrew LLVM**：`tools/build-kernel-host.sh`，结果可逐字节复现（脚本注释说明了 macOS 上需要绕开的几处差异）。Linux + GCC 的构建脚本 `tools/sandbox-build.sh` 已备好，其中列出了所需的软件包，**但还没有实际运行过**。

无论哪种环境，步骤相同：在上游 tag 上应用 `patches/`，用 `pro5_headless_defconfig` 编出 `Image`，再与 BusyBox initramfs 一起打包。

```sh
git clone --depth 1 --branch v7.3.8 https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git linux
cd linux && git checkout --detach 5c9866169944 && git apply ../patches/0*.patch && cd ..

make -C linux ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out/linux pro5_headless_defconfig
make -C linux ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out/linux -j"$(nproc)" Image

sh tools/build-initramfs.sh <静态 arm64 busybox 的路径>
python3 -I tools/mkbootimg.py --kernel out/linux/arch/arm64/boot/Image \
    --ramdisk out/initramfs/initramfs.cpio.gz --output pro5-7.3.8-test.img
```

设备树是编进内核的（补丁 0001），`Image` 目标会一并生成，镜像里没有单独的 dtb。打包工具 `tools/mkbootimg.py` 的头部参数取自这台设备的原厂 boot 镜像，并用原厂镜像做过正对照（重新打包结果与原厂文件逐字节一致）。

## 上机前须知

完整步骤见 `docs/test-procedure.md`。要点：

- 这台设备的 U-Boot 不支持 `fastboot boot`。r34 已真机验证 Linux 可请求进入 Fastboot，主机执行 `fastboot reboot` 后能返回 Linux。
- 刷写会覆盖 `bootimg` 分区。回退需要自己手里的 `bootimg` 分区备份。
- 测试镜像的 telnet 与 USB 串口是**无密码 root**，只适合点对点线缆下的调试。
- 这块板子没有引出调试串口；内核若在 USB 起来之前硬挂死，不会留下任何日志。

## 许可证

尚未选定。`patches/` 里的设备树与内核改动按文件内的 SPDX 标头为 GPL-2.0；initramfs 脚本、工具和文档目前保留所有权利。
