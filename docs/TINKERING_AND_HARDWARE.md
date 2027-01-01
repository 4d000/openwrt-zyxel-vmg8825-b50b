# Hardware Reference & Tinkering Guide

Everything you need for safe hardware tinkering, diagnostics, serial console recovery, and kernel/driver hacking on the **Zyxel VMG8825-B50B & VMG8828-B50B (Broadcom BCM63138)**.

---

## 1. 512 MiB SLC NAND Flash Layout (`/proc/mtd`)

All offsets match [`bcm63138-zyxel-b50b-common.dtsi`](../openwrt-overlay/target/linux/bcm63xx_arm/files/arch/arm/boot/dts/broadcom/bcm63138-zyxel-b50b-common.dtsi) (shared by VMG8825-B50B and VMG8828-B50B; eraseblock size: `128 KiB` / `0x20000`, page size: `2048 B`, 4-bit ECC per 512 B):

| MTD | Offset | Size | Label | Purpose & Safety |
| :--- | :---: | :---: | :--- | :--- |
| `mtd0` | `0x00000000` | `128 KiB` | `cferom` | **READ-ONLY! NEVER ERASE.** Primary Broadcom `cferom` bootloader + CFE NVRAM + Zyxel MRD (base MAC at `0x106a0`, Model ID, hardware config). |
| `mtd1` | `0x00020000` | `187.875 MiB` | `firmware` | Active firmware bank (dynamically swapped by `ofpart_bcm4908` based on highest `cferam.XXX`). Split dynamically into `bootfs` (`9 MiB` / `0x00900000`) + `ubi` (`178.875 MiB` / `0x0b2e0000`: `rootfs` + `~142 MiB` UBIFS `rootfs_data`; `bootfs.jffs2` in the image is padded to `8 MiB` / `0x800000`). |
| `mtd2` | `0x0bc00000` | `187.875 MiB` | `firmware_backup` | Inactive second firmware bank (holds your untouched stock Zyxel OEM firmware after first Web GUI install!). |
| `mtd3` | `0x177e0000` | `128.125 MiB` | `misc1` | Zyxel auxiliary storage partition (untouched by OpenWrt). |
| `mtd4` | `0x1f800000` | `1 MiB` | `romfile` | Zyxel factory default config template (untouched by OpenWrt). |
| `mtd5` | `0x1f900000` | `4 MiB` | `data` | Zyxel runtime JFFS2 partition (`zcfg_config.json*`, TR-098/TR-181 maps, logs, TR-069, `.kernel_nvram.setting`, `CA/`). Left untouched across OpenWrt operation and OpenWrt → Stock OEM rollback. |
| `mtd6` | `0x1fd00000` | `1 MiB` | `rom-d` | Zyxel factory `rom-d` defaults (untouched by OpenWrt). |
| `mtd7` | `0x1fe00000` | `1 MiB` | `wwan` | Zyxel WWAN/LTE dongle config (untouched by OpenWrt). |

> **Runtime `/proc/mtd` Note:** At runtime, `ofpart_bcm4908` assigns `firmware` vs `firmware_backup` dynamically to the active/inactive bank, and `cfe-bootfs` splits `firmware` into `bootfs` (`9 MiB`) and `ubi` (`178.875 MiB`). This shifts `/proc/mtd` indices dynamically depending on which bank is active (for example, `bootfs`/`ubi` become `mtd2`/`mtd3` when bank 1 is active, or `mtd3`/`mtd4` when bank 2 is active, shifting `misc1`–`wwan` to `mtd5`–`mtd9`). Always target partitions by label (`mtd:<label>`, such as `mtd:bootfs` or `mtd:data`) in scripts and commands rather than hardcoding `/dev/mtdN`.

