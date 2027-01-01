# Hardware & Kernel Features Tracker (VMG8825-B50B & VMG8828-B50B)

Central technical reference and implementation tracker for custom Linux 6.18 kernel drivers, clock/power management, hardware sensors, and front-panel LED utilities on the **Broadcom BCM63138 / BCM63136** (`bcm63xx_arm`) port for **Zyxel VMG8825-B50B** and **Zyxel VMG8828-B50B**.

---

## 1. Feature Status Matrix

| Feature | Patch / Tool | Status | Notes |
| :--- | :--- | :---: | :--- |
| **4-Core Runner Hardware NAT (`bcm63138_rdp`)** | `bcm63138_rdp` + `nf_flow_table` | **Live-Tested** | 940+ Mbps LAN/WAN NAT at ~6–7% CPU |
| **Boot-Time Zero-Drift Overclocking** | [`714-clk-bcm-iproc-armpll-bcm63138-overclock.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/714-clk-bcm-iproc-armpll-bcm63138-overclock.patch) | **Live-Tested** | `stock` (1000 MHz), `oc1250` (stock V), `oc1400` (1020 mV AVS); Reset-button safe-boot; pre-built releases + `vmg8825-upgrade --oc` |
| **Live PVTMON `hwmon` Sensor Driver** | [`715-hwmon-add-bcm63138-pvtmon.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/715-hwmon-add-bcm63138-pvtmon.patch) | **Live-Tested** | Integrated in `bcm63138.dtsi` + `config-6.18`; exposes SoC die temp + `1VD` core rail via `/sys/class/hwmon/` and `lm-sensors` |
| **Custom LED Indicators & Thermal Alert** | [`scripts/vmg8825-leds`](../scripts/vmg8825-leds) + `lib/vmg8825-tuning.sh` | **Live-Tested** | Presets (`default`, `wireguard`, `usb`) with `--persist` UCI save/clear, physical `lan1`–`lan4` aggregate / `sfp-sfp:present` / STA-only Wi-Fi LED tracking, and cron-ready `thermal-check` |
| **PCIe MSI Affinity & Wi-Fi/CPU Tuning** | [`704-pci-pcie-brcmstb-add-bcm63138-support.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/704-pci-pcie-brcmstb-add-bcm63138-support.patch) + `lib/vmg8825-tuning.sh` | **Live-Tested** | `brcm_msi_set_affinity()` forwards MSI affinity to parent GIC SPI; `vmg8825_tune_wifi_irq()` pins `0000:` (5 GHz) → CPU0 and `0001:` (2.4 GHz) → CPU1; boot-time `ondemand` tuning (`up_threshold=50`, `sampling_down_factor=10`, `io_is_busy=1`) |
| **Wi-Fi MBSS & AP RX Echo Fixes (`brcmfmac`)** | [`879`](../openwrt-overlay/package/kernel/mac80211/patches/brcm/879-brcmfmac-drop-own-mac-ap-rx-echo.patch) + [`880`](../openwrt-overlay/package/kernel/mac80211/patches/brcm/880-brcmfmac-fix-mbss-stop-start-ap.patch) | **Integrated** | Drops AP own-MAC RX echo frames in `brcmf_netif_rx()` (`879`) and fixes secondary MBSS `stop_ap`/`start_ap` via per-BSS `bss` iovar (`880`); `BCM43664` OEM firmware lacks `AES-CMAC`/`BIP` PMF (use `psk2` + `wpa_disable_eapol_key_retries='1'`) |
| **50 MHz `periph_clk` Clocksource** | [`716-clocksource-bcm63138-periph-timer.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/716-clocksource-bcm63138-periph-timer.patch) | **Live-Tested** | Timer Channel 3 (`0xfffe8080`, 30-bit 50 MHz, rating 350); verified `0.00%` drift across dynamic frequency transitions |
| **Dynamic `cpufreq` Scaling (`PLLARMC.MDIV`)** | [`717-clk-bcm63138-armpll-cpufreq.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/717-clk-bcm63138-armpll-cpufreq.patch) | **Live-Tested** | 3 dynamic OPPs (50% / 67% / 100% of boot clock, default `ondemand` governor); `global_timer` disabled in DT |
| **Automatic Kernel Thermal Throttling** | `715` + `717` + `bcm63138.dtsi` + `config-6.18` | **Integrated** | `cpu-thermal` zone (`step_wise` governor): passive throttling at `75 °C` / `85 °C` (`5 °C` hysteresis) via `cpufreq` `cdev0`, critical shutdown at `105 °C` |
| **Built-In LuCI Hardware & Offload Card** | `rpcd/vmg8825` + `15_vmg8825.js` | **Live-Tested** | Zero-package Status → Overview card showing live Die Temp, 1VD Core Voltage, CPU Freq/Governor/OC, Runner HW NAT flows, and Active NAND Bank |
| **Dual-Bank Boot Inspector & Switcher** | [`scripts/vmg8825-bootbank`](../scripts/vmg8825-bootbank) (`/usr/bin/vmg8825-bootbank`) | **Live-Tested** | Read-only JFFS2 bank inspection (`status`) and wrap-safe `cferam.XXX` bank switcher (`switch [--dry-run] [--yes]`) |
| **Hardware TRNG (`iproc-rng200`)** | `bcm63138.dtsi` (`rng@300`) + `CONFIG_HW_RANDOM_IPROC_RNG200` | **Live-Tested** | Active out of the box at `0xfffe8300` (`/dev/hwrng` feeding Linux CRNG) |
| **Hardware Watchdog (`bcm7038-wdt`)** | `bcm63138.dtsi` (`watchdog@a8`) + `CONFIG_BCM7038_WDT` | **Live-Tested** | Active out of the box at `0xfffe80a8` (30 s timeout, fed every 5 s by `procd`) |
| **SFP Cage SerDes Link** | `bcm63138` SerDes / `port@7` | **Planned (Deferred)** | I2C EEPROM/DOM probing (`kmod-sfp`) works; SerDes bring-up deferred until SFP transceiver hardware is available for testing |
| **Broadcom SPU-M Crypto Offload** | `drivers/crypto/bcm/` | **Not Planned / Incompatible** | Requires `ARCH_BCM_IPROC` + FlexSparx `brcm,iproc-pdc-mbox` DMA (absent on BCM63138); ARM-optimized `AES`/`SHA-256`/`BLAKE2s` + `+40%` OC used instead |
| **xDSL / VDSL2 Modem & VoIP FXS** | — | **Not Planned** | Closed-source proprietary Broadcom PHY/DSP stacks (unsupported across mainline OpenWrt) |

---

## 2. Boot-Time Zero-Drift Overclocking (`714`)

Full user guide, safety rules, and recovery instructions live in **[docs/OVERCLOCKING.md](OVERCLOCKING.md)**.

### Architecture Summary
- **Patch:** [`714-clk-bcm-iproc-armpll-bcm63138-overclock.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/714-clk-bcm-iproc-armpll-bcm63138-overclock.patch) (`drivers/clk/bcm/clk-iproc-armpll.c`).
- **Mechanism:** Adjusts the ARM PLL (`0x80020C00`, `PDIV=2`, `MDIV=2`, `ref=50 MHz`) and optional PMC AVS core voltage (`1VD`) at early boot **before** Linux initializes `arm_global_timer` and `sched_clock`, yielding **zero wall-clock drift** (`sleep 10` measured `9.974 s`, `sched_clock` at `700 MHz`, `2800.00 BogoMIPS` on `oc1400`).
- **Profiles:**
  - `stock` (`1000 MHz`, ~945 mV AVS) — default in all builds.
  - `oc1250` (`1250 MHz`, +25%, stock AVS voltage) — pre-built in GitHub Releases.
  - `oc1400` (`1400 MHz`, +40%, `1020 mV` AVS) — pre-built in GitHub Releases.
  - Local `./build.sh --oc <profile>` also supports `1200` and `1350`.
