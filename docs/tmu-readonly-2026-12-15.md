# Pro 5 TMU0 只读诊断实施与结果（2026-12-15）

## 范围与回退

本轮只启用 thermal 框架和 Exynos7 TMU 驱动，板级 DTS 仅开放 TMU0。
保持 `maxcpus=1`、`HOTPLUG_CPU=n`、`THERMAL_EMULATION=n`；不改内存、
Wi-Fi、UFS 或启动用户态。诊断 zone 没有 trips、cooling map、IRQ handler、
自动轮询或过热动作，不提供热保护。

回退基线是 r57：`out/pro5-auto-r57-wifi-recovery.img`，SHA-256
`eb1761123e23076cbbdd850f6b7384ead608feb2ab0a979f7b65b0d4baa49827`。
固件分区授权仅限 `sda26`；操作前核实当前版本、UFS、分区 PARTNAME/容量、
候选大小/摘要，操作后按候选实际长度回读。其他分区不在本实验范围。

## 隔离与校准

设备树的 `samsung,read-only` 路径只接受 Pro 5 的 Exynos7 TMU。内核参数
`/sys/module/exynos_thermal/parameters/read_only_probe` 默认 `N`，且 gate
位于 regulator、设备映射、时钟和寄存器访问之前。启动后先验证系统与 SSH
健康，再由 root 临时设为 `Y`，手动绑定 `10060000.tmu`。每次重启参数恢复
为 `N`；不加入自动启动。

手动绑定时，驱动先关硬件 trip、五组中断使能和温度仿真，但保持当前 sensing
状态，以便读取校准。最多尝试 20 次稳定读取 P0 的 TRIMINFO；读前后 current
probe 均须为 P0，trim 记录须非零。bit 23 选择单点/双点，两个字段按厂商
格式解码；TMU0 非零 VREF 覆盖默认值。第一校准点必须在主线该实例 15–100
范围内，双点第二校准码须大于第一点。拒绝异常校准，不回退到默认 75，也不
在公开日志中输出设备校准值。随后停止 core 并有界等待 STATUS-ready，重新
启用后有界等待 P0 sample-valid。初始化、样本或停止状态不合格时绑定失败。
成功后注册零 trip zone，只提供 `get_temp`；未校准可信范围外的结果返回错误，
不 clamp 成看似正常的读数。解绑、挂起与注册失败都会走停止/屏蔽清理。若 probe 清理或卸载无法确认停核，驱动保留 SCLK 并记录错误，不能将这一异常态当作验收通过。

该实现遵循本机下游 TMU 控制与校准寄存器格式，但仍须在设备上确认 STATUS
位语义与实际融合值。主线设备树把 TMU0 接到 A57 cluster thermal zone；不能
仅凭逻辑编号或温度变化推断它物理测量 A53。即使温度随负载变化，也须与独立
测温仪对照，才能判断读数精度和传感器位置。TMU 数据在上述硬件验收前不能
作为开核依据。

## 上机步骤与停止条件

本轮实验写入前确认 r57 正常、UFS 为 running、root 位于 userdata、`sda26` 标记为
`bootimg` 且容量 24 MiB、候选小于分区、回退镜像可读。写后对 `sda26` 按
候选实际长度回读并核对 SHA-256。启动后先确认候选内核、UFS、systemd、
Wi-Fi SSH 和系统服务健康；任一项异常则停止 TMU 操作，按既定回退路径恢复
r57。

默认启动阶段应看到参数 `N`。驱动因 gate 返回未绑定状态；在系统就绪前不应
访问 TMU 寄存器。确认基线健康后执行：

```sh
echo Y > /sys/module/exynos_thermal/parameters/read_only_probe
echo 10060000.tmu > /sys/bus/platform/drivers/exynos-tmu/bind
```

绑定必须成功。检查 `pro5-tmu0` zone 的 `mode` 为 disabled、没有任何
`trip_point_*` 文件，`/proc/interrupts` 中没有 TMU handler。手动读取 `temp`
三次并记录温度；所有结果须在驱动允许范围内且连续稳定，不能出现超范围
“正常值”、oops、hung task、Wi-Fi/UFS/systemd 异常或 stop warning。任一条件
不满足即停止测试，不启动负载，不开启额外 CPU。

完成后先解绑再关 gate：

```sh
echo 10060000.tmu > /sys/bus/platform/drivers/exynos-tmu/unbind
echo N > /sys/module/exynos_thermal/parameters/read_only_probe
```

确认没有停止超时或清理告警，再重启一次验证参数恢复 `N`、默认启动无 TMU
访问且系统基线不变。解绑和重启通过后，先用独立温度计比较相近位置的温度。读数稳定本身不等于
绝对温度准确；只有参考温度差异得到解释后，才安排低负载和单核 A53 相关性
试验。该后续试验另行记录，不与本轮 TMU bring-up 混在一起。

## 构建与刷写

最终上机镜像 r61：out/pro5-tmu-r61-diagnostic.img，15,970,304 B，源码
标识 951ba84，内核 7.3.8+951ba84-dirty，由 Homebrew clang 23.1.7 构建。
SHA-256 为
e33a296c5dc723c0b7abceaf0c347bb05cee7f46dcacbab5187255a09669efbb。
镜像写入授权范围内的 sda26，写后按镜像全长回读，摘要一致。

