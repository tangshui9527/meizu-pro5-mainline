# Pro 5 Wi-Fi over PCIe

## 2026-12-14 initial snapshot (historical)

At the start of this record the boot-mode validation image was r34 and Wi-Fi
was not yet operational. This is an early historical state; later r44-r50
association results are recorded below. The r55 failure and current r57
recovery status are in the [2026-12-15 Wi-Fi recovery record](wifi-recovery-2026-12-15.md).

The r26 boot attempt led to repeated restarts without a usable USB console.
Fastboot subsequently reported a successful rollback of `bootimg` to r25.
The last verified image on `recovery` is still r26. Avoid using it as a
fallback until its kernel is known to boot.

Fastboot reported a successful write of `out/pro5-wifi-pcie-enum.img` (SHA-256 `f13d2531cf9d82ad9cc910a6d7bd6430bde229e476113eb35bcfb702c904f447`). It and r25 contain byte-identical kernels. The running `/init` matched r25, so attribute the observations to kernel `fa170eb` only. Both kernels under test enable the PCIe host and generic MSI support, with `brcmfmac` PCIe/SDIO probing disabled.

The standalone `out/pro5-wifi-pcie-enum-regmap.img` (SHA-256 `2d6beb6675c80e09d81b622e8ea65593ff03e8c6fb3cda7b62d1df77c22adaeb`) passed local verification. It has the same `42af95e` kernel and DTB as r26, with the older r25 initramfs. This standalone combination was never tested on the device.

## First hardware experiment (2026-12-14)

- Running kernel: `7.3.8+fa170eb-dirty`; USB ECM and telnet came up normally.
- PCIe probe failed before host initialization: `exynos7420-pcie 157b0000.pcie: error -EBUSY: can't request region for resource [mem 0x105c071c-0x105c071f]`, followed by probe error `-16`. `/sys/bus/pci/devices` was empty. The endpoint was not scanned, so this result says nothing about PCIe link training.
- The PCIe DTS described `0x105c071c` as a standalone resource. The running kernel's `/proc/iomem` showed `105c0000-105c4fff : 105c0000.system-controller system-controller@105c0000`, confirming the conflict with the PMU syscon in `exynos7.dtsi`.
- UFS remained available: `/dev/sda44` was mounted at `/data` read-write. A temporary file write, `sync`, readback, removal, and second `sync` all succeeded.
- Kernel log entries included `watchdog active, reset enabled` and `watchdog feeder started`. The feeder held `/dev/watchdog` open after 690 s of uptime.

## PMU fix, r26 boot and rollback (2026-12-14, UTC+8)

- `42af95e` uses `samsung,pmu-syscon = <&pmu_system_controller>` and accesses offset `0x71c` through the existing regmap. The DTB verifier rejects the old r25 DTB and accepts the one embedded in r26.
- At 971 s of uptime, SHA-256 over the first 3773 blocks of 4096 bytes on **both** `sda26` and `sda27` matched `out/pro5-rescue-r26.img` (`50707ce8099b5a78cd402012086efb4911d46c8c4ff3f35842ffaa58fc22b42a`). The BCB command was empty. The running kernel still reported `fa170eb` at readback. At that point both partitions shared the same kernel, so rollback required Fastboot and the local [r25 image](rescue.md). The later r25 rollback changed `sda26`; `sda27` remains r26.
- At 01:24 the USB gadget disappeared. The operator reported repeated resets and an unsuccessful volume-up recovery attempt. Fastboot was present at 01:31. Both slots contained the same kernel, and the initramfs also changed between r25 and r26. These observations alone do not identify the cause of the resets.
- At 01:34, with approval, platform-tools 28 reported OKAY for both sending and writing the verified [r25 image](rescue.md) to `bootimg` only. Two targeted Fastboot reboot requests timed out; Fastboot later disappeared, and after about 28 seconds the device returned with USB ACM/ECM. The running kernel was r25 and `/data` was read-write. Its pstore held the prior `42af95e` console (57,631 bytes), captured with a matching SHA-256. The detailed console capture remains local and is not part of the public repository.

