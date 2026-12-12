#!/bin/sh
# Cross compile the kernel on the host with Homebrew's LLVM.
#
# Usage: build-kernel-host.sh ELF_H [KERNEL_TREE]
#
# This is a compile check of the patches and the configuration, nothing
# more: the image that goes to the phone is built with GCC in the sandbox
# (tools/sandbox-build.sh) unless it is decided otherwise. What it proves is
# that the patched sources and pro5_headless_defconfig build to an Image
# without touching a sandbox.
#
# The result is reproducible: the same sources give the same Image byte for
# byte. The version string is set from fixed values rather than from the
# account, the clock and a build counter, and carries a short id derived from
# the patch manifest, so "uname -a" on the device names the source state:
#   7.3.8-dirty+<id> (builder@pro5-build) ... #1 <date of the base commit>
# The real build time is in BUILD-INFO.txt.
#
# macOS lacks four things the kernel's host tools take for granted, and the
# build works around each of them without editing the tree:
#   elf.h           ELF_H is the path of a complete one (glibc's elf/elf.h);
#                   the kernel's own UAPI copy lacks the relocation macros
#                   modpost needs
#   byteswap.h,
#   endian.h        written below, for a little-endian host
#   uuid_t          macOS defines it in <unistd.h>; predefined include
#                   guards keep it out of scripts/mod/file2alias.c
#   sed             arch/arm64/tools/gen-kernel-hwcaps.sh uses GNU-only
#                   regular expression syntax that BSD sed silently ignores,
#                   which leaves every KERNEL_HWCAP_* undefined; GNU sed from
#                   Homebrew is put first in the build's PATH as `sed`
#   copy_file_range,
#   O_LARGEFILE     usr/gen_init_cpio.c uses both and macOS has neither; a
#                   forced-in include makes the copy call fail, which is a
#                   path the tool handles by reading and writing itself
#   date -d         usr/gen_initramfs.sh turns KBUILD_BUILD_TIMESTAMP into
#                   the mtimes of the built-in initramfs with GNU date; BSD
#                   date fails there, the script takes the clock instead,
#                   and every build differs. A `date` in the build's PATH
#                   parses that one ISO form with BSD date and passes
#                   everything else on.
# On a case-insensitive filesystem git reports files that differ from a
# sibling in letter case only as modified; none of them is built here.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WS=$(dirname "$HERE")
ELF_H=$1
TREE=${2:-$WS/linux}
OUT=$WS/out/host-build
SHIM=$OUT/macos-include
GNUBIN=$OUT/gnu-bin
JOBS=${JOBS:-9}
NAME=exynos7420-meizu-pro5

for tool in gmake flex bc gsed; do
	command -v "$tool" >/dev/null 2>&1 || { echo "missing tool: $tool" >&2; exit 1; }
done
[ -f "$ELF_H" ] || { echo "not found: $ELF_H (a complete elf.h)" >&2; exit 1; }
grep -q 'define R_ARM_THM_PC22' "$ELF_H" || { echo "$ELF_H is not a complete elf.h" >&2; exit 1; }
[ -f "$TREE/Makefile" ] || { echo "not a kernel tree: $TREE" >&2; exit 1; }
export PATH="$GNUBIN:/opt/homebrew/opt/llvm/bin:/opt/homebrew/opt/bison/bin:$PATH"

# The patches are exported first, so that what is in patches/ is always the
# tree that gets built, and the id below is taken from that manifest.
sh "$HERE/export-patches.sh" >/dev/null
ID=$(grep -E '^(base_commit|[0-9a-f]{64}  )' "$WS/patches/MANIFEST.tsv" | shasum -a 256 | cut -c1-7)
BASE_DATE=$(cd "$TREE" && git log -1 --format=%cd --date=format:'%Y-%m-%d %H:%M:%S %z' HEAD)

