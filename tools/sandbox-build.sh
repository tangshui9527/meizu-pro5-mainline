#!/bin/bash
# Runs inside the instabox sandbox: build the kernel from the pristine tag
# plus the exported patches with Debian's GCC cross compiler.
#
# Inputs, next to this script (pushed from the host):
#   patches/            the exported topic patches and MANIFEST.tsv
# Output, in $ARTIFACTS (default ~/pro5-build/artifacts):
#   Image                        arch/arm64/boot/Image, uncompressed
#   exynos7420-meizu-pro5.dtb    the same tree that is built into the kernel
#   config                       the .config the build used
#   build.log                    full build output
#   BUILD-INFO.txt               versions, base commit, patch hashes, sizes
#
# The ramdisk and the boot image are made on the host (tools/build-test-image.sh)
# with the mkbootimg that was checked against the stock image.
set -euo pipefail

BASE=5c986616994475d0e5f56f22dfddd2fadcd2c07b
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$HOME/pro5-build}
ARTIFACTS=$WORK/artifacts
SRC=${SRC:-https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git}

if ! command -v aarch64-linux-gnu-gcc >/dev/null; then
	sudo env DEBIAN_FRONTEND=noninteractive apt-get update
	sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
		gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu make bc flex bison \
		libssl-dev libelf-dev ccache git ca-certificates xz-utils
fi

mkdir -p "$WORK"
cd "$WORK"
if [ ! -d linux/.git ]; then
	git clone --depth 1 --branch v7.3.8 "$SRC" linux
fi
cd linux
git checkout -q --detach "$BASE"
git clean -fdxq
git apply --check "$HERE"/patches/0*.patch
git apply "$HERE"/patches/0*.patch
echo "--- tree after the patches:"
git diff --stat | tail -n 3
[ "$(git status --short | grep -v '^??' | wc -l)" -gt 0 ] || { echo "the patches changed nothing" >&2; exit 1; }

# The same version string as tools/build-kernel-host.sh makes: a short id
# of the source state from the patch manifest, the base commit's date and a
# fixed build number, so that "uname -a" names the sources, not the clock.
ID=$(grep -E '^(base_commit|[0-9a-f]{64}  )' "$HERE/patches/MANIFEST.tsv" | sha256sum | cut -c1-7)
BASE_DATE=$(git log -1 --format=%cd --date=format:'%Y-%m-%d %H:%M:%S %z')
export LOCALVERSION="+$ID"
export KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP="$BASE_DATE"
export KBUILD_BUILD_USER=builder KBUILD_BUILD_HOST=pro5-build

mkdir -p "$ARTIFACTS"
export PATH="/usr/lib/ccache:$PATH"
MAKE=(make -j"$(nproc)" O="$WORK/out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-)
"${MAKE[@]}" pro5_headless_defconfig
"${MAKE[@]}" Image 2>&1 | tee "$ARTIFACTS/build.log"

cp "$WORK/out/arch/arm64/boot/Image" "$ARTIFACTS/Image"
cp "$WORK/out/arch/arm64/boot/dts/exynos/exynos7420-meizu-pro5.dtb" "$ARTIFACTS/"
cp "$WORK/out/.config" "$ARTIFACTS/config"
{
	echo "source_id $ID"
	echo "base_commit $(git rev-parse HEAD)"
	echo "base_tree $(git describe --tags --always)"
	echo "date $(date -u +%Y-%m-%dT%H:%M:%SZ)"
	echo "host $(. /etc/os-release && echo "$PRETTY_NAME"), $(uname -m), $(nproc) cpus"
	aarch64-linux-gnu-gcc --version | head -n 1
	aarch64-linux-gnu-ld --version | head -n 1
	grep '^CONFIG_CC_VERSION_TEXT=' "$WORK/out/.config"
	strings -a "$ARTIFACTS/Image" | grep -m1 '^Linux version' | sed 's/^/banner /'
	echo "--- patches"
	( cd "$HERE/patches" && sha256sum 0*.patch )
	echo "--- artifacts"
	( cd "$ARTIFACTS" && sha256sum Image exynos7420-meizu-pro5.dtb config )
	( cd "$ARTIFACTS" && wc -c Image exynos7420-meizu-pro5.dtb config )
} > "$ARTIFACTS/BUILD-INFO.txt"
cat "$ARTIFACTS/BUILD-INFO.txt"
echo "SANDBOX-BUILD-DONE"