- **Hard Safety Clamps & Recovery:**
  - Kernel clamps frequency to `1000..1450 MHz` and core voltage to `880..1030 mV` (Broadcom `MAX_AVS_MV = 1035 mV`), reverting to stock `NDIV=80` if `PLL_LOCK` fails.
  - **Reset-Button Safe-Boot:** Holding the physical Reset button (`0xfffe8118` bit 0) for ~3 s at power-on bypasses overclocking completely and boots at stock `1000 MHz`.
  - **Switching Profiles over SSH:**
    ```sh
    vmg8825-upgrade --oc 1250    # Switch to 1250 MHz (stock voltage)
    vmg8825-upgrade --oc 1400    # Switch to 1400 MHz (1020 mV AVS)
    vmg8825-upgrade --oc stock   # Return to stock 1000 MHz
    ```
  - Pre-built OC images only modify the appended DTB — the kernel `vermagic` is **100% identical** to stock, preserving full `apk` `kmod-*` compatibility.

### Verified Benchmarks (VMG8825-B50B, Linux `6.18.60`)

| Workload (`openssl speed -multi 2` / dual-core) | `1000 MHz` (Stock) | `1250 MHz` (Stock V) | `1400 MHz` (`1020 mV`) | Gain (`1400` vs Stock) |
| :--- | :---: | :---: | :---: | :---: |
| **ChaCha20-Poly1305** (WireGuard) | ~120 MB/s | ~150 MB/s | **168.3 MB/s** (~1.35 Gbps) | **+40%** |
| **AES-128-CBC** | ~71.6 MB/s | ~89.5 MB/s | **100.3 MB/s** (~802 Mbps) | **+40%** |
| **AES-256-CBC** (file-backed / `openssl speed`) | 47.8 MB/s | 59.6 MB/s | **63.5 / 77.1 MB/s** | **+33% to +40%** |
| **SHA-256** (file-backed / `openssl speed`) | 49.2 MB/s | 60.1 MB/s | **63.4 / 125.1 MB/s** | **+29% to +40%** |
| **SoC Die Thermal Plateau** | ~48 °C | ~50 °C | **48.9 °C idle → 51.8 °C peak** | `67 °C` below `118.5 °C` warn |

