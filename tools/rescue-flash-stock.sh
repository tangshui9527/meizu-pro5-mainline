#!/bin/sh
# Wait for the phone to show up in fastboot, then put the stock boot image
# back and boot Android. Used after a test kernel hangs: the bootloader
# window is only a second or two, too short to react by hand.
#
# Usage: rescue-flash-stock.sh            (waits up to ~5 minutes)
set -u

WS=$(cd "$(dirname "$0")/.." && pwd)
STOCK=$WS/private/stock/bootimg.img

[ -f "$STOCK" ] || { echo "missing $STOCK" >&2; exit 1; }

i=0
while [ $i -lt 600 ]; do
	if fastboot devices 2>/dev/null | grep -q fastboot; then
		echo "fastboot seen, flashing stock"
		fastboot flash bootimg "$STOCK" 2>&1 | tail -3
		sleep 1
		fastboot reboot 2>&1 | tail -1
		sleep 1
		fastboot devices 2>/dev/null | grep -q fastboot && fastboot reboot 2>&1 | tail -1
		echo "stock restored"
		exit 0
	fi
	sleep 0.5
	i=$((i + 1))
done

echo "no fastboot device in 5 minutes" >&2
exit 1
