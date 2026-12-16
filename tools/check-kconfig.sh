#!/bin/sh
# Expand pro5_headless_defconfig with the kernel's own Kconfig tools on the
# host (no cross compiler needed) and check that every option it asks for,
# and every option the first boot depends on, actually made it into .config.
#
# Usage: check-kconfig.sh [KERNEL_TREE]
#
# Host requirements: gmake, the Homebrew LLVM (clang + ld.lld, the Apple
# clang is rejected as too old), flex, and bison >= 3 from Homebrew.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
TREE=${1:-$WS/linux}
OUT=$WS/out/kconfig

for tool in gmake flex; do
	command -v "$tool" >/dev/null 2>&1 || { echo "missing tool: $tool" >&2; exit 1; }
done
export PATH="/opt/homebrew/opt/llvm/bin:/opt/homebrew/opt/bison/bin:$PATH"

DEFCONFIG=$TREE/arch/arm64/configs/pro5_headless_defconfig
[ -f "$DEFCONFIG" ] || { echo "not found: $DEFCONFIG" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT"
# A clean output directory is left behind, so that nothing is built from it.
( cd "$TREE" && gmake O="$OUT" ARCH=arm64 LLVM=1 pro5_headless_defconfig >/dev/null )

python3 -I "$HERE/check-defconfig.py" "$DEFCONFIG" "$OUT/.config" \
	ARCH_EXYNOS SMP NR_CPUS=8 \
	BUILTIN_DTB BUILTIN_DTB_NAME='"exynos/exynos7420-meizu-pro5"' GENERIC_BUILTIN_DTB \
	ARCH_TIMER_REGISTERS_NOT_FW_CONFIGURED ARM_ARCH_TIMER_OOL_WORKAROUND ARM_ARCH_TIMER \
	PM PM_GENERIC_DOMAINS EXYNOS_PM_DOMAINS CPU_IDLE ARM_EXYNOS7420_LEGACY_CPUIDLE ARM_PSCI_CPUIDLE=n \
	THERMAL THERMAL_OF EXYNOS_THERMAL THERMAL_EMULATION=n HOTPLUG_CPU \
	USB_GADGET USB_CONFIGFS USB_CONFIGFS_RNDIS USB_CONFIGFS_NCM USB_CONFIGFS_ECM USB_CONFIGFS_ACM \
	U_SERIAL_CONSOLE USB_U_ETHER USB_F_RNDIS USB_F_NCM USB_F_ECM USB_F_ACM VT \
	USB_DWC3 USB_DWC3_EXYNOS PHY_EXYNOS5_USBDRD \
	SCSI_UFSHCD SCSI_UFSHCD_PLATFORM SCSI_UFS_EXYNOS PHY_SAMSUNG_UFS BLK_DEV_SD \
	BLK_DEV_INITRD RD_GZIP DEVTMPFS DEVTMPFS_MOUNT \
	POWER_RESET POWER_RESET_SYSCON POWER_RESET_SYSCON_POWEROFF \
	PSTORE PSTORE_RAM PSTORE_CONSOLE \
	SOFTLOCKUP_DETECTOR DETECT_HUNG_TASK WQ_WATCHDOG DEFAULT_HUNG_TASK_TIMEOUT=30 \
	SERIAL_SAMSUNG SERIAL_SAMSUNG_CONSOLE SERIAL_EARLYCON \
	COMMON_CLK_SAMSUNG EXYNOS_ARM64_COMMON_CLK PINCTRL_SAMSUNG PINCTRL_EXYNOS_ARM64 MFD_SYSCON \
	PCI PCI_MSI PCI_EXYNOS7420 PCIE_DW_HOST BRCMFMAC \
	BRCMFMAC_PCIE BRCMFMAC_SDIO=n \
	BPF_SYSCALL CGROUP_BPF TUN MEMCG MEMCG_V1 \
	BLK_CGROUP BLK_DEV_THROTTLING BFQ_GROUP_IOSCHED \
	NETFILTER_XTABLES NF_CONNTRACK NF_NAT NF_TABLES NF_TABLES_INET \
	NFT_CT NFT_COMPAT NFT_NAT NFT_MASQ NFT_REJECT \
	CONFIGFS_FS TMPFS NET INET UNIX PACKET \
	BINFMT_ELF BINFMT_SCRIPT UNIX98_PTYS EPOLL EVENTFD SIGNALFD TIMERFD \
	MAGIC_SYSRQ DEBUG_FS PRINTK_TIME
