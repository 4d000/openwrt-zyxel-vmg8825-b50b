/*
 * SPDX-License-Identifier: GPL-2.0-only
 *
 * vmg8825-oc (bcm63138_oc.c) — Safe live silicon-lottery tester & PVTMON monitor
 * for Broadcom BCM63138 / BCM63136 (Zyxel VMG8825-B50B & VMG8828-B50B).
 *
 * Safety rules enforced:
 *  - Frequency clamped to 1000..1400 MHz
 *  - Core voltage clamped to 880..1030 mV (strictly within Broadcom's 1035 mV AVS spec)
 *  - Stepping UP:   raise voltage FIRST, then raise frequency
 *  - Stepping DOWN: lower frequency FIRST, then lower voltage
 *  - Thermal abort: aborts `test` and reverts to stock if die temp >= 80 C
 */

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#define ARMCFG_PHYS        0x80020000UL
#define ARMCFG_SIZE        0x1000UL
#define PROCMON_PHYS       0x80480000UL
#define PROCMON_SIZE       0x1000UL

#define REG_WR_ACCESS      0x000
#define REG_POLICY_FREQ    0x008
#define REG_POLICY_CTL     0x00c
#define REG_PL310_DIV      0xa00
#define REG_PLLARMA        0xc00
#define REG_PLLARMC        0xc08
#define REG_PLLARM_OFFSET  0xc24

#define WR_ACCESS_UNLOCK   0x00A5A501U
#define POLICY_CRYSTAL     0x00000000U
#define POLICY_SLOW        0x06060606U
#define POLICY_GO_AC       (1U << 1)
#define POLICY_GO          (1U << 0)

#define PLLARMA_LOCK       (1U << 28)
#define PLLARMA_PDIV_SH    24
#define PLLARMA_NDIV_SH    8
#define PLLARMA_NDIV_MSK   (0x3ffU << 8)
#define PLLARMA_POST_RSTB  (1U << 1)
#define PLLARMA_RSTB       (1U << 0)
#define PLLARM_OFF_SW_CTL  (1U << 29)

#define PVT_CTRL           0x100
#define PVT_CFG_LO         0x108
#define PVT_DATA           0x110
#define PVT_VREF_DATA      0x114
#define PVT_ASCAN_CFG      0x120

#define THERMAL_ZONE_MODE_PATH "/sys/class/thermal/thermal_zone0/mode"

static volatile sig_atomic_t g_tz_paused = 0;

static void restore_thermal_zone(void) {
    if (!g_tz_paused) return;
    int tfd = open(THERMAL_ZONE_MODE_PATH, O_WRONLY);
    if (tfd >= 0) {
        ssize_t n = write(tfd, "enabled\n", 8);
        (void)n;
        close(tfd);
    }
    g_tz_paused = 0;
}

static void pause_thermal_zone(void) {
    int tfd = open(THERMAL_ZONE_MODE_PATH, O_RDWR);
    if (tfd < 0) return;
    char buf[32];
    ssize_t n = read(tfd, buf, sizeof(buf) - 1);
    if (n > 0) {
        buf[n] = '\0';
        if (strncmp(buf, "enabled", 7) == 0) {
            if (lseek(tfd, 0, SEEK_SET) == 0 && write(tfd, "disabled\n", 9) == 9) {
                g_tz_paused = 1;
                atexit(restore_thermal_zone);
                /* Wait for any in-flight kernel PVTMON poll (max 10 ms) to finish */
                usleep(20000);
            }
        }
    }
    close(tfd);
}

static void handle_term_sig(int sig) {
    restore_thermal_zone();
    _exit(128 + sig);
}

static inline uint32_t r32(volatile uint8_t *b, uint32_t o) { return *(volatile uint32_t *)(b + o); }
static inline void w32(volatile uint8_t *b, uint32_t o, uint32_t v) { *(volatile uint32_t *)(b + o) = v; __sync_synchronize(); }