mkdir -p "$SHIM" "$OUT/build" "$GNUBIN"
ln -sf "$(command -v gsed)" "$GNUBIN/sed"
cat > "$GNUBIN/date" <<'EOF'
#!/bin/sh
# GNU date's -d, for the ISO form the build hands it; see the script above.
case "$1" in
	-d*) stamp=${1#-d}; shift
		exec /bin/date -j -f '%Y-%m-%d %H:%M:%S %z' "$stamp" "$@" ;;
esac
exec /bin/date "$@"
EOF
chmod 755 "$GNUBIN/date"
cp "$ELF_H" "$SHIM/elf.h"
cat > "$SHIM/byteswap.h" <<'EOF'
#ifndef _MACOS_SHIM_BYTESWAP_H
#define _MACOS_SHIM_BYTESWAP_H
#define bswap_16(x) __builtin_bswap16(x)
#define bswap_32(x) __builtin_bswap32(x)
#define bswap_64(x) __builtin_bswap64(x)
#endif
EOF
cat > "$SHIM/endian.h" <<'EOF'
#ifndef _MACOS_SHIM_ENDIAN_H
#define _MACOS_SHIM_ENDIAN_H
#define __LITTLE_ENDIAN 1234
#define __BIG_ENDIAN 4321
#define __BYTE_ORDER __LITTLE_ENDIAN
#define htobe16(x) __builtin_bswap16(x)
#define htole16(x) (x)
#define be16toh(x) __builtin_bswap16(x)
#define le16toh(x) (x)
#define htobe32(x) __builtin_bswap32(x)
#define htole32(x) (x)
#define be32toh(x) __builtin_bswap32(x)
#define le32toh(x) (x)
#define htobe64(x) __builtin_bswap64(x)
#define htole64(x) (x)
#define be64toh(x) __builtin_bswap64(x)
#define le64toh(x) (x)
#endif
EOF
cat > "$SHIM/copy_file_range.h" <<'EOF'
#ifndef _MACOS_SHIM_COPY_FILE_RANGE_H
#define _MACOS_SHIM_COPY_FILE_RANGE_H
#include <errno.h>
#include <sys/types.h>
/* macOS has no copy_file_range(). Failing makes gen_init_cpio copy by
 * reading and writing, which is what it does for any failed copy. */
static inline ssize_t macos_copy_file_range(int fd_in, off_t *off_in, int fd_out,
					    off_t *off_out, size_t len, unsigned int flags)
{
	(void)fd_in; (void)off_in; (void)fd_out; (void)off_out; (void)len; (void)flags;
	errno = ENOSYS;
	return -1;
}
#define copy_file_range macos_copy_file_range
#endif
EOF

BUILD="$OUT/build"
HWCAP=$BUILD/arch/arm64/include/generated/asm/kernel-hwcap.h
# A header left behind by a build that ran without GNU sed has none of the
# KERNEL_HWCAP_* definitions in it, and make would keep it.
if [ -f "$HWCAP" ] && ! grep -q 'define KERNEL_HWCAP_EVTSTRM' "$HWCAP"; then
	rm -f "$HWCAP" "$BUILD/arch/arm64/include/generated/asm/.kernel-hwcap.h.cmd"
fi

# Read by the kernel makefiles from the environment. The timestamp is the
# one of the base commit, the build number is fixed: both decide the version
# string, and neither the clock nor a build counter may go into it.
export LOCALVERSION="+$ID"
export KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP="$BASE_DATE"
export KBUILD_BUILD_USER=builder KBUILD_BUILD_HOST=pro5-build

( cd "$TREE" && gmake O="$BUILD" ARCH=arm64 LLVM=1 pro5_headless_defconfig ) >/dev/null
cp "$BUILD/.config" "$OUT/config"

# The exit status of make is what counts; the Image of an earlier build may
# still be lying around when this one fails.
if ! ( cd "$TREE" && gmake O="$BUILD" ARCH=arm64 LLVM=1 -j"$JOBS" \
	HOSTCFLAGS="-I$SHIM" \
	HOSTCFLAGS_file2alias.o="-D_UUID_T -D__GETHOSTUUID_H" \
	HOSTCFLAGS_gen_init_cpio.o="-include $SHIM/copy_file_range.h -DO_LARGEFILE=0" \
	Image ) > "$OUT/build.log" 2>&1; then
	grep -E 'error|Error [0-9]|No such file|not found' "$OUT/build.log" | head -n 20 >&2
	echo "RESULT: FAIL, see $OUT/build.log" >&2
	exit 1
fi
tail -n 4 "$OUT/build.log"

cp "$BUILD/arch/arm64/boot/Image" "$OUT/Image"
cp "$BUILD/arch/arm64/boot/dts/exynos/$NAME.dtb" "$OUT/"
{
	echo "source_id $ID"
	echo "built $(date -u +%Y-%m-%dT%H:%M:%SZ) on $(uname -srm)"
	(cd "$TREE" && echo "base_commit $(git rev-parse HEAD)")
	echo "compiler $(clang --version | head -n 1)"
	echo "banner $(strings -a "$OUT/Image" | grep -m1 '^Linux version')"
	echo "--- patches"
	grep -E '^[0-9a-f]{64}  ' "$WS/patches/MANIFEST.tsv"
	echo "--- artifacts"
	(cd "$OUT" && shasum -a 256 Image "$NAME.dtb" config)
	(cd "$OUT" && wc -c Image "$NAME.dtb" config | head -n 3)
} > "$OUT/BUILD-INFO.txt"
echo "RESULT: built $(wc -c < "$OUT/Image" | tr -d ' ') bytes of Image, source id $ID ($(clang --version | head -n 1))"
