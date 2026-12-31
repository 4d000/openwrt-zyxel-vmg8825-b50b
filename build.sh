#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 4d000
#
# Reproducible local OpenWrt build script for Zyxel VMG8825-B50B (BCM63138).
# Clones upstream OpenWrt at the pinned tested commit, applies the tiny
# upstream integration patch and target overlay, and builds clean GPLv2 images.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENWRT_REPO="${OPENWRT_REPO:-https://github.com/openwrt/openwrt.git}"
OPENWRT_COMMIT="3d5a743f1f0cb77aed8ed63b2f9aa75700b4322c"
BUILD_DIR="${BUILD_DIR:-$SCRIPT_DIR/openwrt-src}"
JOBS="${JOBS:-$(nproc)}"
ALL_KMODS=0
CFERAM_PATH=""
DEVICE="${DEVICE:-vmg8825-b50b}"
OC_PROFILE="${OC_PROFILE:-stock}"

usage() {
	cat <<'EOF'
Usage: ./build.sh [options]

Options:
  --dir PATH        OpenWrt source directory (default: ./openwrt-src)
  --jobs N          Parallel make jobs (default: nproc)
  --all-kmods       Build all kernel modules (CONFIG_ALL_KMODS=y) for self-hosted apk feed
  --cferam PATH     Optional local path to your OWN cferam binary (also generates .ras.bin locally)
  --device NAME     Device profile to build (default: vmg8825-b50b)
  --oc PROFILE      Optional CPU overclock profile: stock (default), 1200, 1250, 1350, 1400
  -h, --help        Show this help

Examples:
  ./build.sh
  ./build.sh --oc 1250
  ./build.sh --jobs 8 --all-kmods
  ./build.sh --cferam /path/to/your/cferam.001
EOF
	exit 0
}

while [ $# -gt 0 ]; do
	case "$1" in
		--dir) [ $# -ge 2 ] || { echo "Missing argument for $1" >&2; exit 1; }; BUILD_DIR="$2"; shift 2 ;;
		--jobs) [ $# -ge 2 ] || { echo "Missing argument for $1" >&2; exit 1; }; JOBS="$2"; shift 2 ;;
		--all-kmods) ALL_KMODS=1; shift ;;
		--cferam) [ $# -ge 2 ] || { echo "Missing argument for $1" >&2; exit 1; }; CFERAM_PATH="$2"; shift 2 ;;
		--device) [ $# -ge 2 ] || { echo "Missing argument for $1" >&2; exit 1; }; DEVICE="$2"; shift 2 ;;
		--oc) [ $# -ge 2 ] || { echo "Missing argument for $1" >&2; exit 1; }; OC_PROFILE="$2"; shift 2 ;;
		-h|--help) usage ;;
		*) echo "Unknown option: $1" >&2; exit 1 ;;
	esac
done

# Validate arguments upfront before touching $BUILD_DIR
case "$JOBS" in
	''|*[!0-9]*|0) echo "ERROR: --jobs must be a positive integer (got '$JOBS')" >&2; exit 1 ;;
esac

OC_MHZ=""
OC_MV=""
case "$OC_PROFILE" in
	stock) ;;
	1200) OC_MHZ=1200 ;;
	1250) OC_MHZ=1250 ;;
	1350) OC_MHZ=1350; OC_MV=1015 ;;
	1400) OC_MHZ=1400; OC_MV=1020 ;;
	*) echo "ERROR: Unknown --oc profile '$OC_PROFILE' (valid: stock, 1200, 1250, 1350, 1400)" >&2; exit 1 ;;
esac

CONFIG_FILE="${CONFIG_FILE:-${DEVICE}.diffconfig}"
if [ ! -f "$SCRIPT_DIR/openwrt-overlay/target/linux/bcm63xx_arm/$CONFIG_FILE" ]; then
	echo "ERROR: Diffconfig not found for device '$DEVICE': $CONFIG_FILE" >&2
	exit 1
fi
if [ "$OC_PROFILE" != "stock" ] && [ ! -f "$SCRIPT_DIR/openwrt-overlay/target/linux/bcm63xx_arm/files/arch/arm/boot/dts/broadcom/bcm63138-zyxel-${DEVICE}.dts" ]; then
	echo "ERROR: DTS not found for device '$DEVICE'" >&2
	exit 1