构建、DTS 检查、thermal binding schema、补丁 0013/0014 的严格 checkpatch、
镜像结构检查和独立源码审查通过。Kconfig 检查仍报告 TD-37 的六项既有
服务器配置差异。构建摘要和回读记录保存在忽略的 out/ 下。

## 真机结果

- r58 启动与系统健康检查通过，默认 gate 为 N，但手动绑定在运行采样阶段
  超时，未注册 thermal zone。
- r59 将超时定位到状态寄存器：P0-valid 置位而 STATUS-ready 位未置位，说明
  该运行阶段不能用 READY 位判定启动完成。后续代码保留停止状态与 core 自检
  的 READY 检查，改以 P0-valid 判定采样可用。
- r60 的一次手动绑定在初始化阶段超时，未注册 zone；系统健康，gate 恢复为
  N。没有对同一候选重复绑定。
- r61 的一次手动绑定成功：驱动接受双点校准并注册 pro5-tmu0，zone 的
  mode 为 disabled，没有 trip_point_* 文件，也没有 TMU IRQ handler。三次
  温度读取均为 52000 m°C（52°C）。这证明读取链路和转换路径可工作，尚未
  证明绝对温度准确或该传感器对应 A53 簇。
- 后续在 r61 的单独只读检查中再次绑定，三次读取均为 51000 m°C（51°C）；
  随即解绑并关闭 gate。此重复读数仍未与同一环境下的外部温度参考比较。
- 2026-12-15 19:14:52–19:14:54 CST 在 r63 上再次只读绑定，三次均为
  51000 m°C（51°C）。当时 CPU0 online、其余 CPU offline，UFS running，解绑后
  gate 为 N、thermal zone 不存在；Wi-Fi 为 up、failed units 为零。该读数复现
  了 51°C，但仍不能独立证明绝对精度。
- r64（7.3.8+4fc1bac-dirty）上在系统健康后尝试一次绑定。驱动报告
  `Read-only trim probe failed: -110, status 0x11b0`，随后以 `-ETIMEDOUT`
  退出，没有注册 zone；该次未启动 CPU 负载。第一次 shell 在 bind 失败后未能
  自动执行清理，随后已单独确认设备未绑定、thermal zone 不存在，并把 gate
  设回 N。未重复同一绑定；需先分析该状态与历史成功采样的差异。
- 手动解绑成功，gate 设回 N；随后普通重启验证默认 gate 仍为 N，启动时
  在访问 TMU 寄存器前以 -ENODEV 退出。UFS、systemd、Wi-Fi SSH 健康，
  systemctl --failed 为空。

## 外部参考与 Wi-Fi 吞吐背景

用户提供的 Xiaomi Mi 6 快照时间为 2026-12-15 19:06:08 CST：未充电，电量
80%，负载 0.18，CPU 使用率约 5%（94% idle）。八个 CPU thermal 通道为
32.3–33.9°C，最高 cpu2/cpu3 为 33.9°C；battery 为 25.5°C，PMIC 为
30.0°C。该设备与 Pro 5 的芯片、传感器和热路径不同，只适合作为并排环境
参考，不能当作 Pro 5 SoC 的校准标准。

Pro 5 最近一次采样发生在 19:14:52–19:14:54 CST，较 Mi 6 快照晚 8 分 44 秒，
三次均为 51°C。按读数直接相减，Pro 5 比 Mi 6 的 CPU 通道最高值高 17.1°C；
由于时间未同步且硬件不同，这只是显著差异信号，不能据此断定 TMU 有固定偏差。
主线 DTS 仍将 TMU0 关联到 A57 cluster thermal zone，而本机当前只在线 CPU0
(A53)，所以该读数也不能证明 A53 簇的温度。

用户另报告一段 Wi-Fi 传输：约 1.08 GB、全程约 7 分钟，起始突发约 5 MB/s、
稳定段约 2 MB/s，报告平均约 2.4 MB/s（约 19 Mbps）。传输发生在哪台设备、
具体起止时间及方向尚未记录；因此不能把吞吐结果与某一次温度或 CPU 使用率
直接关联。网络吞吐本身也不能替代 CPU 使用率或功耗测量。

## 下一步与限制

当前仍不运行 CPU 压力测试，也不开额外 CPU。下一步先做一次同步低负载对照：
在 Pro 5 上重复相同的只读 TMU 采样，并让 Mi 6 在同一分钟记录 CPU 温度、
电池温度、充电状态和 CPU 使用率；同时记下是否正在传输 Wi-Fi、设备与流量
方向。若同步结果仍相差约 17°C，先调查校准与 TMU0 的传感器归属，不进入
CPU 负载或多核实验。只有温度读数得到独立解释后，才安排短时、可中止的
CPU0 相关性测试；即使相关，也不能单独证明 TMU0 测量 A53，更不能直接据此
开启多核。

原始校准值、设备标识和连接信息只保存在忽略的 out/ 日志，不进入公开文档。
