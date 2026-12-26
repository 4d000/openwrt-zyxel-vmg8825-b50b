# Complete Installation, Backup & Recovery Guide

This guide covers **every type of Zyxel VMG8825-B50B & VMG8828-B50B user** — whether you only have the standard ISP Web GUI, already have root/supervisor SSH access, or have a 3.3V USB-UART serial cable.

> **Disclaimer — Proceed at Your Own Risk:** Flashing custom firmware is done entirely at your own risk and may void your warranty. While the VMG8825-B50B / VMG8828-B50B dual-bank NAND layout provides a strong safety net, **the authors and contributors are not responsible** for bricked devices, lost factory partitions (`mtd0`), ISP service issues, or any other damage. Read the [Backup Procedure](#3-best-practice-backup-procedure-do-not-skip) carefully and never power off the router while flashing.

---

## 1. Choose Your Installation Path

| Your Current Situation | Recommended Path | Serial Cable Needed? |
| :--- | :--- | :---: |
| **Standard stock router** (WindTre Home&Life HUB `ABLZ` or Generic Zyxel `ABNY`, Web GUI only, **NO SSH/root**) | **[Path A: Zero-Serial Web GUI Install](#path-a-zero-serial-web-gui-install-recommended)** | No |
| **Stock router with root / supervisor SSH access already enabled** | **[Path B: Root / Supervisor SSH Prep + Dual-Bank Install](#path-b-users-who-already-have-root--supervisor-ssh-on-stock-oem)** | No |
| **Bricked / Bootloop / Developer testing `initramfs`** | **[Path C: Serial UART / Zyxel CFE Recovery](#path-c-serial-uart--zyxel-cfe-install-or-recovery)** | Yes (3.3V) |
| **Already running OpenWrt on this router** | **[Upgrading OpenWrt](#6-upgrading-openwrt-cferam-preserved-automatically)** | No |
| **Want to revert to stock Zyxel OEM firmware** | **[Return to Stock Zyxel OEM (2-Click)](#7-returning-to-stock-zyxel-oem-firmware-2-click-zero-serial)** | No |

> **Hardware Check — `VMG8825-B50B` & `VMG8828-B50B` Only:** This port targets the Broadcom **BCM63138** (dual-core ARM Cortex-A9) **`VMG8825-B50B`** (`4543` / `454A`) and sibling **`VMG8828-B50B`** (`4556` / `ABRF`). Always download the matching image for your exact model (`zyxel_vmg8825-b50b` vs `zyxel_vmg8828-b50b` — `vmg8825_factory_builder.py` and `platform.sh` reject mismatched combinations).
> - **`S18` / `S19` / `S20` Serial Prefix Note:** The `S19...` serial prefix simply means manufactured in **2019** — while most `S18`/`S19` WindTre Home&Life HUB units are `VMG8825-B50B` and most `S20` units are `VMG8828-B50B`, early late-2019 `VMG8828-B50B` units also carry `S19` serials. Never identify the model by `S19` vs `S20` alone: always verify `Model:` on the bottom label, the stock Web GUI Firmware ID (`ABLZ`/`ABNY` vs `ABRF`), or `mtd0` via `--inspect` / `vmg8825_mrd_info.py` (`4543`/`454A` vs `4556`). All `S19` and `S20` `VMG8828-B50B` units share the same single board design in Zyxel's GPL source (`g_zyxel_vmg8828_b50b`).
> - **Do NOT flash** onto **`VMG8825-T50K` / `VMG8825-T50`** (MediaTek/EcoNet `EN7516` MIPS, e.g. Tiscali `V5.50`), **`VMG8823-B50B`** (`S17`), or untested **`VMG8825-B50A`** units.

> **Dual-Bank Safety Net:** Both `VMG8825-B50B` and `VMG8828-B50B` have **two 188 MiB firmware banks** (`firmware` and `firmware_backup`). When you install OpenWrt from stock Zyxel firmware, Zyxel flashes OpenWrt into the **inactive** bank and leaves your original stock Zyxel firmware completely intact in the other bank!

> **Using `V5.17` Stock or Modded Firmware?** Always install OpenWrt release **`v2026.11-r6` or newer**. Earlier builds (`<= v2026.11-r5`) fail to reset `CPU1` when newer `cferam` leaves it powered on, resulting in single-core boot (`CPU0` only). `v2026.11-r6+` resets `CPU1` cleanly across `V5.13`, `V5.16`, and `V5.17` bootloaders.

---

## 2. How to Legally Obtain Required Proprietary Files

To keep this project **100% legal**, we never distribute Broadcom's proprietary `cferam` bootloader or Zyxel OEM Wi-Fi blobs. Depending on your situation, here is how you legally obtain what you need:

### What do you actually need?
1. **`cferam.XXX` (~529–652 KB) — Required ONCE for first-time installation:**
   - Needed to assemble your first-time `.ras.bin` installer (after OpenWrt is on NAND, `sysupgrade` preserves your router's own `cferam.XXX` automatically forever). Do **not** mix `cferam` between `VMG8825-B50B` and `VMG8828-B50B`.
   - **If you have root/supervisor SSH on stock OEM (Path B):** You do **NOT** even need to download an OEM `.bin` — our backup script (`scripts/vmg8825_ssh_backup_and_install.sh`) extracts `cferam` directly from your own router!
   - **If you only have Web GUI access (Path A):** Download **any** official Zyxel OEM `.bin` firmware for your exact model — for `VMG8825-B50B`, any `ABLZ` or `ABNY` build (`V5.13` or `V5.17`); for `VMG8828-B50B`, any `ABRF` build (`V5.13`, `V5.16`, or `V5.17`, ~531 KB `cferam`) — and pass it to `--oem` in `vmg8825_factory_builder.py`.
2. **OEM Wi-Fi firmware blobs — Required for 2.4 GHz on VMG8825 & best performance:**
   - **`VMG8825-B50B`:** **5 GHz (`BCM43664`)** works out of the box via official `linux-firmware` (`~427–515 Mbps`). **2.4 GHz (`BCM43602a3`)** and the **+8 dB / up to ~600 Mbps 5 GHz boost** require legally extracting the March 2020 `V5.13` blobs from your router's untouched `firmware_backup` bank (if your unit came with `V5.13`) OR from an official Zyxel `V5.13` OEM `.bin` (see [Step A4](#step-a4--enable-both-wi-fi-radios-required-for-24-ghz-on-vmg8825--best-performance)). *Note:* VMG8825 `V5.17` blobs (`10.10.131.*` / `7.97.*`, `-noclminc`) lack embedded CLM data and are skipped automatically; you can safely mix `cferam` from `V5.17` with Wi-Fi blobs from a `V5.13` `.bin` (`V5.13(ABNY.2)C0` or `V5.13(ABLZ.1)b10`).
   - **`VMG8828-B50B`:** Uses **dual `BCM43664`** radios (no `BCM43602`), so both bands work with `linux-firmware` out of the box. Unlike VMG8825 `V5.17`, **all** VMG8828 `ABRF` firmwares (`V5.13`, `V5.16`, and `V5.17`) stayed on Broadcom SDK `4.16L.05` and ship CLM-enabled `10.10.122.26` `4366c0` blobs, so `vmg8825-extract-wifi-fw` works directly from your `firmware_backup` bank. Also generate the board calibration file for full 2.4 GHz RF performance (see [VMG8828-B50B: the board calibration file](#vmg8828-b50b-the-board-calibration-file)).

### Where to legally find official Zyxel `VMG8825-B50B` / `VMG8828-B50B` OEM firmware `.bin` files:
1. **Official Zyxel Support / Download Library:** Search for `VMG8825-B50B` on [zyxel.com/support](https://www.zyxel.com) (generic unbranded `ABNY` releases such as `V5.13(ABNY.2)C0`–`V5.13(ABNY.4)C0` or `V5.17(ABNY.5)C0`–`V5.17(ABNY.7)C0`; `V5.17(ABNY.7)C0` is the final release for `VMG8825-B50B` — there is no `V5.18`, and `V5.50` belongs to the incompatible EcoNet `VMG8825-T50`/`T50K`).
2. **Your ISP Support Portal:** WindTre Italy distributes `ABLZ` releases (`V5.13(ABLZ.1)b8` / `b10`, `V5.17(ABLZ.x)`) for the **VMG8825-B50B** Home&Life HUB, and `ABRF` releases (`V5.13(ABRF.0)b4` / `b5`, `V5.16(ABRF.0)b4`, `V5.17(ABRF.0)b4`) for the **VMG8828-B50B** (no official generic `ABNY` firmware exists for VMG8828-B50B — even community `nobrand` builds keep `ABRF` / `4556`); wholesale FTTH ISPs such as B4RN (UK) also deploy unbranded `VMG8825-B50B` units.
3. **Public Hardware Communities Archiving Official & Debranded Zyxel Releases:**
   - **HWUpgrade Forum (`[Thread ufficiale] Zyxel VMG8825-B50B - Firmware modding`, `forum.hwupgrade.it`, `t=2871045`)**: archives official WindTre `ABLZ` / Zyxel `ABNY` `.bin` releases, checksums, and community debranding builds (`nontiseguo`, `Takuya`, `desigabri`, `andreacos92`).
   - **GitHub community documentation repos:** `a13ssandr0/vgm8825` and `avwarez/vmg8825_b50b` document WindTre debranding, `zycli` commands, and OEM SDK header layouts.
4. **Always verify any downloaded `.bin` before using it:**
   ```bash
   python3 scripts/vmg8825_factory_builder.py --inspect /path/to/oem_firmware.bin
   ```
   Confirm the output reports:
   - `format: zyxel-ras`
   - `chip: 63138`
   - `product: VMG8825-B50B` (with `model_id` `4543` or `454A`) or `product: VMG8828-B50B` (with `model_id` `4556`)
   - `crc_ok: True` and `hdr_sum_ok: True`
   - A `cferam.XXX` entry under `bootfs files:` (plus matching `cferam_board`)

---

### VMG8828-B50B: the board (calibration) file

The BCM43664 radios report `Neither SPROM nor OTP has valid image`, so the host must supply
their 590-word SROM. Stock firmware patches it per radio (5 GHz `0x43c5`, 2.4 GHz `0x43c4`,
differing in ~397/590 words). Without it the radios work but run uncalibrated — measured about
**10 dB weaker on 2.4 GHz** on this hardware.

That data derives from Zyxel firmware and carries per-unit MACs, so it is **not** shipped in
this repository or in releases. Generate it directly from your own VMG8828-B50B OEM `.bin` in
one zero-dependency command with [`scripts/vmg8828_calibration.py`](../scripts/vmg8828_calibration.py)
([README](../scripts/vmg8828-calibration-README.md)):

```sh
python3 scripts/vmg8828_calibration.py \
    --oem /path/to/vmg8828_oem_abrf.bin \
    -o brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt
```

*(You can also pass pre-extracted `--ko dhd.ko --map bcm43664_map.bin --kernel stockkernel.bin`.)*

Install the result as `/lib/firmware/brcm/brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt` (and add
that path to `/etc/sysupgrade.conf` so it survives upgrades), then re-probe the radios or reboot.
Leave `--mac-5g`/`--mac-2g` out so MACs keep coming from `cferom`.

## 3. Best-Practice Backup Procedure (Do Not Skip!)

Your router's NAND contains unique per-device factory data in **`mtd0` (`cferom`)** (base MAC address, serial number, hardware Model ID, default Wi-Fi/admin credentials) and Zyxel runtime data in `romfile`, `data`, `rom-d`, and `wwan`.

### Best procedure by user type:

| User Type | When to Back Up | Command |
| :--- | :--- | :--- |
| **Have root/supervisor SSH on stock OEM (Path B)** | **BEFORE** flashing OpenWrt | `./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup --full` |
| **Standard Web GUI only (Path A, no SSH)** | 1) Export Zyxel config backup via Web GUI **before** flashing.<br>2) Run full NAND backup via OpenWrt SSH **immediately after** first OpenWrt boot! | `./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup --full` |

> **Why post-boot backup works safely for Path A users:** Installing OpenWrt via the Zyxel Web GUI **never touches** `mtd0` (`cferom`), `romfile`, `data`, `rom-d`, `wwan`, OR your original OEM bank (`firmware_backup`). So backing up immediately after booting OpenWrt captures 100% of your factory partitions AND your untouched original stock OEM firmware!

> **Privacy Warning:** Store your `vmg8825_backup/` directory somewhere safe and **never upload `mtd0_cferom.bin` or `mtd5_data.bin` publicly** — they contain your router's unique MAC addresses, serial number, and credentials.

---

## Path A: Zero-Serial Web GUI Install (Recommended)

This works on completely stock routers with **no SSH, no supervisor password, and no serial cable**.

### Step A1 — Identify Your Running Firmware Variant (`ABLZ`, `ABNY`, or Forum Mod)
Log into your stock Zyxel Web GUI (usually `http://192.168.1.1`) and check the **Firmware Version** shown on the home/status page:

| Currently Running Firmware | Typical Versions Seen | Expected `Model ID` / `FwID` | Builder Flag to Use (`vmg8825_factory_builder.py`) |
| :--- | :--- | :--- | :--- |
| **VMG8825-B50B WindTre Home&Life HUB (Stock ISP)** | `V5.13(ABLZ.1)b8`, `V5.13(ABLZ.1)b10`, `V5.17(ABLZ.x)` | `4543` / `ABLZ` | **`--brand wind3`** *(or `--brand auto` with an `ABLZ` `.bin`; passes `ABLZ.1_b10` anti-downgrade)* |
| **VMG8825-B50B Generic Unbranded Retail / ISP (`B4RN`, EU)** | `V5.13(ABNY.2)C0`–`ABNY.4`, `V5.17(ABNY.5)C0`–`ABNY.7` | `454A` / `ABNY` | **`--brand generic`** *(or `--brand auto` with a stock `ABNY` `.bin`)* |
| **VMG8828-B50B WindTre / Community `nobrand` (`ABRF`)** | `V5.13(ABRF.0)b4` / `b5` (`NonTiSeguo`), `V5.16(ABRF.0)b4`, `V5.17(ABRF.0)b4` | `4556` / `ABRF` | **`--brand auto`** with a VMG8828 `.bin` or **`--brand vmg8828`** *(all VMG8828 builds — even `nobrand` — use `4556` / `ABRF`; do **not** use `--brand generic`)* |
| **VMG8825-B50B Forum Debrand / Cross-Brand Mods on WindTre Hardware**<br>*(`Takuya`, `nontiseguo`, `desigabri`)* | e.g. `5.13(ABNY.0)C0` / `5.17(ABNY.7)C0` (`nontiseguo` / `Takuya`) or `ABLZ2`/`ABLZ4` / `CHROOT_mod-W02` / `mod-downgrade` (`desigabri`) | Often **mixed!** e.g. `4543` + `ABNY` *(hardware stayed `4543`, header spoofed for GUI)* | Run **`zycli fwidcheck off` + `zycli modelcheck off`** via Zyxel Telnet/SSH *(any `--brand` works; see below)*, **OR** `--brand auto` with `--oem <that_mod.bin>`, **OR** `--fw-version "V5.17(ABNY.9)C0" --model-id 4543` *(Option 4)* |
| **Other Regional / Custom ISP Build** | Custom operator string | Check with `--inspect` | **`zycli fwidcheck off` + `zycli modelcheck off`** over Telnet/SSH, **OR** `--brand auto` with your ISP `.bin`, **OR** `--fw-version "..." --model-id XXXX` |

> **Easier CLI Shortcut on Mixed-ID / Cross-Brand / Version-Locked Routers (If You Have Telnet or SSH):**
> Most forum mods (`Takuya`, `nontiseguo`, `desigabri`) and unlocked stock units already have Telnet or SSH enabled. Instead of matching headers (`--fw-version` / `--model-id` or keeping the original mod `.bin`), you can tell Zyxel to ignore both the **Firmware ID / version check** (including `ABLZ.1_b10` anti-downgrade) and the **Model ID check** (`4543` vs `454A`) right before flashing via the Web GUI:
> 1. Log into your router over Telnet or SSH (`admin` at the `ZySH>` prompt, or `supervisor`/`root`), and run:
>    ```text
>    zycli fwidcheck off
>    zycli modelcheck off
>    ```
>    *(Optional: verify with `zycli fwidcheck show` and `zycli modelcheck show`; from a `root`/`supervisor` shell you can also run `./scripts/vmg8825_ssh_backup_and_install.sh unlock-gui root@192.168.1.1`.)*
> 2. **Do NOT reboot** the router — Zyxel keeps both flags in RAM only (`#Not support save to flash#`), so rebooting immediately turns them back `on`.
> 3. Immediately upload **any** `VMG8825-B50B` `.ras.bin` (whether built with `--brand wind3` or `--brand generic` from any official `.bin`) in **Maintenance → Firmware Upgrade** — Zyxel still verifies the `vZyToken` checksum and JFFS2/UBI image integrity before writing.

> **Why Forum Mods (`Takuya`, `nontiseguo`, `desigabri`) Need Special Care Without Telnet/SSH:**
> - On a WindTre unit debranded via **`nontiseguo` `V5.17`** or **`Takuya` `5.17(ABNY.7)`**, the Web GUI displays `ABNY` while the hardware's factory MRD Model ID in `mtd0` is still WindTre's **`4543`**.
>   - Unless you ran `zycli fwidcheck off` + `zycli modelcheck off`, passing `--brand wind3` (`ABLZ` + `4543`) fails the firmware ID check (`ABLZ != ABNY`), and passing `--brand generic` (`ABNY` + `454A`) — or `--brand auto` with an official `ABNY` `.bin` like `V513ABNY2C0.bin` (`454A`) — fails the hardware model check (`454A != 4543`).
>   - Without Telnet/SSH, passing **`--oem <that_mod.bin>` with `--brand auto` (omit `--brand`)** copies its exact `fw_version` and `model_id` automatically. If you no longer have the mod `.bin` on disk, pass any official `VMG8825-B50B` `.bin` to `--oem` together with **`--fw-version "V5.17(ABNY.9)C0" --model-id 4543`**.
> - On **`desigabri` `ABLZ2`/`ABLZ4`/`CHROOT_mod-W02`/`ABLZ4C0_mod-downgrade`** builds (`model_id = 4543`, custom `ABLZ*` version strings, standard MTD partitions), both `--brand auto` (with the mod `.bin`) and `--brand wind3` (with any `.bin`) are accepted cleanly even without `zycli`.
> - *(Note: If the router rejects a Web GUI upload with `Invalid image` / `Caricamento immagine non riuscito`, it safely aborts and never bricks the router. Also note that if you flashed a community mod without factory resetting first, your Web GUI / Telnet / SSH credentials remain your previous WindTre credentials stored in `data`, not `admin`/`1234`.)*

### Step A2 — Download OpenWrt & Assemble Your `.ras.bin`
Download your exact board's image (`openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin` **or** `openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin`) and `vmg8825_factory_builder.py` from **[Releases](https://github.com/4d000/openwrt-zyxel-vmg8825-b50b/releases)** (always use **`v2026.11-r6` or newer** for VMG8825-B50B, or **`v2026.11-r11` or newer** for VMG8828-B50B, and verify `sha256sums`!).

Run the pure-Python builder on Windows, macOS, or Linux (Python 3.8+, zero extra packages needed):

**Option 1 — Auto-Match From Your Current Firmware `.bin` (Safest for `Takuya` / `nontiseguo` / `desigabri` Mods & Matching OEM `.bin`):**
```bash
python3 vmg8825_factory_builder.py \
  --oem /path/to/your_current_fw.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
  -o openwrt-vmg8825-b50b-factory.ras.bin
```

**Option 2 — Force WindTre Home&Life HUB Header (`ABLZ` / `4543`) From Any Official `.bin`:**
```bash
python3 vmg8825_factory_builder.py \
  --oem /path/to/official_zyxel_vmg8825.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
  --brand wind3 \
  -o openwrt-vmg8825-b50b-wind3.ras.bin
```

**Option 3 — Force Generic Unbranded Zyxel Header (`ABNY` / `454A`) From Any Official `.bin`:**
```bash
python3 vmg8825_factory_builder.py \
  --oem /path/to/official_zyxel_vmg8825.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
  --brand generic \
  -o openwrt-vmg8825-b50b-generic.ras.bin
```

**Option 4 — `ABNY`-on-WindTre Mod (`nontiseguo` / `Takuya`) Without Telnet/SSH or the Original Mod `.bin`:**
If your WindTre (`4543`) router runs an `ABNY` mod, you don't want to use the `zycli fwidcheck off` / `zycli modelcheck off` CLI shortcut above, and you only have an official Zyxel `.bin` (such as `V513ABNY2C0.bin`, which carries `454A`), override both header fields explicitly instead of using `--brand auto`:
```bash
python3 vmg8825_factory_builder.py \
  --oem /path/to/V513ABNY2C0.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
  --fw-version "V5.17(ABNY.9)C0" \
  --model-id 4543 \
  -o openwrt-vmg8825-b50b-mod-4543.ras.bin
```

**Option 5 — Zyxel `VMG8828-B50B` (`ABRF` / `4556`):**
Use your VMG8828-B50B OEM `.bin` (any `V5.13`, `V5.16`, or `V5.17` `ABRF` image) with `openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin` (`--brand auto` copies `VMG8828-B50B` / `ABRF` / `4556`, or pass `--brand vmg8828` to set `V5.17(ABRF.0)b9` / `4556`):
```bash
python3 vmg8825_factory_builder.py \
  --oem /path/to/vmg8828_oem_abrf.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin \
  --brand vmg8828 \
  -o openwrt-vmg8828-b50b-factory.ras.bin
```

### Step A3 — Flash via Zyxel Web GUI
1. Connect your PC directly to **LAN1–LAN4** via Ethernet cable (avoid flashing over Wi-Fi).
2. Optional: Export your current Zyxel settings (*Maintenance → Backup/Restore*).
3. Open **Maintenance → Firmware Upgrade** in the Zyxel Web GUI.
4. Select `openwrt-vmg8825-b50b-*.ras.bin` and click **Upload**.
5. **Do not power off the router.** The upload, NAND write, and reboot take **2 to 3 minutes**.
6. Wait until your PC receives a DHCP lease in `192.168.1.x` and open **`https://192.168.1.1`** (accept the self-signed LuCI HTTPS certificate).
7. Log in as `root` (blank password initially) and immediately set a strong root password under **System → Administration**.

### Step A4 — Enable Both Wi-Fi Radios (Required for 2.4 GHz on VMG8825 & Best Performance)
- **Out of the box:**
  - **`VMG8825-B50B`:** **5 GHz (`BCM43664`)** works immediately via official `linux-firmware` (`~427–515 Mbps`), while **2.4 GHz (`BCM43602a3`)** does not initialize with `linux-firmware` (upstream only ships `43602a1`, not `43602a3`).
  - **`VMG8828-B50B`:** Both radios are **`BCM43664`**, so both bands initialize with `linux-firmware`. Running `vmg8825-extract-wifi-fw` installs your router's OEM `4366c0` (`10.10.122.26`) blob even when `firmware_backup` holds VMG8828 `V5.17(ABRF.0)b4`, and you should also generate the SROM board calibration file (`brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt`, see [VMG8828-B50B: the board calibration file](#vmg8828-b50b-the-board-calibration-file)) for full 2.4 GHz signal strength.
- **1-Command Fix (Legal Local Extraction — Persists Across Upgrades):**
  If your router's untouched backup bank holds Zyxel `V5.13` (on VMG8825) or any VMG8828 `ABRF` (`V5.13`/`V5.16`/`V5.17`) OEM firmware, run this once via SSH:
  ```bash
  ssh root@192.168.1.1 "vmg8825-extract-wifi-fw && reboot"
  ```
  This legally copies your router's own OEM blobs (`4366c0` + `43602a3` on VMG8825; `4366c0` only on VMG8828) onto `/overlay` **and** registers them in `/etc/sysupgrade.conf` so they survive every future OpenWrt upgrade automatically.
- **If your backup bank has Zyxel `V5.17`** (note: even if your unit shipped with `V5.13` and you only flashed `V5.17` / `nontiseguo` / `Takuya` **once**, Zyxel wrote `V5.17` to the second bank and then OpenWrt overwrote your `V5.13` bank — so `firmware_backup` now holds `V5.17`, and `vmg8825-extract-wifi-fw` skips its `-noclminc` blobs automatically), extract them on your PC from any official Zyxel `V5.13` `.bin` (such as `V513ABNY2C0.bin` or `V5.13(ABLZ.1)b10`) instead:
  ```bash
  python3 vmg8825_factory_builder.py --oem V513ABNY2C0.bin --extract-wifi-fw ./wifi_fw
  scp -O ./wifi_fw/brcmfmac*.bin root@192.168.1.1:/lib/firmware/brcm/
  ssh root@192.168.1.1 '
    echo "/lib/firmware/brcm/brcmfmac4366c-pcie.bin" >> /etc/sysupgrade.conf
    echo "/lib/firmware/brcm/brcmfmac43602-pcie.bin" >> /etc/sysupgrade.conf
    reboot
  '
  ```
  *(Note: Use `scp -O` for legacy SCP protocol since OpenWrt Dropbear does not include `sftp-server` by default; if you prefer SFTP/WinSCP, run `apk add openssh-sftp-server` on the router first.)*
- After reboot, open **Network → Wireless** in LuCI: both **`radio0` (5 GHz)** and **`radio1` (2.4 GHz)** will appear. Set your country code, choose **WPA2-PSK (CCMP)**, and click **Enable**.

### Step A5 — Back Up Your Factory NAND Partitions
1. **Run your full NAND backup right away** from your PC (captures `mtd0_cferom.bin` + your untouched stock OEM bank):
   ```bash
   ./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup --full
   ```
2. **Installing Packages & Kernel Modules:** Releases `v2026.11-r5` and newer come with this repository's signed GitHub Pages `kmod-*` + toolchain feed pre-configured out of the box, so `apk update` and LuCI **Package Manager** work immediately — see [docs/PACKAGES_AND_UPDATES.md](PACKAGES_AND_UPDATES.md).

---

## Path B: Users Who Already Have Root / Supervisor SSH on Stock OEM

If you **already** have root or supervisor SSH access on your stock Zyxel firmware, you get three advantages:
1. Full pre-flash NAND backup **before** modifying anything.
2. Direct extraction of your router's own `cferam.XXX` — **no external OEM `.bin` download required**.
3. Optional `zycli` check bypass if you have a non-standard ISP branding.

### Step B1 — Full Pre-Flash NAND Backup & `cferam` Extraction
```bash
./scripts/vmg8825_ssh_backup_and_install.sh backup root@192.168.1.1 ./vmg8825_backup --full
```
*(Use `root@192.168.1.1` or another account that provides a `/bin/sh` shell; standard `admin` / stock `supervisor` accounts that land in `ZySH>` can run `zycli` interactively below, whereas raw `/dev/mtd*` backup requires a `/bin/sh` root shell.)*

This creates `./vmg8825_backup/` containing all factory partitions (`mtd0_cferom.bin`, `data`, `romfile`, `rom-d`, `wwan`, full compressed firmware banks, `SHA256SUMS`) and `cferam_router.bin`.

### Step B2 — Assemble Your `.ras.bin` Using Your Own Extracted `cferam`
```bash
# For VMG8825-B50B (WindTre ABLZ / 4543; use --brand generic for genuine ABNY / 454A):
python3 scripts/vmg8825_factory_builder.py \
  --cferam ./vmg8825_backup/cferam_router.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin \
  --brand wind3 \
  -o openwrt-vmg8825-b50b-factory.ras.bin

# Or for VMG8828-B50B (WindTre ABRF / 4556):
python3 scripts/vmg8825_factory_builder.py \
  --cferam ./vmg8825_backup/cferam_router.bin \
  --openwrt openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin \
  --brand vmg8828 \
  -o openwrt-vmg8828-b50b-factory.ras.bin
```
*(For cross-branded `ABNY`-on-WindTre mods on VMG8825-B50B, pass `--fw-version "V5.17(ABNY.9)C0" --model-id 4543` if you don't run Step B3, or run Step B3 first so any header for that model is accepted!)*

### Step B3 — (Recommended on Modded / Custom ISP Units) Ignore GUI FWID/Version/Model Checks
If your router runs a forum mod (`Takuya`, `nontiseguo`, `desigabri`), an older/newer firmware version check you want to bypass, or a non-standard ISP Firmware/Model ID:
- **Via interactive Telnet / SSH** (`admin` at the `ZySH>` prompt, or `supervisor`/`root`):
  ```text
  zycli fwidcheck off
  zycli modelcheck off
  ```
- **Or one-liner from your PC** (when connecting to a `root` or `supervisor` `/bin/sh` account):
  ```bash
  ./scripts/vmg8825_ssh_backup_and_install.sh unlock-gui root@192.168.1.1
  ```
> **Do not reboot before flashing:** Both `zycli` flags are runtime-only (`#Not support save to flash#`) in `zcmd` RAM and reset on reboot. Proceed straight to Step B4 — Zyxel still validates image integrity (`vZyToken` CRC32 and JFFS2/UBI format), while accepting either `--brand wind3` (`ABLZ`/`4543`) or `--brand generic` (`ABNY`/`454A`).

### Step B4 — Upload via Zyxel Web GUI
Upload `openwrt-vmg8825-b50b-factory.ras.bin` in the Zyxel Web GUI (**Maintenance → Firmware Upgrade**). Because Zyxel writes it to the inactive NAND bank, your original stock firmware remains untouched in the second bank!

---

## Path C: Serial UART / Zyxel CFE Install or Recovery

Use this method when you don't have Web GUI access, want to recover from a bad flash, or want to test `initramfs.bin` in RAM.

| Option | What It Does | Modifies NAND Flash? | CFE Unlock Needed? |
| :--- | :--- | :---: | :---: |
| **[Option C1 (`ATUR`)](#option-c1--permanently-flash-rasbin-or-oem-bin-to-nand-via-tftp-atur)** | Downloads `.ras.bin` / OEM `.bin` via TFTP, flashes NAND, and auto-reboots into persistent OS | **Yes (permanently flashes NAND)** | **No** |
| **[Option C2 (`ATSE`/`ATEN` + `ATIP` + `ATGO`)](#option-c2--boot-initramfsbin-in-ram-only-does-not-flash-nand)** | Unlocks CFE debug mode and TFTP-boots `vmlinux.elf` (`initramfs`) directly into RAM | **No** *(RAM only, unless you run `sysupgrade` afterward)* | **Yes (`ATSE` + `ATEN`)** |

### UART Hardware Connection
- **Voltage:** **3.3V TTL ONLY** (never connect 5V or RS-232 — it will damage the SoC!).
- **Settings:** `115200` baud, `8N1`, no hardware/software flow control.
- Connect **GND**, **TX**, and **RX** to the 4-pin UART header on the mainboard (leave **VCC** disconnected!).
- Plug a PC Ethernet cable into **LAN1–LAN4** (`192.168.1.33/24` or `192.168.1.100/24`), make sure no firewall blocks TFTP (UDP port `69`), power on the router, and press **Enter/Space** rapidly in the serial console to stop at `CFE>` (`Hit any key to stop autoboot`).

### Option C1 — Permanently Flash `.ras.bin` or OEM `.bin` to NAND via TFTP (`ATUR`)
This is the **fastest recovery/install method** over serial — it works on **stock locked CFE** (no `ATSE`/`ATEN` unlock needed) and **permanently writes the firmware to NAND flash** (offset `0x00020000`), then automatically reboots into persistent OpenWrt (or stock Zyxel).

1. Serve `openwrt-vmg8825-b50b-factory.ras.bin` (assembled with `vmg8825_factory_builder.py`, **or** an official Zyxel OEM `.bin`) from your TFTP server on your PC (e.g. `192.168.1.33` or `192.168.1.100`).
2. At the `CFE>` prompt, run:
   ```text
   CFE> ATUR 192.168.1.33:openwrt-vmg8825-b50b-factory.ras.bin
   ```
3. CFE will download the 16 MB image over TFTP, check Model ID (`Correct model ID!!!`), **flash NAND**, print `Succeed to flash the rootFS. OK`, and **automatically reboot** (`Resetting board in 0 seconds...`) into persistent OpenWrt! *(Wait ~40–60s on first boot for UBIFS `rootfs_data` formatting and network bring-up, then open `https://192.168.1.1` / `ssh root@192.168.1.1`.)*
> **Note:** `ATUR` validates the Zyxel `vZyToken` header and **rejects** raw `initramfs.bin` or `squashfs.bin` with `Illegal Zyxel image header of whole flash image!`. Always pass a `.ras.bin` (built with `vmg8825_factory_builder.py`) or an official Zyxel OEM `.bin` to `ATUR`.

### Option C2 — Boot `initramfs.bin` in RAM Only (Does Not Flash NAND)
Stock Zyxel CFE locks out host TFTP RAM boot (`ATIP` / `ATGO`) by default. Booting `initramfs.bin` into RAM **does not touch or flash NAND** — it is ideal for testing builds, inspecting `/dev/mtd*`, or running `ubiformat`/`sysupgrade` manually from Linux.

1. **Wrap `initramfs.bin` into a CFE-bootable ARM ELF (`0x04000000`):**
   Zyxel CFE's `ATGO` TFTP loader requires a 32-bit little-endian ARM ELF (load & entry address `0x04000000`), not raw `initramfs.bin`. Wrap it with zero extra tools using:
   ```bash
   python3 scripts/vmg8825_factory_builder.py \
     --make-tftp-elf openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-initramfs.bin \
     -o vmlinux.elf
   ```
   Copy `vmlinux.elf` into your TFTP server root (e.g. `/srv/tftp/vmlinux.elf` on `192.168.1.33/24`).

2. **Unlock CFE Debug Mode (`ATSH` + `ATSE` + `ATEN`):**
   On `CFE 1.0.38-118.8` (Multiboot `1.3`), read your router's **First MAC Address** (`ATSH`) and per-boot **36-hex-char seed** using `ATSE VMG8825_B50B` (or **`ATSE VMG8828_B50B`** on VMG8828-B50B):
   ```text
   CFE> ATSH
   ...
   First MAC Address      : <12_HEX_MAC>
   ...
   CFE> ATSE VMG8825_B50B    # or ATSE VMG8828_B50B on VMG8828-B50B
   <36_HEX_SEED>
   OK
   ```
   Compute your per-boot `ATEN` unlock code locally on your PC with Python (replace `mac` and `seed` with your router's `ATSH` First MAC and `ATSE` output):
   ```bash
   python3 -c '
   mac  = "AABBCCDDEEFF"        # Replace with First MAC Address from ATSH (12 hex chars, no colons)
   seed = "<36_HEX_SEED>"       # Replace with 36-hex-char output from ATSE VMG8825_B50B (or VMG8828_B50B)
   ror32 = lambda v, n: ((v >> (n % 32)) | (v << (32 - (n % 32)))) & 0xffffffff
   sn    = "".join(seed[i * 3] for i in range(12))
   sum_f = sum(int("".join(seed[i*3 + o] for i in range(2)), 16) for o in (2, 8, 14))
   f36   = int("".join(seed[i * 3 + 20] for i in range(6)), 16)
   key   = ((f36 & 0xffffff) + [0x10f0a563, 0xbeafbeaf, 0x14387052][sum_f % 3]) & 0xffffffff
   v1, v2, v3 = (int(sn[k:k+4] + mac[k:k+4], 16) for k in (0, 4, 8))
   for _ in range((key >> (sum_f & 3)) & 0xff):
       v1, v2, v3 = ror32(v1, 1), ror32(v2, 2), ror32(v3, 3)
   print("ATEN 1", f"{v1 ^ key}{v2 ^ key}{v3 ^ key}")
   '
   ```
   Run the printed command at `CFE>` (note the **space** between `1` and `<key>`, and note that `ATSE` generates a fresh seed on every reboot):
   ```text
   CFE> ATEN 1 <calculated_key>
   OK
   ```
   *(Once unlocked, CFE enables `ATBT`, `ATIP`, `ATBP`, `ATWZ`, `ATLD`, `ATRF`, `ATER`, `ATWF`, and prints `web info: Waiting for connection on socket 0.`.)*

3. **Enable Block0 Write (`ATBT 1`), Configure TFTP Host Boot (`ATIP`), and Boot (`ATGO`):**
   `ATIP` fails with `Block0 is forbidden to write!` unless you run `ATBT 1` first. Press Enter (`\r`) once at prompts you want to keep unchanged:
   ```text
   CFE> ATBT 1
   current boot block flag is 1.
   OK
   CFE> ATIP
   Board IP address                  : 192.168.1.1:ffffff00
   Host IP address                   : 192.168.1.33
   Gateway IP address                :
   Run from flash/host/tftp (f/h/c)  : h
   Default host run file name        : vmlinux.elf
   Default host flash file name      : bcm963xx_fs_kernel
   Boot delay (0-9 seconds)          : 0
   Boot image (0=latest, 1=previous) : 0
   ```
   *(Tip: You can verify your settings with `ATBL`, or switch `Boot image` from `0` to `1` to temporarily boot your untouched second NAND bank.)*

   Then run **`ATGO`** — CFE downloads `vmlinux.elf` over TFTP to `0x04000000` and boots OpenWrt `initramfs` **in RAM only** (`https://192.168.1.1`, `ssh root@192.168.1.1`).

4. **Important — Switch `ATIP` Back to Flash (`f`) When Done:**
   `ATIP` saves `Run from flash/host/tftp: h` into NVRAM, so future reboots will keep trying to TFTP-boot `vmlinux.elf` until you switch it back! When you finish testing `initramfs`, reboot (`reboot`), catch `CFE>`, run `ATSE VMG8825_B50B` (or `ATSE VMG8828_B50B`) → `ATEN 1 <key>` → `ATBT 1` → `ATIP`, and set `Run from flash/host/tftp (f/h/c)` back to **`f`** and `Default host run file name` back to `vmlinux`.

5. **Optional — Permanently Flash NAND from Running `initramfs` (or via C1 `ATUR`):**
   If you want to permanently install OpenWrt while booted in `initramfs` (after restoring `ATIP` to `f` or right before doing so), copy your assembled `.ras.bin` over with `scp -O` and run `sysupgrade`:
   ```bash
   scp -O openwrt-vmg8825-b50b-factory.ras.bin root@192.168.1.1:/tmp/fw.ras.bin
   ssh root@192.168.1.1 'sysupgrade -n /tmp/fw.ras.bin'
   ```
   *(Or skip `initramfs` completely and just use **[Option C1 (`ATUR`)](#option-c1--permanently-flash-rasbin-or-oem-bin-to-nand-via-tftp-atur)** to flash `.ras.bin` straight to NAND from CFE.)*

---

## 6. Upgrading OpenWrt (`cferam` Preserved Automatically!)

Once OpenWrt is installed on NAND, you **never** need `vmg8825_factory_builder.py` again for OpenWrt upgrades!

`platform.sh` automatically rescues your router's own `cferam.XXX` from `mtd:bootfs`, flashes the new public GPLv2 `squashfs.bin`, and writes `cferam.(max+1)` back cleanly while preserving `/etc/config`, SSH keys, and any paths listed in `/etc/sysupgrade.conf` (including extracted Wi-Fi blobs).

> **Important (Standard OpenWrt Behavior):** Like all OpenWrt `sysupgrade` operations, **extra packages installed via `apk` after flashing** (such as `luci-app-adguardhome`, `luci-app-samba4`, `htop`, etc.) are wiped when `/overlay` is refreshed and must be reinstalled after reboot. Non-UCI config folders outside `/etc/config/` (for example `/etc/adguardhome`) must be added to `/etc/sysupgrade.conf` if you want them preserved. When using `vmg8825-upgrade`, your extra package list is automatically saved to `/etc/vmg8825-user-packages.list` (and added to `/etc/sysupgrade.conf`) so you can reinstall everything after reboot with:
> ```sh
> apk update && xargs apk add < /etc/vmg8825-user-packages.list
> ```

### Method 1 — LuCI Web GUI (1-Click)
1. Download your board's image (`openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin` or `openwrt-bcm63xx_arm-generic-zyxel_vmg8828-b50b-squashfs.bin`) from **[Releases](https://github.com/4d000/openwrt-zyxel-vmg8825-b50b/releases)**.
2. Go to **System → Backup / Flash Firmware → Flash new firmware image**.
3. Upload the `.bin`, keep *"Keep settings and retain the current configuration"* checked, and click **Continue**.

### Method 2 — SSH One-Liner (Auto-Checks SHA-256 & Board Model)
```bash
# Check latest release without flashing:
vmg8825-upgrade --check

# Download, verify SHA-256, and upgrade (preserves config):
vmg8825-upgrade
```

---

## 7. Returning to Stock Zyxel OEM Firmware (2-Click Zero-Serial)

You can revert to **any** official Zyxel OEM firmware for your board directly from OpenWrt LuCI (`ABLZ` or `ABNY`, `V5.13` or `V5.17` on `VMG8825-B50B`; `ABRF`, `V5.13`/`V5.16`/`V5.17` on `VMG8828-B50B`) — no serial cable needed! (`platform.sh` verifies the `vZyToken` product string and blocks flashing a VMG8825 OEM image onto a VMG8828 or vice versa.)

1. Open LuCI: **System → Backup / Flash Firmware → Flash new firmware image**.
2. Select your official Zyxel OEM `.bin` file (e.g. `V513ABNY2C0.bin`, `V513ABLZ1b8.bin`, or a VMG8828 `ABRF` `.bin`).
3. Click **Upload** (OpenWrt automatically disables *"Keep settings"* for OEM images), then click **Continue**.
4. Wait ~2–3 minutes for reboot.

**What `platform.sh` automatically does under the hood for a clean stock boot:**
- Validates the 1024-byte Zyxel `vZyToken` trailer (`BCM63138` + matching `VMG8825-B50B` or `VMG8828-B50B` product string) and JFFS2 magic (`0x1985`).
- Detaches UBI, writes the raw unified JFFS2 OEM image to `mtd:firmware`, and atomically renames/bumps `cferam.XXX` higher than both banks before flashing (using `bcm4908img jffs2mv`, fixed in `v2026.11-r6` so flashing e.g. `V5.13(ABLZ.1)b10` or `V5.17` over an older `b8` backup bank won't fall back to the older bank).
- Leaves Zyxel's `data` partition (`mtd:data`) completely untouched — keeping all stock configuration (`zcfg_config.json*`, TR-069 / TR-098 / TR-181 files, `.kernel_nvram.setting`, `CA/`) intact so your Wi-Fi, passwords, and ISP settings return seamlessly. *(If switching across incompatible branches or downgrading `V5.17` → `V5.13` and you encounter stale config or prefer clean defaults, run a factory reset via the Zyxel Web GUI or rear Reset button after rebooting.)*

> **Cross-Brand Note (WindTre `4543` Units):** OpenWrt LuCI does not enforce Zyxel's `ModelId` check, so you can flash official unbranded `ABNY` firmware such as `V5.17(ABNY.7)C0` (`454A`) onto WindTre (`4543`) hardware cleanly from LuCI. However, `mtd0` (`cferom`) still stores `ModelId = 4543`, so **once back inside Zyxel OEM firmware**, Zyxel's own Web GUI will still reject subsequent `454A` (`ABNY`) uploads unless you run `zycli modelcheck off` via OEM SSH/console.

---

## 8. Troubleshooting

| Symptom | Cause & Fix |
| :--- | :--- |
| Zyxel Web GUI says **"Invalid image"** / **"Caricamento immagine non riuscito"** / **"Il file selezionato è un'immagine non valida"** | Mismatched `product`, `fw_version`, or `model_id` (note: `V5.17` is the final release for `VMG8825-B50B`; no `V5.18` exists, and `V5.50` is EcoNet `T50/T50K`). **Fastest fix if Telnet/SSH works** (`admin` `ZySH>` or `supervisor`/`root`): run `zycli fwidcheck off` and `zycli modelcheck off` (do **not** reboot — settings live only in RAM), then re-upload your `.ras.bin`. **Without CLI:** check [Step A1](#step-a1--identify-your-running-firmware-variant-ablz-abny-or-forum-mod) — VMG8825 WindTre needs `--brand wind3` (`ABLZ` / `4543`), VMG8825 generic needs `--brand generic` (`ABNY` / `454A`), VMG8825 `ABNY`-on-WindTre mods (`Takuya`, `nontiseguo`) need `--brand auto` with that exact mod `.bin` or `--fw-version "V5.17(ABNY.9)C0" --model-id 4543`, and **all VMG8828-B50B units** (including `nobrand`) need `--brand vmg8828` or `--brand auto` with a VMG8828 OEM `.bin` (`ABRF` / `4556`). |
| Only **1 CPU core** shows in `/proc/cpuinfo` after installing from Zyxel `V5.17` | You flashed an OpenWrt build older than `v2026.11-r6`, before the PMB `CPU1` reset fix (`PMB: CPU1 is already powered on`). Upgrade to **`v2026.11-r6` or newer** (`vmg8825-upgrade` or LuCI `sysupgrade`). |
| `vmg8825-extract-wifi-fw` skips blobs (`V5.17` `-noclminc` / `10.10.131.*`) | Normal if your router's backup bank holds `V5.17` — including units that flashed `V5.17` (`ABNY`, `ABLZ`, `nontiseguo`, `Takuya`) **once** over `V5.13` before installing OpenWrt (OpenWrt overwrote the older `V5.13` bank). Extract the March 2020 blobs on your PC from an official `V5.13` `.bin` (`V513ABNY2C0.bin` / `V5.13(ABLZ.1)b10`) via `--extract-wifi-fw` and `scp -O` them to `/lib/firmware/brcm/` — see [Step A4](#step-a4--enable-both-wi-fi-radios-required-for-24-ghz-on-vmg8825--best-performance). |
| Browser warns about certificate on `https://192.168.1.1` after flashing OpenWrt | Normal! OpenWrt generates a unique self-signed HTTPS certificate per router on first boot. Click *Advanced → Proceed*. |
| Wi-Fi SSIDs don't appear after first OpenWrt boot | Normal! OpenWrt disables Wi-Fi by default for security. Log into LuCI → **Network → Wireless**, set your country code, configure WPA2-PSK (CCMP), and click **Enable**. |
| `sysupgrade` from `initramfs` refuses public `squashfs.bin` | `platform.sh` automatically rescues `cferam.XXX` from NAND when flashing public `squashfs.bin` from `initramfs`; this only fails if NAND itself has no recoverable `cferam.XXX` in `bootfs`/`firmware`/`firmware_backup` (in which case build and flash a `.ras.bin` with `vmg8825_factory_builder.py`). |
| Can't reach `192.168.1.1` after return-to-stock | Release/renew your PC's DHCP lease (`ipconfig /renew` or reconnect Ethernet) and allow up to 3 minutes for Zyxel's first-boot initialization. |
