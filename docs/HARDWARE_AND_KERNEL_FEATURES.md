# Hardware & Kernel Features Tracker (VMG8825-B50B & VMG8828-B50B)

Central technical reference and implementation tracker for custom Linux 6.18 kernel drivers, clock/power management, hardware sensors, and front-panel LED utilities on the **Broadcom BCM63138 / BCM63136** (`bcm63xx_arm`) port for **Zyxel VMG8825-B50B** and **Zyxel VMG8828-B50B**.

---

## 1. Feature Status Matrix

| Feature | Patch / Tool | Status | Notes |
| :--- | :--- | :---: | :--- |
| **4-Core Runner Hardware NAT (`bcm63138_rdp`)** | `bcm63138_rdp` + `nf_flow_table` | **Live-Tested** | 940+ Mbps LAN/WAN NAT at ~6–7% CPU |
| **Boot-Time Zero-Drift Overclocking** | [`714-clk-bcm-iproc-armpll-bcm63138-overclock.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/714-clk-bcm-iproc-armpll-bcm63138-overclock.patch) | **Live-Tested** | `stock` (1000 MHz), `oc1250` (stock V), `oc1400` (1020 mV AVS); Reset-button safe-boot; pre-built releases + `vmg8825-upgrade --oc` |
| **Live PVTMON `hwmon` Sensor Driver** | [`715-hwmon-add-bcm63138-pvtmon.patch`](../openwrt-overlay/target/linux/bcm63xx_arm/patches-6.18/715-hwmon-add-bcm63138-pvtmon.patch) | **Implemented** | Cross-compiled (`W=1`, 0 warnings) & integrated in `bcm63138.dtsi` + `config-6.18`; exposes SoC die temp + `1VD` core rail via `/sys/class/hwmon/` |
| **Custom LED Indicators & Thermal Alert** | [`scripts/vmg8825-leds`](../scripts/vmg8825-leds) (`/usr/bin/vmg8825-leds`) | **Implemented** | Presets (`default`, `wireguard`, `usb`) + cron-ready `thermal-check` reading `bcm63138_pvtmon` |
| **50 MHz `periph_clk` Clocksource** | `716-clocksource-bcm63138-periph-timer.patch` | **Queued** | Cross-compiled (`W=1`, 0 warnings); Timer Channel 3 (`0xfffe8080`, 30-bit 50 MHz, rating 350); staged for integration & live-boot test |
| **Dynamic `cpufreq` Scaling (`PLLARMC.MDIV`)** | `717-clk-bcm63138-armpll-cpufreq.patch` | **Queued** | Cross-compiled (`W=1`, 0 warnings); 3 dynamic OPPs (50% / 67% / 100% of boot clock); requires `716` + disabling `arm_global_timer` |
| **SFP Cage SerDes Link** | `bcm63138` SerDes / `port@7` | **Planned (Deferred)** | I2C EEPROM/DOM probing (`kmod-sfp`) works; SerDes bring-up deferred until SFP transceiver hardware is available for testing |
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

### LuCI Thermal & Voltage Graphs (`collectd` / `luci-app-statistics`)
Because `bcm63138_pvtmon` registers as a standard Linux `hwmon` device, it integrates directly with `lm-sensors` and LuCI Statistics:
```sh
apk update
apk add lm-sensors luci-app-statistics collectd-mod-sensors
/etc/init.d/collectd enable && /etc/init.d/collectd restart
```
Then open **LuCI → Statistics → Setup → General Plugins → Sensors** (enable `sensors`), save & apply, and view live die temperature and core voltage history under **Statistics → Graphs → Sensors**.

---

## 4. Dynamic `cpufreq` & 50 MHz Peripheral Clocksource (`716` / `717`)

> [!NOTE]
> **Status: Queued (Cross-Compiled, Pending Hardware Live-Boot Test).**
> Both patches apply with zero fuzz on top of `714` against Linux `6.18.60` and cross-compile with `W=1` (0 errors, 0 warnings). They are staged outside the default image until live-boot testing on VMG8825-B50B hardware verifies `sched_clock`, `udelay`, and `cpufreq` transitions under load.

### Why a Separate Clocksource Is Required
On BCM63138, `arm_global_timer` and `arm_twd_timer` both derive from `axi_clk = armpll / 2`. If `armpll` scales dynamically at runtime:
1. `arm_global_timer`'s `gt_clk_rate_change_cb()` returns `NOTIFY_BAD` on `PRE_RATE_CHANGE` whenever `axi_clk` drops below the boot rate (`psv=1`), vetoing `clk_set_rate()` with `-EBUSY`.
2. Even without the veto, changing `arm_global_timer`'s input clock would cause wall-clock drift and break `sched_clock` / `udelay`.

### Architecture (`716` + `717`)
1. **50 MHz `periph_clk` Clocksource (`716-clocksource-bcm63138-periph-timer.patch`):**
   - Adds `drivers/clocksource/timer-bcm63138-periph.c` (`CONFIG_BCM63138_PERIPH_TIMER`).
   - Uses **Timer Channel 3** in `TIMR_PHYS_BASE = 0xfffe8080` (`TimerCtl3` `+0x0c`, `TimerCnt3` `+0x1c`, `TimerMask` `+0x20` bit 3 masked, `TimerInts` `+0x24` bit 3 cleared).
   - **Zero conflict** with `bcm7038_wdt` (`+0x28..+0x2f`) or `syscon-reboot` (`SoftRst` at `+0x34`); uses `of_iomap()` without exclusive `request_mem_region()`.
   - Runs off fixed **50 MHz `periph_clk`** (independent of `armpll`): 30-bit free-running counter (20 ns resolution, 21.47 s wrap), **rating 350** (outranks `arm_global_timer`'s 300).
   - Self-verifying init probe confirms Timer 3 ticks and auto-detects up vs. down count direction.
   - Registers **clocksource**, **`sched_clock`**, and a wrap-safe **ARM `delay_timer`** (`raw_30bit << 2` at `4 * rate = 200 MHz`, 5 ns resolution, preventing 30-bit wrap glitches in `arch/arm/lib/delay.c`).
2. **Dynamic `PLLARMC.MDIV` `cpufreq` (`717-clk-bcm63138-armpll-cpufreq.patch`):**
   - Extends `drivers/clk/bcm/clk-iproc-armpll.c` with `.determine_rate` and `.set_rate` for `brcm,bcm63138-armpll`, scaling `PLLARMC.MDIV` (`2..10`) inside `stop_machine()` with `WR_ACCESS` (`0x00a5a501`), matching Broadcom SDK `clk-bcm63xx.c`.
   - Adds `drivers/cpufreq/bcm63138-cpufreq.c` (`CONFIG_ARM_BCM63138_CPUFREQ`):
     - Dynamically derives **3 OPPs** (`MDIV = 4, 3, 2` → **50% / 67% / 100%** of the active boot frequency) via `clk_get_rate()` + `clk_round_rate()` — automatically adapting to:
       - **Stock:** `500 / 667 / 1000 MHz`
       - **OC1250:** `625 / 833 / 1250 MHz`
       - **OC1400:** `700 / 933 / 1400 MHz`
       - **Reset safe-boot:** `500 / 667 / 1000 MHz`
     - Shared dual-core policy (`policy0`, `affected_cpus = 0 1`, `transition_latency = 50 µs`).
     - Safety guard refuses to register (`-EBUSY`) if `arm_global_timer` is still active.
   - **`smp_twd.c` Compatibility:** `local_timer` (`arm,cortex-a9-twd-timer`, rating 350) already registers `twd_clk_nb` on `axi_clk` (`armpll / 2`), automatically updating per-CPU clockevents on `POST_RATE_CHANGE`. All UART/WDT/DMA peripherals run off fixed 50 MHz `periph_clk`.

### Critical Integration Caveats
- **`arm_global_timer` MUST be disabled** when enabling `cpufreq` (`# CONFIG_ARM_GLOBAL_TIMER is not set` and `# CONFIG_CLKSRC_ARM_GLOBAL_TIMER_SCHED_CLOCK is not set`, or `global_timer { status = "disabled"; }` in DT), both to avoid its `PRE_RATE_CHANGE` `-EBUSY` veto and so `sched_clock` / `delay_timer` stay on the 50 MHz `periph_clk` timer.
- **Required `config-6.18` knobs when enabling:**
  - Disable `CONFIG_ARM_GLOBAL_TIMER` and `CONFIG_CLKSRC_ARM_GLOBAL_TIMER_SCHED_CLOCK`.
  - Enable `CONFIG_BCM63138_PERIPH_TIMER=y`, `CONFIG_CPU_FREQ=y`, `CONFIG_ARM_BCM63138_CPUFREQ=y`, and governors (`CONFIG_CPU_FREQ_GOV_ONDEMAND=y`, `CONFIG_CPU_FREQ_GOV_SCHEDUTIL=y`, `CONFIG_CPU_FREQ_DEFAULT_GOV_ONDEMAND=y`).
- **Optional DT tidy-up:** Add `clocks = <&periph_clk>;` to `timer@80` and `always-on;` to `local_timer` in `bcm63138.dtsi`.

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
| `green:sfp` | `gpio0 20` | Unused (SFP disabled) | Available spare LED on both boards |
| `green:lan1`–`green:lan4` | `leds@10`–`13` | Back-panel LAN1–LAN4 | Per-port `netdev` (`link tx rx`) |
| `green:lan-aggregate-link` / `-act` | `gpio0 23` / `24` | Front "LAN" aggregate | Multiplexed on VMG8828 |
| `green:wlan-2g` / `green:wlan-5g` | `brcmfmac` | Front Wi-Fi 2.4G / 5G | On VMG8828: `green:wlan-5g_1` (2.4G lamp) & `green:wlan-5g` (5G lamp) |
| `red:wps-2g` / `red:wps-5g` | `gpio1 5` / `4` | Off | WPS indicators |

### Usage & Presets

```sh
# 1. Inspect all LEDs, active triggers, and live PVTMON SoC temperature:
vmg8825-leds status

# 2. Bind an unused front-panel LED to WireGuard tunnel activity (link+tx+rx):
vmg8825-leds preset wireguard           # Uses wg0 on green:dsl (VMG8825) / green:phone (VMG8828)
vmg8825-leds preset wireguard wg1 green:sfp   # Custom interface and LED

# 3. Bind an unused front-panel LED to USB / disk activity:
#    (Uses usbport if kmod-ledtrig-usbport is installed, else disk-activity / usb-host)
vmg8825-leds preset usb
vmg8825-leds preset usb green:sfp

# 4. Run a one-shot thermal check (blinks red:wan-online at 200ms/200ms if >= 75 C):
vmg8825-leds thermal-check 75

# 5. Restore standard OpenWrt LED triggers:
vmg8825-leds preset default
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

## 6. Related Documentation

- **[docs/OVERCLOCKING.md](OVERCLOCKING.md)** — Full overclocking workflow, silicon lottery testing (`bcm63138_oc.c`), and Reset-button recovery.
- **[docs/TINKERING_AND_HARDWARE.md](TINKERING_AND_HARDWARE.md)** — NAND MTD layout, CFE serial console, PCIe/DSA/SFP/GPIO map, and `vmg8825-diag`.
- **[docs/CONTRIBUTING_AND_PORTING.md](CONTRIBUTING_AND_PORTING.md)** — Local builds (`./build.sh`), SFP SerDes roadmap, and upstreaming plan.


---

## LuCI Live Graphs (Temperature, Core Voltage & CPU Frequency)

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

Open **LuCI → Statistics → Graphs** to view live historical charts for **Sensors** (`SoC Die` °C + `1VD Core` V) and **CPU Frequency** (`700 / 933 / 1400 MHz`).

For a quick CLI readout via `lm-sensors`:
```text
$ sensors
bcm63138_pvtmon-isa-80480100
Adapter: ISA adapter
1VD Core:      1.02 V
SoC Die:      +48.4°C  (high = +118.5°C, crit = +133.2°C)
```

---

## Real-World Benefits & Trade-Offs of Variable Clock (`cpufreq`)

Because Broadcom's **4-core Runner HW NAT** handles standard Gigabit LAN/WAN routing off-CPU, the ARM Cortex-A9 cores spend **90–95%+ of daily uptime nearly idle**.

- **Cooler 24/7 idle operation & hardware longevity:** Under `ondemand` (default), the CPU and L2 cache drop to **50% clock** (`500 MHz` stock, `625 MHz` OC1250, `700 MHz` OC1400) at idle, cutting dynamic switching power ($P_{\text{dyn}} \propto f \cdot V^2$) roughly in half inside the passively cooled enclosure.
- **Instant full-speed burst:** Under WireGuard, OpenVPN, SQM/CAKE, AdGuard Home, USB/Samba, or LuCI load, `ondemand` scales immediately to **100% clock** (`1000` / `1250` / `1400 MHz`) and drops back when idle.
- **Zero clock drift & zero HW NAT impact:** `bcm63138_periph_timer` runs off the independent 50 MHz `periph_clk` (verified `0.00%` drift across `700 / 933 / 1400 MHz`), and Runner HW NAT operates on its own clock domain.
- **Trade-off (when to pin `performance`):** Each `PLLARMC.MDIV` step executes inside `stop_machine()` (~50 µs brief pause across both cores). For normal routing, VPN, and NAS use this is imperceptible; if you run ultra-latency-sensitive **software-only** SQM/CAKE at high line rates and want zero transition jitter, switch live to `performance` without rebooting:
  ```sh
  echo performance > /sys/devices/system/cpu/cpufreq/policy0/scaling_governor
  ```
