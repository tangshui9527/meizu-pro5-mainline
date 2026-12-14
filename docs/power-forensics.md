# 断电取证：怎么记录"它什么时候、在什么状态下没电的"

状态：**已部署并运行**（2026-12-14）｜设备侧路径 `/usr/local/sbin/pro5-power-*`｜源码在本目录

---

## 1. 为什么需要它

这台机器的内核里**没有任何供电相关的驱动**：

- `/sys/class/power_supply/` 是空的 —— 没有 charger，也没有 battery
- `/sys/bus/i2c/devices/` 不存在 —— 内核根本没编 I2C，连 BQ25892 / TSU6721 都摸不到
- `/sys/class/thermal/` 是空的 —— 没有 TMU，读不到温度
- 没有 RTC 设备 —— 每次断电后时钟归零，靠持久锚点恢复

结论：软件层面**永远看不到电压和电流**。所以能做的只有一件事——**留遗言**。每 10 秒把"我还活着、此刻的工况"写进磁盘并强制刷盘，硬断电之后最后一行的时间就是断电时刻。

## 2. 装了三个东西

| 组件 | 路径 | 作用 |
|---|---|---|
| 心跳守护 | `/usr/local/sbin/pro5-power-watch` | 每 10 秒写一行并 `sync -f`；UDC 状态一变立刻记事件 |
| 死因审计 | `/usr/local/sbin/pro5-power-audit` | 每次启动跑一次，算上次死后隔了多久、属于哪一类 |
| 关机标记 | `/usr/local/sbin/pro5-power-mark-shutdown` | 正常关机时留一个标记，用来区分"正常关的"和"断电" |

两个 systemd 单元：`pro5-power-watch.service`（常驻，`Restart=always`）、`pro5-power-mark.service`（只提供关机钩子）。

数据落在 `/var/lib/pro5-power/`：`heartbeat.log`（滚动保留约 3000 行）、`outages.log`（只追加，一行一次事件）。

## 3. 心跳行长什么样

```
1797261427|2026-12-14T23:17:07+0800|up:1194.54|la:0.00/0.06/0.06|mem:2417MB|wlan:up|udc:not attached|irq41:100000|boot:39da30e7-...
```

字段依次是：epoch、可读时间、uptime、loadavg 三段、可用内存、wlan0 状态、**UDC 状态**、IRQ 41 计数、boot_id。

其中两个字段是专门挑出来的：

- **`udc`**：`not attached` 表示 USB 控制器没看到 VBUS。这是目前唯一能从软件判断"USB 到底插着没有"的信号。断电瞬间它是不是 `configured`，直接决定嫌疑方向。
- **`irq41`**：`brcmf_pcie_intr` 的计数，之前正好卡在 100000 的 spurious 上限。如果这个数开始动，说明中断风暴的行为变了，和 WiFi 稳定性直接相关。

## 4. 死因怎么分类

`pro5-power-audit` 在每次启动时算：`本次启动墙钟 = now - uptime`，再减掉最后一条心跳的时刻，得到**停机时长 gap**。

- `GRACEFUL`：发现了关机标记 → 上一轮是走正常流程关的（哪怕后面卡住，也属于 D1 那类）
- `POWER-GAP`：无标记且 gap ≥ 60 秒 → **真的没电了一段时间**（拔电源、电源关断、接触断开）
- `FAST-RESET`：无标记且 gap < 60 秒 → 复位级（看门狗、panic、瞬间掉压后立刻恢复）
- `SUSPECT-CLOCK`：gap 算成负数 → 时钟被往回调过，数据不可信
- `FIRST-RUN`：第一次跑，没有上一轮

另有一条防污染规则：如果上次心跳的 `boot_id` 和这次相同，说明只是心跳进程自己重启（`Restart=always`），直接跳过、不写 `outages.log`。

## 5. 怎么读

```sh
pro5-power-report            # 统计 + 明细 + 最近心跳
```

或者分开看：

```sh
awk -F'|' '{print $2}' /var/lib/pro5-power/outages.log | sort | uniq -c   # 各类事件计数
tail -3 /var/lib/pro5-power/heartbeat.log                                  # 断电前最后三行
cat /var/lib/pro5-power/events.log                                         # USB 插拔时刻
```

## 6. 判读矩阵

| 观察到的现象 | 指向 |
|---|---|
| 全是 `POWER-GAP`，最后心跳里 `udc:not attached`，负载和内存正常 | 外部供电自己断了：电源关断/欠流保护/接触不良 |
| `POWER-GAP`，最后心跳 `udc:configured` | 插着 USB 也断了 → 与 USB 无关，纯 DC 侧问题 |
| `FAST-RESET` 反复出现 | 看门狗或 panic；查 `pstore` 和 `journalctl -b -1` 尾部 |
| `GRACEFUL` 之后长时间 gap | 卡在关机流程（D1），不是断电 |
| gap 忽长忽短无规律，且总在低负载时 | 电源的低负载自动关断（充电宝类最典型） |

## 7. 它做不到什么

- **测不到电压和电流**。所以"是电压塌了还是电流不够"分不出来，只能靠外部万用表。
- **分不出"电源关断"和"焊点接触不良"**，两者现象一样。
- **10 秒精度**。断电时刻有 ±10 秒的模糊，判断次序够用，抓瞬态不够。
- 如果断电发生在关机流程里，`GRACEFUL` 标记可能已经写下，会掩盖真实原因 —— 看 gap 长度来区分。

## 8. 一句话

这套东西不是为了"修好"什么，而是为了**把猜测换成数据**：下次它再消失，`outages.log` 会直接告诉你"断了多久、当时插没插 USB、负载多少"。有了这个，才知道该去查焊点还是查内核。
---

## 9. 观测结果与撤销（2026-12-15 01:39）

**结论：这套东西跑了一整轮，什么都没抓到 —— 而这本身就是结论。**

- 部署区间：2026-12-14 23:16:56 → 2026-12-15 01:39:11，共 2 小时 42 分
- 心跳样本：828 条，全程 `wlan:up`、`udc:not attached`、`mem` 稳定在 2414–2421 MB、load 基本为 0
- `outages.log`：**只有一条 `FIRST-RUN`，没有任何 `POWER-GAP` / `FAST-RESET`**
- `events.log`：**根本不存在** —— 说明这 2 小时 42 分里 USB 一次都没插拔过

也就是说：**这台机器在完全脱离 USB、只靠 DC 供电的情况下，连续稳定运行了 2 小时 42 分，一次掉电都没有。** 这与 D11 的勘误一致 —— 之前"靠 USB 供电"的判断确实是错的，DC 那一路是好的。

用户判断机器已经稳定，决定撤销监控。设备侧已彻底清理：两个 unit 停用并删除、`/usr/local/sbin` 下四个脚本删除、`/var/lib/pro5-power` 删除、临时测试目录 `/root/pw-test` 删除。`systemctl is-system-running` 仍为 `running`，无残留。

原始数据留档在 `logs/power-forensics-2026-12-15/`（`outages.log` + `heartbeat.log`），仓库里的 `tools/power-watch/` 保留全部源码，将来需要时照第 2 节重新部署即可，几分钟的事。
