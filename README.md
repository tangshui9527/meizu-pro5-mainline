# meizu-pro5-mainline: 魅族 Pro 5（`m86` / turbo）主线 Linux 移植

把 **魅族 Pro 5（Meizu Pro 5 / `m86` / M576 / 三星 Exynos 7420）** 移植到 **上游主线 Linux（`v7.3.8`）**，最终目标是纯无头的 Ubuntu arm64 服务器。

> **当前阶段：首个测试镜像已构建，尚未上机。** 仓库里凡是涉及这台设备硬件行为的结论，都还没有设备侧证据。文档中的“实证 / 推断 / 待验证”标注了每条结论的可信程度。

## 现状

- 带 BusyBox 与 USB 网卡（NCM）+ USB 串口的测试 `boot.img`，11.34 MiB。
- 板级设备树 `arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts` 与 `pro5_headless_defconfig`。
- 4 个内核补丁（见 `patches/`）。
- 状态、实验步骤与主机侧命令见 `docs/test-procedure.md`；临时做法及还清办法见 `docs/tech-debt.md`。

## 目录

```
patches/      对 v7.3.8（提交 5c9866169944）的补丁序列，按序号应用；MANIFEST.tsv 记录基线提交与各补丁的 SHA-256
initramfs/    BusyBox initramfs 的源文件：/init（configfs gadget、telnetd、DHCP、日志）、pro5-info、etc/
tools/        检查、构建、打包脚本；全部用路径作参数，从工作区根目录调用
docs/         启动链调查记录、技术债表、上机测试步骤
```

不在仓库里的内容（只保留在本地）：

- Linux 源码树本身：用 `patches/` 在上游 tag 上重建。
- `ref/`（取证用的第三方与原厂材料的副本）与 `private/`（这台设备的分区备份）。文档中以这两个路径引用的证据不随仓库分发。
- 构建产物（`out/`）。测试镜像没有发布：它还没有在真机上验证过。

## 补丁内容

| 补丁 | 作用 | 性质 |
|---|---|---|
| 0001 | arm64 新增 `BUILTIN_DTB`：用编进内核的设备树替换 bootloader 传入的原厂设备树，只从后者读取 ramdisk 的位置 | 带外，未提交上游 |
| 0002 | `arm_arch_timer`：识别 `arm,cpu-registers-not-fw-configured` 时改读物理计数器 CNTPCT，并使用物理非安全定时中断 | 带外，未提交上游 |
| 0003 | `clk: samsung: exynos7`：`aclk_peric0_66` / `aclk_peric1_66` 标记 `CLK_IS_CRITICAL` | 带外，未提交上游 |
| 0004 | 板级设备树、Makefile 登记、`pro5_headless_defconfig` | 新增文件 |

## 构建

**实际跑通的只有 macOS + Homebrew LLVM**：`tools/build-kernel-host.sh`，结果可逐字节复现（脚本注释说明了 macOS 上需要绕开的几处差异）。Linux + GCC 的构建脚本 `tools/sandbox-build.sh` 已备好，其中列出了所需的软件包，**但还没有实际运行过**。

无论哪种环境，步骤相同：在上游 tag 上应用 `patches/`，用 `pro5_headless_defconfig` 编出 `Image`，再与 BusyBox initramfs 一起打包。

```sh
git clone --depth 1 --branch v7.3.8 https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git linux
cd linux && git checkout --detach 5c9866169944 && git apply ../patches/0*.patch && cd ..

make -C linux ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out/linux pro5_headless_defconfig
make -C linux ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out/linux -j"$(nproc)" Image

python3 -I tools/mkinitramfs.py initramfs <静态 arm64 busybox 的路径> out/initramfs.cpio.gz
python3 -I tools/mkbootimg.py --kernel out/linux/arch/arm64/boot/Image \
    --ramdisk out/initramfs.cpio.gz --output pro5-7.3.8-test.img
```

设备树是编进内核的（补丁 0001），`Image` 目标会一并生成，镜像里没有单独的 dtb。打包工具 `tools/mkbootimg.py` 的头部参数取自这台设备的原厂 boot 镜像，并用原厂镜像做过正对照（重新打包结果与原厂文件逐字节一致）。

## 上机前须知

完整步骤见 `docs/test-procedure.md`。要点：

- 先用 `fastboot boot` 做不写分区的内存启动；它在这台设备上是否可用还没有结论。
- 刷写会覆盖 `bootimg` 分区。回退需要自己手里的 `bootimg` 分区备份。
- 测试镜像的 telnet 与 USB 串口是**无密码 root**，只适合点对点线缆下的调试。
- 这块板子没有引出调试串口；内核若在 USB 起来之前硬挂死，不会留下任何日志。

## 许可证

尚未选定。`patches/` 里的设备树与内核改动按文件内的 SPDX 标头为 GPL-2.0；initramfs 脚本、工具和文档目前保留所有权利。
