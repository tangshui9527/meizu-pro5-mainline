#!/bin/sh
# Read the pstore/ramoops region out of a running Android and list the debug
# markers the test kernel left in the console record.
#
# Usage: dump-ramoops.sh [OUTPUT_BASENAME] [ADB_SERIAL]
#   OUTPUT_BASENAME defaults to out/pro5-ramoops-raw.bin
#
# The region is fixed by the board dts of the test kernel: 1 MiB at physical
# 0x60000000. Android's /dev/mem only allows RAM, so 2 MiB is read from the
# start of the region (the console record lives at +0xc0000) and the console
# slice is cut out locally.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
RAW=${1:-$WS/out/pro5-ramoops-raw.bin}
SERIAL=${2:-192.168.31.5:5555}
CONSOLE=$RAW.console

adb -s "$SERIAL" shell 'su -c "dd if=/dev/mem of=/data/local/tmp/ramoops.bin bs=4096 skip=393216 count=512 2>/dev/null"' >/dev/null
adb -s "$SERIAL" pull /data/local/tmp/ramoops.bin "$RAW" >/dev/null
adb -s "$SERIAL" shell 'su -c "rm -f /data/local/tmp/ramoops.bin"' >/dev/null

# console record: 256 KiB at +0xc0000
dd if="$RAW" of="$CONSOLE" bs=4096 skip=192 count=64 2>/dev/null

echo "raw      $RAW ($(wc -c < "$RAW" | tr -d ' ') bytes)"
echo "console  $CONSOLE ($(wc -c < "$CONSOLE" | tr -d ' ') bytes)"
echo "records  $(grep -ac '^\[ *[0-9]' "$CONSOLE" || true)"
echo "markers  $(grep -ac 'PRO5DBG' "$CONSOLE" || true)"
echo "--- last markers"
grep -a 'PRO5DBG' "$CONSOLE" | tail -8
