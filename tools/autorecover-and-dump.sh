#!/bin/sh
# Rescue a hung test boot and bring its log home, in one go.
#
# Usage: autorecover-and-dump.sh [OUTPUT_BASENAME] [WAIT_SECONDS]
#
# Waits for the phone to show up in fastboot (the user has to get it there by
# hand: the bootloader only enters fastboot from the key combination, TD-16),
# flashes the stock boot image back, boots Android, and reads the ramoops
# region the test kernel left behind. The wait defaults to 900 s.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
RAW=${1:-$WS/out/pro5-ramoops-raw.bin}
WAIT=${2:-900}
SERIAL=192.168.31.5:5555
STOCK=$WS/private/stock/bootimg.img

echo "waiting up to ${WAIT}s for fastboot..."
i=0
while [ "$i" -lt "$WAIT" ]; do
	dev=$(perl -e 'alarm 1; exec @ARGV' fastboot devices 2>/dev/null || true)
	if [ -n "$dev" ]; then
		echo "fastboot seen: $dev"
		break
	fi
	i=$((i + 1))
	sleep 0.5
done
[ -n "${dev:-}" ] || { echo "no fastboot within ${WAIT}s" >&2; exit 1; }

echo "flashing stock..."
perl -e 'alarm 150; exec @ARGV' fastboot flash bootimg "$STOCK" 2>&1 | tail -2

# This bootloader routinely answers the first "reboot" with usb_read failed and
# stays put; resend until the device is gone from fastboot.
i=0
while [ "$i" -lt 4 ]; do
	perl -e 'alarm 15; exec @ARGV' fastboot reboot 2>&1 | tail -1 || true
	sleep 2
	dev=$(perl -e 'alarm 1; exec @ARGV' fastboot devices 2>/dev/null || true)
	[ -z "$dev" ] && break
	i=$((i + 1))
done

echo "waiting for Android..."
i=0
while [ "$i" -lt 60 ]; do
	adb connect "$SERIAL" >/dev/null 2>&1 || true
	if adb devices | grep -q "$SERIAL	device"; then
		echo "android up after ~$((i * 5))s"
		break
	fi
	i=$((i + 1))
	sleep 5
done
adb devices | grep -q "$SERIAL	device" || { echo "android did not come up" >&2; exit 1; }

echo "reading ramoops..."
sh "$HERE/dump-ramoops.sh" "$RAW" "$SERIAL"