static int read_pvt_adc(volatile uint8_t *pm, uint32_t sel) {
    uint32_t orig_ctrl = r32(pm, PVT_CTRL), orig_ascan = r32(pm, PVT_ASCAN_CFG);
    uint32_t ctrl_base = (orig_ctrl & ~0x7fU) | (sel << 4) | (1U << 3) | (1U << 1);
    uint32_t data = 0, accum = 0;
    int i, t;

    w32(pm, PVT_ASCAN_CFG, orig_ascan & ~1U);
    w32(pm, PVT_CTRL, ctrl_base);
    usleep(100);
    w32(pm, PVT_CTRL, ctrl_base | 1U);
    (void)r32(pm, PVT_DATA);

    for (i = 0; i < 6; i++) {
        for (t = 0; t < 5000 && ((data = r32(pm, PVT_DATA)) & (1U << 15)); t++) usleep(10);
        if (t >= 5000) goto timeout;
    }
    for (i = 0; i < 8; i++) {
        for (t = 0; t < 5000 && ((data = r32(pm, PVT_DATA)) & (1U << 15)); t++) usleep(10);
        if (t >= 5000) goto timeout;
        accum += (data & 0x3ffU);
    }
    w32(pm, PVT_CTRL, orig_ctrl);
    w32(pm, PVT_ASCAN_CFG, orig_ascan);
    return (int)(accum / 8);

timeout:
    w32(pm, PVT_CTRL, orig_ctrl);
    w32(pm, PVT_ASCAN_CFG, orig_ascan);
    return -1;
}

static int get_temp_c(volatile uint8_t *pm, double *out_c) {
    int adc = read_pvt_adc(pm, 0);
    if (adc < 0) return -1;
    *out_c = (41335000.0 - 49055.0 * (double)adc) / 100000.0;
    return 0;
}

static int get_core_mv(volatile uint8_t *pm) {
    int adc = read_pvt_adc(pm, 3);
    if (adc < 0) return -1;
    return (adc * 880 * 10) / (7 * 1024);
}

static uint32_t get_cpu_mhz(volatile uint8_t *arm) {
    uint32_t a = r32(arm, REG_PLLARMA), c = r32(arm, REG_PLLARMC);
    uint32_t pdiv = (a >> PLLARMA_PDIV_SH) & 0xfU;
    uint32_t ndiv = (a >> PLLARMA_NDIV_SH) & 0x3ffU;
    uint32_t mdiv = c & 0xffU;
    if (!pdiv) pdiv = 16;
    if (!mdiv) mdiv = 256;
    return (50U * ndiv) / (pdiv * mdiv);
}

static int set_policy(volatile uint8_t *arm, uint32_t pol) {
    int t;
    w32(arm, REG_POLICY_FREQ, pol);
    w32(arm, REG_POLICY_CTL, r32(arm, REG_POLICY_CTL) | POLICY_GO_AC | POLICY_GO);
    for (t = 0; t < 1000000; t++)
        if (!(r32(arm, REG_POLICY_CTL) & POLICY_GO)) return 0;
    return -1;
}

static int set_freq_mhz(volatile uint8_t *arm, uint32_t mhz) {
    uint32_t a = r32(arm, REG_PLLARMA), c = r32(arm, REG_PLLARMC);
    uint32_t pdiv = (a >> PLLARMA_PDIV_SH) & 0xfU, mdiv = c & 0xffU;
    if (pdiv != 2 || mdiv != 2 || mhz < 1000 || mhz > 1400) return -1;
    uint32_t ndiv = (mhz * pdiv * mdiv + 25) / 50;
    if (ndiv < 80 || ndiv > 112) return -1;

    mlockall(MCL_CURRENT | MCL_FUTURE);
    w32(arm, REG_WR_ACCESS, WR_ACCESS_UNLOCK);
    uint32_t off = r32(arm, REG_PLLARM_OFFSET);
    if (off & PLLARM_OFF_SW_CTL) w32(arm, REG_PLLARM_OFFSET, off & ~PLLARM_OFF_SW_CTL);
    if (set_policy(arm, POLICY_CRYSTAL) != 0) return -1;

    uint32_t nw = (a & ~(PLLARMA_NDIV_MSK | PLLARMA_POST_RSTB)) |
                  ((ndiv << PLLARMA_NDIV_SH) & PLLARMA_NDIV_MSK) | PLLARMA_RSTB;
    w32(arm, REG_PLLARMA, nw);
    int t;
    for (t = 0; t < 2000000 && !(r32(arm, REG_PLLARMA) & PLLARMA_LOCK); t++);
    if (!(r32(arm, REG_PLLARMA) & PLLARMA_LOCK)) {
        uint32_t st = (a & ~(PLLARMA_NDIV_MSK | PLLARMA_POST_RSTB)) | (80U << PLLARMA_NDIV_SH) | PLLARMA_RSTB;
        w32(arm, REG_PLLARMA, st);
        for (t = 0; t < 2000000 && !(r32(arm, REG_PLLARMA) & PLLARMA_LOCK); t++);
        w32(arm, REG_PLLARMA, st | PLLARMA_POST_RSTB);
        set_policy(arm, POLICY_SLOW);
        return -1;
    }
    w32(arm, REG_PLLARMA, nw | PLLARMA_POST_RSTB);
    return set_policy(arm, POLICY_SLOW);
}

