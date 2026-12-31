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
# Required inputs (choose ONE mode, all from your own firmware):
#   Mode 1 — Direct from a VMG8828-B50B OEM .bin image (zero extra tools):
#     --oem     official/community VMG8828-B50B .bin (V5.13 / V5.16 / V5.17 ABRF)
#
#   Mode 2 — From pre-extracted files:
#     --ko      /lib/modules/3.4.11/dhd.ko            (wl.ko has an incomplete layout)
#     --map     /etc/wlan/bcm43664_map.bin
#     --kernel  decompressed /vmlinux.lz, e.g.
#               dd if=vmlinux.lz bs=1 skip=20 | xz --format=lzma -d > stockkernel.bin
#
# The output derives from Zyxel firmware and is meant to stay local.

import argparse
import lzma
import re
import struct
import sys
import zlib

# JFFS2 constants (little-endian, 128 KiB NAND eraseblock)
JFFS2_MAGIC_BITMASK = 0x1985
JFFS2_NODETYPE_DIRENT = 0xE001
JFFS2_NODETYPE_INODE = 0xE002
JFFS2_COMPR_NONE = 0x00
JFFS2_COMPR_ZERO = 0x01
JFFS2_COMPR_RTIME = 0x02
JFFS2_COMPR_ZLIB = 0x06
ERASE_SIZE = 0x20000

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


def jffs2_rtime_decompress(src: bytes, dst_len: int) -> bytes:
    out = bytearray()
    positions = [0] * 256
    pos = 0
    while len(out) < dst_len and pos + 1 < len(src):
        val = src[pos]
        pos += 1
        out.append(val)
        repeat = src[pos]
        pos += 1
        backoffs = positions[val]
        positions[val] = len(out)
        if repeat:
            if backoffs + repeat >= len(out):
                while repeat > 0 and len(out) < dst_len:
                    out.append(out[backoffs])
                    backoffs += 1
                    repeat -= 1
            else:
                out.extend(out[backoffs : backoffs + repeat])
    return bytes(out[:dst_len])


def jffs2_crc32(data: bytes) -> int:
    """Linux JFFS2 CRC32 (matches kernel `crc32(0, buf, len)`)."""
    return zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF


def extract_jffs2_paths(buf: bytes, target_paths: list) -> dict:
    """Two-pass little-endian JFFS2 extractor for specific paths inside an OEM .bin."""
    limit = len(buf)
    dirents = {}

    pos = 0
    while pos + 12 <= limit:
        magic, nodetype, totlen = struct.unpack_from("<HHI", buf, pos)
        if magic != JFFS2_MAGIC_BITMASK:
            if magic == 0xFFFF:
                next_eb = (pos + ERASE_SIZE) & ~(ERASE_SIZE - 1)
                pos = next_eb if next_eb > pos else pos + 4
            else:
                pos += 4
            continue
        hdr_crc = struct.unpack_from("<I", buf, pos + 8)[0]
        if totlen < 12 or pos + totlen > limit or jffs2_crc32(buf[pos : pos + 8]) != hdr_crc:
            pos += 4
            continue
        if nodetype == JFFS2_NODETYPE_DIRENT and totlen >= 40:
            pino, version, ino, _mctime, nsize, _ftype = struct.unpack_from("<IIIIBB", buf, pos + 12)
            if 40 + nsize <= totlen:
                name = buf[pos + 40 : pos + 40 + nsize].decode("ascii", "replace")
                key = (pino, name)
                prev = dirents.get(key)
                if prev is None or version >= prev[0]:
                    dirents[key] = (version, ino)
        pos = (pos + totlen + 3) & ~3

    target_inos = {}
    for path in target_paths:
        cur_ino = 1
        found = True
        for part in path.strip("/").split("/"):
            entry = dirents.get((cur_ino, part))
            if entry is None or entry[1] == 0:
                found = False
                break
            cur_ino = entry[1]
        if found:
            target_inos.setdefault(cur_ino, []).append(path)

    if not target_inos:
        return {}

    inodes = {}
    pos = 0
    while pos + 12 <= limit:
        magic, nodetype, totlen = struct.unpack_from("<HHI", buf, pos)
        if magic != JFFS2_MAGIC_BITMASK:
            if magic == 0xFFFF:
                next_eb = (pos + ERASE_SIZE) & ~(ERASE_SIZE - 1)
                pos = next_eb if next_eb > pos else pos + 4
            else:
                pos += 4
            continue
        hdr_crc = struct.unpack_from("<I", buf, pos + 8)[0]
        if totlen < 12 or pos + totlen > limit or jffs2_crc32(buf[pos : pos + 8]) != hdr_crc:
            pos += 4
            continue
        if nodetype == JFFS2_NODETYPE_INODE and totlen >= 68:
            ino = struct.unpack_from("<I", buf, pos + 12)[0]
            if ino in target_inos:
                (
                    ino, version, _mode, _uid, _gid, isize,
                    _atime, _mtime, _ctime, offset, csize, dsize, compr
                ) = struct.unpack_from("<IIHHIIIIIIIIB", buf, pos + 12)
                if 68 + csize <= totlen:
                    raw = buf[pos + 68 : pos + 68 + csize]
                    if compr == JFFS2_COMPR_NONE:
                        chunk = raw[:dsize]
                    elif compr == JFFS2_COMPR_ZERO:
                        chunk = b"\x00" * dsize
                    elif compr == JFFS2_COMPR_ZLIB:
                        chunk = zlib.decompress(raw)[:dsize]
                    elif compr == JFFS2_COMPR_RTIME:
                        chunk = jffs2_rtime_decompress(raw, dsize)
                    else:
                        raise ValueError(f"Unsupported JFFS2 compression type {compr} in inode {ino}")
                    inodes.setdefault(ino, []).append((version, offset, chunk, isize))
        pos = (pos + totlen + 3) & ~3

    results = {}
    for ino, paths in target_inos.items():
        frags = inodes.get(ino, [])
        if not frags:
            continue
        frags.sort(key=lambda x: x[0])
        final_size = frags[-1][3]
        out = bytearray(final_size)
        for _, off, chunk, _ in frags:
            end = min(off + len(chunk), final_size)
            if off < final_size:
                out[off:end] = chunk[: end - off]
        data_bytes = bytes(out)
        for path in paths:
            results[path] = data_bytes
    return results


def load_elf_bytes(data: bytes):
    if len(data) < 52 or data[:6] != b"\x7fELF\x01\x01":
        raise ValueError("Input dhd.ko is not a valid 32-bit little-endian ELF file")
    shoff = struct.unpack_from("<I", data, 32)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
    if shentsize < 40 or shnum == 0 or shoff + shnum * shentsize > len(data):
        raise ValueError("Truncated or invalid ELF section header table in dhd.ko")
    if shstrndx >= shnum:
        raise ValueError("Invalid ELF shstrndx in dhd.ko")
    sections = [list(struct.unpack_from("<10I", data, shoff + i * shentsize))
                for i in range(shnum)]
    strtab = sections[shstrndx][4]

    def name_at(off, table):
        if table + off < 0 or table + off >= len(data):
            return ""
        end = data.find(b"\0", table + off)
        return data[table + off:end].decode("latin1") if end >= 0 else data[table + off:].decode("latin1")

    names = [name_at(s[0], strtab) for s in sections]
    return data, sections, names


def bcm_crc32(data: bytes, crc: int = 0xFFFFFFFF) -> int:
    """Broadcom raw IEEE 802.3 CRC32 (initial 0xffffffff, no final inversion)."""
    return (zlib.crc32(data, crc ^ 0xFFFFFFFF) ^ 0xFFFFFFFF) & 0xFFFFFFFF


def zyxel_checksum(data: bytes) -> int:
    """Zyxel 16-bit folded byte-sum checksum (`zyxelChecksum` in addvtoken)."""
    total = sum(data) & 0xFFFFFFFF
    return ((total >> 16) + total) & 0xFFFF


