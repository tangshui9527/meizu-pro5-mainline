#!/bin/sh
# Export the working tree changes of the sparse v7.3.8 checkout as patch
# files, one topic per file, without committing anything. The build in the
# sandbox clones the pristine tag and applies these with "git apply".
#
# Usage: export-patches.sh [KERNEL_TREE]
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
TREE=${1:-$WS/linux}
OUT=$WS/patches

# Keep the tree an honest "upstream + patches" tree: only tracked files, and
# the two added ones, may differ from the tag.
NEW_FILES="arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts arch/arm64/configs/pro5_headless_defconfig"

# Some files differ from a sibling file in letter case only. On a host
# filesystem that does not distinguish case (macOS) the two collapse into one
# as soon as the whole tree is checked out, and git reports them as modified.
# They are found by comparing every tracked path case-insensitively, and
# none of them is built by this configuration.
CASE_COLLISIONS=$(cd "$TREE" && git ls-files | LC_ALL=C sort -f |
	awk 'tolower($0) == tolower(prev) { print prev; print $0 } { prev = $0 }' |
	LC_ALL=C sort -u)

( cd "$TREE" && git add -N $NEW_FILES )

rm -rf "$OUT"
mkdir -p "$OUT"

emit() { # emit FILE MESSAGE PATHSPEC...
	file=$1; shift
	( cd "$TREE" && git diff --no-color HEAD -- "$@" ) > "$OUT/$file"
	lines=$(wc -l < "$OUT/$file" | tr -d ' ')
	printf '%-86s %5s lines\n' "$file" "$lines"
}

emit 0001-arm64-let-a-built-in-device-tree-replace-the-bootloader-one.patch \
	arch/arm64/Kconfig arch/arm64/kernel/setup.c
emit 0002-clocksource-arm_arch_timer-read-the-physical-counter-when-firmwar.patch \
	drivers/clocksource/Kconfig drivers/clocksource/arm_arch_timer.c
emit 0003-clk-samsung-exynos7-keep-the-PERIC-interface-clocks-on.patch \
	drivers/clk/samsung/clk-exynos7.c
emit 0004-arm64-dts-exynos-add-the-Meizu-Pro-5-and-its-headless-config.patch \
	arch/arm64/boot/dts/exynos/Makefile arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dts \
	arch/arm64/configs/pro5_headless_defconfig

BASE=$(cd "$TREE" && git rev-parse HEAD)
COVERED=$(for f in "$OUT"/0*.patch; do grep '^diff --git ' "$f"; done |
	sed -E 's#^diff --git a/(.*) b/.*#\1#' | sort -u)
{
	printf 'base_commit\t%s\n' "$BASE"
	printf 'covered\t%s\n' "$(echo $COVERED | tr ' ' ',')"
	printf 'excluded\t%s\n' "$(echo $CASE_COLLISIONS | tr ' ' ',')"
	( cd "$OUT" && shasum -a 256 0*.patch )
} > "$OUT/MANIFEST.tsv"

# Anything that is modified but not covered above would silently miss the
# build, so fail on a changed file the topic patches do not contain (the
# case collisions aside), and fail if they do not add up to the whole diff.
EXCLUDE=""
for f in $CASE_COLLISIONS; do
	EXCLUDE="$EXCLUDE :(exclude)$f"
done
printf '%s\n' $COVERED > "$OUT/.covered"
stray=$(cd "$TREE" && git diff HEAD --name-only -- . $EXCLUDE | grep -v -x -F -f "$OUT/.covered" || true)
rm -f "$OUT/.covered"
[ -z "$stray" ] || { echo "changed files that no patch covers:" >&2; echo "$stray" >&2; exit 1; }

whole=$(cd "$TREE" && git diff HEAD -- . $EXCLUDE | grep -c '^[+-][^+-]')
sum=0
for f in "$OUT"/0*.patch; do
	n=$(grep -c '^[+-][^+-]' "$f" || true)
	sum=$((sum + n))
done
[ "$sum" -eq "$whole" ] || { echo "patch lines ($sum) != tree diff lines ($whole)" >&2; exit 1; }
echo "base: $BASE"
echo "RESULT: patches cover the whole tree diff ($whole changed lines)"
