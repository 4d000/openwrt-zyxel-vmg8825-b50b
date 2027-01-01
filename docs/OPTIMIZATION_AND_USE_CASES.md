# Optimization, Tuning & Use Cases

With **512 MiB DDR3 RAM**, **142 MiB writable UBIFS NAND**, a **dual-core 1.0 GHz Cortex-A9 CPU**, a **4-core Runner hardware NAT engine**, **5× Gigabit DSA Ethernet ports**, **dual-band Wi-Fi** (AC2200 on `VMG8825-B50B`; AC2600 dual `BCM43664` on `VMG8828-B50B`), and **USB 3.0**, both Zyxel BCM63138 routers running OpenWrt go far beyond a basic ISP gateway.

---

## 1. Wi-Fi Tuning & Optional 2020 OEM Wi-Fi Firmware Boost

### Recommended Default Wi-Fi Settings
- **Country Code:** Always set your real regulatory country code (e.g. `IT`, `DE`, `US`) in **Network → Wireless → Advanced Settings**.
- **TX Power (`option txpower` trap):** Leave `option txpower` **unset** in `/etc/config/wireless` (or *driver default* in LuCI) for full CLM/PA-calibrated `auto` power (`31.00 dBm`), or set a numeric value (e.g. `option txpower '20'` for cleanest 256-QAM EVM at close-to-medium range). Do **not** write literal `option txpower 'auto'` in UCI — upstream OpenWrt's `/lib/netifd/wireless/mac80211.sh` appends `00` and passes `iw ... set txpower fixed auto00`, which fails on `wifi reload`.
- **5 GHz (BCM43664 4×4 AC — `radio0` on VMG8825, `radio1` on VMG8828 `0000:01:00.0`):**
  - Width: `80 MHz`, Channel: `36` (non-DFS) or `100` (DFS, higher TX power in EU/ETSI — requires CLM-enabled firmware).
  - Security: **WPA2-PSK (CCMP)** (`encryption='psk2'`) with `wpa_disable_eapol_key_retries='1'`.
  - *Note on WPA3 & 802.11w PMF:* Neither `BCM43664` nor `BCM43602` (`brcmfmac` OEM firmware) advertises `AES-CMAC` (`BIP`) / 802.11w PMF ciphers or WPA3-SAE in AP mode (even Zyxel stock `V5.17` lacks AP SAE). Do **not** enable `ieee80211w` or select WPA3-SAE in LuCI.
  - *Note on Multi-SSID (MBSS) & AP RX Echo:* Kernel patch `880-brcmfmac-fix-mbss-stop-start-ap.patch` fixes secondary MBSS AP `stop_ap` (using the per-BSS `bss` iovar instead of radio-wide `BRCMF_C_DOWN`) and re-enables secondary MBSS APs on primary `start_ap`, while `879-brcmfmac-drop-own-mac-ap-rx-echo.patch` drops AP own-MAC RX echo frames in `brcmf_netif_rx()` to silence `br-lan: received packet on phy0-ap0 with own address as source address` log spam. On encrypted multi-SSID setups, if a reload only touches the primary BSS, a full `wifi down radio0 && sleep 3 && wifi up radio0` is still recommended since firmware `WLC_DOWN` can clear secondary GTK keys.
- **2.4 GHz (`radio1` BCM43602 3×3 N on VMG8825 / `radio0` BCM43664 4×4 N on VMG8828 `0001:01:00.0`):**
  - Width: `20 MHz` (best compatibility in crowded neighborhoods) or `40 MHz` (up to ~195 Mbps).
  - Channel: `1`, `6`, or `11`.
  - *VMG8828-B50B calibration note:* Both BCM43664 radios on VMG8828 lack SPROM/OTP data; generate `/lib/firmware/brcm/brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt` with [`scripts/vmg8828_calibration.py`](../scripts/vmg8828_calibration.py) so 2.4 GHz runs at full calibrated TX power.