---

## 3. Live PVTMON `hwmon` Driver (`715`)

Native Linux `hwmon` driver exposing real-time BCM63138/BCM63136 SoC die temperature, hardware thermal thresholds, and `1VD` core rail voltage.

### Implementation Details
- **Patch:** [`715-hwmon-add-bcm63138-pvtmon.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/715-hwmon-add-bcm63138-pvtmon.patch) (`drivers/hwmon/bcm63138-pvtmon.c`).
- **Device Tree:** `pvtmon: hwmon@480100` (`compatible = "brcm,bcm63138-pvtmon"`, `reg = <0x480100 0x40>` under `axi@80000000`, physical `0x80480100..0x8048013f`) in `bcm63138.dtsi`.
- **Kernel Config:** `CONFIG_HWMON=y` and `CONFIG_SENSORS_BCM63138_PVTMON=y` in `config-6.18`.
- **Sampling Protocol:** `mutex`-serialized ADC reads with `readl_poll_timeout()` (20 µs poll, 10 ms timeout), 2 settle discards + 8-sample average, restoring `control` (`+0x00`) and `ascan_cfg` (`+0x20`) on every read so PMC auto-scan is never disturbed.

### Register Map (`PROCMON + 0x100 = 0x80480100`, size `0x40`)

| Offset | Register | Description |
| :--- | :--- | :--- |
| `+0x00` | `control` | Channel select (`sel << 4`), enable/strobe bits |
| `+0x08` | `cfg_lo` | PVTMON low configuration |
| `+0x10` | `data` | Bit 15 = stale flag; bits `9:0` = 10-bit ADC sample |
| `+0x14` | `vref_data` | Reference voltage ADC reading |
| `+0x20` | `ascan_cfg` | Bit 0 = hardware auto-scan enable (cleared during read, restored after) |
| `+0x24` | `warn_temp` | Hardware warning temperature threshold (raw 10-bit ADC) |
| `+0x28` | `reset_temp` | Hardware critical reset temperature threshold (raw 10-bit ADC) |

### Sysfs Interface (`/sys/class/hwmon/hwmonX/`, typically `hwmon0`)

| File | Value / Formula | Description |
| :--- | :--- | :--- |
| `name` | `bcm63138_pvtmon` | hwmon device name |
| `temp1_label` | `SoC Die` | Temperature channel label |
| `temp1_input` | `m°C = (41335000 - 49055 * adc) / 100` | Live SoC die temperature (channel `sel=0`, millidegrees C) |
| `temp1_max` | `m°C` from `+0x24` (`warn_temp`) | Hardware warning threshold |
| `temp1_crit` | `m°C` from `+0x28` (`reset_temp`) | Hardware reset threshold |
| `in0_label` | `1VD Core` | Voltage channel label |
| `in0_input` | `mV = (adc * 880 * 10) / (7 * 1024)` | Live 1VD core rail voltage (channel `sel=3`, millivolts) |

Quick CLI check:
```sh
grep . /sys/class/hwmon/hwmon*/name /sys/class/hwmon/hwmon*/temp1_* /sys/class/hwmon/hwmon*/in0_*
```
*(For the zero-package LuCI Overview card and optional historical `collectd` charts, see [Section 6: LuCI Hardware Card & Live Graphs](#6-luci-live-graphs-temperature-core-voltage--cpu-frequency).)*

### Automatic Kernel Thermal Throttling (`cpu-thermal` + `cpufreq`)
In addition to passive `hwmon` monitoring, the kernel binds `bcm63138_pvtmon` directly to Linux's thermal framework and `bcm63138-cpufreq` so the SoC automatically throttles itself if ambient temperatures or sustained workloads push the die hot:
- **Thermal Sensor Registration (`715`):** `drivers/hwmon/bcm63138-pvtmon.c` registers a Device Tree thermal zone via `devm_thermal_of_zone_register()` (`bcm63138_pvtmon_thermal_get_temp()`, guarded by `CONFIG_THERMAL_OF`), while `CONFIG_THERMAL_HWMON=n` in `config-6.18` prevents duplicate `hwmon` sysfs entries.
- **CPU Cooling Device (`717` + `config-6.18`):** `drivers/cpufreq/bcm63138-cpufreq.c` sets `CPUFREQ_IS_COOLING_DEV` on `bcm63138_cpufreq_driver.flags`, paired with `CONFIG_THERMAL=y`, `CONFIG_THERMAL_OF=y`, `CONFIG_THERMAL_DEFAULT_GOV_STEP_WISE=y`, `CONFIG_CPU_THERMAL=y`, and `CONFIG_CPU_FREQ_THERMAL=y` so `cpufreq` registers automatically as `cdev0` (`#cooling-cells = <2>` on `cpu0` / `cpu1`).
- **Thermal Zone & Trip Points (`bcm63138.dtsi`, `/sys/class/thermal/thermal_zone0/`):**
  - **Governor:** `step_wise` (`polling-delay = 2000 ms`, `polling-delay-passive = 250 ms`).
  - **`passive_75` (`75 °C`, `5 °C` hysteresis):** Begins stepping `cpufreq` down automatically (`1400 → 933 → 700 MHz` on OC1400, `1250 → 833 → 625 MHz` on OC1250, or `1000 → 667 → 500 MHz` on stock).
  - **`passive_85` (`85 °C`, `5 °C` hysteresis):** Enforces deeper passive throttling to hold die temperature well within safe limits.
  - **`critical_105` (`105 °C`, `2 °C` hysteresis):** Triggers an orderly kernel thermal shutdown (`CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=0`) with generous headroom below the hardware `118.5 °C` warning / `133.2 °C` reset thresholds.

Quick CLI verification:
```sh
grep . /sys/class/thermal/thermal_zone0/type /sys/class/thermal/thermal_zone0/policy \
  /sys/class/thermal/thermal_zone0/temp /sys/class/thermal/thermal_zone0/trip_point_*_temp \
  /sys/class/thermal/cooling_device0/type /sys/class/thermal/cooling_device0/cur_state
```

---

## 4. Dynamic `cpufreq` & 50 MHz Peripheral Clocksource (`716` / `717`)

> [!NOTE]
> **Status: Integrated & Live-Tested (Enabled by Default).**
> Both [`716-clocksource-bcm63138-periph-timer.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/716-clocksource-bcm63138-periph-timer.patch) and [`717-clk-bcm63138-armpll-cpufreq.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/717-clk-bcm63138-armpll-cpufreq.patch) are enabled in `config-6.18` and `bcm63138.dtsi` (with `ondemand` as the default governor), verified with `0.00%` clock drift across `700 / 933 / 1400 MHz` on live hardware.

### Why a Separate Clocksource Is Required
On BCM63138, `arm_global_timer` and `arm_twd_timer` both derive from `axi_clk = armpll / 2`. If `armpll` scales dynamically at runtime:
1. `arm_global_timer`'s `gt_clk_rate_change_cb()` returns `NOTIFY_BAD` on `PRE_RATE_CHANGE` whenever `axi_clk` drops below the boot rate (`psv=1`), vetoing `clk_set_rate()` with `-EBUSY`.
2. Even without the veto, changing `arm_global_timer`'s input clock would cause wall-clock drift and break `sched_clock` / `udelay`.

### Architecture (`716` + `717`)
1. **50 MHz `periph_clk` Clocksource ([`716-clocksource-bcm63138-periph-timer.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/716-clocksource-bcm63138-periph-timer.patch)):**
   - Adds `drivers/clocksource/timer-bcm63138-periph.c` (`CONFIG_BCM63138_PERIPH_TIMER=y`).
   - Uses **Timer Channel 3** in `TIMR_PHYS_BASE = 0xfffe8080` (`TimerCtl3` `+0x0c`, `TimerCnt3` `+0x1c`, `TimerMask` `+0x20` bit 3 masked, `TimerInts` `+0x24` bit 3 cleared).
   - **Zero conflict** with `bcm6345-wdt` (`+0x28..+0x2f`) or `syscon-reboot` (`SoftRst` at `+0x34`); uses `of_iomap()` without exclusive `request_mem_region()`.
   - Runs off fixed **50 MHz `periph_clk`** (independent of `armpll`): 30-bit free-running counter (20 ns resolution, 21.47 s wrap), **rating 350** (outranks `arm_global_timer`'s 300).
   - Self-verifying init probe confirms Timer 3 ticks and auto-detects up vs. down count direction.
   - Registers **clocksource**, **`sched_clock`**, and a wrap-safe **ARM `delay_timer`** (`raw_30bit << 2` at `4 * rate = 200 MHz`, 5 ns resolution, preventing 30-bit wrap glitches in `arch/arm/lib/delay.c`).
2. **Dynamic `PLLARMC.MDIV` `cpufreq` ([`717-clk-bcm63138-armpll-cpufreq.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/717-clk-bcm63138-armpll-cpufreq.patch)):**
   - Extends `drivers/clk/bcm/clk-iproc-armpll.c` with `.determine_rate` and `.set_rate` for `brcm,bcm63138-armpll`, scaling `PLLARMC.MDIV` (`2..10`) inside `stop_machine()` with `WR_ACCESS` (`0x00a5a501`), matching Broadcom SDK `clk-bcm63xx.c`.
   - Adds `drivers/cpufreq/bcm63138-cpufreq.c` (`CONFIG_ARM_BCM63138_CPUFREQ=y`):
     - Dynamically derives **3 OPPs** (`MDIV = 4, 3, 2` → **50% / 67% / 100%** of the active boot frequency) via `clk_get_rate()` + `clk_round_rate()` — automatically adapting to:
       - **Stock:** `500 / 667 / 1000 MHz`
       - **OC1250:** `625 / 833 / 1250 MHz`
       - **OC1400:** `700 / 933 / 1400 MHz`
       - **Reset safe-boot:** `500 / 667 / 1000 MHz`
     - Shared dual-core policy (`policy0`, `affected_cpus = 0 1`, `transition_latency = 50 µs`).
     - Safety guard refuses to register (`-EBUSY`) if `arm_global_timer` is still active.
   - **`smp_twd.c` Compatibility:** `local_timer` (`arm,cortex-a9-twd-timer`, rating 350) already registers `twd_clk_nb` on `axi_clk` (`armpll / 2`), automatically updating per-CPU clockevents on `POST_RATE_CHANGE`. All UART/WDT/DMA peripherals run off fixed 50 MHz `periph_clk`.
   - **Device Tree & Kernel Config:** `bcm63138.dtsi` disables `global_timer` (`status = "disabled";`) and wires `clocks = <&periph_clk>;` on `timer@80`; `config-6.18` enables `CONFIG_BCM63138_PERIPH_TIMER=y`, `CONFIG_CPU_FREQ=y`, `CONFIG_CPU_FREQ_STAT=y`, and governors (`ondemand` default, `schedutil`, `performance`, `powersave`, `userspace`).

### Real-World Benefits & Trade-Offs of Variable Clock (`cpufreq`)
Because Broadcom's **4-core Runner HW NAT** handles standard Gigabit LAN/WAN routing off-CPU, the ARM Cortex-A9 cores spend **90–95%+ of daily uptime nearly idle**.

- **Cooler 24/7 idle operation & hardware longevity:** Under `ondemand` (default), the CPU and L2 cache drop to **50% clock** (`500 MHz` stock, `625 MHz` OC1250, `700 MHz` OC1400) at idle, cutting dynamic switching power ($P_{\text{dyn}} \propto f \cdot V^2$) roughly in half inside the passively cooled enclosure.
- **Instant full-speed burst:** Under WireGuard, OpenVPN, SQM/CAKE, AdGuard Home, USB/Samba, or LuCI load, `ondemand` scales immediately to **100% clock** (`1000` / `1250` / `1400 MHz`) and drops back when idle. At boot, `lib/vmg8825-tuning.sh` (`vmg8825_tune_cpufreq()`) tunes `cpufreq/ondemand` to `up_threshold=50`, `sampling_down_factor=10`, and `io_is_busy=1` for snappy ramp-up without unnecessary frequency thrashing.
- **Zero clock drift & zero HW NAT impact:** `bcm63138_periph_timer` runs off the independent 50 MHz `periph_clk` (verified `0.00%` drift across `700 / 933 / 1400 MHz`), and Runner HW NAT operates on its own clock domain.
- **Trade-off (when to pin `performance`):** Each `PLLARMC.MDIV` step executes inside `stop_machine()` (~50 µs brief pause across both cores). For normal routing, VPN, and NAS use this is imperceptible; if you run ultra-latency-sensitive **software-only** SQM/CAKE at high line rates and want zero transition jitter, switch live to `performance` without rebooting:
  ```sh
  echo performance > /sys/devices/system/cpu/cpufreq/policy0/scaling_governor
  ```

---

## 5. Custom LED Indicators (`vmg8825-leds`)

The POSIX `sh` utility [`scripts/vmg8825-leds`](../scripts/vmg8825-leds) (installed on the router at `/usr/bin/vmg8825-leds`) lets you inspect LEDs, repurpose unused front-panel lamps (such as DSL or Phone, since xDSL and VoIP are unsupported on OpenWrt), and blink a red warning LED on high SoC temperature.

### Real Sysfs LED Names (`/sys/class/leds/`)

Defined in [`bcm63138-zyxel-b50b-common.dtsi`](../openwrt-overlay/target/linux/bcm63xx_arm/files/arch/arm/boot/dts/broadcom/bcm63138-zyxel-b50b-common.dtsi) and [`01_leds`](../openwrt-overlay/target/linux/bcm63xx_arm/base-files/etc/board.d/01_leds):

| Sysfs Name | Hardware Source | Default OpenWrt Role | Notes |
| :--- | :--- | :--- | :--- |
| `green:power` | `leds@26` | Power / boot / running | Solid on when booted |
| `red:fault` | `leds@25` | Failsafe / upgrade / alert | Off normally; fallback thermal alert LED |
| `green:wan-online` | `leds@15` | Front "Internet" (green) | `netdev` `wan` (`link tx rx`) |
| `red:wan-online` | `leds@16` | Front "Internet" (red) | Off normally; default thermal alert LED |
| `green:wan` | `leds@22` | Front WAN / Link (green) | `wan` (VMG8825) / `br-lan` (VMG8828) |
| `green:dsl` / `amber:dsl` | `leds@17` / `leds@21` | Unused (xDSL unsupported) | Default WireGuard LED on VMG8825 (`led@17` aliases Link on VMG8828) |
| `green:phone` / `amber:phone` | `leds@27` / `leds@29` | Unused (VoIP unsupported) | Default USB LED on VMG8825; default WireGuard / USB LEDs on VMG8828 |
| `green:sfp` | `gpio0 20` | SFP module presence | Uses `sfp-sfp:present` trigger by default; still available as a spare LED |
| `green:lan1`–`green:lan4` | `leds@10`–`13` | Back-panel LAN1–LAN4 | Per-port `netdev` (`link tx rx`) |
| `green:lan-aggregate-link` / `-act` | `gpio0 23` / `24` | Front "LAN" aggregate | Tracks physical DSA ports `lan1`–`lan4` (not `br-lan`) via `lib/vmg8825-tuning.sh` (multiplexed on VMG8828) |
| `green:wlan-2g` / `green:wlan-5g` | `brcmfmac` | Front Wi-Fi 2.4G / 5G | Dynamically follows `phy*-sta*` when in STA-only mode; on VMG8828: `green:wlan-5g_1` (2.4G lamp) & `green:wlan-5g` (5G lamp) |
| `red:wps-2g` / `red:wps-5g` | `gpio1 5` / `4` | Off | WPS indicators |

### Usage & Presets

```sh
# 1. Inspect all LEDs, active triggers, and live PVTMON SoC temperature:
vmg8825-leds status

# 2. Bind an unused front-panel LED to WireGuard tunnel activity (link+tx+rx):
#    Add --persist to save the LED rule into UCI /etc/config/system across reboots:
vmg8825-leds preset wireguard                     # Uses wg0 on green:dsl (VMG8825) / green:phone (VMG8828)
vmg8825-leds preset wireguard --persist wg1 green:sfp   # Custom interface and LED, persisted in UCI

# 3. Bind an unused front-panel LED to USB / disk activity:
#    (Uses usbport via kmod-usb-ledtrig-usbport, bundled in release images, else disk-activity / usb-host)
vmg8825-leds preset usb
vmg8825-leds preset usb --persist green:sfp

# 4. Run a one-shot thermal check (blinks red:wan-online at 200ms/200ms if >= 75 C):
vmg8825-leds thermal-check 75

# 5. Restore standard OpenWrt LED triggers (uses max_brightness for green:power;
#    add --persist to also clear saved UCI preset entries):
vmg8825-leds preset default
vmg8825-leds preset default --persist
```

### 1-Line Cron Thermal Alert
To monitor SoC die temperature every minute via `bcm63138_pvtmon` and blink the front red Internet LED if it ever reaches `75 °C` (turning it back off automatically once cool), add this line to `/etc/crontabs/root` (or **LuCI → System → Scheduled Tasks**):
```cron
* * * * * /usr/bin/vmg8825-leds thermal-check 75 >/dev/null 2>&1
```
Then reload cron:
```sh
/etc/init.d/cron enable && /etc/init.d/cron restart
```

---

## 6. LuCI Live Graphs (Temperature, Core Voltage & CPU Frequency)

### Built-In Status → Overview Card (Zero Extra Packages)
Every image ships with a lightweight, zero-dependency **"BCM63138 Hardware & Offload"** card built directly into **LuCI → Status → Overview**:
- **Backend (`rpcd`):** `openwrt-overlay/target/linux/bcm63xx_arm/base-files/usr/libexec/rpcd/vmg8825` (installed at `/usr/libexec/rpcd/vmg8825`) exposes `ubus call vmg8825 status` returning live `temp_mc`, `core_mv`, `cpu_cur_khz`/`cpu_max_khz`/`cpu_min_khz`, `governor`, `oc_profile`, `hwnat_enabled`/`hwnat_active`/`hwnat_added`/`hwnat_errors`, and `active_bank`/`active_cferam` (resolved permanently from `/sys/class/mtd/mtd*/offset`, `/sys/module/ofpart/parameters/{active_bank,bank1_cferam,bank2_cferam}`, and `/var/run/vmg8825-bootbank.info` — immune to `dmesg` ring-buffer wraparound).
- **ACL:** `openwrt-overlay/target/linux/bcm63xx_arm/base-files/usr/share/rpcd/acl.d/luci-mod-status-vmg8825.json` grants read-only access to `ubus: { "vmg8825": ["status"] }`.
- **Frontend View:** `openwrt-overlay/target/linux/bcm63xx_arm/base-files/www/luci-static/resources/view/status/include/15_vmg8825.js` renders live **SoC Die Temperature**, **Core Voltage (1VD)**, **CPU Frequency / Governor / OC Profile**, **Broadcom Runner HW NAT** flow counters, and **Active NAND Bank** out of the box with no extra packages required.

### Optional Historical Graphs (LuCI Statistics / `collectd`)
Because `bcm63138_pvtmon` registers as a standard Linux `hwmon` device (`/sys/class/hwmon/hwmon0/`) and `bcm63138-cpufreq` registers standard `cpufreq` sysfs nodes, OpenWrt's official **LuCI Statistics** plugin graphs all three natively (storing RRD data in `/tmp/rrd` in RAM for zero SLC NAND wear):

```sh
apk update
apk add luci-app-statistics collectd-mod-sensors collectd-mod-cpufreq lm-sensors
uci set luci_statistics.collectd_sensors.enable=1
uci set luci_statistics.collectd_cpufreq.enable=1
uci commit luci_statistics
/etc/init.d/luci_statistics enable && /etc/init.d/luci_statistics restart
/etc/init.d/uhttpd restart
```

Open **LuCI → Statistics → Graphs** to view live historical charts for **Sensors** (`SoC Die` °C + `1VD Core` V) and **CPU Frequency** (`500 / 667 / 1000 MHz` stock, `625 / 833 / 1250 MHz` OC1250, or `700 / 933 / 1400 MHz` OC1400).

For a quick CLI readout via `lm-sensors`:
```text
$ sensors
bcm63138_pvtmon-isa-80480100
Adapter: ISA adapter
1VD Core:      1.02 V
SoC Die:      +48.4°C  (high = +118.5°C, crit = +133.2°C)
```

---

## 7. Hardware TRNG, Hardware Watchdog & Crypto Offload Audit

### Active Out of the Box
- **Hardware TRNG (`iproc-rng200`):** Enabled in `bcm63138.dtsi` (`rng@300` at `0xfffe8300`, `compatible = "brcm,iproc-rng200"`) and `config-6.18` (`CONFIG_HW_RANDOM_IPROC_RNG200=y`). Exposes `/dev/hwrng` (`rng_current = iproc-rng200`) and seeds Linux's kernel CRNG automatically at boot.
- **Hardware Watchdog (`bcm7038-wdt`):** Enabled in `bcm63138.dtsi` (`watchdog@a8` at `0xfffe80a8`, `compatible = "brcm,bcm6345-wdt"`) and `config-6.18` (`CONFIG_BCM7038_WDT=y`). Exposes `/dev/watchdog` and `/dev/watchdog0` with a **30 s timeout** fed every **5 s** by `procd` (verify live via `ubus call system watchdog`), automatically recovering the router on any hard lockup.

### Wi-Fi (`brcmfmac`) & PCIe MSI Notes
- **PCIe MSI Affinity Steering (`704` + `lib/vmg8825-tuning.sh`):** [`704-pci-pcie-brcmstb-add-bcm63138-support.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/704-pci-pcie-brcmstb-add-bcm63138-support.patch) implements `brcm_msi_set_affinity()` in `pcie-brcmstb`, forwarding MSI affinity requests to the parent GIC SPI. `vmg8825_tune_wifi_irq()` (invoked from `etc/init.d/vmg8825-irq` and `etc/hotplug.d/net/99-vmg8825-rps`) pins PCIe RC0 (`0000:`, 5 GHz) to `CPU0` and PCIe RC1 (`0001:`, 2.4 GHz) to `CPU1`.
- **MBSS `stop_ap`/`start_ap` Fix (`880`):** [`880-brcmfmac-fix-mbss-stop-start-ap.patch`](../openwrt-overlay/package/kernel/mac80211/patches/brcm/880-brcmfmac-fix-mbss-stop-start-ap.patch) switches secondary MBSS AP teardown from radio-wide `BRCMF_C_DOWN` to the per-BSS `bss` iovar and re-enables secondary MBSS APs when the primary AP starts. On encrypted multi-SSID setups, a full `wifi down radio0 && sleep 3 && wifi up radio0` is still recommended if a reload only touches the primary BSS (since firmware `WLC_DOWN` can clear secondary GTK keys).
- **AP Own-MAC RX Echo Filter (`879`):** [`879-brcmfmac-drop-own-mac-ap-rx-echo.patch`](../openwrt-overlay/package/kernel/mac80211/patches/brcm/879-brcmfmac-drop-own-mac-ap-rx-echo.patch) drops AP own-MAC RX echo frames in `brcmf_netif_rx()`, silencing `br-lan: received packet on phy0-ap0 with own address as source address` kernel log spam.
- **802.11w PMF / WPA3-SAE Limitation (`BCM43664`):** `BCM43664` (`brcmfmac` OEM firmware) does not advertise `AES-CMAC` (`BIP`) / 802.11w PMF ciphers or AP-mode WPA3-SAE. Use `psk2` (WPA2-CCMP) with `wpa_disable_eapol_key_retries='1'`; do **not** enable `ieee80211w` or WPA3-SAE.

### Not Planned / Incompatible: Broadcom SPU-M Hardware Crypto
Mainline Linux's Broadcom SPU-M crypto driver (`drivers/crypto/bcm/`, `CONFIG_CRYPTO_DEV_BCM_SPU`) is **hardware-incompatible** with BCM63138:
- `CONFIG_CRYPTO_DEV_BCM_SPU` requires `ARCH_BCM_IPROC && MAILBOX` (BCM63138 is `ARCH_BCMBCA`).
- The driver and binding (`brcm,spum-crypto.yaml`) require FlexSparx PDC/FA2 mailbox DMA (`brcm,iproc-pdc-mbox` / `brcm,iproc-fa2-mbox`), which BCM63138 lacks (BCM63138's legacy SPU-C block uses out-of-tree BCA SDK DMA).
- Instead, this port uses mainline ARM-optimized crypto (`CONFIG_CRYPTO_AES_ARM=y`, `CONFIG_CRYPTO_LIB_SHA256_ARCH=y`, `CONFIG_CRYPTO_LIB_BLAKE2S_ARCH=y`) together with optional `+40%` CPU overclocking (up to **260.8 Mbps** WireGuard and **208.8 Mbps** OpenVPN DCO).

---

## 8. Dual-Bank Boot Inspector & Switcher (`vmg8825-bootbank`)

The POSIX `sh` utility [`scripts/vmg8825-bootbank`](../scripts/vmg8825-bootbank) (installed on the router at `/usr/bin/vmg8825-bootbank`) provides read-only inspection of both Broadcom CFE-ROM NAND banks (`vmg8825-bootbank status`) and a wrap-safe bank switcher (`vmg8825-bootbank switch [--dry-run] [--yes]`) that verifies `cferam.XXX` and `vmlinux.lz` on `firmware_backup` read-only and lowers only the isolated active `bootfs` `cferam.XXX` (`bak - 1`, or `999` if `bak == 000`) while leaving `firmware_backup` 100% untouched. See [docs/TINKERING_AND_HARDWARE.md](TINKERING_AND_HARDWARE.md#e-dual-bank-boot-inspector--switcher-vmg8825-bootbank) for full CLI usage and examples.

---

## 9. Related Documentation

- **[docs/OVERCLOCKING.md](OVERCLOCKING.md)** — Full overclocking workflow, silicon lottery testing (`bcm63138_oc.c`), and Reset-button recovery.
- **[docs/TINKERING_AND_HARDWARE.md](TINKERING_AND_HARDWARE.md)** — NAND MTD layout, CFE serial console, PCIe/DSA/SFP/GPIO map, and `vmg8825-diag`.
- **[docs/CONTRIBUTING_AND_PORTING.md](CONTRIBUTING_AND_PORTING.md)** — Local builds (`./build.sh`), SFP SerDes roadmap, and upstreaming plan.