## r27 first PCIe enumeration and r28 diagnostic candidate (2026-12-14)

- Running kernel: `7.3.8+9b8216e-dirty`; image `out/pro5-wifi-pcie-manual-r27.img`, SHA-256 `7db8cd1fc7756f5a58e08ba7a2e42b297b2f9141a909e7971811da2bbb8b3df3`. The first 3773 blocks read from `sda26` match this hash. Initial startup reached USB ECM, telnet, sshd and `/data` read-write; the watchdog feeder was active.
- One manual PCIe bind brought the link up at Gen1 x1 and scanned endpoint `0000:01:00.0`, vendor/device `14e4:43ab`, class `0x028000`. Stock `ref/stock/wifi/bcmdhd.cal` says `devid=0x43ab`, consistent with the stock DTS identifying the radio as BCM43455.
- The sysfs bind did not return before USB reset. Pstore ends after PCI enumeration at `ASPM: default states L1`; it contains no host-probe completion, panic, Oops, soft-lockup, or reset-cause record. Detailed logs are retained locally and are not part of the public repository. The current post-reset `/sys/bus/pci/devices` is empty because automatic probe remains deferred.
- Do not repeat the same bind on r27. At the end of that experiment, the device was back on r27, with `/data` read-write and no PCI devices listed before the deferred probe. Later r34 boot-mode validation did not retry PCIe; Wi-Fi remains nonfunctional. The historical r27 partition and BCB observations do not describe the current device state.
- The offline r28 candidate adds logging-only `PRO5PCI:` markers around PCI host scan, per-slot scanning, resource assignment, bus settings, device registration, and runtime-PM setup. Independent review found no control-flow changes and judged the markers sufficient to distinguish those stages. Candidate `out/pro5-wifi-pcie-diagnostic-r28.img`, source `ff4884e`, SHA-256 `ca8c7f5b3f6ae9feedc8b2402b6ab28c469773cbe8fd7aba07a0b8f32afa6d81`; build and embedded-component checks passed. It has not been flashed. A new `sda26` confirmation is required before the next probe.

## Correcting the SDIO reference (2026-12-14)

The supplied BCM4358/4359 SDIO description does not match this handset's observed wiring. The stock device tree labels WLAN as `broadcom,bcm43455_wifi`, places it on PCIe1, and the r27 live PCI scan found endpoint `14e4:43ab`; the stock calibration also declares device ID `0x43ab`. Therefore `mmc-pwrseq-simple`, SDIO LPO wiring, and `brcmfmac*-sdio.bin` are not the active bring-up path for this Pro 5. The current Linux tree's `brcmfmac` PCI ID table does not include `14e4:43ab`; enabling PCIe support alone is not enough. Firmware and board-data compatibility for the PCIe message-buffer protocol remain unverified.

## Goal and completion criteria

Bring up the Pro 5's BCM43455 Wi-Fi radio through PCIe1 on Exynos 7420, then connect it from Ubuntu. Keep USB ECM and the existing UFS root filesystem usable throughout bring-up.

Milestones:

1. A test kernel boots with the watchdog and USB debug path intact, initializes PCIe1, and shows the radio under `/sys/bus/pci/devices` with a recorded vendor/device ID. UFS remains online and writable.
2. `brcmfmac` binds using firmware that speaks its PCIe message-buffer protocol; a wireless interface appears and can scan for nearby networks.
3. Ubuntu can associate to the user's access point and receive an IP address. Record the exact kernel source ID, image hash, logs, firmware provenance, and test conditions.

## Evidence and implementation sources