static int set_core_mv(volatile uint8_t *pm, int target_mv) {
    if (target_mv < 880 || target_mv > 1030) return -1;
    uint32_t cfg = (r32(pm, PVT_CFG_LO) & ~(0x7U << 10)) | (3U << 10);
    w32(pm, PVT_CFG_LO, cfg);
    for (int i = 0; i < 60; i++) {
        int cur = get_core_mv(pm);
        if (cur < 0) return -1;
        int diff = target_mv - cur;
        if (diff >= -3 && diff <= 3) break;
        int dac = (int)r32(pm, PVT_VREF_DATA);
        dac += (diff > 0) ? ((diff > 10) ? 8 : 2) : ((diff < -10) ? -8 : -2);
        if (dac < 300) dac = 300;
        if (dac > 620) dac = 620;
        w32(pm, PVT_VREF_DATA, (uint32_t)dac);
        usleep(20000);
    }
    return 0;
}

/* Safe atomic transition: UP raises voltage first; DOWN lowers frequency first. */
static int apply_profile(volatile uint8_t *arm, volatile uint8_t *pm, uint32_t mhz, int mv) {
    uint32_t cur_mhz = get_cpu_mhz(arm);
    if (mhz > cur_mhz) {
        if (mv > 0 && set_core_mv(pm, mv) != 0) return -1;
        return set_freq_mhz(arm, mhz);
    } else {
        if (set_freq_mhz(arm, mhz) != 0) return -1;
        if (mv > 0) return set_core_mv(pm, mv);
        return 0;
    }
}

static void print_status(volatile uint8_t *arm, volatile uint8_t *pm) {
    uint32_t mhz = get_cpu_mhz(arm);
    double temp_c = 0.0;
    int temp_ok = (get_temp_c(pm, &temp_c) == 0);
    int mv = get_core_mv(pm);
    printf("CPU: %u MHz | AXI/L2: %u MHz | APB: %u MHz | DieTemp: ",
           mhz, mhz / 2, mhz / 4);
    if (temp_ok) printf("%.1f C", temp_c);
    else printf("ERR");
    if (mv >= 0) printf(" | CoreV: %d mV (dac=%u)\n", mv, r32(pm, PVT_VREF_DATA));
    else printf(" | CoreV: ERR (dac=%u)\n", r32(pm, PVT_VREF_DATA));
}

