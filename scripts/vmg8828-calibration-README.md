# VMG8828-B50B board (calibration) file

The BCM43664 radios on this board have **no calibration of their own**:

```
Neither SPROM nor OTP has valid image
wl:srom/otp not programmed, using main memory mapped srom info (wombo board)
```

Stock firmware therefore builds a **590-word SROM** in the host and patches it per radio
(5 GHz device `0x43c5`, 2.4 GHz `0x43c4`). Without that data `brcmfmac` still works, but the
radios run uncalibrated — measured **~10 dB weaker on 2.4 GHz** on this hardware.

`vmg8828_calibration.py` rebuilds the equivalent `brcmfmac` board file from **your own** stock
firmware. It is not shipped here because the result derives from Zyxel firmware and, if MACs are
included, from one unit's identity.

## Usage

### Option 1 — Directly from a VMG8828-B50B OEM `.bin` (Recommended, Zero Extra Tools)

```sh
python3 vmg8828_calibration.py \
    --oem /path/to/vmg8828_oem_abrf.bin \
    -o    brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt
```

### Option 2 — From Pre-Extracted Stock Files

| Input | Where it comes from |
|---|---|
| `dhd.ko` | stock rootfs `/lib/modules/3.4.11/dhd.ko` — holds the field layout (`wl.ko` has an incomplete one) |
| `bcm43664_map.bin` | stock rootfs `/etc/wlan/bcm43664_map.bin` |
| decompressed `vmlinux` | stock `/vmlinux.lz` is a 20-byte BRCM header + LZMA stream: `dd if=vmlinux.lz bs=1 skip=20 \| xz --format=lzma -d > stockkernel.bin` |

Extract them with `jefferson`, or by mounting the stock bank read-only:

```sh
python3 vmg8828_calibration.py \
    --ko     dhd.ko \
    --map    bcm43664_map.bin \
    --kernel stockkernel.bin \
    -o       brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt
```

Optional `--mac-5g` / `--mac-2g` add `macaddr=` lines. **Leave them out** for a reusable image:
`05-fix-wifi-mac` derives the MACs from `cferom` at first boot.

Install the result as `/lib/firmware/brcm/brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt` (and add
that path to `/etc/sysupgrade.conf` so it persists across upgrades), then re-probe the radios
(`echo 0000:01:00.0 > /sys/bus/pci/drivers/brcmfmac/unbind`, then `bind`) or reboot.

## Output

Two scoped sections in one file: `pcie/1/1/` for 5 GHz (slot `0000`, `devid=0x43c5`) and
`pcie/2/1/` for 2.4 GHz (slot `0001`, `devid=0x43c4`). They differ in about 397 of 590 words —
they are separate calibration patches, not duplicates.

## Caveats

- The two kernel addresses (`0xC04FC41C` / `0xC04FBDC0`) and `dhd.ko` field offsets have been verified identical across Zyxel `VMG8828-B50B` **`V5.13(ABRF.0)b5`**, **`V5.16(ABRF.0)b4`**, and **`V5.17(ABRF.0)b4`** (all Broadcom SDK `4.16L.05` / Linux `3.4.11`), producing byte-identical output. Any unknown firmware whose layout differs fails the `devid` assertion instead of producing a wrong file.
- The result is calibration for `BCM43664/4` with this board's FEM and antenna configuration; it
  is not portable to other BCM43664 designs.
