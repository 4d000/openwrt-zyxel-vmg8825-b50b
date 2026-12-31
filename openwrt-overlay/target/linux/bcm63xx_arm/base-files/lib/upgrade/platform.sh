# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 4d000

RAMFS_COPY_BIN="bcm4908img dd expr grep head hexdump mtd mv sed sort sync tail tr ubidetach wc"

PART_NAME=firmware
BCM63138_FW_FORMAT=

get_hex_u32_le() {
	dd if="$1" skip="$2" bs=1 count=4 2>/dev/null | hexdump -v -e '1/4 "%08x"'
}

get_content() {
	dd if="$1" skip="$2" bs=1 count="$3" 2>/dev/null
}

# Prepare a bcm4908img-compatible file (strips the 1004-byte Zyxel vZyToken
# extension after the 20-byte Broadcom WFI trailer when flashing a .ras.bin or
# stock Zyxel VMG8825-B50B OEM firmware image).
platform_prepare_bcm4908img() {
	local src="$1"
	local dst="$2"
	local size wfi_ver chip_id product

	size=$(wc -c < "$src")
	if [ "$size" -gt 1024 ]; then
		wfi_ver=$(get_hex_u32_le "$src" $((size - 1020)))
		chip_id=$(get_hex_u32_le "$src" $((size - 1016)))
		product=$(get_content "$src" $((size - 1004)) 12)
		if [ "$wfi_ver" = "00005732" ] && [ "$chip_id" = "00063138" ]; then
			# Only accept the image for THIS board: a VMG8825 must not flash a
			# VMG8828 .ras.bin, or vice versa.
			case "$(cat /tmp/sysinfo/board_name 2>/dev/null):$product" in
				zyxel,vmg8825-b50b:VMG8825-B50B*|zyxel,vmg8828-b50b:VMG8828-B50B*)
					BCM63138_FW_FORMAT="zyxel-ras"
					head -c $((size - 1004)) "$src" > "$dst" || return 1
					return 0
					;;
			esac
		fi
	fi

	if [ "$size" -gt 20 ]; then
		wfi_ver=$(get_hex_u32_le "$src" $((size - 16)))
		chip_id=$(get_hex_u32_le "$src" $((size - 12)))
		if [ "$wfi_ver" = "00005732" ] && [ "$chip_id" = "00063138" ]; then
			BCM63138_FW_FORMAT="bcm4908img"
			cp "$src" "$dst" || return 1
			return 0
		fi
	fi

	return 1
}

# Scan an MTD partition's JFFS2 bootfs (if present) for cferam.XXX index.
platform_read_cferam_idx() {
	local part="$1"
	local mtd dir idx

	mtd=$(find_mtd_part "$part")
	[ -z "$mtd" ] && return 1

	[ "$(dd if="$mtd" bs=1 count=2 2>/dev/null | hexdump -v -e '1/2 "%04x"')" = "1985" ] || return 1

	dir="/tmp/sysupgrade-cferam-$part"
	rm -rf "$dir"
	mkdir -p "$dir"
	if mount -t jffs2 -o ro "mtd:$part" "$dir" 2>/dev/null || mount -t jffs2 -o ro "$mtd" "$dir" 2>/dev/null; then
		idx=$(for f in "$dir"/cferam.[0-9][0-9][0-9]; do
			[ -e "$f" ] || continue
			echo "${f##*.}"
		done | sort -n | tail -n 1)
		umount "$dir" 2>/dev/null
	fi
	rm -rf "$dir"

	[ -n "$idx" ] && echo "$idx" && return 0
	return 1
}

# Rescue the router's own cferam.XXX binary from existing NAND JFFS2 bootfs
# (used when upgrading from a public cferam-free OpenWrt squashfs.bin).
platform_save_existing_cferam() {
	local dst="$1"
	local part dir src

	rm -f "$dst"
	for part in bootfs firmware_backup firmware; do
		local pmtd
		pmtd=$(find_mtd_part "$part")
		[ -n "$pmtd" ] || continue
		[ "$(dd if="$pmtd" bs=1 count=2 2>/dev/null | hexdump -v -e '1/2 "%04x"')" = "1985" ] || continue
		dir="/tmp/sysupgrade-rescue-$part"
		rm -rf "$dir"
		mkdir -p "$dir"
		if mount -t jffs2 -o ro "mtd:$part" "$dir" 2>/dev/null || mount -t jffs2 -o ro "$pmtd" "$dir" 2>/dev/null; then
			src=$(for f in "$dir"/cferam.[0-9][0-9][0-9]; do
				[ -s "$f" ] && echo "$f"
			done | sort | tail -n 1)
			if [ -n "$src" ] && [ -s "$src" ]; then
				cp "$src" "$dst"
			fi
			umount "$dir" 2>/dev/null
		fi
		rm -rf "$dir"
		[ -s "$dst" ] && return 0
	done

	return 1
}