### How Broadcom Dual-Bank Boot (`cferam.XXX`) Works
At power-on, `cferom` (`mtd0`) scans the JFFS2 root directory of **both** `0x00020000` (bank 1) and `0x0bc00000` (bank 2) for `cferam.XXX` (`000`–`999`). It loads `cferam` and `vmlinux.lz` from whichever bank has the **higher** 3-digit suffix (with `(000, 999)` wraparound).
- Our kernel patch `710-mtd-parsers-ofpart-bcm4908-cferam-active-bank.patch` reads the same `cferam.XXX` numbers at boot (using the identical `(000, 999)` comparison rule), maps the active bank to `mtd:firmware` (`bootfs` + `ubi`) and the inactive bank to `mtd:firmware_backup`, and exports permanent read-only module parameters `/sys/module/ofpart/parameters/{active_bank,bank1_cferam,bank2_cferam}`. Together with `/sys/class/mtd/mtd*/offset` and the `/var/run/vmg8825-bootbank.info` boot snapshot, `rpcd/vmg8825`, `vmg8825-bootbank`, and `vmg8825-diag` report the active bank reliably even after `dmesg` wraps around.
- On every `sysupgrade` or OEM rollback, `platform.sh` calculates the next sequence number so CFE-ROM is guaranteed to boot the newly flashed image cleanly even across `998`/`999`/`000` boundaries.
- You can inspect both banks read-only or safely switch next-boot banks without a serial cable using [`vmg8825-bootbank`](#e-dual-bank-boot-inspector--switcher-vmg8825-bootbank).

---

## 2. Included Tinkering & Diagnostic Tools

### A. On-Router Diagnostics (`vmg8825-diag`)
Pre-installed at `/usr/bin/vmg8825-diag` (also in [`scripts/vmg8825-diag`](../scripts/vmg8825-diag)). Prints a complete, privacy-safe hardware & performance snapshot suitable for pasting directly into GitHub Issues:
```sh
vmg8825-diag
```
Checks:
- Kernel version, OpenWrt release, uptime, free RAM
- Active NAND bank & `cferam.XXX` index (via `/sys/class/mtd/mtd*/offset`, `/sys/module/ofpart/parameters/{active_bank,bank1_cferam,bank2_cferam}`, and `/var/run/vmg8825-bootbank.info` — immune to `dmesg` wraparound), `/proc/mtd` layout, and `/overlay` free space (run `ubinfo -a` for detailed UBI PEB/erase-counter info)
- 4-Core Broadcom Runner `[OFFLOAD]` active conntrack flow count (`/proc/net/nf_conntrack`) and `/sys/kernel/debug/bcm63138_rdp/hwnat` counters (`conduit`, `active_flows`/`added`/`deleted`, `rejected_non_sf2`, `rejected_unsupported`, `hw_errors` — added in `v2026.11-r7`)
- Ethernet DSA switch port link states (`lan1`–`lan4`, `wan`; unplugged ports report `down`)
- IRQ affinity (`eth0` on CPU1, PCIe RC0 `0000:` 5 GHz on CPU0, PCIe RC1 `0001:` 2.4 GHz on CPU1) & RPS masks
- Both Wi-Fi radios: active firmware versions and sources (`linux-firmware` vs local OEM extract; `BCM43664` + `BCM43602` on VMG8825-B50B, or dual `BCM43664` + optional calibration status on VMG8828-B50B)

### B. Local Hardware / MRD Backup Inspector (`vmg8825_mrd_info.py`)
Run on your PC against your **own** `mtd0_cferom.bin` backup to inspect hardware board identity (Model ID `4543` WindTre VMG8825, `454A` Generic VMG8825, `4556` WindTre VMG8828, Board ID, Voice Board ID, MAC count) without exposing secrets:
```bash
python3 scripts/vmg8825_mrd_info.py ./vmg8825_backup/mtd0_cferom.bin
```

### C. Firmware Builder & Inspector (`vmg8825_factory_builder.py`)
Inspect any Zyxel `.bin` or OpenWrt image (`vZyToken`, CRC32, Model ID, JFFS2 bootfs contents):
```bash
python3 scripts/vmg8825_factory_builder.py --inspect firmware.bin
```

### D. Custom LED Presets & Thermal Alert (`vmg8825-leds`)
Pre-installed at `/usr/bin/vmg8825-leds` (also in [`scripts/vmg8825-leds`](../scripts/vmg8825-leds)) — inspect LEDs, bind unused DSL/Phone/SFP LEDs to WireGuard or USB activity, or run a cron thermal alert reading `bcm63138_pvtmon` (see [docs/HARDWARE_AND_KERNEL_FEATURES.md](HARDWARE_AND_KERNEL_FEATURES.md#5-custom-led-indicators-vmg8825-leds)).

### E. Dual-Bank Boot Inspector & Switcher (`vmg8825-bootbank`)
Pre-installed at `/usr/bin/vmg8825-bootbank` (also in [`scripts/vmg8825-bootbank`](../scripts/vmg8825-bootbank)) — safely inspect both Broadcom CFE-ROM NAND banks without touching flash, or switch next-boot banks without needing a serial cable:
```sh
# 1. Inspect both active and backup NAND banks (100% read-only JFFS2 mounts):
vmg8825-bootbank status

# 2. Preview the exact wrap-safe cferam.XXX rename without writing to NAND:
vmg8825-bootbank switch --dry-run

# 3. Switch next-boot bank to the backup bank (prompts for confirmation; add --yes to skip):
vmg8825-bootbank switch
vmg8825-bootbank switch --yes
```
Safety guarantees:
- `status`, `switch --dry-run`, and `firmware_backup` inspection **never write to NAND** (read-only mounts only, cleaned up automatically on exit).
- `firmware_backup` (`mtd4`, which holds both JFFS2 and UBI/rootfs) is **never** mounted read-write. Instead, `switch` verifies that `firmware_backup` contains **both** a non-empty `cferam.XXX` and `vmlinux.lz` read-only, then safely lowers ONLY the isolated 9 MiB active `bootfs` `cferam.XXX` sequence number under Broadcom CFE-ROM's exact wrap-safe rule (`999` if backup is `000`, otherwise `bak - 1`) so the untouched backup bank wins next boot.

---

## 3. Hardware Subsystem Map

### PCIe Devices
| PCIe Bus | Chip (`VMG8825-B50B` / `VMG8828-B50B`) | Band / Specs | Driver | NVRAM File |
| :--- | :--- | :--- | :--- | :--- |
| `0000:01:00.0` (`pcie0`) | Broadcom **BCM43664** (`14e4:4365`) | 5 GHz 4×4:4 802.11ac Wave 2 (`devid=0x43c5` on VMG8828) | `brcmfmac` (`DHDHDR`) | `brcmfmac4366c-pcie.zyxel,vmg8825-b50b.txt` / `brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt` |
| `0001:01:00.0` (`pcie1`) | **BCM43602** (`14e4:aa52`, VMG8825) / **BCM43664** (VMG8828) | 2.4 GHz 3×3:3 N (VMG8825) / 2.4 GHz 4×4:4 N (`devid=0x43c4`, VMG8828) | `brcmfmac` | `brcmfmac43602-pcie.zyxel,vmg8825-b50b.txt` / `brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt` |

*(Note on VMG8828-B50B: `0000:01:00.0` is `devid=0x43c5` (5 GHz, configured as `radio1` in `99-vmg8828-wifi`) and `0001:01:00.0` is `devid=0x43c4` (2.4 GHz, configured as `radio0` in `99-vmg8828-wifi`).)*

### Ethernet Switch (`bcm_sf2` DSA)
| Switch Port | Linux Interface | PHY | Notes |
| :---: | :--- | :--- | :--- |
| `port@0` | `lan1` | Internal GPHY (`phy8`) | 10/100/1000 Mbps |
| `port@1` | `lan2` | Internal GPHY (`phy9`) | 10/100/1000 Mbps |
| `port@2` | `lan3` | Internal GPHY (`phy10`) | 10/100/1000 Mbps |
| `port@3` | `lan4` | Internal GPHY (`phy11`) | 10/100/1000 Mbps |
| `port@4` | `wan` | Internal GPHY (`phy12`) | 10/100/1000 Mbps |
| `port@7` | `sfp` (disabled) | SerDes (WIP) | I2C EEPROM/DOM wired (`i2c-gpio`) |
| `port@8` | `eth0` (`conduit`) | 1000 Mbps fixed-link | Connected to 4-core Runner RDP |

### Key GPIOs (Reference for Hardware Hackers)
- **Buttons (`gpio-keys-polled`):** Reset (`gpio1 0`), WPS (`gpio1 1`), Wi-Fi (`gpio1 3`) — all active-low.
- **Wi-Fi Reset / Disable Hogs:** 5 GHz reset (`gpio2 27`), 2.4 GHz reset (`gpio2 28`), 5 GHz disable (`gpio3 19`), 2.4 GHz disable (`gpio3 24`).
- **SFP Cage (`i2c-sfp` & `sff,sfp`):** SDA (`gpio3 21`), SCL (`gpio3 23`), MOD-DEF0 (`gpio2 14`), LOS (`gpio0 28`; note Zyxel `boardparms_63138.c` lists `BP_GPIO_28_AL` for VMG8825 vs `BP_GPIO_28_AH` for VMG8828, untested on SFP hardware), TX-Fault (`gpio2 12`), TX-Disable (`gpio2 13`), SFP LED (`gpio0 20`).

---

## 4. Serial UART & Zyxel CFE Bootloader Cheatsheet

- **Interface:** 3.3V TTL UART (**never 5V!**), `115200 8N1`, no flow control.
- Press any key immediately at power-on to break into the Zyxel `CFE>` prompt (`AT*` command set).

Standard Zyxel CFE commands (available on stock locked CFE):
- `ATHE` — List available CFE `AT*` commands.
- `ATSH` — Print hardware/system info (Board ID, Model ID, MAC, firmware version).
- `ATUR 192.168.1.100:firmware.ras.bin` — Download and flash a Zyxel-header `.ras.bin` or official OEM `.bin` over TFTP *(rejects raw `initramfs.bin` without a Zyxel `vZyToken` header)*.
- `ATGO` — Continue booting from flash (or from TFTP host if host boot is enabled).
- `ATSR` — Reboot the router.

Advanced commands (unlocked on `CFE 1.0.38-118.8` / Multiboot 1.3 via `ATSE VMG8825_B50B` — or `ATSE VMG8828_B50B` on VMG8828 — + `ATEN 1 <key>`; see [docs/INSTALLATION.md](INSTALLATION.md#option-c2--boot-initramfsbin-in-ram-only-does-not-flash-nand) for the offline key helper):
- `ATBT 1` — Enable block0 write access (required before `ATIP` can save bootline changes; otherwise `ATIP` fails with `Block0 is forbidden to write!`).
- `ATIP` — Configure Board/Host IP, switch `Run from flash/host/tftp` (`f` ↔ `h`), set `Default host run file name` to `vmlinux.elf` (built with `vmg8825_factory_builder.py --make-tftp-elf <initramfs.bin> -o vmlinux.elf` at `0x04000000`), or flip `Boot image` (`0`=latest, `1`=previous bank) to boot the untouched backup bank.
- `ATBP` / `ATWZ` — Inspect/modify board parameters and NVRAM manufacturer data (MAC, Country Code, `EngDbgFlag`, FeatureBit).
- `ATLD` / `ATRF` / `ATER` / `ATWF` — TFTP download to RAM, read/dump flash, erase NAND blocks, and write RAM to flash.

> **Harmless CFE Boot Messages:** During OpenWrt boot, CFE prints `cfe_fs_fetch_file: file 963138.dtb not found`, `dt_reserved_* not defined`, `Failed to add blparms to DTB`, and `ret:-9`. These messages are normal and harmless: unlike stock Zyxel firmware (which ships a separate `963138.dtb` in `bootfs`), OpenWrt appends its Linux Device Tree directly inside `vmlinux.lz` (`append-dtb`).

---

## 5. Verifying Hardware Offload & Performance Live

```sh
# 1. Confirm 4-Core Broadcom Runner HW NAT is offloading active flows:
grep -c '\[OFFLOAD\]' /proc/net/nf_conntrack
grep '\[OFFLOAD\]' /proc/net/nf_conntrack | head -n 5
cat /sys/kernel/debug/bcm63138_rdp/hwnat

# 2. Check per-CPU IRQ distribution (eth0 & 2.4 GHz PCIe RC1 on CPU1, 5 GHz PCIe RC0 on CPU0):
cat /proc/interrupts | grep -E "eth0|brcm|pcie|xhci"

# 3. Inspect 5 GHz client PHY rate (e.g. 866.7 MBit/s VHT-MCS 9 80MHz):
iw dev phy0-ap0 station dump | grep -E "Station|signal|bitrate"

# 4. Inspect NAND UBI volume health and free LEBs:
ubinfo -a

# 5. Inspect connected SFP transceiver EEPROM (if an SFP module is inserted):
dmesg | grep -i sfp
```

---

## 6. Note on Stock Zyxel Supervisor Access

This repository intentionally does **not** include stock ISP supervisor/admin password generators, config decryptors, or TR-069/Web GUI credential-bypass tools, to remain 100% compliant with legal and security standards. *(The physical 3.3V UART `ATSE`/`ATEN` unlock documented in Option C2 only applies to CFE serial bootloader recovery when you physically open the router.)*

You do **not** need stock supervisor access to install OpenWrt:
- **Path A ([docs/INSTALLATION.md](INSTALLATION.md#path-a-zero-serial-web-gui-install-recommended))** flashes OpenWrt directly through the standard user Web GUI without any supervisor or SSH access.
- Once OpenWrt boots, you immediately have **full native Linux `root` SSH access** with no ISP locks or TR-069 restrictions.
