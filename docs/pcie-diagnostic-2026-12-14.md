# r26 / r27 PCIe 诊断与 r28 候选（2026-12-14）

## 结果

没有拔掉直流电源。两次定向 `fastboot reboot` 请求都超时。随后 Fastboot USB 枚举消失，约 28 秒后 USB ACM/ECM 以 r25 上线；触发切换的动作无法从主机日志确认。r25 正常启动，`/data` 挂载为可写 ext4。通过 ECM telnet 导出 pstore 后，将文件与 `sha256sum` 校验值比较一致；原始日志仅保存于被忽略的 `out/` 目录。

- 回退后运行：`7.3.8+fa170eb-dirty`。
- pstore 中上一轮：`7.3.8+42af95e-dirty`。
- 文件：`out/r26-20261214-console-ramoops-0.log`；长度 57,631 字节；SHA-256 `177edf19b318caceb65b6f9a098d739e9f2911f3c9eb252c28e31df3cab1df52`。
- 回滚后只读回读：`sda26` = r25 SHA-256 `12038fec3bde6270a7088df9858705408ccb2c1f77a848cb0a971435c3154905`；`sda27` = r26 SHA-256 `50707ce8099b5a78cd402012086efb4911d46c8c4ff3f35842ffaa58fc22b42a`。r27 后续写入 `sda26`，Linux 启动后逐块回读与候选镜像 SHA-256 一致。
- 救援分区仍是 r26。misc BCB 未修改。下一次冷启动可能经 recovery 又启动相同故障版本；本记录没有授予再次写分区的权限。

## 上一轮内核证据

PCIe 枚举内核在启动约 4.16 秒时两次报告 `HW irq 237 has invalid type`，调用栈位于 GIC irq-domain mapping → `platform_get_irq` → `dw_pcie_msi_host_init`。其设备树声明 `interrupts = <GIC_SPI 205 IRQ_TYPE_NONE>`，通用 DesignWare MSI 路径把同一个 IRQ 当作 MSI 汇聚中断。Linux 按 GIC SPI 规则将 SPI 205 映射成硬件 IRQ 237。诊断内核把触发类型改成 `IRQ_TYPE_LEVEL_HIGH`，并通过 `pci=nomsi` 暂时绕过 MSI 映射。

随后记录到 `iATU: unroll F, 3 ob, 5 ib`。约 24.83 秒记录 `soft lockup - CPU#0 stuck for 23s`，PC 是 `default_idle_call`。取回的 pstore 控制台最后一条记录就是这段 soft-lockup 栈，没有 panic/Oops 报告或 watchdog reset 标记。它证明出现了 soft lockup 警告，但不能单独确定之后 SoC 为何重启。r25 在回退后稳定完成 init、USB、UFS/data 和 sshd 交接。

## 隔离后的诊断镜像

下一轮镜像在设备树 cmdline 加 `pci=nomsi`，避开 MSI 映射路径；并使 PCIe 控制器匹配到驱动时以 `-ENODEV` 返回。初始启动不触碰 PCIe 寄存器，也不建立链路。USB、pstore、UFS 和网络上线后，管理员可通过标准平台设备 `driver_override` 设为 `exynos7420-pcie`，再写 driver 的 `bind` 文件只触发一次探测；驱动匹配后会自行清掉 override。有效触发类型、高电平，仍须由实机验证。

候选镜像：

- `out/pro5-wifi-pcie-manual-r27.img`；源 `9b8216e`。
- SHA-256：`7db8cd1fc7756f5a58e08ba7a2e42b297b2f9141a909e7971811da2bbb8b3df3`。
- 仍使用已验证的 r26 initramfs；改用 Linux `pci=nomsi` 并延迟 PCIe 探测。
- 构建及镜像逐段校验通过；DTS 检查和 `git diff --check` 通过。
- Fastboot 在用户确认后报告 r27 写入 `bootimg` 的传输及写入均 OKAY；随后 Linux 启动并通过分区回读校验。

r27 已确认开机约 50 秒时 USB ECM、telnet、sshd、看门狗喂狗正常，`/data` 为读写挂载，`sda26` 回读 SHA-256 与候选镜像一致；自动 PCIe 探测被推迟，初始 `/sys/bus/pci/devices` 为空。手动探测前读取到 `driver_override=(null)` 且驱动 `bind` 节点存在。

