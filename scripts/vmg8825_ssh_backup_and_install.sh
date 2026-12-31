#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 4d000
#
# Zyxel VMG8825-B50B & VMG8828-B50B SSH Backup & Preparation Helper
#
# For users who ALREADY have SSH access to their router (either root/supervisor
# shell on stock Zyxel OEM firmware, or root SSH on OpenWrt).
#
# Modes:
#   backup [user@host] [outdir] [--full]
#     Backs up all critical factory MTD partitions (cferom / MRD / MACs,
#     romfile, data, rom-d, wwan, misc*) over SSH, saves /proc/mtd, generates
#     SHA256SUMS, and attempts to copy the device's own cferam.XXX binary so
#     you can assemble a factory .ras.bin with vmg8825_factory_builder.py even
#     without downloading an external OEM .bin file.
#     Add --full to also gzip-dump the large firmware / firmware_backup banks
#     (~188 MiB each, takes ~2-3 minutes).
#
#   unlock-gui [user@host]
#     For stock Zyxel OEM firmware with supervisor/root shell: disables
#     cross-brand FWID/Model checks (`zycli fwidcheck off`, `zycli modelcheck off`)
#     so the Zyxel Web GUI accepts either ABLZ, ABNY, or ABRF headers.

set -euo pipefail

usage() {
	local rc="${1:-1}"
	cat <<'EOF'
Usage:
  vmg8825_ssh_backup_and_install.sh backup [user@host] [outdir] [--full]
  vmg8825_ssh_backup_and_install.sh unlock-gui [user@host]

Examples:
  # Backup critical factory partitions from stock Zyxel OEM (supervisor/root SSH):
  ./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup

  # Full NAND backup (including 188 MiB firmware banks, gzip-compressed):
  ./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup --full

  # Backup from an already-running OpenWrt router:
  ./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup

  # Optional (stock Zyxel OEM with root/supervisor): relax Web GUI model/FWID checks:
  ./scripts/vmg8825_ssh_backup_and_install.sh unlock-gui root@192.168.1.1
EOF
	exit "$rc"
}

[ $# -lt 1 ] && usage 1
CMD="$1"
shift

ACTIVE_TMP=""
cleanup_tmp() {
	if [ -n "$ACTIVE_TMP" ] && [ -e "$ACTIVE_TMP" ]; then
		rm -f "$ACTIVE_TMP"
	fi
}
trap cleanup_tmp EXIT INT TERM

# Stock Zyxel OEM Dropbear uses older ssh-rsa / kex algorithms on some builds;
# these SSH options stay compatible with both OpenWrt and stock Zyxel OEM.
SSH_OPTS=(
	-o StrictHostKeyChecking=accept-new
	-o HostKeyAlgorithms=+ssh-rsa
	-o PubkeyAcceptedAlgorithms=+ssh-rsa
)

case "$CMD" in
-h|--help)
	usage 0
	;;
