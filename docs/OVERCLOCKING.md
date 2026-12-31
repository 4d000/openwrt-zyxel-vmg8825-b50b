# CPU Overclocking Guide (VMG8825-B50B & VMG8828-B50B)

Optional, zero-drift boot-time overclocking for the **Broadcom BCM63138 / BCM63136** dual-core ARM Cortex-A9 SoC (`1000 MHz` stock → up to **`1400 MHz`**).

> [!NOTE]
> **Stock is always the default.** Official releases and plain `./build.sh` run at 100% stock `1000 MHz` and stock AVS core voltage. Overclocking is strictly opt-in.

---

## 1. Do You Actually Need Overclocking?

Because this port already offloads LAN/WAN NAT routing to the **4-core Broadcom Runner (RDP)** hardware engine, standard Gigabit routing is **not** CPU-bound. Overclocking gives real, measurable gains for **CPU-bound workloads**:
- **WireGuard & OpenVPN** throughput (`ChaCha20-Poly1305`, `AES-128/256-CBC`)
- **SQM / CAKE** traffic shaping at high WAN speeds
- **AdGuard Home**, DNS-over-HTTPS, Samba/USB file sharing, and LuCI responsiveness

---

## 2. Available Profiles

All profiles scale the ARM PLL (`0x80020C00`, `PDIV=2, MDIV=2, ref=50 MHz`) cleanly at early boot, while the 50 MHz `periph_clk` clocksource (`bcm63138_periph_timer`) and dynamic `cpufreq` driver (`ondemand` default) keep wall-clock drift at **0.00%** and automatically step down to 50% / 67% clock when idle (e.g., `500/667/1000 MHz` stock, `625/833/1250 MHz` OC1250, `700/933/1400 MHz` OC1400 — see [docs/HARDWARE_AND_KERNEL_FEATURES.md](HARDWARE_AND_KERNEL_FEATURES.md#4-dynamic-cpufreq--50-mhz-peripheral-clocksource-716--717)).

| Profile | CPU Clock | AXI / L2 Cache | APB Bus | Core Rail (`1VD`) | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `stock` *(default)* | **1000 MHz** | 500 MHz | 250 MHz | Stock AVS (`~945 mV`) | Official default |
| `1200` | **1200 MHz** (+20%) | 600 MHz | 300 MHz | Stock AVS (`~945 mV`) | Zero voltage change; largest safety margin |
| `1250` | **1250 MHz** (+25%) | 625 MHz | 312.5 MHz | Stock AVS (`~945 mV`) | Best stock-voltage sweet spot (~100 MHz below stock-V cliff) |
| `1350` | **1350 MHz** (+35%) | 675 MHz | 337.5 MHz | `1015 mV` (AVS ≤ 1035 mV) | Conservative AVS bump within Broadcom's spec |
| `1400` | **1400 MHz** (+40%) | 700 MHz | 350 MHz | `1020 mV` (AVS ≤ 1035 mV) | Max tested daily profile (~100 MHz below 1500 MHz cliff) |

*(Broadcom's official SDK `pmc_avs.c` defines `MAX_AVS_MV = 1035 mV`. Our kernel patch hard-clamps core voltage to **`1030 mV`** maximum and frequency to **`1450 MHz`** maximum.)*

---

## 3. Real Benchmarks & Thermals (Measured on VMG8825-B50B)

Tested on a passively cooled retail **VMG8825-B50B (BCM63136B0)** running Linux `6.18.60`:

### Dual-Core Throughput (`openssl` / `sha256sum`)
| Workload | `1000 MHz` (Stock) | `1250 MHz` (Stock V) | `1400 MHz` (`1020 mV`) | Gain (`1400` vs Stock) |
| :--- | :---: | :---: | :---: | :---: |
| **ChaCha20-Poly1305** (WireGuard, `openssl speed -multi 2`) | ~120 MB/s | ~150 MB/s | **168.3 MB/s** (~1.35 Gbps) | **+40%** |
| **AES-128-CBC** (`openssl speed -multi 2`) | ~71.6 MB/s | ~89.5 MB/s | **100.3 MB/s** (~802 Mbps) | **+40%** |
| **AES-256-CBC** (file-backed dual-core / `openssl speed`) | 47.8 MB/s | 59.6 MB/s | **63.5 / 77.1 MB/s** | **+33% to +40%** |
| **SHA-256** (file-backed dual-core / `openssl speed`) | 49.2 MB/s | 60.1 MB/s | **63.4 / 125.1 MB/s** | **+29% to +40%** |
| **RSA-2048** (`openssl speed -multi 2`) | ~53 sign/s | ~67 sign/s | **74.7 sign/s · 2924 verify/s** | **+40%** |

### Stress & Thermal Soak (`1400 MHz @ 1020 mV`)
- **40-round dual-core AES-256-CBC + ChaCha20 + gzip/gunzip + SHA-256 RAM soak (1.28 GB):** `FAIL=0`, zero kernel warnings/errors.
- **NAND flash read integrity under 100% dual-core load:** 5/5 exact SHA-256 matches on `mtd:cferom` and `mtd:bootfs`, zero ECC errors.
- **Zero wall-clock drift verified:** `sleep 10` measured `9.974 s` externally (`sched_clock` natively at `700 MHz`, `2800.00 BogoMIPS`).
- **Thermal plateau:** `48.9 °C` idle → **`51.3–51.8 °C` peak** under continuous 100% dual-core load (`67 °C` below the chip's `118.5 °C` hardware warning threshold).

---

## 4. Safe 3-Step Workflow

### Step 1: Test Your Chip's Silicon Lottery First (Non-Persistent)
Every chip varies slightly. Before building a permanent overclocked image, you can cross-compile [`scripts/bcm63138_oc.c`](../scripts/bcm63138_oc.c) and test live in RAM:
```sh
# Check current clocks, live PVTMON die temperature, and core voltage:
./bcm63138_oc status

# Temporarily test a profile (runs 5-round dual-core crypto/RAM check, then auto-reverts to stock):
./bcm63138_oc test 1250
./bcm63138_oc test 1400
```
- If your chip hits its limit during `test`, the kernel panics and the hardware watchdog automatically reboots cleanly back to stock `1000 MHz`.
- `bcm63138_oc` automatically aborts if die temperature reaches `80 °C`, and enforces safe ordering (**voltage first** when stepping up, **frequency first** when stepping down).

### Step 2: Install Your Chosen Profile (Pre-Compiled or Local Build)

#### Option A — Pre-Compiled GitHub Release Images (Easiest, Zero Compiling)
Every GitHub Release automatically ships pre-compiled **`-oc1250-squashfs.bin`** (stock voltage, +25%) and **`-oc1400-squashfs.bin`** (1020 mV AVS, +40%) images for both **VMG8825-B50B** and **VMG8828-B50B** alongside stock images:
- **Switch directly over SSH** (keeps `/etc/config` and `cferam.XXX`):
  ```sh
  vmg8825-upgrade --oc 1250    # Switch to pre-built 1250 MHz (stock voltage)
  vmg8825-upgrade --oc 1400    # Switch to pre-built 1400 MHz (1020 mV AVS)
  vmg8825-upgrade --oc stock   # Return to stock 1000 MHz anytime
  ```
- **Or flash via LuCI:** Download `openwrt-bcm63xx_arm-generic-zyxel_vmg882*-b50b-oc1250-squashfs.bin` (or `oc1400`) from the latest GitHub Release and upload in *System → Backup / Flash Firmware*.

> [!TIP]
> **Seamless Future Updates & 100% `kmod-*` Compatibility:**
> - **Updates:** Running plain `vmg8825-upgrade` automatically detects your current OC profile from Device Tree and keeps you on `stock`, `1250`, or `1400` across all future releases.
> - **Packages (`apk`):** Pre-compiled OC images only change the appended DTB — the kernel binary and `vermagic` are **100% identical** to stock, so every `kmod-*` package on the GitHub Pages feed installs cleanly.

#### Option B — Custom Local Build (`1200`, `1250`, `1350`, or `1400`)
Pass `--oc <profile>` to [`build.sh`](../build.sh):
```bash
# Stock-voltage sweet spot (+25%):
./build.sh --oc 1250

# Maximum tested profile (+40% @ 1020 mV):
./build.sh --oc 1400

# Also works for VMG8828-B50B:
./build.sh --device vmg8828-b50b --oc 1250
```
Flash the resulting `openwrt-bcm63xx_arm-generic-zyxel_vmg8825-b50b-squashfs.bin` via `sysupgrade` or LuCI as usual.

### Step 3: Verify After Boot
```sh
dmesg | grep -E "bcm63138-armpll|bcm63138-cpufreq|bcm63138_periph"
cat /sys/devices/system/cpu/cpufreq/policy0/scaling_available_frequencies
cat /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq
```
You should see `scaling_available_frequencies` report `625000 833333 1250000` (OC1250) or `700000 933333 1400000` (OC1400) in kHz. *(Because dynamic `cpufreq` defaults to `ondemand`, `scaling_cur_freq` / `clk_summary` naturally sits at 50% clock when idle and boosts to 100% under load.)*

---

## 5. Built-In Safeties & Recovery (No Serial Cable Needed!)

1. **Automatic Kernel Thermal Throttling (`cpu-thermal`):** `bcm63138_pvtmon` + `bcm63138-cpufreq` (`CPUFREQ_IS_COOLING_DEV`) bind automatically to `/sys/class/thermal/thermal_zone0/` (`step_wise` governor): if die temperature ever reaches **`75 °C`** or **`85 °C`** (`5 °C` hysteresis), the kernel automatically steps the CPU down (`1400 → 933 → 700 MHz` on OC1400), and triggers an orderly shutdown at **`105 °C`** (see [docs/HARDWARE_AND_KERNEL_FEATURES.md](HARDWARE_AND_KERNEL_FEATURES.md#automatic-kernel-thermal-throttling-cpu-thermal--cpufreq)).
2. **Reset-Button Safe-Boot Bypass:** If an overclocked image ever fails to boot cleanly on your unit, **hold the physical Reset button while powering on** for ~3 seconds. The kernel reads the Reset GPIO (`0xfffe8118` bit 0) before touching voltage or PLL, skips overclocking, and boots at **100% stock `1000 MHz`**. From there, flash a lower profile (e.g., `1200` or `stock`) via SSH or LuCI.
3. **Hard Kernel Safety Clamps:** Even if misconfigured, the kernel refuses frequencies outside `1000..1450 MHz` and voltages outside `880..1030 mV`, and automatically reverts to stock `NDIV=80` if `PLL_LOCK` fails.
4. **Dual-Bank NAND Backup:** Your previous working firmware remains untouched in `firmware_backup` (`mtd2`) and can be inspected or booted directly from OpenWrt via `vmg8825-bootbank status` / `vmg8825-bootbank switch [--dry-run] [--yes]` (see [docs/TINKERING_AND_HARDWARE.md](TINKERING_AND_HARDWARE.md#e-dual-bank-boot-inspector--switcher-vmg8825-bootbank)) or via CFE `ATIP` over serial if needed.