def load_elf(path):
    with open(path, "rb") as f:
        return load_elf_bytes(f.read())


class Firmware:
    """Parsed stock dhd.ko: sections, relocations and the field tables we need."""

    def __init__(self, source):
        if isinstance(source, (bytes, bytearray)):
            self.data, self.sections, self.names = load_elf_bytes(bytes(source))
        else:
            self.data, self.sections, self.names = load_elf(source)
        self.relocations = self._relocations()
        self.tables = self._tables()

    def _relocations(self):
        data, sections = self.data, self.sections
        rel = {}
        for idx, sec in enumerate(sections):
            if sec[1] != 9:                      # SHT_REL
                continue
            target = sec[7]
            if sec[6] >= len(sections) or target >= len(sections):
                continue
            if sections[target][1] == 8:         # SHT_NOBITS
                continue
            symtab = sections[sec[6]]
            for k in range(sec[5] // 8):
                off, info = struct.unpack_from("<II", data, sec[4] + k * 8)
                if info & 0xFF != 2:             # R_ARM_ABS32
                    continue
                sym_off = symtab[4] + (info >> 8) * 16
                if sym_off + 16 > len(data) or sections[target][4] + off + 4 > len(data):
                    continue
                _, val, _, _, _, shndx = struct.unpack_from("<IIIBBH", data, sym_off)
                addend = struct.unpack_from("<I", data, sections[target][4] + off)[0]
                rel[(target, off)] = (shndx, val + addend)
        return rel

    def _cstr(self, sec, off):
        if sec >= len(self.sections):
            return ""
        base = self.sections[sec][4] + off
        if base < 0 or base >= len(self.data):
            return ""
        end = self.data.find(b"\0", base)
        return self.data[base:end].decode("latin1") if end >= 0 else self.data[base:].decode("latin1")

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
            if pf & 1:                            # 32-bit value: two words
                if off + 1 >= len(words):
                    continue
                vals.append((words[off] | words[off + 1] << 16, 0xFFFFFFFF))
            else:
                if off >= len(words) or mask == 0:
                    continue
                shift = (mask & -mask).bit_length() - 1
                vals.append(((words[off] & mask) >> shift, mask >> shift))
        if not vals:
            continue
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
    if len(base_map) != SROM_WORDS * 2:
        raise ValueError(f"Expected {SROM_WORDS * 2}-byte base SROM map, got {len(base_map)} bytes")
    words = list(struct.unpack("<%dH" % SROM_WORDS, base_map))
    offset = patch_va - KERNEL_BASE
    if offset < 0:
        raise ValueError(f"Patch virtual address 0x{patch_va:08x} is below KERNEL_BASE 0x{KERNEL_BASE:08x}")
    while True:
        if offset + 4 > len(kernel):
            raise ValueError(f"Kernel patch table truncated at offset 0x{offset:x} (len={len(kernel)})")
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


def load_from_oem(oem_path: str):
    """Extract dhd.ko, bcm43664_map.bin, and decompressed vmlinux directly from a VMG8828 OEM .bin."""
    with open(oem_path, "rb") as f:
        data = f.read()
    if len(data) > 1024:
        trailer = data[-1024:]
        img_crc, ver, chip, _, _ = struct.unpack_from("<5I", trailer, 0)
        if ver == 0x00005732 and chip == 0x00063138:
            expected_hdr_sum = struct.unpack_from("<H", trailer, 0x3FE)[0]
            actual_hdr_sum = zyxel_checksum(trailer[:0x3FE])
            if actual_hdr_sum != expected_hdr_sum:
                sys.exit(
                    f"ERROR: {oem_path} has invalid vZyToken header checksum "
                    f"(0x{actual_hdr_sum:04x} != 0x{expected_hdr_sum:04x})."
                )
            payload = data[:-1024]
            actual_crc = bcm_crc32(payload)
            if actual_crc != img_crc:
                sys.exit(
                    f"ERROR: {oem_path} has invalid vZyToken image CRC32 "
                    f"(0x{actual_crc:08x} != 0x{img_crc:08x})."
                )
            product = trailer[0x14:0x34].split(b"\x00", 1)[0].decode("ascii", "replace")
            if product and product != "VMG8828-B50B":
                sys.exit(f"ERROR: {oem_path} is for {product!r}, not 'VMG8828-B50B'.")
            data = payload

    needed = ["lib/modules/3.4.11/dhd.ko", "etc/wlan/bcm43664_map.bin", "vmlinux.lz"]
    found = extract_jffs2_paths(data, needed)
    missing = [p for p in needed if p not in found]
    if missing:
        sys.exit(f"ERROR: Missing required files in {oem_path}: {', '.join(missing)}")

    vml = found["vmlinux.lz"]
    if len(vml) <= 20:
        sys.exit(f"ERROR: vmlinux.lz inside {oem_path} is unexpectedly small ({len(vml)} bytes).")
    try:
        kernel = lzma.decompress(vml[20:])
    except lzma.LZMAError as exc:
        sys.exit(f"ERROR: Failed to LZMA-decompress vmlinux.lz from {oem_path}: {exc}")

    return found["lib/modules/3.4.11/dhd.ko"], found["etc/wlan/bcm43664_map.bin"], kernel


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--oem", help="Zyxel VMG8828-B50B OEM firmware .bin (extracts dhd.ko, map, and kernel automatically)")
    ap.add_argument("--ko", help="stock /lib/modules/3.4.11/dhd.ko")
    ap.add_argument("--map", help="stock /etc/wlan/bcm43664_map.bin")
    ap.add_argument("--kernel", help="decompressed stock vmlinux")
    ap.add_argument("-o", "--output", default="brcmfmac4366c-pcie.zyxel,vmg8828-b50b.txt")
    ap.add_argument("--mac-5g", default="", help="optional, otherwise comes from cferom")
    ap.add_argument("--mac-2g", default="", help="optional, otherwise comes from cferom")
    args = ap.parse_args()

    for label, mac in (("--mac-5g", args.mac_5g), ("--mac-2g", args.mac_2g)):
        if mac and not re.fullmatch(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", mac):
            ap.error(f"Invalid MAC address for {label}: {mac!r} (expected xx:xx:xx:xx:xx:xx)")

    if args.oem:
        if args.ko or args.map or args.kernel:
            ap.error("--oem cannot be combined with --ko, --map, or --kernel")
        print(f"Scanning {args.oem} for dhd.ko, bcm43664_map.bin, and vmlinux.lz...")
        ko_src, base_map, kernel = load_from_oem(args.oem)
    else:
        if not (args.ko and args.map and args.kernel):
            ap.error("Specify either --oem <VMG8828_OEM.bin> OR all three of --ko, --map, and --kernel")
        ko_src = args.ko
        with open(args.map, "rb") as f:
            base_map = f.read()
        with open(args.kernel, "rb") as f:
            kernel = f.read()

    fw = Firmware(ko_src)
    fields = build_fields(fw)

    srom_5g = decode(read_radio(kernel, base_map, PATCH_VA_5G), fields)
    srom_2g = decode(read_radio(kernel, base_map, PATCH_VA_2G), fields)

    if srom_5g.get("devid") != "0x43c5" or srom_2g.get("devid") != "0x43c4":
        sys.exit("unexpected devid (%s / %s): the kernel addresses do not match this firmware"
                 % (srom_5g.get("devid"), srom_2g.get("devid")))

    text = render([(1, srom_5g, args.mac_5g), (2, srom_2g, args.mac_2g)])
    with open(args.output, "w", encoding="ascii") as f:
        f.write(text)
    print("%s: %d vars (5G) + %d vars (2G)" %
          (args.output, len(srom_5g), len(srom_2g)))


if __name__ == "__main__":
    main()