backup)
	FULL=0
	POSITIONAL=()
	for arg in "$@"; do
		case "$arg" in
			--full)
				FULL=1
				;;
			-h|--help)
				usage 0
				;;
			-*)
				echo "Unknown option: $arg" >&2
				usage 1
				;;
			*)
				POSITIONAL+=("$arg")
				;;
		esac
	done
	if [ ${#POSITIONAL[@]} -gt 2 ]; then
		echo "Unexpected extra argument: ${POSITIONAL[2]}" >&2
		usage 1
	fi
	TARGET="${POSITIONAL[0]:-root@192.168.1.1}"
	OUTDIR="${POSITIONAL[1]:-./vmg8825_nand_backup_$(date +%Y%m%d_%H%M%S)}"

	mkdir -p "$OUTDIR"
	echo "[1/4] Reading /proc/mtd from $TARGET ..."
	ACTIVE_TMP=$(mktemp "$OUTDIR/.proc_mtd.XXXXXX")
	ssh -n "${SSH_OPTS[@]}" -- "$TARGET" 'cat /proc/mtd' > "$ACTIVE_TMP"
	mv "$ACTIVE_TMP" "$OUTDIR/proc_mtd.txt"
	ACTIVE_TMP=""
	cat "$OUTDIR/proc_mtd.txt"

	echo "[2/4] Dumping factory MTD partitions into $OUTDIR ..."
	DUMP_ERRORS=0
	while IFS= read -r line; do
		line=${line%$'\r'}
		case "$line" in
			mtd[0-9]*:*) ;;
			*) continue ;;
		esac
		dev=$(printf '%s\n' "$line" | cut -d: -f1)
		size_hex=$(printf '%s\n' "$line" | awk '{print $2}')
		name=$(printf '%s\n' "$line" | sed -n 's/.*"\(.*\)"/\1/p' | tr ' /' '__' | tr -cd 'A-Za-z0-9._-')
		[ -n "$name" ] || name="unknown"
		if [[ ! "$dev" =~ ^mtd[0-9]+$ ]] || [[ ! "$size_hex" =~ ^[0-9a-fA-F]+$ ]]; then
			echo "  [WARN] Skipping malformed /proc/mtd line: $line" >&2
			continue
		fi
		size_dec=$((0x$size_hex))

		# Skip huge partitions (>16 MiB) unless --full is requested
		if [ "$size_dec" -gt 16777216 ] && [ "$FULL" = "0" ]; then
			echo "  [SKIP] $dev ($name, $((size_dec / 1048576)) MiB) — pass --full to include"
			continue
		fi

		if [ "$size_dec" -gt 16777216 ]; then
			out="$OUTDIR/${dev}_${name}.bin.gz"
			echo "  [DUMP] $dev ($name, $((size_dec / 1048576)) MiB) -> $out (gzip)..."
			ACTIVE_TMP=$(mktemp "$OUTDIR/.${dev}.XXXXXX")
			if ssh -n "${SSH_OPTS[@]}" -- "$TARGET" "if [ -c '/dev/${dev}ro' ]; then cat '/dev/${dev}ro'; else cat '/dev/${dev}'; fi" | gzip -1 > "$ACTIVE_TMP"; then
				if [ ! -s "$ACTIVE_TMP" ]; then
					echo "  [WARN] $out is empty — check permissions on $TARGET" >&2
					rm -f "$ACTIVE_TMP"
					DUMP_ERRORS=$((DUMP_ERRORS + 1))
				else
					mv "$ACTIVE_TMP" "$out"
				fi
			else
				echo "  [WARN] Failed to dump $dev ($name) from $TARGET" >&2
				rm -f "$ACTIVE_TMP"
				DUMP_ERRORS=$((DUMP_ERRORS + 1))
			fi
			ACTIVE_TMP=""
		else
			out="$OUTDIR/${dev}_${name}.bin"
			echo "  [DUMP] $dev ($name, $((size_dec / 1024)) KiB) -> $out ..."
			ACTIVE_TMP=$(mktemp "$OUTDIR/.${dev}.XXXXXX")
			if ssh -n "${SSH_OPTS[@]}" -- "$TARGET" "if [ -c '/dev/${dev}ro' ]; then cat '/dev/${dev}ro'; else cat '/dev/${dev}'; fi" > "$ACTIVE_TMP"; then
				if [ ! -s "$ACTIVE_TMP" ]; then
					echo "  [WARN] $out is empty — check permissions on $TARGET" >&2
					rm -f "$ACTIVE_TMP"
					DUMP_ERRORS=$((DUMP_ERRORS + 1))
				else
					actual_size=$(wc -c < "$ACTIVE_TMP")
					if [ "$actual_size" -ne "$size_dec" ]; then
						echo "  [WARN] $out size mismatch ($actual_size != $size_dec bytes)" >&2
					fi
					mv "$ACTIVE_TMP" "$out"
				fi
			else
				echo "  [WARN] Failed to dump $dev ($name) from $TARGET" >&2
				rm -f "$ACTIVE_TMP"
				DUMP_ERRORS=$((DUMP_ERRORS + 1))
			fi
			ACTIVE_TMP=""
		fi
	done < "$OUTDIR/proc_mtd.txt"

	echo "[3/4] Attempting to extract device's own cferam.XXX (for local factory image assembly)..."
	ACTIVE_TMP=$(mktemp "$OUTDIR/.cferam.XXXXXX")
	if ssh -n "${SSH_OPTS[@]}" -- "$TARGET" '
		mnt=""
		cleanup() {
			if [ -n "$mnt" ]; then
				umount "$mnt" 2>/dev/null
				rmdir "$mnt" 2>/dev/null
				mnt=""
			fi
		}
		trap cleanup EXIT
		for p in / /mnt /tmp; do
			f=$(ls "$p"/cferam.[0-9][0-9][0-9] 2>/dev/null | sort | tail -n 1)
			if [ -n "$f" ] && [ -s "$f" ]; then
				cat "$f" && exit 0
				exit 1
			fi
		done
		for part in bootfs firmware firmware_backup; do
			grep -q "\"$part\"" /proc/mtd || continue
			mnt=$(mktemp -d /tmp/.cfe_mnt.XXXXXX 2>/dev/null || echo "/tmp/.cfe_mnt.$$")
			mkdir -p "$mnt" || { mnt=""; continue; }
			if mount -t jffs2 -o ro "mtd:$part" "$mnt" 2>/dev/null; then
				f=$(ls "$mnt"/cferam.[0-9][0-9][0-9] 2>/dev/null | sort | tail -n 1)
				if [ -n "$f" ] && [ -s "$f" ]; then
					cat "$f" && exit 0
					exit 1
				fi
			fi
			cleanup
		done
		exit 1
	' > "$ACTIVE_TMP"; then
		if [ -s "$ACTIVE_TMP" ]; then
			mv "$ACTIVE_TMP" "$OUTDIR/cferam_router.bin"
			echo "  [OK]   Extracted cferam ($(wc -c < "$OUTDIR/cferam_router.bin") bytes) -> $OUTDIR/cferam_router.bin"
		else
			rm -f "$ACTIVE_TMP"
		fi
	else
		rm -f "$ACTIVE_TMP"
		echo "  [INFO] Could not directly read cferam.XXX over SSH (you can still use --oem <official_zyxel.bin>)."
	fi
	ACTIVE_TMP=""

	echo "[4/4] Generating SHA256SUMS ..."
	(
		cd "$OUTDIR"
		rm -f SHA256SUMS SHA256SUMS.tmp
		files=()
		for f in *; do
			[ -f "$f" ] || continue
			files+=("$f")
		done
		if [ ${#files[@]} -gt 0 ]; then
			tmp_sums=$(mktemp "$PWD/.SHA256SUMS.XXXXXX")
			trap 'rm -f "$tmp_sums"' EXIT
			if command -v sha256sum >/dev/null 2>&1; then
				sha256sum "${files[@]}" > "$tmp_sums"
			else
				shasum -a 256 "${files[@]}" > "$tmp_sums"
			fi
			mv "$tmp_sums" SHA256SUMS
		fi
	)
	echo ""
	echo "Backup complete in: $OUTDIR"
	echo "Keep this backup folder PRIVATE — mtd0_cferom.bin contains your router's"
	echo "unique MAC addresses, serial number, and default Wi-Fi/admin credentials."
	if [ -s "$OUTDIR/cferam_router.bin" ]; then
		echo ""
		echo "Next step — assemble your Web-GUI-flashable OpenWrt .ras.bin:"
		echo "  # For VMG8825-B50B (WindTre ABLZ/4543 or Generic ABNY/454A):"
		echo "  python3 scripts/vmg8825_factory_builder.py \\"
		echo "    --cferam $OUTDIR/cferam_router.bin \\"
		echo "    --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \\"
		echo "    --brand wind3   # or --brand generic for unbranded ABNY units"
		echo "  # Or for VMG8828-B50B (WindTre ABRF/4556):"
		echo "  python3 scripts/vmg8825_factory_builder.py \\"
		echo "    --cferam $OUTDIR/cferam_router.bin \\"
		echo "    --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin \\"
		echo "    --brand vmg8828"
	fi
	if [ "$DUMP_ERRORS" -gt 0 ]; then
		echo "" >&2
		echo "WARNING: $DUMP_ERRORS partition(s) failed to dump cleanly — inspect errors above." >&2
		exit 1
	fi
	;;

unlock-gui)
	POSITIONAL=()
	for arg in "$@"; do
		case "$arg" in
			-h|--help)
				usage 0
				;;
			-*)
				echo "Unknown option: $arg" >&2
				usage 1
				;;
			*)
				POSITIONAL+=("$arg")
				;;
		esac
	done
	if [ ${#POSITIONAL[@]} -gt 1 ]; then
		echo "Unexpected extra argument: ${POSITIONAL[1]}" >&2
		usage 1
	fi
	TARGET="${POSITIONAL[0]:-root@192.168.1.1}"
	echo "Running zycli fwidcheck/modelcheck off on $TARGET ..."
	ssh -n "${SSH_OPTS[@]}" -- "$TARGET" 'zycli fwidcheck off && zycli modelcheck off && echo "OK: Web GUI FWID/Model checks relaxed."'
	;;

*)
	usage 1
	;;
esac