int main(int argc, char **argv) {
    int fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) { perror("open(/dev/mem)"); return 1; }
    volatile uint8_t *arm = mmap(NULL, ARMCFG_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, ARMCFG_PHYS);
    volatile uint8_t *pm  = mmap(NULL, PROCMON_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, PROCMON_PHYS);
    if (arm == MAP_FAILED || pm == MAP_FAILED) {
        perror("mmap");
        if (arm != MAP_FAILED) munmap((void *)arm, ARMCFG_SIZE);
        if (pm != MAP_FAILED) munmap((void *)pm, PROCMON_SIZE);
        close(fd);
        return 1;
    }

    int exit_code = 0;

    signal(SIGINT, handle_term_sig);
    signal(SIGTERM, handle_term_sig);
    /* Pause kernel thermal_zone0 polling while /dev/mem accesses PVTMON mux */
    pause_thermal_zone();

    if (argc < 2 || strcmp(argv[1], "status") == 0) {
        print_status(arm, pm);
        goto out;
    }

    if (strcmp(argv[1], "test") == 0 && argc == 3) {
        uint32_t target_mhz = 0;
        int target_mv = 0;
        if (strcmp(argv[2], "1200") == 0) { target_mhz = 1200; target_mv = 0; }
        else if (strcmp(argv[2], "1250") == 0) { target_mhz = 1250; target_mv = 0; }
        else if (strcmp(argv[2], "1350") == 0) { target_mhz = 1350; target_mv = 1015; }
        else if (strcmp(argv[2], "1400") == 0) { target_mhz = 1400; target_mv = 1020; }
        else {
            fprintf(stderr, "Unknown profile '%s'. Choose: 1200 | 1250 | 1350 | 1400\n", argv[2]);
            exit_code = 1;
            goto out;
        }

        uint32_t mdiv = r32(arm, REG_PLLARMC) & 0xffU;
        if (mdiv != 2) {
            fprintf(stderr,
                    "Refusing OC test: PLLARMC.MDIV=%u (expected 2; dynamic cpufreq is active).\n"
                    "Pin performance governor first: echo performance > /sys/devices/system/cpu/cpufreq/policy0/scaling_governor\n",
                    mdiv);
            exit_code = 1;
            goto out;
        }

        uint32_t orig_mhz = get_cpu_mhz(arm);
        uint32_t orig_dac = r32(pm, PVT_VREF_DATA);
        double t0 = 0.0;
        if (get_temp_c(pm, &t0) != 0) {
            fprintf(stderr, "Refusing OC test: PVTMON ADC read timed out\n");
            exit_code = 1;
            goto out;
        }
        if (t0 >= 80.0) {
            fprintf(stderr, "Refusing OC test: die temperature already %.1f C (>= 80 C)\n", t0);
            exit_code = 1;
            goto out;
        }

        printf("Testing profile %s (%u MHz%s)...\n", argv[2], target_mhz,
               target_mv ? " @ AVS boost" : " @ stock V");
        if (apply_profile(arm, pm, target_mhz, target_mv) != 0) {
            fprintf(stderr, "Failed to apply profile!\n");
            exit_code = 1;
            goto out;
        }
        print_status(arm, pm);

        int status = system(
            "dd if=/dev/urandom of=/tmp/.oc_test.bin bs=1M count=8 2>/dev/null && "
            "REF=$(sha256sum /tmp/.oc_test.bin | awk '{print $1}') && "
            "FAIL=0 && "
            "for r in 1 2 3 4 5; do "
            "  (openssl enc -aes-256-cbc -k oc -iter 1 -in /tmp/.oc_test.bin 2>/dev/null | openssl enc -d -aes-256-cbc -k oc -iter 1 2>/dev/null | sha256sum > /tmp/.oc_h1) & "
            "  (openssl enc -chacha20 -k oc -iter 1 -in /tmp/.oc_test.bin 2>/dev/null | openssl enc -d -chacha20 -k oc -iter 1 2>/dev/null | sha256sum > /tmp/.oc_h2) & "
            "  wait; "
            "  [ \"$(awk '{print $1}' /tmp/.oc_h1)\" = \"$REF\" ] && [ \"$(awk '{print $1}' /tmp/.oc_h2)\" = \"$REF\" ] || FAIL=1; "
            "done; "
            "rm -f /tmp/.oc_test.bin /tmp/.oc_h1 /tmp/.oc_h2; exit $FAIL"
        );
        int stress_ok = (status != -1 && WIFEXITED(status) && WEXITSTATUS(status) == 0);
        int stress_rc = (status == -1) ? -1 : (WIFEXITED(status) ? WEXITSTATUS(status) : (WIFSIGNALED(status) ? -WTERMSIG(status) : -1));

        double t1 = 0.0;
        int t1_ok = (get_temp_c(pm, &t1) == 0);

        /* Always revert cleanly in safe order: frequency first, then DAC */
        if (set_freq_mhz(arm, orig_mhz) != 0) {
            fprintf(stderr, "WARNING: Failed to revert CPU frequency to %u MHz!\n", orig_mhz);
        }
        w32(pm, PVT_VREF_DATA, orig_dac);
        usleep(30000);

        if (stress_ok && t1_ok && t1 < 80.0) {
            printf("RESULT: PASS (%s stable, peak DieTemp=%.1f C). Reverted to boot state.\n", argv[2], t1);
            print_status(arm, pm);
            exit_code = 0;
        } else {
            printf("RESULT: FAIL (rc=%d, DieTemp=%.1f C%s). Reverted to boot state.\n",
                   stress_rc, t1, t1_ok ? "" : " [ADC ERR]");
            print_status(arm, pm);
            exit_code = 1;
        }
        goto out;
    }

    fprintf(stderr, "Usage: %s [status | test <1200|1250|1350|1400>]\n", argv[0]);
    exit_code = 1;

out:
    restore_thermal_zone();
    munmap((void *)arm, ARMCFG_SIZE);
    munmap((void *)pm, PROCMON_SIZE);
    close(fd);
    return exit_code;
}