# Compute next cferam.XXX strictly higher than BOTH firmware banks under
# Broadcom CFE-ROM's exact comparison rule (unsigned > except (0, 999) wrap).
platform_calc_new_cferam() {
	local act_part="firmware" act_idx=-1 bak_idx=-1 max_idx new_idx

	# When bootfs is already split out (8 MiB), scan bootfs + firmware_backup
	# instead of scanning the entire 188 MiB firmware (which includes UBI).
	[ -n "$(find_mtd_index bootfs)" ] && act_part="bootfs"

	act_idx=$(platform_read_cferam_idx "$act_part") || act_idx=""
	bak_idx=$(platform_read_cferam_idx "firmware_backup") || bak_idx=""
	case "$act_idx" in
		[0-9]*) act_idx=$(echo "$act_idx" | sed 's/^0*\([0-9]\)/\1/') ;;
		*) act_idx=-1 ;;
	esac
	case "$bak_idx" in
		[0-9]*) bak_idx=$(echo "$bak_idx" | sed 's/^0*\([0-9]\)/\1/') ;;
		*) bak_idx=-1 ;;
	esac

	if [ "$bak_idx" -eq 999 ]; then
		new_idx=0
	else
		max_idx="$act_idx"
		[ "$bak_idx" -gt "$max_idx" ] && max_idx="$bak_idx"
		[ "$max_idx" -lt 0 ] && max_idx=0
		new_idx=$((max_idx + 1))
		if [ "$new_idx" -ge 999 ] && [ "$bak_idx" -eq 0 ]; then
			new_idx=998
		elif [ "$new_idx" -ge 1000 ]; then
			new_idx=999
		fi
	fi

	printf "cferam.%03d" "$new_idx"
}

# Ensure a bcm4908img image carries $cferam in its bootfs BEFORE erasing NAND.
platform_prepare_bootfs_cferam() {
	local img="$1"
	local cferam="$2"
	local saved_cfe="/tmp/sysupgrade-saved-cferam.bin"
	local old_cfe

	old_cfe=$(bcm4908img bootfs -i "$img" ls 2>/dev/null | grep '^cferam\.[0-9][0-9][0-9]$' | head -n 1)
	if [ -n "$old_cfe" ]; then
		bcm4908img bootfs -i "$img" mv "$old_cfe" "$cferam" || {
			echo "Failed to rename $old_cfe to $cferam" >&2
			return 1
		}
		return 0
	fi

	# Public cferam-free image: rescue device's own cferam.XXX and inject
	# it directly into the JFFS2 bootfs inside $img BEFORE touching NAND.
	platform_save_existing_cferam "$saved_cfe" || {
		echo "Failed to rescue existing cferam.XXX from NAND; aborting before erase!" >&2
		return 1
	}
	bcm4908img bootfs -i "$img" add "$saved_cfe" "$cferam" || {
		echo "Failed to inject $cferam into bootfs; aborting before erase!" >&2
		rm -f "$saved_cfe"
		return 1
	}
	rm -f "$saved_cfe"
}

platform_check_image() {
	[ "$#" -gt 1 ] && return 1

	local tmp="/tmp/sysupgrade-check.img"
	local magic bootfs_ls
	rm -f "$tmp"

	if ! platform_prepare_bcm4908img "$1" "$tmp"; then
		echo "Invalid image: expected BCM63138 bcm4908img or Zyxel VMG8825-B50B / VMG8828-B50B RAS/OEM firmware." >&2
		rm -f "$tmp"
		return 1
	fi

	if bcm4908img info -i "$tmp" >/dev/null 2>&1; then
		bootfs_ls=$(bcm4908img bootfs -i "$tmp" ls 2>/dev/null)
		if ! echo "$bootfs_ls" | grep -q "1-openwrt"; then
			notify_firmware_no_backup
		fi
		rm -f "$tmp"
		return 0
	fi

	# Stock Zyxel VMG8825-B50B OEM firmware is a single unified JFFS2 image
	# (no separate UBI/SquashFS rootfs offset for bcm4908img). Verify both
	# JFFS2 magic and its trailing 20-byte WFI CRC32 before accepting.
	magic=$(dd if="$tmp" bs=1 count=2 2>/dev/null | hexdump -v -e '1/2 "%04x"')
	if [ "$BCM63138_FW_FORMAT" = "zyxel-ras" ] && [ "$magic" = "1985" ] &&
	   bcm4908img jffs2crc -i "$tmp" >/dev/null 2>&1; then
		notify_firmware_no_backup
		rm -f "$tmp"
		return 0
	fi

	echo "Failed to validate BCM63138 image CRC32/structure." >&2
	rm -f "$tmp"
	return 1
}