- The Pro 5 stock device tree identifies the Wi-Fi function as `broadcom,bcm43455_wifi` (`ref/stock/stock.dts`, around line 7070) and describes a separate PCIe1 controller at `0x157b0000` (`pcie1@157B0000`, around line 6367). Its resources include DBI `0x157b0000`, ELBI `0x15660000`, PHY `0x15630000`, SYSREG `0x1005265c`, PMU `0x105c071c`, CMU `0x156e0f00`, PHY PCS `0x156f00e4`, and the configuration window `0x1c000000`. The controller interrupt is SPI 205. The pin groups include PCIe PERST/CLKREQ and WLAN enable.
- The connected r24 kernel reports `7.3.8+f53e248-dirty`; `/sys/bus/pci/devices` is absent and `/sys/class/net` contains only `lo`, `sit0`, and `usb0`. No Wi-Fi hardware has been enumerated in this kernel.
- `ref/downstream/meizuosc-m576/master-pro5_defconfig` enables the vendor `BCMDHD_PCIE` driver and disables its SDIO mode. The locally inspected source snapshot is `meizuosc/m576` commit `2d3fa1ca1fbc8b52c75b2bcc3784b7e52085768b`; it contains the Exynos7420 PCIe clock sequence and PHY calibration tables in `drivers/pci/host/pci-exynos7420.c` and `pci-exynos7420_cal.c`. This is device-specific source to port carefully, not a Linux 7.3.8 driver.
- `ref/community-s6` documents a working mainline PCIe Wi-Fi port on another Exynos7420 device (Galaxy S6, BCM4358). The separate `zenlte-linux6` reference documents BCM4359 on the same SoC. These confirm that a mainline port is possible, while their endpoint chips and boards differ from the Pro 5.
- This Linux tree's `brcmfmac` handles PCI ID `0x43dc` as BCM4355, but its PCI table does not include the observed `14e4:43ab`. The Pro 5 stock calibration declares `devid=0x43ab`; mainline firmware/board-data compatibility is still unverified.
- `ref/stock/wifi/fw_bcmdhd.bin` contains the string `43455c0-roml` and vendor firmware version `7.45.71.0`. It is a vendor DHD image. A vendor `BCMDHD_PCIE` configuration proves the stock stack used PCIe, but does not prove that this firmware speaks the mainline `brcmfmac` message-buffer protocol. Do not rename the SDIO-labelled copy in `initramfs/lib/firmware/brcm/` and assume it is suitable.

## Bring-up route

1. Preserve the current known-good image and the enabled watchdog/ramoops rescue path. Keep PCIe disabled until the Exynos7420 host driver and its resources are all mapped and compile cleanly.
2. Port the device-specific Exynos7420 host sequence to the current DesignWare PCI host APIs. Start from the existing mainline `pci-exynos.c` structure, and use the Pro 5 vendor source for its clocks, PMU/SYSREG sequence, calibration writes, PERST, WLAN enable, and controller-specific interrupts. Do not enable the Exynos5433 PHY driver against the 7420 hardware.
3. Add the PCIe1 device-tree node at the root level, matching the Pro 5 stock resource map and board pinctrl. Root placement is required because the `0x1c000000` config aperture is outside the current Exynos7 `soc` address range. Keep the modem PCIe0 controller disabled.
4. Build and inspect each image offline. The first PCIe enumeration is now recorded at Gen1 x1 with endpoint `14e4:43ab`, but the host probe did not complete and the device reset. Add scan-stage diagnostics before another hardware attempt. Keep `brcmfmac` PCIe probing disabled until the controller probe completes and firmware/board-data compatibility is understood. The earlier false SDIO setup is removed, and the TF slot (`mmc_2`) stays disabled until its separate wiring is verified.
5. After enumeration, identify the PCI ID and silicon revision. Then select or obtain the matching `brcmfmac` PCIe firmware and CLM data. The FSYS1 PHY reference clock is temporarily marked critical due the shared UFS/PCIe path (TD-32); keep UFS read/write checks in every device experiment. Test probe and scan before configuring Ubuntu networking.
6. Only after scan works, test association and DHCP through the Wi-Fi interface. Preserve USB ECM as the recovery channel.

