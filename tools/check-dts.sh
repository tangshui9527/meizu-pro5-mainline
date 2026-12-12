#!/bin/sh
# Compile the Pro 5 board dts from the sparse v7.3.8 tree with host cpp+dtc
# and check that everything the first boot depends on is actually in the DTB.
#
# Usage: check-dts.sh [KERNEL_TREE]
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
TREE=${1:-$WS/linux}
DTS=$TREE/arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts
OUT=$WS/out/dtb

mkdir -p "$OUT"
sh "$HERE/build-dtb.sh" "$TREE" "$DTS" "$OUT/exynos7420-meizu-pro5.dtb"
python3 -I "$HERE/verify_dtb.py" "$OUT/exynos7420-meizu-pro5.dtb"