platform_do_upgrade_ubi() {
	local img="$1"
	local dir="/tmp/sysupgrade-bcm63138"
	local mtd_bootfs_size img_bootfs_size cferam

	mtd_bootfs_size=$(awk -F'[ :]+' '/"bootfs"$/ {print $2; exit}' /proc/mtd)
	[ -z "$mtd_bootfs_size" ] && return 1
	mtd_bootfs_size=$((0x$mtd_bootfs_size))

	cferam=$(platform_calc_new_cferam)
	platform_prepare_bootfs_cferam "$img" "$cferam" || return 1

	rm -rf "$dir"
	mkdir -p "$dir"
	bcm4908img extract -i "$img" -t bootfs > "$dir/bootfs" || {
		echo "Failed to extract JFFS2 bootfs" >&2
		rm -rf "$dir"
		return 1
	}
	img_bootfs_size=$(wc -c < "$dir/bootfs")
	if [ "$img_bootfs_size" -le 0 ] || [ "$img_bootfs_size" -gt "$mtd_bootfs_size" ]; then
		echo "New bootfs ($img_bootfs_size B) invalid or exceeds bootfs partition ($mtd_bootfs_size B)." >&2
		rm -rf "$dir"
		return 1
	fi

	bcm4908img extract -i "$img" -t rootfs > "$dir/root" || {
		echo "Failed to extract UBI rootfs" >&2
		rm -rf "$dir"
		return 1
	}
	if [ ! -s "$dir/root" ]; then
		echo "Extracted UBI rootfs is empty" >&2
		rm -rf "$dir"
		return 1
	fi

	mtd erase bootfs || {
		echo "Failed to erase bootfs" >&2
		rm -rf "$dir"
		return 1
	}
	mtd write "$dir/bootfs" bootfs || {
		echo "Failed to write bootfs" >&2
		rm -rf "$dir"
		return 1
	}
	rm -f "$dir/bootfs"

	nand_do_upgrade "$dir/root"
}

platform_do_upgrade() {
	local img="/tmp/sysupgrade-work.img"
	local cferam

	rm -f "$img"
	platform_prepare_bcm4908img "$1" "$img" || {
		echo "Failed to prepare firmware image" >&2
		exit 1
	}

	# OpenWrt -> OpenWrt on NAND: use NAND-aware UBI upgrade (preserves config,
	# UBI wear-leveling counters, and existing cferam.XXX for cferam-free builds).
	if bcm4908img bootfs -i "$img" ls 2>/dev/null | grep -q "1-openwrt" &&
	   [ -n "$(find_mtd_index bootfs)" ] && [ -n "$(find_mtd_index ubi)" ]; then
		platform_do_upgrade_ubi "$img" || {
			rm -f "$img"
			exit 1
		}
		rm -f "$img"
		return 0
	fi

	# Return-to-Stock Zyxel OEM firmware (unified JFFS2) or first OpenWrt install
	# from initramfs (bootfs+UBI): detach any active UBI volume before erasing.
	cferam=$(platform_calc_new_cferam)
	local is_bcm4908=0
	if bcm4908img info -i "$img" >/dev/null 2>&1; then
		is_bcm4908=1
		platform_prepare_bootfs_cferam "$img" "$cferam" || {
			rm -f "$img"
			exit 1
		}
	else
		if ! bcm4908img jffs2mv -i "$img" "cferam.*" "$cferam"; then
			echo "Failed to update $cferam in OEM JFFS2; aborting before erase!" >&2
			rm -f "$img"
			exit 1
		fi
	fi

	local part mtd_idx
	for part in ubi "$PART_NAME"; do
		mtd_idx=$(find_mtd_index "$part")
		[ -z "$mtd_idx" ] && continue
		if type nand_detach_ubi >/dev/null 2>&1; then
			nand_detach_ubi "$part" || {
				echo "Failed to detach active UBI on $part (mtd$mtd_idx); aborting before erase!" >&2
				rm -f "$img"
				exit 1
			}
		else
			ubidetach -p "/dev/mtd$mtd_idx" 2>/dev/null || true
		fi
	done

	mtd erase "$PART_NAME" || {
		echo "Failed to erase $PART_NAME" >&2
		rm -f "$img"
		exit 1
	}

	if [ "$is_bcm4908" = "1" ]; then
		bcm4908img extract -i "$img" -t firmware | mtd write - "$PART_NAME" || {
			echo "Failed to write $PART_NAME" >&2
			rm -f "$img"
			exit 1
		}
	else
		# Unified JFFS2 Zyxel OEM image: cferam.XXX was already updated in-place
		# by bcm4908img jffs2mv above; strip 20-byte WFI trailer and write cleanly.
		local img_size
		img_size=$(wc -c < "$img")
		head -c $((img_size - 20)) "$img" | mtd write - "$PART_NAME" || {
			echo "Failed to write OEM JFFS2 to $PART_NAME" >&2
			rm -f "$img"
			exit 1
		}
		# Leave Zyxel's 'data' partition (mtd:data) untouched so existing
		# zcfg_config.json*, TR-069/TR-098/TR-181 files, .kernel_nvram.setting,
		# and CA/ certificates stay intact across return-to-stock.
	fi
	rm -f "$img"
}