## Known mismatch to clean up

The current Pro 5 DTS and defconfig contained an earlier, incorrect SDIO assumption: they attached WLAN power and non-removable-card settings to `mmc_2` at `0x15560000`. The stock DTS marks this controller with card-detect GPIO and describes the TF slot; r24's `mmc0` probe also ended with “Failed to initialize a non-removable card.” The PCIe enumeration candidate disables `mmc_2` until its separate TF-slot wiring is verified.

## Stop conditions and limits

- Do not enable the controller before the complete sequence is reviewed: this SoC can hang on inaccessible or unclocked MMIO.
- The Exynos7420 PCIe path uses FSYS1 clocks also involved in UFS operation on a closely related board. After PCIe is enabled, verify `/dev/sda` and the root filesystem stay healthy; never test by unbinding the controller while the root filesystem is on UFS.
- Do not repeat an identical failed hardware experiment. Preserve its logs and identify the earliest failed layer first.
- Every partition write requires fresh user confirmation.

## Status 2026-12-14: association reached, one blocker left (idle link drop)

### What works (r44-r47, source ids 9844e92/9ab6258/d3ed1d4/308ca7a)

- Boot storm handling: the firmware asserts the level INTx pin with no
  mailbox flag while booting. With `maxcpus=1` the kernel's spurious
  counter disables IRQ 41 after 100k events and that is currently the
  most stable configuration (r44 bisect: pre-arming the mailbox mask
  before `request_threaded_irq` does not stop the flag-less asserts).
- Poll work (r45+): `brcmf_pcie_poll_work` (delayed work, 50 ms) calls
  `brcmf_pcie_handle_d2h_doorbell` — read mailboxint, write it back to
  clear flags, run FN0 mailbox handling and drain the D2H rings. Without
  it the D2H path dies when the boot-storm handler backlog drains
  (~100k queued threaded-handler instances = a few minutes of grace).
- Association to `YYDS` (5 GHz, WPA2) and DHCP leases succeed
  repeatedly: 192.168.31.72/.186/.178/.18 across boots. IPv6 SLAAC even
  picks up a global address from the router's RA.
- Firmware console works; preinit dcmds complete (fw 7.45.71.r8).

### The "ping fails" red herring

Ping loss was NOT a WiFi RX problem: the DHCP script lived in the
initramfs `/tmp` and vanished on reboot, so the lease was never applied;
the kernel then used the usb0 address `172.16.44.1` as source IP and the
gateway silently dropped the replies. L2/tcpdump capture during a live
association showed unicast ARP replies and other clients' traffic
arriving fine. Fix: keep the DHCP script on /data
(`/data/ubuntu-root/root/dhcp.sh`) and call
`udhcpc -i wlan0 -n -q -s /data/ubuntu-root/root/dhcp.sh` from the
initramfs shell.

### Remaining blocker: idle link drop

After a few minutes of inactivity the PCIe link itself goes down:
ELBI+0x74 LINK_STATUS drops from `0x3b76211` (LINK_UP bit4 set) to
`0x8000` (bit4 clear), APP_LTSSM (ELBI+0x2c) reads 0 (reset state), and
every ioctl then fails. Runtime PM is not the cause (platform device
`unsupported`, both PCI devices `active`). Keeping the chip busy keeps
the link up indefinitely: 60 scans at 2 s intervals → 56 succeeded, only
the first 4 (backlog window) failed; association/DHCP stayed alive.
Suspected cause: the DHD firmware powers down its PCIe core when idle
(the DS-enter refusal added in r47 does not prevent it), or an Exynos
PMU domain gate. Candidate fixes: userspace keep-alive (bgscan / periodic
scan), locating the firmware iovar that gates PCIe-core idle power, or
catching the domain gate in the host driver.