### Tested Wi-Fi Radio Firmware Matrix & Recommendation
Both radios use the mainline Linux 6.18 **`brcmfmac`** driver (with our `DHDHDR` TX cache-sync fast-path and inline RX optimizations). Because Broadcom FullMAC chips execute their Wi-Fi stack inside a radio firmware blob, the firmware version you load makes a big difference:

| Firmware Source | `4366c0` (`BCM43664/4`) | `43602a3` (`BCM43602/3`, VMG8825 only) | Embedded CLM | Verdict & Measured Performance |
| :--- | :--- | :--- | :---: | :--- |
| **VMG8825 `V5.13` (`ABLZ` / `ABNY`) — Recommended** | `10.10.122.26` (`Mar 11 2020`, `FWID 01-e44e82f8`) | `7.76.6` (`Mar 4 2020`, `FWID 01-96c2ecb7`) | **Yes** | **Best choice:** Newest CLM-enabled build (`Mar 2020`), `DHDHDR` on both radios. VMG8825 5 GHz: `~446–551 Mbps` 1× DL, `~536–579 Mbps` 4× DL, **`560–625 Mbps`** UL; 2.4 GHz: **`109–116 Mbps`** (20 MHz) / **`152–195 Mbps`** (40 MHz). |
| **Upstream `linux-firmware`** *(Built-in legal default)* | `10.28.2` (`Nov 5 2018`) | `7.35.177` (`43602a1`) | Yes (`4366c0`) | **5 GHz works out of the box** (`~427–515 Mbps`); on VMG8828 both bands work (`4366c0`). **VMG8825 2.4 GHz does not initialize** (`linux-firmware` only ships `43602a1`, not `43602a3`). |
| **VMG8828 `V5.13` / `V5.16` / `V5.17` (`ABRF`)** | `10.10.122.26` (`Mar 11 2020` on `5.13`; `Sep 26 2019` on `5.16`/`5.17`) | *(not used on VMG8828)* | **Yes** | **All** VMG8828 `ABRF` releases keep embedded CLM (`vmg8825-extract-wifi-fw` extracts `4366c0` cleanly even from `5.17`). Prefer `Mar 2020` (`5.13`) over `Sep 2019` (`5.16`/`5.17`) if choosing manually. |
| **VMG8825 `V5.17` (`ABNY` / `ABLZ` / `Takuya`)** | `10.10.131.4201` | `7.97.1` | **No (`-noclminc` / CLM-less)** | **Incompatible with standalone `brcmfmac`:** fails with `-52 BCME_BADCHAN` (requires Broadcom's proprietary `dhd.ko` CLM loader). Automatically skipped by our extractor tools. |

### Extracting the Recommended March 2020 `V5.13` Wi-Fi Blobs
Public releases ship with official upstream `linux-firmware` (`brcmfmac-firmware-4366c0-pcie` + `brcmfmac-firmware-43602a1-pcie`), which is 100% legally redistributable and enables 5 GHz immediately.

To enable **2.4 GHz (`BCM43602a3`)** and unlock the **+8 dB / up to ~625 Mbps 5 GHz boost**, legally extract the recommended March 2020 `V5.13` blobs (`10.10.122.26` / `7.76.6`) from your **own** router or official Zyxel `V5.13` firmware onto `/overlay` (they are automatically added to `/etc/sysupgrade.conf` so they persist across future OpenWrt upgrades):

#### Option 1 — Directly on the Router (if your untouched `firmware_backup` bank has Zyxel `V5.13`)
```bash
ssh root@192.168.1.1
vmg8825-extract-wifi-fw
reboot
```
To check active firmware versions or revert back to default `linux-firmware` anytime:
```bash
vmg8825-extract-wifi-fw --status
vmg8825-extract-wifi-fw --restore && reboot
```

#### Option 2 — From a Local Official Zyxel `V5.13` OEM `.bin` on Your PC
If your router's backup bank has `V5.17` (whose blobs use `-noclminc` and are automatically skipped), extract the CLM-enabled blobs from any official Zyxel `V5.13` OEM `.bin` on your PC:
```bash
python3 scripts/vmg8825_factory_builder.py \
  --oem /path/to/V513ABNY2C0.bin \
  --extract-wifi-fw ./wifi_fw

scp -O ./wifi_fw/brcmfmac*.bin root@192.168.1.1:/lib/firmware/brcm/
ssh root@192.168.1.1 '
for f in /lib/firmware/brcm/brcmfmac4366c-pcie.bin /lib/firmware/brcm/brcmfmac43602-pcie.bin; do
  [ -f "$f" ] && (grep -qxF "$f" /etc/sysupgrade.conf 2>/dev/null || echo "$f" >> /etc/sysupgrade.conf)
done
reboot'
```

---

## 2. Installing Packages (`apk`) & Kernel Modules (`kmod-*`)

For the complete step-by-step guide (including signing key persistence across releases, LuCI setup, and firmware updates), see **[docs/PACKAGES_AND_UPDATES.md](PACKAGES_AND_UPDATES.md)**.

OpenWrt snapshots on this port use the **`apk`** package manager:
- **All 6 official upstream OpenWrt `arm_cortex-a9` feeds** (`base`, `luci`, `packages`, `routing`, `telephony`, `video`) work natively out of the box — thousands of user-space packages (`adguardhome`, `samba4-server`, `htop`, `iperf3`, `tailscale`, `ddns-scripts`, `luci-app-*`, etc.) install immediately with:
  ```bash
  apk update
  apk add htop iperf3
  ```
- **Kernel modules (`kmod-*`) & toolchain libs (`libstdcpp6`, `libatomic1`):** Pre-configured out of the box since `v2026.11-r5` via this repository's signed GitHub Pages feed (`apk update && apk add kmod-fs-ext4 luci-app-samba4` works immediately). For older builds or custom forks, see **[docs/PACKAGES_AND_UPDATES.md](PACKAGES_AND_UPDATES.md)**.

---

## 3. High-Value Use Cases Beyond a Basic Router

### A. High-Speed WireGuard / OpenVPN DCO VPN Gateway
Both **WireGuard** (`kmod-wireguard`, `wireguard-tools`, `luci-proto-wireguard`) and **OpenVPN 2.7 with Kernel DCO** (`openvpn-openssl`, `kmod-ovpn-backports`, `luci-proto-openvpn`) are **pre-installed** in the default image!
- **Measured WireGuard throughput:** **260.8 Mbps** real TCP (encrypts an entire 200+ Mbps home connection without breaking a sweat).
- **Measured OpenVPN 2.7 DCO throughput:** **208.8 Mbps** real TCP (`CHACHA20-POLY1305` / `AES-256-GCM` offloaded in kernel space).
- Configure directly via LuCI: **Network → Interfaces → Add new interface → WireGuard VPN** (includes QR code generation via `luci-lib-uqr`) or **OpenVPN** (`luci-proto-openvpn`). *(If you prefer the dedicated **VPN → OpenVPN** menu tab for `.ovpn` file uploads, install `apk add luci-app-openvpn`.)*
- **WireGuard tunnel tip:** Use `MTU 1420` (or `1412` over nested PPPoE) and `PersistentKeepalive 21` behind NAT.

### B. Network-Wide AdGuard Home & SLC NAND Wear Prevention
Unlike typical 16 MiB flash routers, the VMG8825-B50B has **512 MiB RAM (`~233 MiB` `tmpfs` on `/tmp` / `/var`)** and **142 MiB free SLC NAND `/overlay`** — easily enough to run **AdGuard Home** directly without wearing out NAND flash:
```bash
apk update
apk add adguardhome
```
To achieve **near-zero NAND writes** and fast startup:
1. **Keep `work_dir` in RAM (`tmpfs`):** In `/etc/config/adguardhome`, set `option work_dir '/var/lib/adguardhome'` (`/var` → `/tmp` `tmpfs`) so filter downloads, sessions, and stats never touch NAND, while keeping only the small YAML config in `/etc/adguardhome/adguardhome.yaml` (add `/etc/adguardhome` to `/etc/sysupgrade.conf` to preserve it across upgrades).
2. **Disable query-log file persistence:** In `adguardhome.yaml`, set `querylog.file_enabled: false` (keeps recent queries in RAM) and keep `statistics` lightweight.
3. **Right-size filter lists & Go GC memory:** Avoid oversized or overlapping blocklists to keep RAM usage and startup time low, set `option memlimit '268435456'` (`256 MiB`) in `/etc/config/adguardhome`, and enable `cache_optimistic: true` (disable `enable_dnssec` when forwarding to DoH/DoT upstreams that already validate DNSSEC).
4. **Prevent post-`sysupgrade` DNS lockout:** See [docs/PACKAGES_AND_UPDATES.md](PACKAGES_AND_UPDATES.md#avoiding-post-sysupgrade-dns-deadlock-adguardhome-with-dnsmasq-port0) for the `/etc/rc.local` `dnsmasq` fallback and router self-DNS separation (`localuse='0'`).
5. **Check SLC NAND health anytime:** `dmesg | grep 'ubi0: good PEBs'` (healthy flash reports `0 bad PEBs, 0 corrupted PEBs`).

### C. 5-Port Managed 802.1Q VLAN Gigabit Switch + Multi-SSID AC2200 Access Point
Because all 5 Ethernet ports (`lan1`, `lan2`, `lan3`, `lan4`, `wan`) are exposed via Linux **DSA** (`bcm_sf2`), you can use the VMG8825-B50B either as a **full Layer-3 VLAN router** (routing & firewalling between VLANs) or in **Layer-2+ Switch / Access Point mode** behind another main router (sometimes called "Dumb AP" in OpenWrt docs simply meaning DHCP/NAT are disabled, even though it still manages full 802.1Q VLANs, multi-SSID VLAN bridging, 802.11r roaming, and QoS!):
1. Add `wan` into `br-lan` (giving you 5 unified Gigabit switch ports).
2. Enable **Bridge VLAN Filtering** under **Network → Interfaces → Devices → `br-lan` → Configure → Bridge VLAN filtering** to tag/untag separate Main, Guest, IoT, and Management VLANs on any physical port and bind each Wi-Fi SSID to its own VLAN (`br-lan.10`, `br-lan.20`, etc.).
3. If running behind another main router, disable DHCP/DNS on `lan` and assign a static management IP on your management VLAN — you get wire-speed hardware L2 switching across all 5 ports + multi-VLAN 4×4 5 GHz Wi-Fi.

### D. Lightweight USB 3.0 NAS / Media Server
The rear **USB 3.0** port supports full xHCI + UAS (`kmod-usb-storage-uas` pre-installed):
```bash
apk update
apk add kmod-fs-ext4 block-mount samba4-server luci-app-samba4
```
Format a USB 3.0 SSD/HDD as `ext4` for best speed and reliability.

### E. Built-in Performance Tuning & Hardware Offload Coverage
You do **not** need to manually tweak IRQ/RPS or firewall offloading — `etc/uci-defaults/99_vmg8825_perf`, `etc/init.d/vmg8825-irq`, `etc/hotplug.d/net/99-vmg8825-rps`, `lib/vmg8825-tuning.sh`, and `etc/sysctl.d/99-vmg8825.conf` automatically configure:
- **4-Core Broadcom Runner Hardware NAT** (`flow_offloading=1`, `flow_offloading_hw=1`) with `FLOW_OFFLOAD_XMIT_DIRECT` bridge bypass (`941+ Mbps` WAN↔LAN at `~6–7%` CPU).
- **2-Stage Dual-Core Pipeline & PCIe MSI Steering:** `eth0` IRQ pinned to `CPU1`, `eth0` RPS on `CPU0`, PCIe Wi-Fi MSI IRQs split across cores via `pcie-brcmstb` `brcm_msi_set_affinity()` + `vmg8825_tune_wifi_irq()` (`0000:` 5 GHz → `CPU0`, `0001:` 2.4 GHz → `CPU1`), Wi-Fi RPS spread across `CPU0+CPU1`, and PL310 L2 cache + `DHDHDR` TX cache-sync fast-path for `brcmfmac`.
- **Responsive `cpufreq/ondemand` Tuning:** Boot-time `up_threshold=50`, `sampling_down_factor=10`, and `io_is_busy=1` in `lib/vmg8825-tuning.sh` for fast ramp-up under bursty VPN/Wi-Fi/USB workloads.

#### Live-Verified Runner Hardware Offload Scenarios
You can inspect active offloaded flows and error counters live via `cat /sys/kernel/debug/bcm63138_rdp/hwnat` or `vmg8825-diag` (see [docs/TINKERING_AND_HARDWARE.md](TINKERING_AND_HARDWARE.md#5-verifying-hardware-offload--performance-live)):

| Scenario | Offload Path | Verified Result & Notes |
| :--- | :---: | :--- |
| **Plain IPv4 Routing / NAT (`wan` ↔ `br-lan`)** | Runner HW NAT | **941–942 Mbps** (`~6–7%` CPU) |
| **Single 802.1Q VLAN (`lanX.VID` / `br-lan.VID`)** | Runner HW NAT | **~929–938 Mbps** (`1.3–2.1%` CPU) |
| **Double 802.1Q VLAN (QinQ)** | Runner HW NAT | **~852–922 Mbps** DL (`1.2–1.5%` CPU); set underlying port MTU to `1508` if passing full `1500B` IP payload across 2× VLAN tags |
| **Bridge VLAN Filtering (`vlan_filtering=1`)** | Runner HW NAT | **~923–938 Mbps** (`1.3–3.4%` CPU) across tagged trunk SVIs and PVID/untagged access ports |
| **PPPoE & PPPoE-over-802.1Q VLAN** | Runner HW NAT | **~800–935 Mbps** (`1.3–1.9%` CPU) with Runner L2/L3 PPPoE header push/strip |
| **RFC 4638 PPPoE (`MTU 1500`)** | Runner HW NAT | **1500-byte DF MTU** verified end-to-end; set the underlying DSA port (`wan`/`lanX`) MTU to `1508` (raises `eth0` to `1512` and enables SF2 jumbo frames) |
| **IPv6 Routing, NAT66 & IPv6-over-PPPoE** | Runner HW NAT | **~924–926 Mbps** UL on routed IPv6 / NAT66 (`1.5–2.1%` CPU) |
| **Wi-Fi (`brcmfmac`) & GREv0 Tunnels** | Software Flowtable | Automatically handled by OpenWrt software flow offloading (`DHDHDR` + PL310 + dual-core RPS) rather than Runner switch-to-switch offloads |

### F. Wi-Fi-WAN (STA Mode) & Guest QoS Notes
- **`BCM43602` `#channels <= 1` limit (VMG8825 2.4 GHz):** Running `radio1` (`BCM43602`) in STA (`wwan`) + AP mode simultaneously forces both onto the upstream channel and halves repeater airtime. For Wi-Fi-WAN deployments, dedicate 2.4 GHz (`phy1-sta0`) to WAN and serve LAN/guest SSIDs on 5 GHz (`BCM43664` 4×4 `VHT80`).
- **Static-rate CAKE SQM on Wi-Fi STA WAN:** Static-rate CAKE is ideal on fixed-rate wired WANs (fiber/VDSL/cable), but on a variable-rate 2.4 GHz Wi-Fi STA uplink (`phy1-sta0`), 802.11n A-MPDU bursts trigger heavy ingress drops and sharply reduce throughput (use `cake-autorate` or skip static ingress shaping on Wi-Fi WAN).
- **Guest rate-limiting with `fw4` flow offloading:** `nft_limit` and `nft_hash` are built into the image, but note that `fw4` flow offloading (`flowtable ft`) bypasses `nftables` `limit` rules on offloaded flows unless the guest bridge is excluded from offloading (and if behind an upstream RFC1918 router, add a `guest → wan` `REJECT` rule for RFC1918 subnets so guests cannot reach the upstream admin UI).
