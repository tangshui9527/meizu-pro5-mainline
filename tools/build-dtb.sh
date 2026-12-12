#!/bin/sh
# Compile one in-tree arm64 board dts the way Kbuild does (cpp, then dtc),
# using only host tools. Meant for quick local iteration; the real build is
# done by "make dtbs" with the kernel's own scripts/dtc.
#
# Usage: build-dtb.sh KERNEL_TREE DTS [OUT_DTB]
set -eu

TREE=$1
DTS=$2
OUT=${3:-${DTS%.dts}.dtb}

for tool in cc dtc; do
	command -v "$tool" >/dev/null 2>&1 || { echo "missing tool: $tool" >&2; exit 1; }
done

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# cc -E rather than cpp: the macOS /usr/bin/cpp shim mangles the -I flags.
cc -E -nostdinc -I "$TREE/include" -I "$TREE/arch/arm64/boot/dts" \
   -I "$TREE/scripts/dtc/include-prefixes" -undef -D__DTS__ -pipe \
   -x assembler-with-cpp "$DTS" > "$TMP/preprocessed.dts"

# -Wno-unit_address_vs_reg: the vendor-era SoC dtsi files trip this a lot and
# it is not something a board file can fix.
dtc -@ -I dts -O dtb -o "$OUT" \
    -i "$TREE/arch/arm64/boot/dts/exynos" \
    -i "$TREE/scripts/dtc/include-prefixes" \
    -Wno-unit_address_vs_reg "$TMP/preprocessed.dts"

echo "wrote $OUT ($(wc -c < "$OUT" | tr -d ' ') bytes)"
