#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
#
# Build a brcmfmac board (NVRAM) file for the Zyxel VMG8828-B50B from the user's own
# stock firmware.
#
# The BCM43664 radios report "Neither SPROM nor OTP has valid image": the host must supply
# the 590-word SROM, and stock firmware patches it per radio (5 GHz device 0x43c5,
# 2.4 GHz device 0x43c4). The field layout lives in the stock dhd.ko, the base table in
# /etc/wlan/bcm43664_map.bin, and the per-radio patches in the stock kernel.
#
# Required inputs, all extracted from the user's own firmware:
#   --ko      /lib/modules/3.4.11/dhd.ko            (wl.ko has an incomplete layout)
#   --map     /etc/wlan/bcm43664_map.bin
#   --kernel  decompressed /vmlinux.lz, e.g.
#             dd if=vmlinux.lz bs=1 skip=20 | xz --format=lzma -d > stockkernel.bin
#
# The output derives from Zyxel firmware and is meant to stay local.

import argparse
import struct
import sys

# Addresses of the two per-radio patch lists inside stock V5.17 for this model.
# A different firmware will fail the devid assertion below instead of producing junk.
PATCH_VA_5G = 0xC04FC41C
PATCH_VA_2G = 0xC04FBDC0
SROM_WORDS = 590
KERNEL_BASE = 0xC0008000

ANCHOR_NAMES = {
    "devid", "maxp5gb0a", "maxp2ga", "swctrlmap4_cfg", "pa5g40a",
    "maxp5gb0a0", "pa2ga", "rxgains5gmelnagaina",
}


def load_elf(path):
    data = open(path, "rb").read()
    shoff = struct.unpack_from("<I", data, 32)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
    sections = [list(struct.unpack_from("<10I", data, shoff + i * shentsize))
                for i in range(shnum)]
    strtab = sections[shstrndx][4]

    def name_at(off, table):
        end = data.find(b"\0", table + off)
        return data[table + off:end].decode("latin1") if 0 <= table + off < len(data) and end >= 0 else ""

    names = [name_at(s[0], strtab) for s in sections]
    return data, sections, names


