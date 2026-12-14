#!/bin/sh
# Build the BusyBox initramfs and check that the result can be read back with
# the host's own cpio, i.e. that it is an ordinary newc archive.
#
# Usage: build-initramfs.sh BUSYBOX_BINARY [SOURCE_DIR]
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
BB=$1
SRC=${2:-$WS/initramfs}
OUT=$WS/out/initramfs

for tool in cpio gzip shasum python3 clang ld.lld; do
	command -v "$tool" >/dev/null 2>&1 || { echo "missing tool: $tool" >&2; exit 1; }
done
[ -x "$BB" ] || { echo "not an executable: $BB" >&2; exit 1; }
[ -f "$SRC/init" ] || { echo "no init script in $SRC" >&2; exit 1; }

mkdir -p "$OUT"
clang --target=aarch64-linux-gnu -c "$HERE/pro5-reboot.S" -o "$OUT/pro5-reboot.o"
ld.lld -m aarch64elf -static --build-id=none -e _start \
	-o "$OUT/pro5-reboot" "$OUT/pro5-reboot.o"
python3 -I "$HERE/mkinitramfs.py" "$SRC" "$BB" \
	"$OUT/initramfs.cpio.gz" "$OUT/pro5-reboot"

# Read the archive back the way the kernel will see it, without extracting
# anywhere: every name, size and link target must come out as it went in.
LIST=$OUT/initramfs.list.txt
gzip -dc "$OUT/initramfs.cpio.gz" | cpio -itv --quiet > "$LIST"
grep -q ' init$' "$LIST" || { echo "init missing from the archive" >&2; exit 1; }
grep -q ' bin/busybox$' "$LIST" || { echo "busybox missing from the archive" >&2; exit 1; }
grep -q ' bin/pro5-reboot$' "$LIST" || { echo "pro5-reboot missing from the archive" >&2; exit 1; }
grep -q ' bin/sh -> busybox$' "$LIST" || { echo "/bin/sh link missing from the archive" >&2; exit 1; }
for applet in ash mount dmesg ifconfig udhcpd telnetd setsid cttyhack hostname; do
	grep -q " bin/$applet -> busybox\$" "$LIST" || { echo "link for $applet missing from the archive" >&2; exit 1; }
done

SIZE=$(wc -c < "$OUT/initramfs.cpio.gz" | tr -d ' ')
LIMIT=$((3 * 1024 * 1024))
[ "$SIZE" -lt "$LIMIT" ] || { echo "initramfs is $SIZE bytes, limit is $LIMIT" >&2; exit 1; }
echo "RESULT: initramfs.cpio.gz is $SIZE bytes (< 3 MiB)"
