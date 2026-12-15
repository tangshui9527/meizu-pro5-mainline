# Docker 内核配置与真机网络检查（2026-12-15）

## 目标与配置修正

r61 的 defconfig 没有启用 `CONFIG_BPF_SYSCALL`、`CONFIG_TUN` 或
`CONFIG_MEMCG_V1`。因此 `CONFIG_CGROUP_BPF` 因依赖未满足而没有进入最终配置；
rootlesskit/slirp4netns 没有 TUN 设备；cgroup v1 memory 也没有编入。旧配置还
使用已移除的 `CONFIG_CGROUP_BLKIO` 名称，并请求若干未满足依赖的 legacy
iptables 选项。

r62 的 defconfig 修正为：

- cgroup v2 设备控制：`CONFIG_BPF_SYSCALL=y`、`CONFIG_CGROUP_BPF=y`；
- rootless 隧道与 cgroup v1：`CONFIG_TUN=y`、`CONFIG_MEMCG=y`、
  `CONFIG_MEMCG_V1=y`；
- 块 I/O 与 bridge：`BLK_CGROUP`、throttling、BFQ、bridge、veth、
  conntrack 及 nftables NAT/masquerade/reject。旧 iptables 兼容层仍由
  `CONFIG_NFT_COMPAT` 提供。

`tools/check-kconfig.sh` 增加了这些依赖检查，150 项全部通过。`TD-37` 的
配置缺项已修正；cgroup v1 独立启动模式尚未真机验收。

## TUN 节点权限

r62 真机确认 `/dev/net/tun` 由 devtmpfs 生成为 `0600 root:root`。内核 TUN
驱动和字符设备都在，但 `dockertest` 无法打开它；以 rootless 用户启动
RootlessKit 时，创建 `tap0` 报 `Permission denied`。暂时将 devtmpfs 节点改为
`0666` 后，slirp4netns 能创建接口和默认路由并 ping 通虚拟网关，证实权限是
阻塞点。

r63 的 initramfs 在 `/dev` 挂载后把节点改为 `1000:1000`、`0600`，只让当前
rootless 服务账号访问。冷启动后属主和权限正确，普通用户运行 RootlessKit +
slirp4netns 成功；测试创建的网络命名空间已退出并清理。

## r62/r63 真机回归

- r62：Linux 7.3.8+e4a5da6-dirty；启用新内核配置后 rootful Docker 可创建并
  删除 `--network=none` 容器。临时自定义 bridge 容器取得 `eth0` 和默认路由，
  可 ping 通本地 bridge 网关。
- r63：保持 r62 内核，只更新 initramfs TUN 设备权限。镜像
  `out/pro5-docker-config-r63.img`，17,104,896 B，SHA-256
  `7301b4257f59abe285efffffe987dfe4264151bc9c3ef5a3de62e03a140d7169`。仅写
  `sda26`；分区回读摘要一致，普通重启后 UFS、systemd、Wi-Fi 均健康。
- `tools/check-docker-runtime.sh` 在 r63 真机通过：内核配置与 memory controller
  检查、rootful container create/remove、临时 bridge 到网关、普通用户的
  RootlessKit/slirp4netns 到虚拟网关。脚本清理临时 Docker 网络、RootlessKit
  state 和 helper。
- `tools/check-wifi.py --kernel e4a5da6 --samples 3 --interval 2` 三次采样通过；
  无 kernel Oops，Wi-Fi 关联、UFS、systemd 均正常，failed units 为零。

## 仍未验证的用户态网络

上述 bridge 和 slirp 测试都只验证到各自的本机虚拟网关，不代表容器能访问外网。
Docker daemon 两次都提示 IPv4 forwarding disabled。当前 rootful
`/etc/docker/daemon.json` 设为 `bridge=none`、`iptables=false`、
`ip6tables=false`；rootless daemon 配置相同，启动器还明确使用
`rootlesskit --net=host`，所以实际 rootless Docker 服务不会调用 slirp4netns。

现行系统仍在 cgroup v2 上运行。`/proc/cgroups` 显示 memory controller 已注册；
尝试在当前启动中临时挂载独立 v1 memory hierarchy，mount 返回
`cgroup already mounted or mount point busy`。因此只能确认内核编译和注册了 v1
memory controller，不能宣称 v1 启动模式或 Docker v1 资源限制已经真机通过。

完整 bridge/NAT 与 rootless slirp 服务需要改 Ubuntu rootfs 上的 Docker daemon
配置和 RootlessKit 启动器。这些文件位于 `sda44`；当前项目授权仅允许固件写
入 `sda26`，故本轮没有改动 `sda44`。详见 [技术债 TD-40](tech-debt.md)。
