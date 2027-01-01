#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 4d000
#
# Shared runtime tuning and LED helpers for Zyxel VMG8825-B50B / VMG8828-B50B.
# Sourced by /etc/init.d/vmg8825-irq, /etc/hotplug.d/{iface,net}/99-vmg8825-rps,
# and /usr/bin/vmg8825-leds.

vmg8825_tune_eth0() {
	_vmg_eth_irq=$(awk -F: '/eth0/{gsub(/ /,"",$1); print $1; exit}' /proc/interrupts 2>/dev/null)
	[ -n "$_vmg_eth_irq" ] && [ -w "/proc/irq/$_vmg_eth_irq/smp_affinity" ] && \
		echo 2 > "/proc/irq/$_vmg_eth_irq/smp_affinity" 2>/dev/null || true
	[ -w /sys/class/net/eth0/queues/rx-0/rps_cpus ] && \
		echo 1 > /sys/class/net/eth0/queues/rx-0/rps_cpus 2>/dev/null || true
}

vmg8825_tune_wifi_irq() {
	# With pcie-brcmstb MSI affinity routing (patch 704), split dual-band
	# Wi-Fi hard IRQs across cores: PCIe RC0 (0000:, 5 GHz) -> CPU0 (1),
	# PCIe RC1 (0001:, 2.4 GHz) -> CPU1 (2).
	awk -F: '/brcmf_pcie/{
		irq = $1
		gsub(/ /, "", irq)
		if ($0 ~ /0000:/) print irq, 1
		else if ($0 ~ /0001:/) print irq, 2
	}' /proc/interrupts 2>/dev/null | while read -r _vmg_wirq _vmg_mask; do
		[ -n "$_vmg_wirq" ] && [ -w "/proc/irq/$_vmg_wirq/smp_affinity" ] && \
			echo "$_vmg_mask" > "/proc/irq/$_vmg_wirq/smp_affinity" 2>/dev/null || true
	done
}