class Firmware:
    """Parsed stock dhd.ko: sections, relocations and the field tables we need."""

    def __init__(self, path):
        self.data, self.sections, self.names = load_elf(path)
        self.relocations = self._relocations()
        self.tables = self._tables()

    def _relocations(self):
        data, sections = self.data, self.sections
        rel = {}
        for idx, sec in enumerate(sections):
            if sec[1] != 9:                      # SHT_REL
                continue
            target = sec[7]
            symtab = sections[sec[6]]
            for k in range(sec[5] // 8):
                off, info = struct.unpack_from("<II", data, sec[4] + k * 8)
                if info & 0xFF != 2:             # R_ARM_ABS32
                    continue
                _, val, _, _, _, shndx = struct.unpack_from(
                    "<IIIBBH", data, symtab[4] + (info >> 8) * 16)
                addend = struct.unpack_from("<I", data, sections[target][4] + off)[0]
                rel[(target, off)] = (shndx, val + addend)
        return rel

    def _cstr(self, sec, off):
        base = self.sections[sec][4] + off
        end = self.data.find(b"\0", base)
        return self.data[base:end].decode("latin1")

    def _entry(self, sec, off):
        _, mask, flags, field_off, fld_mask = struct.unpack_from(
            "<IIIHH", self.data, self.sections[sec][4] + off)
        reloc = self.relocations.get((sec, off))
        name = self._cstr(*reloc) if reloc else None
        return name, mask, flags, field_off, fld_mask

    def _table_at(self, sec, start):
        rows = []
        pos = start
        while pos + 16 <= self.sections[sec][5] and self._entry(sec, pos)[0] is not None:
            rows.append(self._entry(sec, pos))
            pos += 16
        return rows

    def _tables(self):
        out = {}
        for (sec, off), reloc in self.relocations.items():
            if self._cstr(*reloc) not in ANCHOR_NAMES:
                continue
            start = off
            while start >= 16 and self._entry(sec, start - 16)[0] is not None:
                start -= 16
            out[(sec, start)] = self._table_at(sec, start)
        return out


def build_fields(fw):
    """Flatten the common and per-path tables into (name, flags, [(word, mask)]) rows."""
    rodata = fw.names.index(".rodata")
    common = [x for x in fw.tables[(rodata, 0x6D8)] if x[1] & (1 << 13)]
    perpath = [x for x in fw.tables[(rodata, 0x36F8)] if x[1] & (1 << 13)]

    def walk(rows, base, suffix):
        i = 0
        while i < len(rows):
            name, flags = rows[i][0], rows[i][2]
            parts = []
            while True:
                _, _, part_flags, off, mask = rows[i]
                i += 1
                parts.append((base + off, mask, part_flags))
                if part_flags & 1 and i < len(rows) and rows[i][0] == "":
                    i += 1                        # unnamed row is the high half
                if not part_flags & 0x100:        # no continuation
                    break
            yield name + suffix, flags, parts

    fields = list(walk(common, 0, ""))
    for count, base in enumerate((256, 328, 400, 512)):
        fields += list(walk(perpath, base, str(count)))
    return fields


def decode(words, fields):
    values = {}
    for name, flags, parts in fields:
        if flags & 0xA0 or not name:              # NOVAR / MAC
            continue
        vals = []
        for off, mask, pf in parts:
            shift = (mask & -mask).bit_length() - 1
            if pf & 1:                            # 32-bit value: two words
                vals.append((words[off] | words[off + 1] << 16, 0xFFFFFFFF))
            else:
                vals.append(((words[off] & mask) >> shift, mask >> shift))
        if flags & 0x10:                          # country code: two ASCII chars
            v = vals[0][0]
            if v not in (0, 0xFFFF):
                values[name] = chr(v >> 8) + chr(v & 0xFF)
            continue
        # Skip fields the board never programmed; a 1-bit "1" is a real value.
        if not flags & 2 and all(v == m and m != 1 for v, m in vals):
            continue
        values[name] = ",".join(("0x%x" % v) if flags & 6 or v > 9 else str(v)
                                for v, _ in vals)
    values["sromrev"] = "13"
    return values


def read_radio(kernel, base_map, patch_va):
    words = list(struct.unpack("<%dH" % SROM_WORDS, base_map))
    offset = patch_va - KERNEL_BASE
    while True:
        field_off, val = struct.unpack_from("<HH", kernel, offset)
        offset += 4
        if (field_off == 0 and val == 0) or field_off >= SROM_WORDS:
            return words
        words[field_off] = val


def render(sections):
    lines = []
    for domain, values, mac in sections:
        values = dict(values, ledbh9="0x88")
        if mac:
            values["macaddr"] = mac                # omitted when not supplied
        lines += ["pcie/%d/1/%s=%s" % (domain, k, v) for k, v in values.items()]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ko", required=True, help="stock /lib/modules/3.4.11/dhd.ko")
    ap.add_argument("--map", required=True, help="stock /etc/wlan/bcm43664_map.bin")
    ap.add_argument("--kernel", required=True, help="decompressed stock vmlinux")
    ap.add_argument("-o", "--output", default="brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt")
    ap.add_argument("--mac-5g", default="", help="optional, otherwise comes from cferom")
    ap.add_argument("--mac-2g", default="", help="optional, otherwise comes from cferom")
    args = ap.parse_args()

    fw = Firmware(args.ko)
    fields = build_fields(fw)
    base_map = open(args.map, "rb").read()
    kernel = open(args.kernel, "rb").read()

    srom_5g = decode(read_radio(kernel, base_map, PATCH_VA_5G), fields)
    srom_2g = decode(read_radio(kernel, base_map, PATCH_VA_2G), fields)

    if srom_5g.get("devid") != "0x43c5" or srom_2g.get("devid") != "0x43c4":
        sys.exit("unexpected devid (%s / %s): the kernel addresses do not match this firmware"
                 % (srom_5g.get("devid"), srom_2g.get("devid")))

    text = render([(1, srom_5g, args.mac_5g), (2, srom_2g, args.mac_2g)])
    open(args.output, "w").write(text)
    print("%s: %d vars (5G) + %d vars (2G)" %
          (args.output, len(srom_5g), len(srom_2g)))


if __name__ == "__main__":
    main()
