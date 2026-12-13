# Pro 5 Wi-Fi over PCIe

Last updated: 2026-12-14. Last observed hardware state: r24 was running; no PCI bus or Wi-Fi interface had been observed.

Offline candidate for the first PCIe enumeration test: `out/pro5-wifi-pcie-enum.img`, source id `fa170eb`, SHA-256 `f13d2531cf9d82ad9cc910a6d7bd6430bde229e476113eb35bcfb702c904f447` (14.74 MiB). It contains the Exynos7420 host driver and PCIe1 DT node. Generic MSI support is selected by `PCIE_DW_HOST`; `brcmfmac` PCIe/SDIO probing remains off. It has not been flashed.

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
- This Linux tree's `brcmfmac` already handles PCI ID `0x43dc` as BCM4355 and has corresponding PCIe firmware names. Whether the Pro 5 BCM43455 enumerates with that ID and works with that firmware remains unverified; record the ID and chip revision before changing the driver.
- `ref/stock/wifi/fw_bcmdhd.bin` contains the string `43455c0-roml` and vendor firmware version `7.45.71.0`. It is a vendor DHD image. A vendor `BCMDHD_PCIE` configuration proves the stock stack used PCIe, but does not prove that this firmware speaks the mainline `brcmfmac` message-buffer protocol. Do not rename the SDIO-labelled copy in `initramfs/lib/firmware/brcm/` and assume it is suitable.

## Bring-up route

1. Preserve the current known-good image and the enabled watchdog/ramoops rescue path. Keep PCIe disabled until the Exynos7420 host driver and its resources are all mapped and compile cleanly.
2. Port the device-specific Exynos7420 host sequence to the current DesignWare PCI host APIs. Start from the existing mainline `pci-exynos.c` structure, and use the Pro 5 vendor source for its clocks, PMU/SYSREG sequence, calibration writes, PERST, WLAN enable, and controller-specific interrupts. Do not enable the Exynos5433 PHY driver against the 7420 hardware.
3. Add the PCIe1 device-tree node at the root level, matching the Pro 5 stock resource map and board pinctrl. Root placement is required because the `0x1c000000` config aperture is outside the current Exynos7 `soc` address range. Keep the modem PCIe0 controller disabled.
4. Build and inspect the resulting config, DTB, and boot image offline. The first hardware experiment enables PCIe host bring-up and the generic MSI support selected by the DesignWare host core; `brcmfmac` PCIe probing stays disabled until the endpoint ID is recorded. The earlier false SDIO setup is removed, and the TF slot (`mmc_2`) stays disabled for this experiment. Its pass condition is endpoint enumeration plus continued USB ECM, UFS reads/writes, and watchdog operation; an absent endpoint with a healthy boot is a PCIe-link failure, while loss of USB/UFS or a watchdog reset is a stop-and-analyze result.
5. After enumeration, identify the PCI ID and silicon revision. Then select or obtain the matching `brcmfmac` PCIe firmware and CLM data. The FSYS1 PHY reference clock is temporarily marked critical due the shared UFS/PCIe path (TD-32); keep UFS read/write checks in every device experiment. Test probe and scan before configuring Ubuntu networking.
6. Only after scan works, test association and DHCP through the Wi-Fi interface. Preserve USB ECM as the recovery channel.

## Known mismatch to clean up

The current Pro 5 DTS and defconfig contained an earlier, incorrect SDIO assumption: they attached WLAN power and non-removable-card settings to `mmc_2` at `0x15560000`. The stock DTS marks this controller with card-detect GPIO and describes the TF slot; r24's `mmc0` probe also ended with “Failed to initialize a non-removable card.” The PCIe enumeration candidate disables `mmc_2` until its separate TF-slot wiring is verified.

## Stop conditions and limits

- Do not enable the controller before the complete sequence is reviewed: this SoC can hang on inaccessible or unclocked MMIO.
- The Exynos7420 PCIe path uses FSYS1 clocks also involved in UFS operation on a closely related board. After PCIe is enabled, verify `/dev/sda` and the root filesystem stay healthy; never test by unbinding the controller while the root filesystem is on UFS.
- Do not repeat an identical failed hardware experiment. Preserve its logs and identify the earliest failed layer first.
- Every boot-partition write requires fresh user confirmation. No partition has been written for this Wi-Fi work.
