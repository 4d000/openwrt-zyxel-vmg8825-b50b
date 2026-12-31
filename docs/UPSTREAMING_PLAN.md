# Upstream OpenWrt PR Split Plan (`bcm63xx_arm` / Zyxel VMG8825-B50B & VMG8828-B50B)

This document maps the changes in this repository into clean, reviewable, independent upstream OpenWrt pull requests (and Linux kernel patches where applicable), following OpenWrt submission guidelines.

## PR Split Sequence

| Order | PR Scope | Repo / Subsystem | Files & Patches | Dependencies |
| :--- | :--- | :--- | :--- | :--- |
| **PR 1** | `wifi-scripts`: add Broadcom BCM43664 PCI ID | `openwrt/openwrt` (`package/network/config/wifi-scripts`) | `wifi_devices.json` hunk from [001-bcm63xx-arm-openwrt-integration.patch](../patches/upstream/001-bcm63xx-arm-openwrt-integration.patch) (`0x14e4:0x4365` -> `Broadcom BCM43664`) | None |
| **PR 2** | `iwinfo`: add Broadcom BCM43664 hardware entry | `openwrt/iwinfo` (or `package/network/utils/iwinfo`) | [200-add-bcm43664.patch](../openwrt-overlay/package/network/utils/iwinfo/patches/200-add-bcm43664.patch) (`0x14e4 0x4365` -> `Broadcom BCM43664`) | None |
| **PR 3** | `mac80211` / `brcmfmac`: BCM43602/BCM43664 fixes & features | `openwrt/openwrt` (`package/kernel/mac80211/patches/brcm/`) + upstream `linux-wireless` | `872`–`878` in `openwrt-overlay/package/kernel/mac80211/patches/brcm/`:<br>- `872`: msgbuf dcmd timeout<br>- `873`: BCM43602 HT clock<br>- `874`: PCIe DHDHDR support<br>- `875`: LED classdev support<br>- `876`: TX pktid exhaustion storm fix<br>- `877`: VHT LDPC/STBC/AMPDU advertisement<br>- `878`: cancel reset work on uninit | None (submit `876`/`878` bugfixes upstream to `linux-wireless` first, then `872`–`875`/`877`) |
| **PR 4** | `bcm4908img`: BCM63138 chip ID, bootfs `add`, raw `jffs2mv`/`jffs2crc` | `openwrt/openwrt` (`package/utils/bcm4908img`) | `package/utils/bcm4908img/Makefile` + `src/bcm4908img.c` hunks from [001-bcm63xx-arm-openwrt-integration.patch](../patches/upstream/001-bcm63xx-arm-openwrt-integration.patch) | None (enable `TARGET_bcm63xx_arm` in `DEPENDS` with PR 5) |
| **PR 5** | `bcm63xx_arm`: Broadcom BCM63138 target + Zyxel VMG8825-B50B & VMG8828-B50B | `openwrt/openwrt` (`target/linux/bcm63xx_arm/`) | Target Makefile, `config-6.18`, DTS (`bcm63138.dtsi`, `bcm63138-zyxel-b50b-common.dtsi`, `bcm63138-zyxel-vmg8825-b50b.dts`, `bcm63138-zyxel-vmg8828-b50b.dts`), `patches-6.18/700`–`713`, `files/drivers/net/ethernet/broadcom/`, `base-files/`, `image/Makefile` | PR 1–PR 4 |

## Readiness & Scoping Notes

### 1. `base-files/etc/diag.sh` Readiness
- **Status: Ready (no target `etc/diag.sh` needed).**
- Both `zyxel,vmg8825-b50b` and `zyxel,vmg8828-b50b` inherit [bcm63138-zyxel-b50b-common.dtsi](../openwrt-overlay/target/linux/bcm63xx_arm/files/arch/arm/boot/dts/broadcom/bcm63138-zyxel-b50b-common.dtsi), which defines all four standard OpenWrt Device Tree LED aliases:
  - `led-boot = &led_power_green;`
  - `led-failsafe = &led_power_red;`
  - `led-running = &led_power_green;`
  - `led-upgrade = &led_power_red;`
- OpenWrt's generic `/etc/diag.sh` reads these DT aliases directly. Omitting a target-specific `base-files/etc/diag.sh` is the preferred upstream OpenWrt convention.

### 2. `fstools` `010-overlay-ramoverlay-fallback.patch` Scoping
- **File:** [010-overlay-ramoverlay-fallback.patch](../openwrt-overlay/package/system/fstools/patches/010-overlay-ramoverlay-fallback.patch)
- **Scope issue:** This patch modifies `libfstools/overlay.c` globally for **all** OpenWrt targets, falling back to `ramoverlay()` whenever `overlay_mount_fs()` fails instead of returning the error.
- **Upstreaming decision:** Do **not** include this patch in PR 5 (`bcm63xx_arm` target). Either:
  1. Drop it from upstream PR 5 once UBIFS/JFFS2 `rootfs_data` mount reliability is confirmed on fresh installs, or
  2. Propose it separately to `openwrt/fstools` with a dedicated rationale and test cases showing why returning `ramoverlay()` is safer than leaving `/overlay` unmounted on corrupt flash.

### 3. Downstream-Only Files to Exclude from Upstream PR 5
The following files exist for standalone community releases and self-hosted `apk` feeds and should **not** be included in an upstream OpenWrt target PR:
- `base-files/etc/apk/keys/vmg8825-kmod.pem` and `base-files/etc/uci-defaults/98_vmg8825_apk_feeds` (self-hosted GitHub Pages kmod feed).
- `base-files/usr/bin/vmg8825-upgrade`, `vmg8825-diag`, `vmg8825-extract-wifi-fw`, `vmg8825-leds` (community release helpers; keep in this repo or package separately).
- `base-files/lib/firmware/brcm/brcmfmac*.txt` (evaluate whether upstream prefers `firmware-utils` / `brcmfmac-nvram-*` or keeping calibration files in `base-files` only if legally redistributable).
- `vmg8825-b50b.diffconfig` / `vmg8828-b50b.diffconfig` (local build configs).

### 4. Kernel Patches (`patches-6.18/700`–`713`) Checkpatch & Upstream Status
- All patches `701`–`713` have standard `a/`/`b/` git diff paths, commit descriptions, and `Signed-off-by:` tags, passing Linux `checkpatch.pl --no-tree` with **0 errors**.
- Candidate patches for upstream Linux (`netdev`, `linux-mtd`, `linux-pci`, `linux-arm-kernel`):
  - `700`/`701`/`712` (`bcm_sf2` GPHY & MTU/jumbo) -> `netdev`
  - `703`/`704`/`706`/`711` (BCM63138 PMB, `pcie-brcmstb`, `phy-brcm-usb`, `bcm63xx_pmb`) -> Broadcom/BCM maintainers
  - `713` (`bcmbca_nand` safe PIO & buffer alignment) -> `linux-mtd`
  - `702` + `bcm63138_conduit.c` / `bcm63138_flow_offload.c` / `bcm63138_rdp/` -> requires clean-room/upstream review strategy (OpenWrt target-only initially).
