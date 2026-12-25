# VMG8828-B50B board (calibration) file generator

The BCM43664 radios on this board have **no calibration of their own**:

```
Neither SPROM nor OTP has valid image
wl:srom/otp not programmed, using main memory mapped srom info (wombo board)
```

Stock firmware therefore builds a **590-word SROM** in the host and hands it to each dongle,
patching it per radio (`patching SROM using 5G patch` / `2.4G patch`). Without that data
`brcmfmac` still works, but the radios run uncalibrated — measured **~10 dB weaker on 2.4 GHz**
on this hardware.

This script rebuilds the equivalent `brcmfmac` board file from **your own** stock firmware.
It is not redistributed here because the result derives from Zyxel firmware and contains
per-unit MAC addresses.

## What it needs (all from your own device)

| Input | Where it comes from |
|---|---|
| `dhd.ko` | stock rootfs: `/lib/modules/3.4.11/dhd.ko` — provides the field layout (`wl.ko` has a different, incomplete one) |
| `bcm43664_map.bin` | stock rootfs: `/etc/wlan/bcm43664_map.bin` |
| decompressed `vmlinux` | stock rootfs `/vmlinux.lz` = 20-byte BRCM header + LZMA stream, so `dd if=vmlinux.lz bs=1 skip=20 \| xz --format=lzma -d > stockkernel.bin` |

Extract them from a stock image with `jefferson` or by mounting the stock bank read-only.

## Usage

```sh
VMG_KO=/path/dhd.ko \
VMG_MAP=/path/bcm43664_map.bin \
VMG_KERNEL=/path/stockkernel.bin \
VMG_OUT=brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt \
python3 mk2.py
```

Optional: `VMG_MAC_5G` / `VMG_MAC_2G` add `macaddr=` lines. **Leave them unset** for a reusable
image — `05-fix-wifi-mac` derives the MACs from `cferom` at first boot, which is preferable to
baking one unit's identities into a file.

Install the result as
`/lib/firmware/brcm/brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt` and re-probe the radios
(`echo 0000:01:00.0 > /sys/bus/pci/drivers/brcmfmac/unbind`, then `bind`).

## Expected output

Two scoped sections in one file — `pcie/1/1/` for the 5 GHz radio (slot `0000`, `devid=0x43c5`)
and `pcie/2/1/` for 2.4 GHz (slot `0001`, `devid=0x43c4`). The two differ in about 397 of 590
words, which is expected: they are separate calibration patches.

Verification: on this board the generated file matches the stock kernel's patched SROM dump
word for word (see `coldboot.log`: `=srom[000]` … lines, 74 lines per radio).

## Caveats

- The kernel addresses used to locate the two patch lists (`0xc04fc41c` 5G, `0xc04fbdc0` 2.4G)
  are specific to **stock V5.17 for this model**. Another firmware version will need new
  addresses; the script fails loudly on a `devid` mismatch, which is the intended tripwire.
- The output is per-model, not universal: it is calibration for `BCM43664/4` with this board's
  FEM and antenna configuration.
