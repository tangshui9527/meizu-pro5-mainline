#!/bin/sh
# Pack the test boot image from a built kernel and the BusyBox initramfs, and
# read the result back to prove that what went in is what came out.
#
# Usage: build-test-image.sh KERNEL_IMAGE DTB [OUTPUT]
#
# DTB is the device tree the build produced next to the kernel. It is not
# packed: the tree is built into the kernel (patch 0001). It is passed so the
# check can confirm that the blob inside the kernel is exactly that one.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
KERNEL=$1
DTB=$2
OUTPUT=${3:-$WS/out/pro5-7.3.8-test.img}
INITRD=$WS/out/initramfs/initramfs.cpio.gz

for f in "$KERNEL" "$DTB" "$INITRD"; do
	[ -f "$f" ] || { echo "not found: $f" >&2; exit 1; }
done

python3 -I "$HERE/mkbootimg.py" \
	--kernel "$KERNEL" --ramdisk "$INITRD" --output "$OUTPUT"

echo "--- read back"
python3 -I "$HERE/check-boot-image.py" "$OUTPUT" "$KERNEL" "$INITRD" "$DTB"