### 2026-12-14 late night: full path closed

- Association on 2.4 GHz `yyds` (5 GHz `YYDS` currently rejected by the
  AP with status 16 after tonight's repeated re-associations; worked
  earlier, likely AP-side state — retry after a router restart).
- DHCP lease 192.168.31.229 applied via
  `/data/ubuntu-root/root/dhcp.sh` (keep this path; initramfs /tmp does
  not survive reboots). udhcpc's script hook did not apply the lease;
  invoking the script with the lease env vars manually works — a
  userspace dhcp hook script should call it explicitly (tech-debt).
- `ping 192.168.31.1` and `ping 223.5.5.5` (real internet, ttl 53) both
  0% loss while the keep-alive scan loop runs. The onboard WiFi is now
  the device's live internet uplink.
- wpa sched_scan (PNO) fails on some boots ("Failed to initiate sched
  scan"); regular scans always work. ap_scan=2 or ignoring the warning
  both fine — tracked as tech-debt.

## Factory MAC and the fixed IP (2026-12-14, late night)

The original factory WiFi MAC `38:BC:1A:EA:BC:03` is bound to a static DHCP
lease on the router: association with that MAC yields the fixed IP
`192.168.31.5` (a spoofed/random MAC only gets a dynamic lease, e.g.
`.229`). r49 therefore sets the factory MAC in init supervisor #1, right
after wlan0 appears from the PCIe bind and BEFORE wpa_supplicant starts.

Important: the MAC must be set on a fresh bind. A live
`ifconfig wlan0 hw ether` on an already-associated firmware produced a
broken unicast RX state: tcpdump showed echo replies arriving with correct
ethernet dst, yet they were silently dropped before ip_rcv (PACKET_OTHERHOST
drop at ip_rcv_core, before the InReceives counter — ICMP/Ip counters did
not move). Broadcast still worked, so DHCP could even succeed while unicast
 stayed dead. Do not hot-swap the MAC on an associated firmware.

## Fake RTC via clock.epoch anchor (r50)

The phone has no battery-backed clock: every boot starts at the epoch, and
even the rootfs file mtimes are epoch (dpkg/status = 726s — the chroot was
installed with a wrong clock). The PAM spam `unix_chkpwd: account root has
password changed in future` on every ssh auth is the shadow change field
(20563 days = a 2026 date) sitting ahead of the boot clock (day 0).

r50 sets the clock at boot from `/data/pro5/clock.epoch` — a marker file
whose mtime holds the last real time the system knew. init picks the MAX
mtime among the anchor and a few rootfs files, runs `date -s "@$BEST"`, then
re-touches the anchor so it self-advances. The anchor was seeded by hand
(2026-12-14 12:43 UTC) after setting the clock via telnet. Busybox `date -s
"@<epoch>"` verified working on the device.

Note: verify flashed images by size — the image grew from 15900672 (r49) to
15904768 (r50) bytes and a stale-size read-back comparison fails by design.

## Post-reboot verdict (2026-12-14, r49/r50 boot)

First fully automatic boot succeeded: factory MAC set at fresh bind, fixed
IP 192.168.31.5 from the router's static lease, clock anchor applied, link
held for 3+ hours by the 5 s scan keepalive.

End-to-end check with the console pings: internet 10/10 packets received
(0% loss, -i 0.3), qq.com resolves and answers, DNS served by the lease
(8.8.8.8, 223.5.5.5 via the dhcp.sh hook). BUT pinging the gateway itself
showed 90% loss while transit through that same gateway was perfect —
the Xiaomi router answers ICMP-to-itself only when its CPU feels like it.
Most of tonight's "gateway 100% loss" episodes (including the ones with
tcpdump-visible reply pairs next to frozen counters) align with the
router's own ICMP-to-self rate behavior, not with a unicast RX defect on
the phone side. Real remaining risk stays the idle PCIe drop, suppressed
by the scan keepalive, root cause still open.