本轮只执行了一次手动绑定：

```sh
echo exynos7420-pcie > /sys/bus/platform/devices/157b0000.pcie/driver_override
echo 157b0000.pcie > /sys/bus/platform/drivers/exynos7420-pcie/bind
```

`driver_override` 设置成功后，`bind` 写入没有返回 shell 提示，随后 USB 连接重置。设备之后以 r27 再次启动，pstore 中保存了前一启动的控制台。日志在 PCIe 链路上升到 Gen1 x1 后扫描到根端口 `144d:a574` 和端点 `0000:01:00.0 [14e4:43ab]`（class `0x028000`，网络控制器）；端点 BAR0 为 32 KiB、BAR2 为 4 MiB。最后一条日志是 `ASPM: default states L1`（内核时间 163.354454 秒），没有 `host probe complete`、panic、Oops、soft-lockup 或明确复位原因。设备确实重启，但是否由看门狗触发仍未证实。

原始 pstore 已保存在忽略的本地文件 `out/r27-pcie-manual-20261214-console-ramoops-0.log`，长度 81,775 字节，SHA-256 `09d44b1bb7e6fa21302144259a85e387144ecbd35be55d5f95e1687b60b22978`。stock Wi-Fi calibration 中 `devid=0x43ab`，与 PCI 扫描结果一致；stock DTS compatible 为 BCM43455。当前 Linux `brcmfmac` PCI ID 表没有 `14e4:43ab` 条目，且本轮没有驱动绑定或 Wi-Fi 网卡出现。

不要在当前镜像上重复相同绑定。设备现已重新运行 r27，`/sys/bus/pci/devices` 再次为空；`sda27` 仍为 r26，misc BCB 未动，不能选择 recovery。后续应使用下文已构建的 r28 阶段诊断候选，并另行取得 `sda26` 写入确认。

## r28 PCI 核心阶段诊断候选

针对 r27 的停点，已在通用 PCI 核心加入 `PRO5PCI:` 进度日志，分别标记 root scan、每个 bus/slot 扫描、资源分配、bus settings、设备注册和 runtime-PM 初始化。该改动只增加 `dev_info()` 日志，不改 PCI 控制流。独立只读审查确认这些标记足以判断是否离开端点所在 slot 的扫描并进入后续阶段；它们不能细分单次 config-space 操作。

- 源码标识：`ff4884e`；构建版本：`7.3.8+ff4884e-dirty`。
- 候选：`out/pro5-wifi-pcie-diagnostic-r28.img`，15,454,208 字节。
- SHA-256：`ca8c7f5b3f6ae9feedc8b2402b6ab28c469773cbe8fd7aba07a0b8f32afa6d81`。
- 内核 SHA-256：`b17046fd64f242b21bd9bea4ec4d0676b033ea4efb665be30dad194af4626ea3`；沿用已验证的 r27 initramfs。镜像回读、DTB 和 initramfs 嵌入校验均通过。
- 候选尚未写入设备。当前只读观测为设备运行 r27，`/data` 可写，PCI sysfs 设备列表为空，pstore 中保留 r27 手动探测日志。`sda26` 回读为 r27 SHA-256 `7db8cd1fc7756f5a58e08ba7a2e42b297b2f9141a909e7971811da2bbb8b3df3`；`sda27` 仍为 r26，BCB 未修改。
- 下一次设备实验只需将该候选写入 `bootimg`（`sda26`），启动后确认 USB/UFS 基线，再进行一次手动 PCIe bind 并优先取回 pstore。刷写需要针对 r28 的单独确认。

## telnet 只读日志获取

已验证的主机侧方法为项目脚本 `tools/pro5-telnet.py`，连接 Mac USB ECM 上的 `172.16.44.1:23`。r25 启动后执行：

`uname -r
ls -l /sys/fs/pstore /tmp/pstore
dd if=/dev/sda26 bs=4096 count=3773 2>/dev/null | sha256sum
`

ramoops 文件由 `/init` 从 `/sys/fs/pstore` 复制到 `/tmp/pstore`。使用 telnet 传输文本时可 Base64 编码并在 Mac 解码，再与设备侧 SHA-256 比对。原始日志不要提交或公开，其中可能含主机标识等信息。