vmg8825_tune_wifi_rps() {
	if [ -n "${1:-}" ]; then
		[ -w "/sys/class/net/$1/queues/rx-0/rps_cpus" ] && \
			echo 3 > "/sys/class/net/$1/queues/rx-0/rps_cpus" 2>/dev/null || true
		return 0
	fi
	for _vmg_wdev in /sys/class/net/*; do
		[ -e "$_vmg_wdev/phy80211" ] && [ -w "$_vmg_wdev/queues/rx-0/rps_cpus" ] && \
			echo 3 > "$_vmg_wdev/queues/rx-0/rps_cpus" 2>/dev/null || true
	done
}

vmg8825_tune_cpufreq() {
	_vmg_od="/sys/devices/system/cpu/cpufreq/ondemand"
	[ -d "$_vmg_od" ] || return 0
	[ -w "$_vmg_od/up_threshold" ] && echo 50 > "$_vmg_od/up_threshold" 2>/dev/null || true
	[ -w "$_vmg_od/sampling_down_factor" ] && echo 10 > "$_vmg_od/sampling_down_factor" 2>/dev/null || true
	[ -w "$_vmg_od/io_is_busy" ] && echo 1 > "$_vmg_od/io_is_busy" 2>/dev/null || true
}

vmg8825_snapshot_bootbank() {
	_vmg_info="/var/run/vmg8825-bootbank.info"
	[ -s "$_vmg_info" ] && return 0
	_vmg_tmp="${_vmg_info}.tmp.$$"
	dmesg 2>/dev/null | grep 'ofpart_bcm4908: bank ' > "$_vmg_tmp" 2>/dev/null || true
	if [ -s "$_vmg_tmp" ]; then
		mv -f "$_vmg_tmp" "$_vmg_info" 2>/dev/null || rm -f "$_vmg_tmp"
	else
		rm -f "$_vmg_tmp"
	fi
}

vmg8825_update_lan_leds() {
	_vmg_active=""
	for _vmg_p in lan1 lan2 lan3 lan4; do
		if [ "$(cat "/sys/class/net/${_vmg_p}/carrier" 2>/dev/null)" = "1" ]; then
			_vmg_active="$_vmg_p"
			break
		fi
	done

	_vmg_link="/sys/class/leds/green:lan-aggregate-link"
	_vmg_act="/sys/class/leds/green:lan-aggregate-act"

	if [ -n "$_vmg_active" ]; then
		if [ -d "$_vmg_link" ]; then
			[ -w "$_vmg_link/trigger" ] && echo none > "$_vmg_link/trigger" 2>/dev/null || true
			_vmg_max=$(cat "$_vmg_link/max_brightness" 2>/dev/null || echo 1)
			[ -w "$_vmg_link/brightness" ] && echo "$_vmg_max" > "$_vmg_link/brightness" 2>/dev/null || true
		fi
		if [ -d "$_vmg_act" ]; then
			[ -w "$_vmg_act/trigger" ] && echo netdev > "$_vmg_act/trigger" 2>/dev/null || true
			[ -w "$_vmg_act/device_name" ] && echo "$_vmg_active" > "$_vmg_act/device_name" 2>/dev/null || true
			[ -w "$_vmg_act/link" ] && echo 1 > "$_vmg_act/link" 2>/dev/null || true
			[ -w "$_vmg_act/tx" ] && echo 1 > "$_vmg_act/tx" 2>/dev/null || true
			[ -w "$_vmg_act/rx" ] && echo 1 > "$_vmg_act/rx" 2>/dev/null || true
		fi
	else
		for _vmg_led in "$_vmg_link" "$_vmg_act"; do
			[ -d "$_vmg_led" ] || continue
			[ -w "$_vmg_led/trigger" ] && echo none > "$_vmg_led/trigger" 2>/dev/null || true
			[ -w "$_vmg_led/brightness" ] && echo 0 > "$_vmg_led/brightness" 2>/dev/null || true
		done
	fi
}

vmg8825_update_wifi_sta_led() {
	_vmg_iface="${1:-}"
	case "$_vmg_iface" in
		phy*-sta*) ;;
		*) return 0 ;;
	esac

	_vmg_phy="${_vmg_iface%%-*}"
	# Only take over the radio LED when no AP interface exists on this phy
	[ -d "/sys/class/net/${_vmg_phy}-ap0" ] && return 0

	_vmg_board=$(cat /tmp/sysinfo/board_name 2>/dev/null || true)
	_vmg_led=""
	case "$_vmg_board" in
		zyxel,vmg8828-b50b)
			case "$_vmg_phy" in
				phy0) _vmg_led="green:wlan-5g_1" ;;
				phy1) _vmg_led="green:wlan-5g" ;;
			esac
			;;
		*)
			case "$_vmg_phy" in
				phy0) _vmg_led="green:wlan-5g" ;;
				phy1) _vmg_led="green:wlan-2g" ;;
			esac
			;;
	esac

	[ -n "$_vmg_led" ] && [ -d "/sys/class/leds/${_vmg_led}" ] || return 0
	[ -w "/sys/class/leds/${_vmg_led}/trigger" ] && echo netdev > "/sys/class/leds/${_vmg_led}/trigger" 2>/dev/null || true
	[ -w "/sys/class/leds/${_vmg_led}/device_name" ] && echo "$_vmg_iface" > "/sys/class/leds/${_vmg_led}/device_name" 2>/dev/null || true
	[ -w "/sys/class/leds/${_vmg_led}/link" ] && echo 1 > "/sys/class/leds/${_vmg_led}/link" 2>/dev/null || true
	[ -w "/sys/class/leds/${_vmg_led}/tx" ] && echo 1 > "/sys/class/leds/${_vmg_led}/tx" 2>/dev/null || true
	[ -w "/sys/class/leds/${_vmg_led}/rx" ] && echo 1 > "/sys/class/leds/${_vmg_led}/rx" 2>/dev/null || true
}
