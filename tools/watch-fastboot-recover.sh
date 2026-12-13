#!/bin/sh
# Always-on fastboot watcher: the moment the phone shows up in fastboot, flash
# the stock boot image back, reboot, wait for Android, and read the ramoops
# region the test kernel left behind. Everything goes to a log file so a
# stalled prompt is never mistaken for a stalled watch.
#
# Usage: watch-fastboot-recover.sh DUMP_BASENAME [MINUTES]
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
DUMP=${1:-$WS/out/pro5-ramoops-raw.bin}
MINUTES=${2:-45}
LOG=$WS/out/watch-recover.log
STOCK=$WS/private/stock/bootimg.img
SERIAL=192.168.31.5:5555

say() {
	printf '%s %s\n' "$(date '+%H:%M:%S')" "$*" >>"$LOG"
}

: >"$LOG"
say "watcher start, ${MINUTES} min budget, dump -> $DUMP"

end=$(( $(date +%s) + MINUTES * 60 ))
while [ "$(date +%s)" -lt "$end" ]; do
	dev=$(perl -e 'alarm 1; exec @ARGV' fastboot devices 2>/dev/null || true)
	if [ -z "$dev" ]; then
		sleep 0.5
		continue
	fi

	say "fastboot seen: $dev"
	perl -e 'alarm 150; exec @ARGV' fastboot flash bootimg "$STOCK" >>"$LOG" 2>&1 || true

	i=0
	while [ "$i" -lt 4 ]; do
		perl -e 'alarm 15; exec @ARGV' fastboot reboot >>"$LOG" 2>&1 || true
		sleep 2
		dev=$(perl -e 'alarm 1; exec @ARGV' fastboot devices 2>/dev/null || true)
		[ -z "$dev" ] && break
		i=$((i + 1))
	done
	say "stock flashed, rebooted"

	i=0
	while [ "$i" -lt 40 ]; do
		adb connect "$SERIAL" >/dev/null 2>&1 || true
		if adb devices | grep -q "$SERIAL	device"; then
			say "android up after ~$((i * 5))s"
			break
		fi
		i=$((i + 1))
		sleep 5
	done

	if adb devices | grep -q "$SERIAL	device"; then
		sh "$HERE/dump-ramoops.sh" "$DUMP" "$SERIAL" >>"$LOG" 2>&1 || true
		say "dump finished"
	else
		say "android did not come up, dump skipped"
	fi

	say "cycle done, waiting for the next fastboot window"
done
say "watcher exit"