fi
if [ -n "$CFERAM_PATH" ] && [ ! -r "$CFERAM_PATH" ]; then
	echo "ERROR: --cferam file not readable: $CFERAM_PATH" >&2
	exit 1
fi

echo "[1/6] Preparing upstream OpenWrt source in $BUILD_DIR (commit $OPENWRT_COMMIT)..."
if [ ! -d "$BUILD_DIR/.git" ]; then
	git init "$BUILD_DIR"
	git -C "$BUILD_DIR" remote add origin "$OPENWRT_REPO"
fi
if ! git -C "$BUILD_DIR" cat-file -e "${OPENWRT_COMMIT}^{commit}" 2>/dev/null; then
	git -C "$BUILD_DIR" fetch --depth=1 origin "$OPENWRT_COMMIT"
fi
git -C "$BUILD_DIR" checkout -f "$OPENWRT_COMMIT"
git -C "$BUILD_DIR" clean -fd

echo "[2/6] Applying upstream integration patches..."
for p in "$SCRIPT_DIR"/patches/upstream/*.patch; do
	[ -f "$p" ] || continue
	echo "  Applying $(basename "$p")"
	git -C "$BUILD_DIR" apply "$p"
done

echo "[3/6] Copying bcm63xx_arm / Zyxel VMG8825-B50B overlay..."
cp -a "$SCRIPT_DIR/openwrt-overlay/." "$BUILD_DIR/"

if [ "$OC_PROFILE" != "stock" ]; then
	DTS_FILE="$BUILD_DIR/target/linux/bcm63xx_arm/files/arch/arm/boot/dts/broadcom/bcm63138-zyxel-${DEVICE}.dts"
	[ -f "$DTS_FILE" ] || { echo "ERROR: DTS not found for device '$DEVICE': $DTS_FILE" >&2; exit 1; }
	# Idempotent: strip any previously injected OC block before appending
	sed -i '/^\/\* vmg8825-oc-begin \*\/$/,/^\/\* vmg8825-oc-end \*\/$/d' "$DTS_FILE"
	echo "  Applying optional boot-time overclock profile: ${OC_PROFILE} (${OC_MHZ} MHz${OC_MV:+, ${OC_MV} mV}, Reset-button safe-boot enabled)"
	{
		echo "/* vmg8825-oc-begin */"
		echo "&armpll {"
		echo "	brcm,arm-target-mhz = <${OC_MHZ}>;"
		if [ -n "$OC_MV" ]; then
			echo "	brcm,arm-target-mv = <${OC_MV}>;"
		fi
		echo "	brcm,safe-boot-gpio-dat = <0xfffe8118 0>;"
		echo "};"
		echo "/* vmg8825-oc-end */"
	} >> "$DTS_FILE"
fi

if [ -n "$CFERAM_PATH" ]; then
	echo "  Including local user-supplied cferam -> cferam-zyxel_${DEVICE}.bin (will also build .ras.bin)"
	cp "$CFERAM_PATH" "$BUILD_DIR/target/linux/bcm63xx_arm/image/cferam-zyxel_${DEVICE}.bin"
fi

echo "[4/6] Updating and installing OpenWrt feeds..."
cd "$BUILD_DIR"
./scripts/feeds update -a
./scripts/feeds install -a

echo "[5/6] Configuring target ($CONFIG_FILE)..."
cp "target/linux/bcm63xx_arm/$CONFIG_FILE" .config
if [ "$ALL_KMODS" = "1" ]; then
	echo "CONFIG_ALL_KMODS=y" >> .config
	echo "CONFIG_ALL_NONSHARED=y" >> .config
fi
make defconfig

echo "[6/6] Downloading sources and compiling with -j${JOBS}..."
EXTRA_MAKE_ARGS=()
if [ "$ALL_KMODS" = "1" ]; then
	EXTRA_MAKE_ARGS+=(IGNORE_ERRORS=m)
fi
make download -j"$JOBS" ${EXTRA_MAKE_ARGS[@]+"${EXTRA_MAKE_ARGS[@]}"}
make -j"$JOBS" V=s ${EXTRA_MAKE_ARGS[@]+"${EXTRA_MAKE_ARGS[@]}"}

echo ""
echo "Build complete! Output images:"
ls -lh bin/targets/bcm63xx_arm/generic/openwrt-*
