# OpenWrt for Zyxel VMG8825-B50B & VMG8828-B50B (`bcm63xx_arm` / BCM63138)

[![License: GPL-2.0-only](https://img.shields.io/badge/License-GPL--2.0--only-blue.svg)](LICENSE)
[![Linux Kernel](https://img.shields.io/badge/Linux-6.18-brightgreen.svg)](https://kernel.org)
[![Hardware NAT](https://img.shields.io/badge/Hardware%20NAT-4--Core%20Runner%20940%20Mbps-orange.svg)](#performance-openwrt-vs-stock-zyxel-oem)

Mainline **OpenWrt (Linux 6.18)** port for the **Zyxel VMG8825-B50B** (AC2200) and **Zyxel VMG8828-B50B** (AC2600, contributed by `@olii`) — both sold in Italy as the **WindTre Home&Life HUB / WINDTRE HUB**, powered by the Broadcom **BCM63138** dual-core ARM Cortex-A9 SoC.

> **Why the repo is still named `openwrt-zyxel-vmg8825-b50b`:** The repository slug is kept unchanged so existing routers' pre-configured GitHub Pages `apk` feeds continue working seamlessly while pre-built releases include both boards (`./build.sh --device vmg8825-b50b` or `vmg8828-b50b`; multi-board releases start at `v2026.11-r11`). For VMG8828 Wi-Fi calibration, also see [docs/INSTALLATION.md](docs/INSTALLATION.md#vmg8828-b50b-the-board-calibration-file) and [scripts/vmg8828-calibration-README.md](scripts/vmg8828-calibration-README.md).

> **100% Legal & Open Source:** This repository contains **zero proprietary Zyxel or Broadcom closed-source binaries** (no `cferam`, no OEM Wi-Fi blobs, no private calibration dumps). Public releases use official `linux-firmware` for Wi-Fi and include an open-source zero-dependency Python tool (`scripts/vmg8825_factory_builder.py`) so you assemble your first-time Web GUI installer locally using your **own** router's `cferam` or official Zyxel firmware. Every future OpenWrt upgrade preserves your router's `cferam` automatically.

> **Disclaimer — Use at Your Own Risk:** This project is provided **"AS IS"**, without warranty of any kind (express or implied). Flashing third-party firmware may void your hardware warranty and carries an inherent risk of rendering your device inoperable ("bricking") if instructions are not followed, power is lost during flashing, or hardware variants differ. **You are solely responsible** for backing up your device and for any damage, data loss, or service interruption resulting from using these files or guides. This is an independent community project and is not affiliated with or endorsed by Zyxel, Broadcom, WindTre, or the OpenWrt project.

---

## Quick Navigation

- **[Installation, Backup & Return-to-Stock Guide](docs/INSTALLATION.md)** — Complete step-by-step instructions for **every user type** (standard Web GUI without SSH, users who already have root/supervisor SSH, serial UART/CFE recovery, how to legally obtain OEM files, full NAND backup, and 2-click return to stock Zyxel firmware).
- **[Packages (`apk` Feeds) & Firmware Updates Guide](docs/PACKAGES_AND_UPDATES.md)** — How the pre-configured GitHub Pages `kmod-*` kernel module feed works, installing packages via `apk`, updating firmware with `vmg8825-upgrade`, and configuring GitHub Actions without wasting quota.
- **[Optimization & Use Cases Guide](docs/OPTIMIZATION_AND_USE_CASES.md)** — Optional 2020 OEM Wi-Fi firmware boost, WireGuard / OpenVPN DCO VPN gateway, AdGuard Home, 5-port 802.1Q/QinQ/PPPoE hardware offload, and USB 3.0 NAS.
- **[CPU Overclocking Guide](docs/OVERCLOCKING.md)** — Optional zero-drift boot-time overclocking (`1000` → `1250` / `1400 MHz`), pre-compiled OC release images, `vmg8825-upgrade --oc`, benchmarks, and Reset-button safe-boot recovery.
- **[Hardware & Kernel Features Guide](docs/HARDWARE_AND_KERNEL_FEATURES.md)** — Live PVTMON `hwmon` thermal/voltage sensors, automatic kernel thermal throttling (`cpu-thermal`), 50 MHz peripheral clocksource + dynamic `cpufreq` scaling, built-in LuCI hardware status card, hardware TRNG & watchdog, and `vmg8825-leds` presets.
- **[Hardware Reference & Tinkering Guide](docs/TINKERING_AND_HARDWARE.md)** — Exact 512 MiB NAND MTD layout, dual-bank boot inspector/switcher (`vmg8825-bootbank`), CFE serial console cheatsheet, PCIe/DSA/SFP/GPIO map, and live diagnostics (`vmg8825-diag`, `vmg8825_mrd_info.py`).
- **[Contributing & Porting Guide](docs/CONTRIBUTING_AND_PORTING.md)** — Local builds (`./build.sh`), open roadmap (SFP SerDes, upstreaming to `openwrt/openwrt`), and porting sibling `BCM63138` routers.

---

## Supported vs. Unsupported Models (Check Before Flashing!)

WindTre marketed multiple Zyxel models in nearly identical white housings under **"Home&Life HUB"** / **"WINDTRE HUB"**. Always verify the **`Model:`** line on the bottom sticker **and** the stock Web GUI **Firmware Version** — do **not** rely on the serial number prefix (`S18`/`S19`/`S20`) alone (`S19...` is just the 2019 manufacturing year and appears on both `VMG8825-B50B` and early `VMG8828-B50B` units):

| Model | SoC & Wi-Fi | Model ID / FWID | Support Status & OpenWrt Image |
| :--- | :--- | :--- | :--- |
| **`Zyxel VMG8825-B50B`** | BCM63138, `BCM43664` + `BCM43602` (AC2200) | `4543` (`ABLZ` WindTre) or `454A` (`ABNY` Generic) | **Supported:** `...zyxel_vmg8825-b50b-squashfs.bin` |
| **`Zyxel VMG8828-B50B`** | BCM63138, dual `BCM43664` (AC2600) | `4556` (`ABRF`, even on `nobrand` mods) | **Supported:** `...zyxel_vmg8828-b50b-squashfs.bin` |
| **`Zyxel VMG8825-T50K` / `T50`** *(e.g. Tiscali, `V5.50`)* | MediaTek/EcoNet `EN7516` MIPS | Different platform | **NOT supported — do NOT flash!** |
| **`Zyxel VMG8823-B50B`** / **`VMG8825-B50A`** | BCM63138 (different Wi-Fi / LEDs / board) | Different Model ID | **Not supported / untested — do NOT flash!** |

---

## Hardware Specification

| Component | Details |
| :--- | :--- |
| **SoC** | Broadcom BCM63138 (Dual-Core ARM Cortex-A9 @ 1.0 GHz, PL310 L2 cache, dynamic `cpufreq`, optional OC up to 1.4 GHz) |
| **Network Accelerator** | Broadcom RDP / 4-Core Runner (`bcm63138_rdp` + Linux `nf_flow_table` Hardware Offload) |
| **RAM** | 512 MiB DDR3 |
| **Flash** | 512 MiB SLC NAND (Dual-bank layout: ~188 MiB per bank, **142 MiB writable UBIFS `/overlay`**) |
| **Ethernet** | 5× Gigabit Ethernet (`lan1`–`lan4` + `wan`) via BCM63138 StarFighter2 DSA switch |
| **5 GHz Wi-Fi** | Broadcom BCM43664 4×4:4 802.11ac Wave 2 (`0000:01:00.0`, `brcmfmac` + `DHDHDR` fast-path) |
| **2.4 GHz Wi-Fi** | `VMG8825-B50B`: **BCM43602** 3×3:3 802.11n (`0001:01:00.0`) / `VMG8828-B50B`: second **BCM43664** (`0001:01:00.0`) |
| **USB** | 1× USB 3.0 (xHCI + UAS mass storage support) |
| **Bootloader** | Broadcom CFE (`cferom` + dual-bank `cferam.XXX`, 100% preserved) |

---

## Feature Matrix: What Works & What Doesn't

| Feature | Status | Notes |
| :--- | :---: | :--- |
| **Native Persistent NAND Boot** | Working | Dual-bank `ofpart_bcm4908` (`bootfs` + UBI `rootfs` + 142 MiB UBIFS `/overlay`) + `vmg8825-bootbank` read-only inspector & safe bank switcher |
| **Zero-Serial Web GUI Install** | Working | Tested live on VMG8825 WindTre `ABLZ` (`4543`) & Generic `ABNY` (`454A`); supports VMG8828 `ABRF` (`4556`) |
| **Live OpenWrt Upgrades (`sysupgrade`)** | Working | Preserves `/etc/config`, SSH keys, and `cferam.XXX` automatically |
| **2-Click Return to Stock Zyxel OEM** | Working | Flash any official Zyxel `.bin` directly from LuCI (`platform.sh` handles JFFS2 + `cferam` while leaving your stock `/data` config untouched) |
| **Gigabit LAN / WAN Routing + NAT** | Working | **940+ Mbps** line-rate via 4-Core Runner HW NAT (`~6–7%` CPU); supports 802.1Q single/double VLANs, Bridge VLAN Filtering, PPPoE (incl. RFC 4638 MTU 1500), and IPv6/NAT66 |
| **5× Gigabit Managed Switch (DSA)** | Working | Per-port VLAN filtering (`lan1`–`lan4` + `wan`) and configurable port MTU / jumbo frames (for RFC 4638 / QinQ) |
| **5 GHz Wi-Fi (BCM43664 4×4 AC)** | Working | Works out of the box (`linux-firmware`); up to **~600 Mbps** with optional local `V5.13` blob extract |
| **2.4 GHz Wi-Fi** | Working* | **VMG8825 (`BCM43602a3` 3×3 N):** **151–195 Mbps** TCP (*requires extracting `43602a3` from your own Zyxel `V5.13` via `vmg8825-extract-wifi-fw`, as `linux-firmware` only ships `43602a1`*).<br>**VMG8828 (2nd `BCM43664`):** Works out of the box with `linux-firmware`; generate the SROM calibration file via [`vmg8828_calibration.py`](scripts/vmg8828_calibration.py) for full 2.4 GHz TX/RX calibration. |
| **WireGuard VPN** | Working | **260.8 Mbps** real TCP throughput (4× faster than stock OpenVPN) |
| **OpenVPN 2.7 DCO (Kernel Offload)** | Working | **208.8 Mbps** real TCP throughput |
| **USB 3.0 (Storage / UAS / Extroot)** | Working | Full xHCI USB 3.0 + `kmod-usb-storage-uas` |
| **LEDs, Buttons, Sensors & Safety** | Working | Per-port LAN/WAN/Internet/Wi-Fi LEDs + `vmg8825-leds` presets, Reset button (incl. OC safe-boot), PVTMON `hwmon` die temp/voltage, dynamic `cpufreq` + automatic kernel thermal throttling (`75/85/105 °C`), hardware TRNG (`iproc-rng200`), and hardware watchdog (`bcm7038-wdt`) |
| **LuCI Web Interface (HTTPS)** | Working | Pre-installed on `https://192.168.1.1` with OpenSSL TLS + built-in **BCM63138 Hardware & Offload** Status → Overview card (live die temp, 1VD core voltage, CPU freq/governor/OC profile, Runner HW NAT flows, active NAND bank — zero extra packages) |
| **WPA3-SAE & 802.11w PMF (AP Mode)** | Not supported | Hardware/firmware limitation of `BCM43664`/`BCM43602` FullMAC (`brcmfmac` OEM firmware does not advertise `AES-CMAC`/`BIP` PMF ciphers or AP SAE, even on stock V5.17). Use **WPA2-PSK (CCMP)** (`psk2`) with `wpa_disable_eapol_key_retries='1'`. |
| **xDSL / VDSL2 Modem** | Not supported | Proprietary Broadcom closed-source xDSL PHY/firmware (unsupported across all mainline OpenWrt Broadcom targets). |
| **VoIP / FXS Phone Ports** | Not supported | Proprietary Broadcom closed-source SLIC/DSP stack. |
| **SFP Cage** | WIP / Not working yet | I2C EEPROM/DOM probing works (`kmod-sfp`), BCM63138 SerDes bring-up is open for contributions. |

---

## Who Is This Project For?

### Ideal for you if:
- You have **FTTH / FTTC (with external ONT or bridge modem)** connected via the Gigabit Ethernet **WAN** port and want a modern, secure **Linux 6.18** router with **940 Mbps hardware-offloaded NAT**.
- You want to repurpose an inexpensive/spare **Zyxel VMG8825-B50B** or **WindTre Home&Life HUB** into:
  - A high-speed **WireGuard / OpenVPN DCO VPN router** (200–260 Mbps)
  - A **5-port 802.1Q managed VLAN Gigabit switch + multi-SSID AC2200 Access Point** (supports per-port VLAN tagging, isolated Guest/IoT SSIDs, 802.11r fast roaming — either as a standalone L3 router or in AP/switch mode behind another main router)
  - A **network-wide AdGuard Home / DNS-over-HTTPS** appliance (512 MiB RAM + 142 MiB NAND storage)
  - A lightweight **USB 3.0 home NAS / SMB / DLNA** box
- You want to replace the end-of-life Zyxel stock firmware (stuck on **Linux 3.4 from 2012** with unpatched CVEs and ISP TR-069 remote management).

### Stay on stock Zyxel firmware if:
- You rely on the built-in **VDSL2/ADSL RJ11 modem** directly into a phone wall socket (without an external modem/ONT).
- You rely on the built-in **FXS analog telephone ports** (VoIP).
- You plug a **GPON SFP stick** directly into the SFP cage (until SerDes support is implemented).

---

## Performance: OpenWrt vs. Stock Zyxel OEM

All benchmarks were measured on real VMG8825-B50B hardware (Linux 6.18.60, 4-core Runner HW NAT enabled, 2×2 802.11ac 80 MHz client at 866.7 Mbps PHY):

| Test | Stock Zyxel OEM (`V5.13`) | OpenWrt (Default `linux-firmware`) | OpenWrt (+ Local `V5.13` Wi-Fi Blobs) |
| :--- | :---: | :---: | :---: |
| **Linux Kernel** | 3.4.11 (2012, EOL) | **6.18.60** | **6.18.60** |
| **WAN ↔ LAN NAT (1× TCP)** | 938.7 Mbps | **941.3 Mbps** (`~6%` CPU) | **941.3 Mbps** (`~6%` CPU) |
| **WAN ↔ LAN NAT (4× TCP)** | 944.9 Mbps | **942.0 Mbps** (`~7%` CPU) | **942.0 Mbps** (`~7%` CPU) |
| **5 GHz Wi-Fi DL (1× / 4× TCP)** | 638.7 / 655.0 Mbps | ~427 / ~515 Mbps | **551.3 / 578.5 Mbps** |
| **5 GHz Wi-Fi UL (1× / 4× / 8× TCP)** | 604.8 / 501.4 / 493.9 Mbps | ~480 / ~505 / ~520 Mbps | **584.1 / 561.9 / 599.9 Mbps** |
| **2.4 GHz Wi-Fi (1× / 4× TCP)** | 100.6 / 87.7 Mbps | Requires local `V5.13` blob | **151.7 / 195.2 Mbps** |
| **WireGuard VPN (TCP)** | Not available | **260.8 Mbps** | **260.8 Mbps** |
| **OpenVPN 2.7 DCO (TCP)** | Not available | **208.8 Mbps** | **208.8 Mbps** |
| **Writable NAND Storage** | Locked | **142.2 MiB UBIFS `/overlay`** | **142.2 MiB UBIFS `/overlay`** |

---

## Quick Start (Zero-Serial Web GUI Install)

1. Download your exact board's image (`openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin` **or** `openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin`) and `vmg8825_factory_builder.py` from **[Releases](https://github.com/4d000/openwrt-zyxel-vmg8825-b50b/releases)** (or build locally with `./build.sh`).
2. Obtain an official OEM `.bin` firmware file for your exact board (`VMG8825-B50B` or `VMG8828-B50B` — see [docs/INSTALLATION.md](docs/INSTALLATION.md#2-how-to-legally-obtain-required-proprietary-files)).
3. Assemble your Web-GUI-flashable `.ras.bin` locally (Python 3, zero external dependencies, works on Windows/macOS/Linux):
   ```bash
   # For WindTre Home&Life HUB (stock firmware shows ABLZ):
   python3 scripts/vmg8825_factory_builder.py \
     --oem /path/to/official_zyxel_vmg8825.bin \
     --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
     --brand wind3 \
     -o openwrt-vmg8825-factory.ras.bin

   # For Generic Unbranded Zyxel VMG8825-B50B (genuine ABNY hardware):
   python3 scripts/vmg8825_factory_builder.py \
     --oem /path/to/official_zyxel_vmg8825.bin \
     --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
     --brand generic \
     -o openwrt-vmg8825-factory.ras.bin

   # For VMG8828-B50B (WindTre / nobrand ABRF / 4556 — use the VMG8828 OpenWrt image):
   python3 scripts/vmg8825_factory_builder.py \
     --oem /path/to/official_zyxel_vmg8828.bin \
     --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin \
     --brand vmg8828 \
     -o openwrt-vmg8828-factory.ras.bin

   # For forum debrand mods (Takuya, nontiseguo, desigabri — omits --brand to copy mod header;
   # if you only have an official Zyxel .bin like V513ABNY2C0.bin for an ABNY-on-WindTre mod,
   # pass --fw-version "V5.17(ABNY.9)C0" --model-id 4543 instead):
   python3 scripts/vmg8825_factory_builder.py \
     --oem /path/to/your_current_mod.bin \
     --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
     -o openwrt-vmg8825-factory.ras.bin
   ```
   *(Have Telnet/SSH access on Zyxel? You can ignore mixed-ID and firmware-version GUI checks without guessing flags by running `zycli fwidcheck off` and `zycli modelcheck off`, then flashing any `--brand` immediately without rebooting. Also note: if running `V5.17` stock or modded firmware, use OpenWrt **`v2026.11-r6` or newer** so both CPU cores boot properly — see [docs/INSTALLATION.md](docs/INSTALLATION.md#step-a1--identify-your-running-firmware-variant-ablz-abny-or-forum-mod) for all firmware versions and edge cases.)*
4. Upload your generated `.ras.bin` in your Zyxel Web GUI (**Maintenance → Firmware Upgrade**).
5. Wait ~2–3 minutes until the router reboots into OpenWrt at **`https://192.168.1.1`** (user `root`, blank password initially — set a strong password immediately!).
6. **Enable Both Wi-Fi Radios & Full RF Calibration:**
   - **`VMG8825-B50B`:** 5 GHz works out of the box via `linux-firmware`, while 2.4 GHz (`BCM43602a3`) + the `+8 dB / ~600 Mbps` 5 GHz boost use the March 2020 blobs already sitting in your router's untouched backup bank (or your `V5.13` OEM `.bin`).
   - **`VMG8828-B50B`:** Both `BCM43664` bands initialize with `linux-firmware`; `vmg8825-extract-wifi-fw` extracts `4366c0` (works from `V5.13`, `V5.16`, and `V5.17` `ABRF` backup banks), and [`scripts/vmg8828_calibration.py`](scripts/vmg8828_calibration.py) generates your SROM calibration file for full 2.4 GHz RF strength.
   - Run once via SSH:
     ```bash
     ssh root@192.168.1.1 "vmg8825-extract-wifi-fw && reboot"
     ```
     *(If your VMG8825 was running `V5.17` — even via a single flash of a `V5.17` debrand mod like `nontiseguo`/`Takuya` — your backup bank holds `V5.17`, so extract from an official `V5.13` `.bin` on your PC instead — see [docs/INSTALLATION.md#step-a4](docs/INSTALLATION.md#step-a4--enable-both-wi-fi-radios-required-for-24-ghz-on-vmg8825--best-performance). Extracted blobs are added to `/etc/sysupgrade.conf` automatically so they survive every future upgrade!)*
7. **Back up your factory NAND partitions** right away as described in [docs/INSTALLATION.md](docs/INSTALLATION.md#3-best-practice-backup-procedure-do-not-skip).

---

## Legal Compliance, Licensing & Attribution

- **Code License:** All original OpenWrt target files, patches, DTS, scripts, and tooling in this repository are licensed under **GPL-2.0-only** (see [LICENSE](LICENSE) and [NOTICE](NOTICE)).
- **Attribution:** Under GPL-2.0, forks, ports, and redistributions must preserve the [LICENSE](LICENSE), [NOTICE](NOTICE), and existing `Copyright (C) 2026 4d000` headers, document modifications, and publish modified source under GPL-2.0.
- **Broadcom RDP / Runner Driver (`bcm63138_rdp/`):** Derived from Broadcom's official GPLv2-licensed BCM63138 SDK (published in Zyxel's GPL source release); every file carries Broadcom's `DUAL/GPL` header.
- **Wi-Fi Firmware:** Public builds pull official upstream `linux-firmware` (`brcmfmac-firmware-4366c0-pcie` and `brcmfmac-firmware-43602a1-pcie`), redistributed under `LICENCE.broadcom_bcm43xx`.
- **Zero Proprietary Blobs:** Broadcom's `cferam` bootloader and Zyxel's OEM Wi-Fi blobs are **never** stored or distributed in this repository or its releases. Users extract them strictly locally from their own hardware or official Zyxel firmware.

---

## How You Can Help

- **Test & Report Issues:** Open an Issue with your hardware model/variant (`ABLZ` / `ABNY` / `ABRF`), kernel log (`dmesg`), and reproduction steps.
- **SFP SerDes Bring-Up:** Help bring up the BCM63138 SFP SerDes link (see [docs/CONTRIBUTING_AND_PORTING.md](docs/CONTRIBUTING_AND_PORTING.md)).
- **Upstream OpenWrt Support:** Help clean up and submit `bcm63xx_arm` patches toward mainline `openwrt/openwrt`.
- **Port Sibling BCM63138 Routers:** Reuse this `bcm63xx_arm` target + 4-core Runner HW NAT driver for other BCM63138 routers (Sercomm WD300, Technicolor DGA4130/DGA4132, Netgear D7000).
