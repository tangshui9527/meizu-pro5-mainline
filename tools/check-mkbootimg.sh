#!/bin/sh
# Positive control for mkbootimg.py: take the kernel and the ramdisk out of
# the boot image that ships with the phone, pack them again with the tool,
# and require the result to be the original file byte for byte.
#
# The stock image is padded with zeros up to the full 24 MiB of the
# partition and carries an id computed by some other tool, so the comparison
# pads the rebuilt image the same way and the stock id is passed in. If this
# passes, every header field, address and page alignment the tool writes is
# one the bootloader is known to start.
#
# Usage: check-mkbootimg.sh STOCK_BOOTIMG
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
STOCK=$1
OUT=$WS/out/mkbootimg-check
LIMIT=$((24 * 1024 * 1024))

[ -f "$STOCK" ] || { echo "not found: $STOCK" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT/unpacked"
python3 -I "$HERE/unpack_bootimg.py" --extract "$OUT/unpacked" "$STOCK" > "$OUT/unpacked.txt"

# Read the stock header back rather than trusting remembered numbers.
python3 -I - "$STOCK" > "$OUT/header.txt" <<'PY'
import struct, sys
with open(sys.argv[1], "rb") as f:
    h = f.read(1632)
magic, ksz, kaddr, rsz, raddr, ssz, saddr, tags, page, ver, osver, board, cmdline, ident, extra = \
    struct.unpack("<8s10I16s512s32s1024s", h)
assert magic == b"ANDROID!" and ssz == 0 and ver == 0, "not a version 0 image without a second stage"
assert (kaddr - 0x80000) == raddr - 0x2000000 == tags - 0x100 == saddr - 0xf78000, "addresses are not the expected base + offsets"
print(f"--base {kaddr - 0x80000:#x} --pagesize {page} --id {ident.hex()}")
PY
ARGS=$(cat "$OUT/header.txt")

python3 -I "$HERE/mkbootimg.py" \
	--kernel "$OUT/unpacked/kernel.bin" --ramdisk "$OUT/unpacked/ramdisk.bin" \
	--output "$OUT/rebuilt.img" $ARGS > "$OUT/rebuilt.txt"

# Pad to the size of the stock file, which is the size of its partition.
STOCK_SIZE=$(wc -c < "$STOCK" | tr -d ' ')
REBUILT_SIZE=$(wc -c < "$OUT/rebuilt.img" | tr -d ' ')
[ "$REBUILT_SIZE" -le "$STOCK_SIZE" ] || { echo "rebuilt image is larger than the stock one" >&2; exit 1; }
cp "$OUT/rebuilt.img" "$OUT/rebuilt-padded.img"
head -c $((STOCK_SIZE - REBUILT_SIZE)) /dev/zero >> "$OUT/rebuilt-padded.img"

if cmp -s "$OUT/rebuilt-padded.img" "$STOCK"; then
	echo "RESULT: repacking the stock kernel and ramdisk gives the stock image byte for byte ($STOCK_SIZE bytes)"
else
	echo "RESULT: FAIL, the rebuilt image differs from the stock one" >&2
	cmp -l "$OUT/rebuilt-padded.img" "$STOCK" 2>/dev/null | head -n 5 >&2
	exit 1
fi
