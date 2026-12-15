# Wi-Fi 吞吐与启动策略验证（2026-12-16）

## r68 诊断

设备运行 `7.3.8+807c3ac-dirty`，Wi-Fi 关联 2.4 GHz / HT20，信号约
−47 至 −50 dBm；四核 A53 在线，SoC 温度约 52–53°C。用户此前同机数据为
本地磁盘 351 MB/s、USB ECM 48.9 MB/s、Wi-Fi SMB 0.99 MB/s；这些数字指出
无线链路异常慢，但单独不能排除 SMB 实现及访问模式。

本轮用 iperf3 通过 SSH 转发把 TCP 数据流送过 WLAN，USB 只承载控制连接。
同一 Wi-Fi 转发路径的 USB 对照约 338 Mbps，排除 SSH 转发本身成为主要
瓶颈。省电开启的两次设备上行样本约 15、23 Mbps，关闭后的两次约
30、32 Mbps；另一次关闭省电时 PHY 从 12 Mbps 升至 57.7 Mbps，最后稳定
在 72.2 Mbps。RTT 样本的平均值从约 32 ms 降到 22 ms。无线空口与速率
控制本身有明显波动，因此这些小样本用于定方向，不能代表稳定上限。

r68 同时运行 initramfs 与 Ubuntu 两份每 5 秒全频扫描保活。暂停扫描且
保持省电关闭后，四次 10 秒 TCP 样本约为：设备上行 42.5、31.2 Mbps，
设备下行 42.2、34.5 Mbps。测试后关联仍在、载波为 1、IRQ 41 继续计数；
再进行超过 7.5 分钟无扫描空闲观察，关联与载波仍保持。温度读数约
52–53°C。结果表明旧扫描保活在该观察窗内不是必需条件，频繁扫描与低
吞吐相符；较长时间的无扫描稳定性仍需继续观察。

## 固件与 5 GHz 诊断

通过 `brcmfmac` Broadcom vendor DCMD 只读查询了运行固件：版本
`7.45.71.r8`，内置 CLM API 12.2，data 7.14.8，incremental data 9.2.9；
当前 firmware country 为 `CN/rev 0`。所以内核启动时提示缺少外部 CLM
和 TXCAP 文件，不等于固件内部完全没有 CLM，也不能单独证明发射功率
校准是速率乱跳的根因。

设备向 mac80211 暴露 40 个 5 GHz channel specs；可用集合只有 149、151、
153、157、159、161、165。36–64 与 100–144 均 disabled；扫描可用高段
时没有发现 AP。把主机监管域设为 CN 后也未改变 phy 的集合。Ubuntu
`linux-firmware-broadcom-wireless` 包只提供 43455 SDIO 路径的 Cypress
CLM blob，没有匹配的 `43455-pcie.clm_blob`，也没有 TXCAP。未经验证就把
SDIO 命名的 blob 重命名给本项目 PCIe 设备可能加载了不匹配的通道限制，
故未这样做，也未使用 TXCAP 猜测值。

原厂下游 `dhd_custom_gpio.c` 的一个编译分支含 `CN → CN/rev 212` 映射，
但目前没有证据确认它就是这台设备所用的编译分支。运行固件报告 rev 0，
所以 country mapping / NVRAM rev 是后续优先核对项；不能把监管域放宽到
未经证实的地区或功率。

## r72 真机结果

候选仅改启动策略：正常模式在 wlan0 建立后关闭 firmware power save；
移除 initramfs 每 5 秒扫描；内建 DTB 增加
`systemd.mask=pro5-keepalive.service`，让旧 Ubuntu 扫描 unit 不执行。
没有更改 CLM/TXCAP、Wi-Fi 校准或授权域。救援模式和 USB ECM 通道不变。

r72 镜像 SHA-256 为 `b4ecea138cb07b7cda34a41eef2055f3dc31b432226d3651cdcbdc1b13b9e6e7`，
大小 17,170,432 字节，内核为 `7.3.8+7d32cad-dirty`。仅写 sda26，写后
按镜像字节数回读哈希一致。普通重启后 USB SSH 与 Wi-Fi SSH 都能用；启动
约 27 秒后自动取得 DHCP IPv4 和默认路由。四核 `0,5-7` 在线，TMU 读数
53°C，省电关闭，旧扫描 unit 为 masked/inactive，systemd failed units 为零。
IRQ 41 持续计数。无 Oops、panic 或 RCU stall。启动传感器温度在 53°C 左右，
测试时空载约 53°C。

r72 经 Wi-Fi SSH 转发的 iperf3 TCP：设备接收（AP→设备）54.8 Mbps（10 秒、
0 重传），设备发送（设备→AP）44.5 Mbps（10 秒、0 重传）。它不是空口极
限测量，也不是 SMB 文件
传输；但相较用户早先测得约 8 Mbps 的 SMB，这条无线链路已不再只有约
1 MB/s。r68 旧设置下的同类 SSH 转发样本约 15–37 Mbps；解除省电和每 5 秒
全频扫描后，r68/r71/r72 多轮样本上升到约 42–56 Mbps。当前确认的是 2.4 GHz
吞吐改善，仍未做 24 小时稳定性测试。

DHCP 启动链曾踩到切根问题：原回调路径位于切根后不存在的 rootfs 文件；
把脚本保留到 devtmpfs 后，旧 initramfs shell 仍以已清理的根目录执行，
找不到回调解释器。r72 改为在 initramfs 中启动 chroot 内的 shell 和 DHCP
客户端，并将 BusyBox 与回调存放在持久 devtmpfs。干净重启后自动拿址已通过。

## 5 GHz 限制仍未解决

r72 上复核可见信道：5 GHz 34、36–64 和 100–144 均禁用，只开放 149、153、
157、161、165；当前 AP 在 2.4 GHz。启动日志继续报告找不到外部 CLM/TXCAP。
这和用户提供的频点扫描结果一致，但不等于已证明缺少外部 CLM 就是唯一
根因。设备固件查询显示其内部包含 CLM 数据，Ubuntu 固件包里找到的
43455 CLM 文件属于 SDIO 路径，没有与本机 PCIe 设备相匹配的 CLM/TXCAP。
不能把 SDIO blob 改名后盲目塞入 PCIe initramfs。后续先核对 Pro 5 原厂
NVRAM / firmware country revision 与下游 CN rev 映射；拿到匹配的 PCIe
blob 或确认正确的 regulatory revision 后，再做独立候选验证。

用户报告同环境同时测得 Pro5 约 51°C、小米6 CPU 约 33–34°C，室外 14°C。
这是有用的同时环境观察，不足以校准两个不同 SoC/传感器，也不能据此设置
Pro5 温度偏移。r72 自身 TMU 对四核负载短测仍有响应，温度接口只读，尚无
热节流/关机闭环。

原始设备数据只放本机忽略目录 `out/`，没有记录 SSID、BSSID、设备 MAC、
序列号或内网地址。
