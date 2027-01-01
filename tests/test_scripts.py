#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 4d000
"""Offline deterministic unit tests for Zyxel VMG8825-B50B / VMG8828-B50B Python tools."""

import importlib.util
import json
import lzma
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


addvtoken = load_module("addvtoken", "openwrt-overlay/scripts/addvtoken.py")
factory = load_module("vmg8825_factory_builder", "scripts/vmg8825_factory_builder.py")
calib = load_module("vmg8828_calibration", "scripts/vmg8828_calibration.py")
mrd_info = load_module("vmg8825_mrd_info", "scripts/vmg8825_mrd_info.py")


def make_synthetic_vmlinux_lz(board_compat: bytes) -> bytes:
    """Create a minimal 20-byte Broadcom header + LZMA payload containing a DTB compat string."""
    raw = b"\x00" * 64 + board_compat + b"\x00" * 64
    return b"\x00" * 20 + lzma.compress(raw, format=lzma.FORMAT_ALONE)


def make_synthetic_cferam(board_marker: bytes, size: int = 70000) -> bytes:
    """Create a minimal synthetic cferam binary large enough for size validation."""
    return board_marker + b"\x00" * (size - len(board_marker))


def make_synthetic_openwrt_bin(board_compat: bytes) -> bytes:
    """Create a minimal OpenWrt squashfs.bin (JFFS2 bootfs + UBI# + 20-byte WFI trailer)."""
    vmlinux_lz = make_synthetic_vmlinux_lz(board_compat)
    bootfs = factory.make_jffs2_bootfs(
        [("1-openwrt", b""), ("vmlinux.lz", vmlinux_lz)],
        pad_size=factory.ERASE_SIZE * 2,
    )
    ubi = b"UBI#" + b"\xaa" * (factory.ERASE_SIZE - 4)
    payload = bootfs + ubi
    trailer = addvtoken.build_zyxel_vtoken(payload, zyxel_ext=False)
    return payload + trailer


def make_synthetic_oem_bin(
    product: str,
    fw_version: str,
    model_id: str,
    cferam_bin: bytes,
    cferam_name: str = "cferam.001",
) -> bytes:
    """Create a minimal Zyxel OEM .bin (JFFS2 with cferam + 1024-byte vZyToken trailer)."""
    bootfs = factory.make_jffs2_bootfs(
        [(cferam_name, cferam_bin)],
        pad_size=factory.ERASE_SIZE * 2,
    )
    trailer = factory.build_vzytoken(
        bootfs,
        product=product,
        fw_version=fw_version,
        model_id=model_id,
    )
    return bootfs + trailer


def make_nested_jffs2(files: dict) -> bytes:
    """Build a minimal little-endian JFFS2 image with nested directories and regular files."""
    out = bytearray()
    next_ino = 2
    dir_inos = {"": 1}

    def align4():
        rem = len(out) & 3
        if rem:
            out.extend(b"\xff" * (4 - rem))

    def emit_dirent(pino: int, ino: int, name: str, ftype: int):
        name_b = name.encode("ascii")
        totlen = 40 + len(name_b)
        hdr = struct.pack("<HHI", factory.JFFS2_MAGIC_BITMASK, factory.JFFS2_NODETYPE_DIRENT, totlen)
        hdr_crc = factory.jffs2_crc32(hdr)
        body = struct.pack("<IIIIBBH", pino, 1, ino, 0, len(name_b), ftype, 0)
        node_crc = factory.jffs2_crc32(hdr + struct.pack("<I", hdr_crc) + body)
        name_crc = factory.jffs2_crc32(name_b)
        out.extend(hdr + struct.pack("<I", hdr_crc) + body + struct.pack("<II", node_crc, name_crc) + name_b)
        align4()

    def ensure_dir(path_parts):
        nonlocal next_ino
        cur = ""
        pino = 1
        for part in path_parts:
            nxt = f"{cur}/{part}" if cur else part
            if nxt not in dir_inos:
                ino = next_ino
                next_ino += 1
                dir_inos[nxt] = ino
                emit_dirent(pino, ino, part, factory.DT_DIR)
            pino = dir_inos[nxt]
            cur = nxt
        return pino

    for rel_path, spec in files.items():
        if isinstance(spec, tuple):
            data, compr = spec
        else:
            data, compr = spec, factory.JFFS2_COMPR_NONE
        parts = rel_path.strip("/").split("/")
        pino = ensure_dir(parts[:-1])
        ino = next_ino
        next_ino += 1
        emit_dirent(pino, ino, parts[-1], factory.DT_REG)

        if compr == factory.JFFS2_COMPR_ZLIB:
            raw = zlib.compress(data)
        elif compr == factory.JFFS2_COMPR_ZERO:
            raw = b""
        else:
            raw = data
        totlen = 68 + len(raw)
        hdr = struct.pack("<HHI", factory.JFFS2_MAGIC_BITMASK, factory.JFFS2_NODETYPE_INODE, totlen)
        hdr_crc = factory.jffs2_crc32(hdr)
        meta = struct.pack(
            "<IIHHIIIIIIIIBBH",
            ino, 1, 0o100644, 0, 0, len(data), 0, 0, 0, 0, len(raw), len(data), compr, 0, 0,
        )
        prefix = hdr + struct.pack("<I", hdr_crc) + meta
        out.extend(prefix + struct.pack("<II", factory.jffs2_crc32(raw), factory.jffs2_crc32(prefix)) + raw)
        align4()

    pad = (factory.ERASE_SIZE - (len(out) % factory.ERASE_SIZE)) % factory.ERASE_SIZE
    out.extend(b"\xff" * pad)
    return bytes(out)


class TestAddVToken(unittest.TestCase):
    def test_crc_and_checksum_parity(self):
        sample = b"Broadcom BCM63138 Zyxel VMG8825-B50B test payload" * 17
        self.assertEqual(addvtoken.bcm_crc32(sample), factory.bcm_crc32(sample))
        self.assertEqual(addvtoken.bcm_crc32(sample), calib.bcm_crc32(sample))
        self.assertEqual(addvtoken.zyxel_checksum(sample), factory.zyxel_checksum(sample))
        self.assertEqual(addvtoken.zyxel_checksum(sample), calib.zyxel_checksum(sample))

    def test_wfi_20_byte_trailer(self):
        payload = b"\x11\x22\x33\x44" * 256
        trailer = addvtoken.build_zyxel_vtoken(payload, zyxel_ext=False)
        self.assertEqual(len(trailer), 20)
        info = factory.parse_vzytoken(payload + trailer)
        self.assertEqual(info["format"], "bcm4908img")
        self.assertTrue(info["crc_ok"])

    def test_zyxel_1024_byte_trailer_roundtrip(self):
        payload = b"\x55\xaa" * 1024
        trailer = addvtoken.build_zyxel_vtoken(
            payload,
            product_name="VMG8828-B50B",
            fw_version="V5.17(ABRF.0)b9",
            model_id="4556",
            kernel_data=payload,
            zyxel_ext=True,
        )
        self.assertEqual(len(trailer), 1024)
        info = factory.parse_vzytoken(payload + trailer)
        self.assertEqual(info["format"], "zyxel-ras")
        self.assertEqual(info["product"], "VMG8828-B50B")
        self.assertEqual(info["fw_version"], "V5.17(ABRF.0)b9")
        self.assertEqual(info["model_id"], "4556")
        self.assertTrue(info["crc_ok"])
        self.assertTrue(info["hdr_sum_ok"])

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            addvtoken.build_zyxel_vtoken(b"abc", flashtype="INVALID")
        with self.assertRaises(ValueError):
            addvtoken.build_zyxel_vtoken(b"abc", model_id="45", zyxel_ext=True)
        with self.assertRaises(ValueError):
            addvtoken.build_zyxel_vtoken(b"abc", model_id="٤٥٤٣", zyxel_ext=True)
        with self.assertRaises(ValueError):
            addvtoken.build_zyxel_vtoken(b"abc", endian="middle")
        with self.assertRaises(ValueError):
            addvtoken.build_zyxel_vtoken(b"abc", ddrtype="DDR5")
        with self.assertRaises(ValueError):
            addvtoken.build_zyxel_vtoken(b"abc", chip="100000000")

    def test_big_endian_zyxel_ext_version_tag(self):
        payload = b"big-endian-test" * 16
        wfi = addvtoken.build_zyxel_vtoken(payload, endian="big", zyxel_ext=False)
        ext = addvtoken.build_zyxel_vtoken(
            payload, endian="big", kernel_data=payload, zyxel_ext=True
        )
        self.assertEqual(wfi[4:8], b"2W\x00\x00")
        self.assertEqual(ext[4:8], wfi[4:8])

    def test_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / "in.bin"
            out = Path(td) / "out.ras.bin"
            inp.write_bytes(b"payload-data" * 100)
            res = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "openwrt-overlay/scripts/addvtoken.py"),
                    str(inp),
                    str(out),
                    "--kernelfile",
                    str(inp),
                    "--product",
                    "VMG8825-B50B",
                    "--model-id",
                    "4543",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("image crc =", res.stdout)
            info = factory.parse_vzytoken(out.read_bytes())
            self.assertEqual(info["format"], "zyxel-ras")
            self.assertEqual(info["model_id"], "4543")
            self.assertTrue(info["crc_ok"])
            self.assertTrue(info["hdr_sum_ok"])


class TestFactoryBuilder(unittest.TestCase):
    def test_jffs2_bootfs_roundtrip(self):
        big = bytes(range(256)) * 40  # 10240 bytes (> 4096 chunk size)
        img = factory.make_jffs2_bootfs(
            [("1-openwrt", b""), ("cferam.000", big), ("vmlinux.lz", b"kernel-test")],
            pad_size=factory.ERASE_SIZE * 2,
        )
        extracted = factory.extract_jffs2_files(img)
        self.assertEqual(extracted["1-openwrt"], b"")
        self.assertEqual(extracted["cferam.000"], big)
        self.assertEqual(extracted["vmlinux.lz"], b"kernel-test")

    def _run_factory(self, args):
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/vmg8825_factory_builder.py"), *args],
            capture_output=True,
            text=True,
        )

    def test_vmg8825_and_vmg8828_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            owrt_8825 = td / "owrt-8825.bin"
            oem_8825 = td / "oem-8825.bin"
            out_8825 = td / "out-8825.ras.bin"
            owrt_8825.write_bytes(make_synthetic_openwrt_bin(b"zyxel,vmg8825-b50b\x00"))
            oem_8825.write_bytes(
                make_synthetic_oem_bin(
                    "VMG8825-B50B", "V5.13(ABLZ.1)C0", "4543",
                    make_synthetic_cferam(b"VMG8825_B50B"),
                )
            )
            res = self._run_factory([
                "--oem", str(oem_8825),
                "--openwrt", str(owrt_8825),
                "-o", str(out_8825),
            ])
            self.assertEqual(res.returncode, 0, res.stderr)
            out_bytes = out_8825.read_bytes()
            info = factory.parse_vzytoken(out_bytes)
            self.assertEqual(info["format"], "zyxel-ras")
            self.assertEqual(info["product"], "VMG8825-B50B")
            self.assertEqual(info["model_id"], "4543")
            self.assertTrue(info["crc_ok"])
            self.assertTrue(info["hdr_sum_ok"])
            boot_files = factory.extract_jffs2_files(out_bytes)
            self.assertIn("1-openwrt", boot_files)
            self.assertIn("cferam.000", boot_files)
            self.assertIn("vmlinux.lz", boot_files)
            self.assertEqual(factory.find_ubi_offset(out_bytes[:-1024]), factory.BOOTFS_SIZE)

            # VMG8828-B50B auto-detected roundtrip
            owrt_8828 = td / "owrt-8828.bin"
            oem_8828 = td / "oem-8828.bin"
            out_8828 = td / "out-8828.ras.bin"
            owrt_8828.write_bytes(make_synthetic_openwrt_bin(b"zyxel,vmg8828-b50b\x00"))
            oem_8828.write_bytes(
                make_synthetic_oem_bin(
                    "VMG8828-B50B", "V5.17(ABRF.0)b9", "4556",
                    make_synthetic_cferam(b"VMG8828_B50B"),
                )
            )
            res = self._run_factory([
                "--oem", str(oem_8828),
                "--openwrt", str(owrt_8828),
                "-o", str(out_8828),
            ])
            self.assertEqual(res.returncode, 0, res.stderr)
            info8 = factory.parse_vzytoken(out_8828.read_bytes())
            self.assertEqual(info8["product"], "VMG8828-B50B")
            self.assertEqual(info8["model_id"], "4556")
            self.assertTrue(info8["crc_ok"])
            self.assertTrue(info8["hdr_sum_ok"])

    def test_cross_board_safety_rejections(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            owrt_8825 = td / "owrt-8825.bin"
            owrt_8828 = td / "owrt-8828.bin"
            oem_8825 = td / "oem-8825.bin"
            oem_8828 = td / "oem-8828.bin"
            cfe_8825 = td / "cfe-8825.bin"
            cfe_8828 = td / "cfe-8828.bin"
            out = td / "out.ras.bin"

            owrt_8825.write_bytes(make_synthetic_openwrt_bin(b"zyxel,vmg8825-b50b\x00"))
            owrt_8828.write_bytes(make_synthetic_openwrt_bin(b"zyxel,vmg8828-b50b\x00"))
            cfe_8825_b = make_synthetic_cferam(b"VMG8825_B50B")
            cfe_8828_b = make_synthetic_cferam(b"VMG8828_B50B")
            cfe_8825.write_bytes(cfe_8825_b)
            cfe_8828.write_bytes(cfe_8828_b)
            oem_8825.write_bytes(make_synthetic_oem_bin("VMG8825-B50B", "V5.13(ABLZ.1)C0", "4543", cfe_8825_b))
            oem_8828.write_bytes(make_synthetic_oem_bin("VMG8828-B50B", "V5.17(ABRF.0)b9", "4556", cfe_8828_b))

            # 1. VMG8825 OEM + VMG8828 OpenWrt -> reject
            r = self._run_factory(["--oem", str(oem_8825), "--openwrt", str(owrt_8828), "-o", str(out)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Board mismatch", r.stderr)

            # 2. VMG8828 OEM + VMG8825 OpenWrt -> reject
            r = self._run_factory(["--oem", str(oem_8828), "--openwrt", str(owrt_8825), "-o", str(out)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Board mismatch", r.stderr)

            # 3. VMG8828 cferam + VMG8825 OpenWrt -> reject
            r = self._run_factory(["--cferam", str(cfe_8828), "--openwrt", str(owrt_8825), "-o", str(out)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Board mismatch", r.stderr)

            # 4. VMG8825 inputs + --brand vmg8828 -> reject
            r = self._run_factory([
                "--cferam", str(cfe_8825), "--openwrt", str(owrt_8825),
                "--brand", "vmg8828", "-o", str(out),
            ])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--brand vmg8828", r.stderr)

            # 5. VMG8828 inputs + --brand generic -> reject
            r = self._run_factory([
                "--cferam", str(cfe_8828), "--openwrt", str(owrt_8828),
                "--brand", "generic", "-o", str(out),
            ])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("no generic ABNY/454A variant", r.stderr)

            # 6. Corrupted OEM CRC -> reject
            bad_oem = bytearray(oem_8825.read_bytes())
            bad_oem[0] ^= 0xFF
            bad_oem_path = td / "bad-oem.bin"
            bad_oem_path.write_bytes(bytes(bad_oem))
            r = self._run_factory(["--oem", str(bad_oem_path), "--openwrt", str(owrt_8825), "-o", str(out)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("CRC32/header checksum", r.stderr)

    def test_make_tftp_elf(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            initramfs = td / "initramfs.bin"
            elf = td / "vmlinux.elf"
            initramfs.write_bytes(b"\xde\xad\xbe\xef" * 20000)
            r = self._run_factory(["--make-tftp-elf", str(initramfs), "-o", str(elf)])
            self.assertEqual(r.returncode, 0, r.stderr)
            raw = elf.read_bytes()
            self.assertTrue(raw.startswith(b"\x7fELF\x01\x01\x01\x61"))
            e_type, e_machine, _ver, e_entry = struct.unpack_from("<HHII", raw, 16)
            self.assertEqual(e_type, 2)
            self.assertEqual(e_machine, 40)
            self.assertEqual(e_entry, 0x04000000)

    def test_jffs2_spurious_magic_oob_csize_and_hardlink(self):
        # Craft a valid JFFS2 image followed by spurious 0x1985 magic with bad hdr_crc
        # and a valid-hdr_crc node with out-of-bounds csize.
        valid = factory.make_jffs2_bootfs(
            [("cferam.000", b"VALID-CFE")],
            pad_size=factory.ERASE_SIZE,
        )
        spurious = struct.pack("<HHII", factory.JFFS2_MAGIC_BITMASK, factory.JFFS2_NODETYPE_INODE, 80, 0xDEADBEEF) + b"\x99" * 64
        bad_hdr = struct.pack("<HHI", factory.JFFS2_MAGIC_BITMASK, factory.JFFS2_NODETYPE_INODE, 72)
        bad_inode = bad_hdr + struct.pack("<I", factory.jffs2_crc32(bad_hdr)) + (
            struct.pack("<IIHHIIIIIIIIBBH", 2, 99, 0o100644, 0, 0, 100, 0, 0, 0, 0, 9999, 100, factory.JFFS2_COMPR_ZLIB, 0, 0)
            + b"\x00" * 12
        )
        files = factory.extract_jffs2_files(valid + spurious + bad_inode, max_scan=factory.ERASE_SIZE * 2)
        self.assertEqual(files["cferam.000"], b"VALID-CFE")

        nested = make_nested_jffs2({"etc/wlan/dhd/4366c0/rtecdc.bin": b"BLOB"})
        extracted = factory.extract_jffs2_paths(
            nested + spurious + bad_inode,
            ["etc/wlan/dhd/4366c0/rtecdc.bin", "/etc/wlan/dhd/4366c0/rtecdc.bin"],
        )
        self.assertEqual(extracted["etc/wlan/dhd/4366c0/rtecdc.bin"], b"BLOB")
        self.assertEqual(extracted["/etc/wlan/dhd/4366c0/rtecdc.bin"], b"BLOB")

    def test_cli_validation_and_cross_board_override_guards(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            owrt_8825 = td / "owrt-8825.bin"
            owrt_8828 = td / "owrt-8828.bin"
            owrt_unknown = td / "owrt-unknown.bin"
            oem_8825 = td / "oem-8825.bin"
            cfe_8825 = td / "cfe-8825.bin"
            cfe_8828 = td / "cfe-8828.bin"
            cfe_unknown = td / "cfe-unknown.bin"
            out = td / "out.ras.bin"

            owrt_8825.write_bytes(make_synthetic_openwrt_bin(b"zyxel,vmg8825-b50b\x00"))
            owrt_8828.write_bytes(make_synthetic_openwrt_bin(b"zyxel,vmg8828-b50b\x00"))
            owrt_unknown.write_bytes(make_synthetic_openwrt_bin(b"zyxel,unknown-board\x00"))
            cfe_8825_b = make_synthetic_cferam(b"VMG8825_B50B")
            cfe_8828_b = make_synthetic_cferam(b"VMG8828_B50B")
            cfe_8825.write_bytes(cfe_8825_b)
            cfe_8828.write_bytes(cfe_8828_b)
            cfe_unknown.write_bytes(make_synthetic_cferam(b"GENERIC_CFE"))
            oem_8825.write_bytes(make_synthetic_oem_bin("VMG8825-B50B", "V5.13(ABLZ.1)C0", "4543", cfe_8825_b))

            # 1. Mutual exclusion: --oem + --cferam
            r = self._run_factory([
                "--oem", str(oem_8825), "--cferam", str(cfe_8825),
                "--openwrt", str(owrt_8825), "-o", str(out),
            ])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("mutually exclusive", r.stderr)

            # 2. Mutual exclusion: --inspect + --openwrt
            r = self._run_factory(["--inspect", str(oem_8825), "--openwrt", str(owrt_8825)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("mutually exclusive", r.stderr)

            # 3. --brand vmg8828 cannot be bypassed on VMG8825 inputs using --product
            r = self._run_factory([
                "--cferam", str(cfe_8825), "--openwrt", str(owrt_8825),
                "--brand", "vmg8828", "--product", "CUSTOM", "-o", str(out),
            ])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--brand vmg8828", r.stderr)

            # 4. --brand generic cannot be bypassed on VMG8828 inputs using --fw-version/--model-id
            r = self._run_factory([
                "--cferam", str(cfe_8828), "--openwrt", str(owrt_8828),
                "--brand", "generic", "--fw-version", "V5.17", "--model-id", "4556", "-o", str(out),
            ])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("no generic ABNY/454A variant", r.stderr)

            # 5. Unidentified cferam + unidentified OpenWrt + explicit --brand vmg8828 succeeds
            r = self._run_factory([
                "--cferam", str(cfe_unknown), "--openwrt", str(owrt_unknown),
                "--brand", "vmg8828", "-o", str(out),
            ])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(factory.parse_vzytoken(out.read_bytes())["model_id"], "4556")

            # 6. --extract-wifi-fw rejects corrupt OEM checksum
            bad_oem = bytearray(oem_8825.read_bytes())
            bad_oem[-1] ^= 0xFF
            bad_oem_p = td / "bad_wifi_oem.bin"
            bad_oem_p.write_bytes(bytes(bad_oem))
            r = self._run_factory(["--oem", str(bad_oem_p), "--extract-wifi-fw", str(td / "fw_out")])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("CRC32/header checksum", r.stderr)


class TestVMG8828Calibration(unittest.TestCase):
    def test_jffs2_rtime_and_nested_extract(self):
        # Single literal 'A' (0 repeats), literal 'B' (0 repeats), literal 'A' (repeat 2 -> copies 'B','A')
        dec = calib.jffs2_rtime_decompress(bytes([65, 0, 66, 0, 65, 2]), 5)
        self.assertEqual(dec, b"ABABA")

        img = make_nested_jffs2({
            "lib/modules/3.4.11/dhd.ko": (b"ELF-dhd-payload", factory.JFFS2_COMPR_ZLIB),
            "etc/wlan/bcm43664_map.bin": (b"\x00" * 16, factory.JFFS2_COMPR_ZERO),
            "vmlinux.lz": (b"RAW-vml", factory.JFFS2_COMPR_NONE),
        })
        found = calib.extract_jffs2_paths(
            img,
            ["lib/modules/3.4.11/dhd.ko", "etc/wlan/bcm43664_map.bin", "vmlinux.lz"],
        )
        self.assertEqual(found["lib/modules/3.4.11/dhd.ko"], b"ELF-dhd-payload")
        self.assertEqual(found["etc/wlan/bcm43664_map.bin"], b"\x00" * 16)
        self.assertEqual(found["vmlinux.lz"], b"RAW-vml")

    def test_load_from_oem_valid_and_fail_closed_guards(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            fake_kernel = b"KERNEL-BYTES-1234567890" * 8
            vml = b"\x00" * 20 + lzma.compress(fake_kernel, format=lzma.FORMAT_ALONE)
            jffs2 = make_nested_jffs2({
                "lib/modules/3.4.11/dhd.ko": b"FAKE-DHD-KO",
                "etc/wlan/bcm43664_map.bin": b"FAKE-MAP",
                "vmlinux.lz": vml,
            })
            trailer = factory.build_vzytoken(
                jffs2, product="VMG8828-B50B", fw_version="V5.17(ABRF.0)b9", model_id="4556"
            )
            valid_oem = td / "valid.bin"
            valid_oem.write_bytes(jffs2 + trailer)

            ko, bmap, kern = calib.load_from_oem(str(valid_oem))
            self.assertEqual(ko, b"FAKE-DHD-KO")
            self.assertEqual(bmap, b"FAKE-MAP")
            self.assertEqual(kern, fake_kernel)

            # 1. Corrupted vZyToken header checksum -> SystemExit
            bad_hdr = bytearray(jffs2 + trailer)
            bad_hdr[-1] ^= 0xFF
            p = td / "bad_hdr.bin"
            p.write_bytes(bytes(bad_hdr))
            with self.assertRaises(SystemExit) as cm:
                calib.load_from_oem(str(p))
            self.assertIn("header checksum", str(cm.exception))

            # 2. Corrupted payload CRC32 (with valid header checksum) -> SystemExit
            bad_crc = bytearray(jffs2 + trailer)
            bad_crc[0] ^= 0xFF
            p = td / "bad_crc.bin"
            p.write_bytes(bytes(bad_crc))
            with self.assertRaises(SystemExit) as cm:
                calib.load_from_oem(str(p))
            self.assertIn("image CRC32", str(cm.exception))

            # 3. Wrong product name (VMG8825-B50B) -> SystemExit
            wrong_prod_trailer = factory.build_vzytoken(
                jffs2, product="VMG8825-B50B", fw_version="V5.13(ABLZ.1)C0", model_id="4543"
            )
            p = td / "wrong_prod.bin"
            p.write_bytes(jffs2 + wrong_prod_trailer)
            with self.assertRaises(SystemExit) as cm:
                calib.load_from_oem(str(p))
            self.assertIn("VMG8825-B50B", str(cm.exception))

            # 4. Missing required files -> SystemExit
            empty_jffs2 = make_nested_jffs2({"unrelated.txt": b"hi"})
            empty_trailer = factory.build_vzytoken(
                empty_jffs2, product="VMG8828-B50B", fw_version="V5.17(ABRF.0)b9", model_id="4556"
            )
            p = td / "missing_files.bin"
            p.write_bytes(empty_jffs2 + empty_trailer)
            with self.assertRaises(SystemExit) as cm:
                calib.load_from_oem(str(p))
            self.assertIn("Missing required files", str(cm.exception))

            # 5. Truncated vmlinux.lz -> SystemExit
            short_vml_jffs2 = make_nested_jffs2({
                "lib/modules/3.4.11/dhd.ko": b"x",
                "etc/wlan/bcm43664_map.bin": b"y",
                "vmlinux.lz": b"short",
            })
            t5 = factory.build_vzytoken(
                short_vml_jffs2, product="VMG8828-B50B", fw_version="V5.17(ABRF.0)b9", model_id="4556"
            )
            p = td / "short_vml.bin"
            p.write_bytes(short_vml_jffs2 + t5)
            with self.assertRaises(SystemExit) as cm:
                calib.load_from_oem(str(p))
            self.assertIn("unexpectedly small", str(cm.exception))

            # 6. Corrupt LZMA inside vmlinux.lz -> SystemExit
            bad_lzma_jffs2 = make_nested_jffs2({
                "lib/modules/3.4.11/dhd.ko": b"x",
                "etc/wlan/bcm43664_map.bin": b"y",
                "vmlinux.lz": b"\x00" * 20 + b"not-valid-lzma-data",
            })
            t6 = factory.build_vzytoken(
                bad_lzma_jffs2, product="VMG8828-B50B", fw_version="V5.17(ABRF.0)b9", model_id="4556"
            )
            p = td / "bad_lzma.bin"
            p.write_bytes(bad_lzma_jffs2 + t6)
            with self.assertRaises(SystemExit) as cm:
                calib.load_from_oem(str(p))
            self.assertIn("Failed to LZMA-decompress", str(cm.exception))

    def test_render_format(self):
        out = calib.render([
            (1, {"devid": "0x43c5", "sromrev": "13"}, "aa:bb:cc:dd:ee:01"),
            (2, {"devid": "0x43c4", "sromrev": "13"}, ""),
        ])
        self.assertIn("pcie/1/1/devid=0x43c5\n", out)
        self.assertIn("pcie/1/1/ledbh9=0x88\n", out)
        self.assertIn("pcie/1/1/macaddr=aa:bb:cc:dd:ee:01\n", out)
        self.assertIn("pcie/2/1/devid=0x43c4\n", out)
        self.assertNotIn("pcie/2/1/macaddr=", out)

    def test_jffs2_spurious_magic_elf_and_decode_bounds(self):
        nested = make_nested_jffs2({"etc/wlan/bcm43664_map.bin": b"MAPDATA"})
        spurious = struct.pack("<HHII", calib.JFFS2_MAGIC_BITMASK, calib.JFFS2_NODETYPE_INODE, 80, 0xDEADBEEF) + b"\x99" * 64
        bad_hdr = struct.pack("<HHI", calib.JFFS2_MAGIC_BITMASK, calib.JFFS2_NODETYPE_INODE, 72)
        bad_inode = bad_hdr + struct.pack("<I", calib.jffs2_crc32(bad_hdr)) + (
            struct.pack("<IIHHIIIIIIIIBBH", 2, 99, 0o100644, 0, 0, 100, 0, 0, 0, 0, 9999, 100, calib.JFFS2_COMPR_ZLIB, 0, 0)
            + b"\x00" * 12
        )
        found = calib.extract_jffs2_paths(nested + spurious + bad_inode, ["etc/wlan/bcm43664_map.bin"])
        self.assertEqual(found["etc/wlan/bcm43664_map.bin"], b"MAPDATA")

        with self.assertRaises(ValueError):
            calib.load_elf_bytes(b"not-an-elf")
        with self.assertRaises(ValueError):
            calib.read_radio(b"\x00" * 64, b"\x00" * 10, calib.PATCH_VA_5G)
        with self.assertRaises(ValueError):
            calib.read_radio(b"\x00" * 64, b"\x00" * (calib.SROM_WORDS * 2), calib.PATCH_VA_5G)

        # Zero mask or out-of-range offset must not crash decode()
        decoded = calib.decode([0] * 10, [("zero_mask", 0, [(0, 0, 0)]), ("oob", 0, [(999, 0xFFFF, 0)])])
        self.assertEqual(decoded, {"sromrev": "13"})

        r = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts/vmg8828_calibration.py"),
                "--oem", "nonexistent.bin",
                "--mac-5g", "invalid-mac",
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Invalid MAC address", r.stderr)


class TestMRDInfo(unittest.TestCase):
    def test_mrd_info_bounds_and_detection(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            short_p = td / "short.bin"
            short_p.write_bytes(b"\x00" * (0x10580 + 0x200))
            r = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts/vmg8825_mrd_info.py"), str(short_p)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("smaller than", r.stderr)

            cferom = bytearray(b"\xff" * 0x20000)
            nvram_off = 0x10580
            struct.pack_into("<I", cferom, nvram_off, 6)
            cferom[nvram_off + 0x104 : nvram_off + 0x104 + 12] = b"963138_ZYXEL"
            struct.pack_into("<I", cferom, nvram_off + 0x11C, 8)
            cferom[nvram_off + 0x278 : nvram_off + 0x278 + 8] = b"VOICE_ID"
            mrd_off = 0x10900
            cferom[mrd_off : mrd_off + 26] = b"Zyxel Communications Corp."
            cferom[mrd_off + 0x20 : mrd_off + 0x2C] = b"VMG8828-B50B"
            cferom[mrd_off + 0x40 : mrd_off + 0x44] = bytes([4, 5, 5, 6])

            valid_p = td / "cferom.bin"
            valid_p.write_bytes(bytes(cferom))
            r = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts/vmg8825_mrd_info.py"), str(valid_p)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Board ID       : 963138_ZYXEL", r.stdout)
            self.assertIn("Voice Board ID : VOICE_ID", r.stdout)
            self.assertIn("Model ID       : 4556", r.stdout)
            self.assertIn("WindTre VMG8828-B50B", r.stdout)


class TestShellScripts(unittest.TestCase):
    def test_vmg8825_leds_edge_cases(self):
        script = str(REPO_ROOT / "scripts/vmg8825-leds")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            leds = td / "leds"
            hwmon = td / "hwmon"
            board = td / "board_name"
            board.write_text("zyxel,vmg8828-b50b\n", encoding="utf-8")

            # Create mock hwmon0 (unrelated) and hwmon1 (bcm63138_pvtmon)
            (hwmon / "hwmon0").mkdir(parents=True)
            (hwmon / "hwmon0/name").write_text("other_sensor\n", encoding="utf-8")
            (hwmon / "hwmon1").mkdir(parents=True)
            (hwmon / "hwmon1/name").write_text("bcm63138_pvtmon\n", encoding="utf-8")
            (hwmon / "hwmon1/temp1_input").write_text("-500\n", encoding="utf-8")
            (hwmon / "hwmon1/in0_input").write_text("985\n", encoding="utf-8")

            # Create mock red:fault LED (no red:wan-online -> tests fallback)
            fault_led = leds / "red:fault"
            fault_led.mkdir(parents=True)
            (fault_led / "trigger").write_text("[none] timer default-on\n", encoding="utf-8")
            (fault_led / "brightness").write_text("0\n", encoding="utf-8")
            (fault_led / "max_brightness").write_text("1\n", encoding="utf-8")
            (fault_led / "delay_on").write_text("500\n", encoding="utf-8")
            (fault_led / "delay_off").write_text("500\n", encoding="utf-8")

            env = {
                "PATH": "/usr/bin:/bin",
                "VMG8825_LEDS_DIR": str(leds),
                "VMG8825_HWMON_DIR": str(hwmon),
                "VMG8825_BOARD_FILE": str(board),
            }

            # 1. Status with negative sub-zero temp (-0.5 C) and hwmon1 core voltage
            r = subprocess.run([script, "status"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("SoC Temp: -0.5 C", r.stdout)
            self.assertIn("Core Volt: 985 mV", r.stdout)

            # 2. thermal-check alert at 75 C using hwmon1 + fallback red:fault
            (hwmon / "hwmon1/temp1_input").write_text("78200\n", encoding="utf-8")
            r = subprocess.run([script, "thermal-check", "75"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("ALERT: SoC temp 78.2 C >= 75 C", r.stdout)
            self.assertIn("red:fault", r.stdout)
            self.assertEqual((fault_led / "trigger").read_text(encoding="utf-8").strip(), "timer")

            # 3. thermal-check rejects malformed "-" temperature without shell arithmetic crash
            (hwmon / "hwmon1/temp1_input").write_text("-\n", encoding="utf-8")
            r = subprocess.run([script, "thermal-check", "75"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("invalid temperature reading", r.stderr)

            # 4. preset usb with nonexistent explicit LED reports LED not found
            r = subprocess.run([script, "preset", "usb", "nonexistent:led"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("not found", r.stderr)

            # 5. preset default fallback writes max_brightness (e.g. 9) to green:power
            pwr_led = leds / "green:power"
            pwr_led.mkdir(parents=True)
            (pwr_led / "trigger").write_text("[none] timer\n", encoding="utf-8")
            (pwr_led / "brightness").write_text("0\n", encoding="utf-8")
            (pwr_led / "max_brightness").write_text("9\n", encoding="utf-8")
            r = subprocess.run([script, "preset", "default"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((pwr_led / "brightness").read_text(encoding="utf-8").strip(), "9")

            # 6. --persist saves/removes UCI system.led_vmg8825_* sections; without --persist UCI is untouched
            dsl_led = leds / "green:dsl"
            dsl_led.mkdir(parents=True)
            (dsl_led / "trigger").write_text("[none] netdev\n", encoding="utf-8")
            (dsl_led / "brightness").write_text("0\n", encoding="utf-8")
            (dsl_led / "max_brightness").write_text("9\n", encoding="utf-8")
            (dsl_led / "device_name").write_text("\n", encoding="utf-8")
            (dsl_led / "link").write_text("0\n", encoding="utf-8")
            (dsl_led / "tx").write_text("0\n", encoding="utf-8")
            (dsl_led / "rx").write_text("0\n", encoding="utf-8")

            usb_led = leds / "amber:phone"
            usb_led.mkdir(parents=True)
            (usb_led / "trigger").write_text("[none] usbport\n", encoding="utf-8")
            (usb_led / "brightness").write_text("0\n", encoding="utf-8")
            (usb_led / "max_brightness").write_text("9\n", encoding="utf-8")
            (usb_led / "ports").mkdir()
            (usb_led / "ports/usb1-port1").write_text("0\n", encoding="utf-8")

            uci_log = td / "uci.log"
            mock_uci = td / "mock-uci"
            mock_uci.write_text(
                f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{uci_log}'\nexit 0\n",
                encoding="utf-8",
            )
            mock_uci.chmod(0o755)
            env_uci = dict(env)
            env_uci["VMG8825_UCI_BIN"] = str(mock_uci)

            # Without --persist: UCI is NOT called
            r = subprocess.run([script, "preset", "wireguard", "wg0", "green:dsl"], env=env_uci, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(uci_log.exists())

            # With --persist: UCI saves wireguard, usb, and clears on default
            r = subprocess.run([script, "preset", "wireguard", "--persist", "wg0", "green:dsl"], env=env_uci, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("persisted to UCI", r.stdout)

            r = subprocess.run([script, "preset", "usb", "--persist", "amber:phone"], env=env_uci, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("persisted to UCI", r.stdout)

            r = subprocess.run([script, "preset", "default", "--persist"], env=env_uci, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

            log_text = uci_log.read_text(encoding="utf-8")
            self.assertIn("set system.led_vmg8825_wireguard=led", log_text)
            self.assertIn("set system.led_vmg8825_wireguard.dev=wg0", log_text)
            self.assertIn("set system.led_vmg8825_usb.trigger=usbport", log_text)
            self.assertIn("add_list system.led_vmg8825_usb.port=usb1-port1", log_text)
            self.assertIn("-q delete system.led_vmg8825_wireguard", log_text)
            self.assertIn("-q delete system.led_vmg8825_usb", log_text)
            self.assertIn("commit system", log_text)

    def test_vmg8825_diag_offload_and_link_states(self):
        script = REPO_ROOT / "scripts/vmg8825-diag"
        mirror = REPO_ROOT / "openwrt-overlay/target/linux/bcm63xx_arm/base-files/usr/bin/vmg8825-diag"
        self.assertEqual(script.read_bytes(), mirror.read_bytes())

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            ct = td / "nf_conntrack"
            ct.write_text(
                "ipv4 2 tcp 6 100 ESTABLISHED [OFFLOAD] use=2\n"
                "ipv4 2 tcp 6 100 ESTABLISHED [ASSURED] use=2\n"
                "ipv4 2 udp 17 30 [OFFLOAD] use=2\n",
                encoding="utf-8",
            )
            net_dir = td / "net"
            for port, carrier, speed, duplex in [
                ("lan1", "0", "-1", "unknown"),
                ("lan2", "0", "-1", "unknown"),
                ("lan3", "0", "-1", "unknown"),
                ("lan4", "1", "1000", "full"),
                ("wan", "0", "-1", "unknown"),
            ]:
                pdir = net_dir / port
                pdir.mkdir(parents=True)
                (pdir / "carrier").write_text(f"{carrier}\n", encoding="utf-8")
                (pdir / "speed").write_text(f"{speed}\n", encoding="utf-8")
                (pdir / "duplex").write_text(f"{duplex}\n", encoding="utf-8")

            mtd_sysfs = td / "mtd"
            (mtd_sysfs / "mtd1").mkdir(parents=True)
            (mtd_sysfs / "mtd1/name").write_text("firmware\n", encoding="utf-8")
            (mtd_sysfs / "mtd1/offset").write_text("197132288\n", encoding="utf-8")

            env = {
                "PATH": "/usr/bin:/bin",
                "VMG8825_CONNTRACK_FILE": str(ct),
                "VMG8825_NET_DIR": str(net_dir),
                "VMG8825_MTD_SYSFS_DIR": str(mtd_sysfs),
                "VMG8825_OFPART_PARAM_DIR": str(td / "no_ofpart"),
                "VMG8825_BOOTBANK_INFO_FILE": str(td / "no_bootbank"),
            }
            r = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Active NAND Bank: Bank 2", r.stdout)
            self.assertIn("Active conntrack flows: 3 (OFFLOAD: 2)", r.stdout)
            self.assertIn("  lan1: down", r.stdout)
            self.assertIn("  wan: down", r.stdout)
            self.assertIn("  lan4: carrier=1 speed=1000Mbps duplex=full", r.stdout)
            self.assertNotIn("speed=-1Mbps", r.stdout)

    def test_vmg8825_upgrade_help_and_build_validation(self):
        r = subprocess.run(
            [str(REPO_ROOT / "scripts/vmg8825-upgrade"), "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("vmg8825-upgrade --oc PROFILE", r.stdout)

        r = subprocess.run(
            [str(REPO_ROOT / "build.sh"), "--oc", "9999"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Unknown --oc profile", r.stderr)

        r = subprocess.run(
            [str(REPO_ROOT / "build.sh"), "--cferam", "/nonexistent/cferam.001"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not readable", r.stderr)

    def test_rpcd_vmg8825_status_and_fallbacks(self):
        rpcd_script = REPO_ROOT / "openwrt-overlay/target/linux/bcm63xx_arm/base-files/usr/libexec/rpcd/vmg8825"
        acl_file = REPO_ROOT / "openwrt-overlay/target/linux/bcm63xx_arm/base-files/usr/share/rpcd/acl.d/luci-mod-status-vmg8825.json"
        self.assertTrue(os.access(rpcd_script, os.X_OK))

        acl_data = json.loads(acl_file.read_text(encoding="utf-8"))
        self.assertIn("luci-mod-status-vmg8825", acl_data)
        self.assertEqual(
            acl_data["luci-mod-status-vmg8825"]["read"]["ubus"]["vmg8825"],
            ["status"],
        )

        # 1. rpcd list
        r = subprocess.run([str(rpcd_script), "list"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"status": {}})

        # 2. Full mocked sysfs/debugfs/dmesg (OC 1400, HW NAT active, bank 1 wins)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            hwmon = td / "hwmon"
            (hwmon / "hwmon0").mkdir(parents=True)
            (hwmon / "hwmon0/name").write_text("bcm63138_pvtmon\n", encoding="utf-8")
            (hwmon / "hwmon0/temp1_input").write_text("48871\n", encoding="utf-8")
            (hwmon / "hwmon0/in0_input").write_text("1014\n", encoding="utf-8")

            cpufreq = td / "cpufreq"
            cpufreq.mkdir()
            (cpufreq / "scaling_cur_freq").write_text("933333\n", encoding="utf-8")
            (cpufreq / "scaling_max_freq").write_text("1400000\n", encoding="utf-8")
            (cpufreq / "cpuinfo_max_freq").write_text("1400000\n", encoding="utf-8")
            (cpufreq / "scaling_min_freq").write_text("700000\n", encoding="utf-8")
            (cpufreq / "scaling_governor").write_text("ondemand\n", encoding="utf-8")

            hwnat = td / "hwnat"
            hwnat.write_text(
                "BCM63138 Runner Hardware NAT Offload (TC_SETUP_FT)\n"
                "conduit: eth0 (hw_tc=1)\n"
                "active_flows: 12  added: 345  deleted: 333\n"
                "rejected_non_sf2: 1  rejected_unsupported: 2  hw_errors: 0\n",
                encoding="utf-8",
            )

            dmesg = td / "dmesg"
            dmesg.write_text(
                "[    1.500000] ofpart_bcm4908: bank 1 @0x20000 cferam=021\n"
                "[    2.870000] ofpart_bcm4908: bank 2 @0xbc00000 cferam=006\n",
                encoding="utf-8",
            )

            env = {
                "PATH": "/usr/bin:/bin",
                "VMG8825_HWMON_DIR": str(hwmon),
                "VMG8825_THERMAL_DIR": str(td / "thermal"),
                "VMG8825_CPUFREQ_DIR": str(cpufreq),
                "VMG8825_HWNAT_FILE": str(hwnat),
                "VMG8825_DMESG_FILE": str(dmesg),
                "VMG8825_DT_OC_FILE": str(td / "no_dt"),
                "VMG8825_UCI_HWNAT": "1",
            }
            r = subprocess.run([str(rpcd_script), "call", "status"], input="{}", env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st = json.loads(r.stdout)
            self.assertEqual(st["temp_mc"], 48871)
            self.assertEqual(st["core_mv"], 1014)
            self.assertEqual(st["cpu_cur_khz"], 933333)
            self.assertEqual(st["cpu_max_khz"], 1400000)
            self.assertEqual(st["cpu_min_khz"], 700000)
            self.assertEqual(st["governor"], "ondemand")
            self.assertEqual(st["oc_profile"], "1400")
            self.assertIs(st["hwnat_enabled"], True)
            self.assertEqual(st["hwnat_active"], 12)
            self.assertEqual(st["hwnat_added"], 345)
            self.assertEqual(st["hwnat_errors"], 0)
            self.assertEqual(st["active_bank"], 1)
            self.assertEqual(st["active_cferam"], "cferam.021")

            # 3. Wrap-around in dmesg (bank 2 cferam=000 beats bank 1 cferam=999) + thermal_zone0 fallback
            dmesg.write_text(
                "[    1.500000] ofpart_bcm4908: bank 1 @0x20000 cferam=999\n"
                "[    2.870000] ofpart_bcm4908: bank 2 @0xbc00000 cferam=000\n",
                encoding="utf-8",
            )
            tz0 = td / "thermal/thermal_zone0"
            tz0.mkdir(parents=True)
            (tz0 / "temp").write_text("51200\n", encoding="utf-8")
            env_fallback = {
                "PATH": "/usr/bin:/bin",
                "VMG8825_HWMON_DIR": str(td / "empty_hwmon"),
                "VMG8825_THERMAL_DIR": str(td / "thermal"),
                "VMG8825_CPUFREQ_DIR": str(td / "empty_cpufreq"),
                "VMG8825_HWNAT_FILE": str(td / "no_hwnat"),
                "VMG8825_DMESG_FILE": str(dmesg),
                "VMG8825_DT_OC_FILE": str(td / "no_dt"),
                "VMG8825_UCI_HWNAT": "0",
            }
            r = subprocess.run([str(rpcd_script), "call", "status"], input="{}", env=env_fallback, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st2 = json.loads(r.stdout)
            self.assertEqual(st2["temp_mc"], 51200)
            self.assertIsNone(st2["core_mv"])
            self.assertIsNone(st2["cpu_cur_khz"])
            self.assertIsNone(st2["oc_profile"])
            self.assertIs(st2["hwnat_enabled"], False)
            self.assertIsNone(st2["hwnat_active"])
            self.assertEqual(st2["active_bank"], 2)
            self.assertEqual(st2["active_cferam"], "cferam.000")

            # 4. Partial hwnat output (missing active_flows:) preserves added & hw_errors
            partial_hwnat = td / "partial_hwnat"
            partial_hwnat.write_text("added: 42  hw_errors: 0\n", encoding="utf-8")
            env_partial = dict(env_fallback)
            env_partial["VMG8825_HWNAT_FILE"] = str(partial_hwnat)
            r = subprocess.run([str(rpcd_script), "call", "status"], input="{}", env=env_partial, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st3 = json.loads(r.stdout)
            self.assertIsNone(st3["hwnat_active"])
            self.assertEqual(st3["hwnat_added"], 42)
            self.assertEqual(st3["hwnat_errors"], 0)

            # 5. Persistent active_bank from MTD sysfs + cached bootbank.info without dmesg
            mtd_sysfs = td / "mtd_sysfs"
            (mtd_sysfs / "mtd1").mkdir(parents=True)
            (mtd_sysfs / "mtd1/name").write_text("firmware\n", encoding="utf-8")
            (mtd_sysfs / "mtd1/offset").write_text("197132288\n", encoding="utf-8")

            env_mtd_only = dict(env_fallback)
            env_mtd_only["VMG8825_DMESG_FILE"] = str(td / "empty_dmesg")
            (td / "empty_dmesg").write_text("", encoding="utf-8")
            env_mtd_only["VMG8825_MTD_SYSFS_DIR"] = str(mtd_sysfs)
            env_mtd_only["VMG8825_OFPART_PARAM_DIR"] = str(td / "no_ofpart")
            env_mtd_only["VMG8825_BOOTBANK_INFO_FILE"] = str(td / "no_bootbank")
            r = subprocess.run([str(rpcd_script), "call", "status"], input="{}", env=env_mtd_only, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st4 = json.loads(r.stdout)
            self.assertEqual(st4["active_bank"], 2)
            self.assertIsNone(st4["active_cferam"])

            # Cached bootbank.info (no DMESG_FILE set) yields both active_bank & active_cferam
            bootbank_info = td / "vmg8825-bootbank.info"
            bootbank_info.write_text(
                "[    1.530000] ofpart_bcm4908: bank 1 @0x20000 cferam=010\n"
                "[    4.490000] ofpart_bcm4908: bank 2 @0xbc00000 cferam=025\n",
                encoding="utf-8",
            )
            env_cached = dict(env_mtd_only)
            del env_cached["VMG8825_DMESG_FILE"]
            env_cached["VMG8825_BOOTBANK_INFO_FILE"] = str(bootbank_info)
            r = subprocess.run([str(rpcd_script), "call", "status"], input="{}", env=env_cached, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st5 = json.loads(r.stdout)
            self.assertEqual(st5["active_bank"], 2)
            self.assertEqual(st5["active_cferam"], "cferam.025")

            # ofpart module parameters override/provide cferam cleanly
            ofpart_dir = td / "ofpart_params"
            ofpart_dir.mkdir()
            (ofpart_dir / "active_bank").write_text("1\n", encoding="utf-8")
            (ofpart_dir / "bank1_cferam").write_text("24\n", encoding="utf-8")
            (ofpart_dir / "bank2_cferam").write_text("6\n", encoding="utf-8")
            env_ofpart = dict(env_mtd_only)
            env_ofpart["VMG8825_MTD_SYSFS_DIR"] = str(td / "no_mtd")
            env_ofpart["VMG8825_OFPART_PARAM_DIR"] = str(ofpart_dir)
            r = subprocess.run([str(rpcd_script), "call", "status"], input="{}", env=env_ofpart, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st6 = json.loads(r.stdout)
            self.assertEqual(st6["active_bank"], 1)
            self.assertEqual(st6["active_cferam"], "cferam.024")

    def test_vmg8825_bootbank_cli_wrap_and_safety(self):
        script = REPO_ROOT / "scripts/vmg8825-bootbank"
        mirror = REPO_ROOT / "openwrt-overlay/target/linux/bcm63xx_arm/base-files/usr/bin/vmg8825-bootbank"
        self.assertTrue(os.access(script, os.X_OK))
        self.assertTrue(os.access(mirror, os.X_OK))
        self.assertEqual(script.read_bytes(), mirror.read_bytes())

        # 1. --help
        r = subprocess.run([str(script), "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("vmg8825-bootbank switch [--dry-run] [--yes]", r.stdout)

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            act = td / "act"
            bak = td / "bak"
            act.mkdir()
            bak.mkdir()
            dmesg = td / "dmesg"
            dmesg.write_text(
                "[    1.500000] ofpart_bcm4908: bank 1 @0x20000 cferam=021\n"
                "[    2.870000] ofpart_bcm4908: bank 2 @0xbc00000 cferam=006\n",
                encoding="utf-8",
            )
            (act / "1-openwrt").write_bytes(b"")
            (act / "cferam.021").write_bytes(b"CFE")
            (act / "vmlinux.lz").write_bytes(b"KRN")
            (bak / "963138.dtb").write_bytes(b"DTB")
            (bak / "cferam.006").write_bytes(b"CFE")
            (bak / "vmlinux.lz").write_bytes(b"OEMKRN")

            env = {
                "PATH": "/usr/bin:/bin",
                "VMG8825_ACTIVE_DIR": str(act),
                "VMG8825_BACKUP_DIR": str(bak),
                "VMG8825_DMESG_FILE": str(dmesg),
                "VMG8825_CPUFREQ_DIR": str(td / "no_cpufreq"),
                "VMG8825_DT_OC_FILE": str(td / "no_dt"),
            }

            # 2. status detects OpenWrt active + Zyxel OEM backup
            r = subprocess.run([str(script), "status"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Active bank (Bank 1):", r.stdout)
            self.assertIn("OS        : OpenWrt", r.stdout)
            self.assertIn("cferam    : cferam.021", r.stdout)
            self.assertIn("Backup bank (Bank 2):", r.stdout)
            self.assertIn("OS        : Zyxel OEM", r.stdout)
            self.assertIn("cferam    : cferam.006", r.stdout)

            # 3. switch --dry-run computes cferam.005 for active bootfs and does not modify either dir
            r = subprocess.run([str(script), "switch", "--dry-run"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("cferam.021) -> cferam.005", r.stdout)
            self.assertIn("[dry-run]", r.stdout)
            self.assertIn("firmware_backup untouched", r.stdout)
            self.assertTrue((act / "cferam.021").exists())
            self.assertTrue((bak / "cferam.006").exists())
            self.assertFalse((act / "cferam.005").exists())

            # 4. non-interactive switch without --yes refuses safely
            r = subprocess.run(
                [str(script), "switch"],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--yes", r.stderr)
            self.assertTrue((act / "cferam.021").exists())
            self.assertTrue((bak / "cferam.006").exists())

            # 5. wrap-around: active cferam.001, backup cferam.000 -> active cferam.999
            (act / "cferam.021").unlink()
            (act / "cferam.001").write_bytes(b"CFE")
            (bak / "cferam.006").unlink()
            (bak / "cferam.000").write_bytes(b"CFE")
            r = subprocess.run([str(script), "switch", "--dry-run"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("cferam.001) -> cferam.999", r.stdout)

            # 6. pre-wrap: active cferam.000, backup cferam.999 -> active cferam.998
            (act / "cferam.001").unlink()
            (act / "cferam.000").write_bytes(b"CFE")
            (bak / "cferam.000").unlink()
            (bak / "cferam.999").write_bytes(b"CFE")
            r = subprocess.run([str(script), "switch", "--dry-run"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("cferam.000) -> cferam.998", r.stdout)

            # 7. switch --yes lowers ONLY active cferam.000 -> cferam.998 (backup cferam.999 untouched),
            #    then second run detects backup already wins and is a safe no-op
            r = subprocess.run([str(script), "switch", "--yes"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((act / "cferam.998").exists())
            self.assertFalse((act / "cferam.000").exists())
            self.assertTrue((bak / "cferam.999").exists())

            r = subprocess.run([str(script), "switch", "--dry-run"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("already has winning cferam.999", r.stdout)

            # 8. refuses to switch if backup bank is missing vmlinux.lz
            (bak / "vmlinux.lz").unlink()
            r = subprocess.run([str(script), "switch", "--dry-run"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("missing vmlinux.lz", r.stderr)

    def test_vmg8825_ssh_backup_and_install_mocked_ssh(self):
        script = str(REPO_ROOT / "scripts/vmg8825_ssh_backup_and_install.sh")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bindir = td / "bin"
            bindir.mkdir()
            outdir = td / "backup"
            outdir.mkdir()
            (outdir / "existing_subdir").mkdir()
            (outdir / "SHA256SUMS.tmp").write_text("stale\n", encoding="utf-8")

            # Mock ssh script handling /proc/mtd, mtd0/mtd1 dumps, cferam extraction, and failure mode
            mock_ssh = bindir / "ssh"
            mock_ssh.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "remote_cmd=\"${!#}\"\n"
                "case \"$remote_cmd\" in\n"
                "  *'--help'*)\n"
                "    echo 'SSH_CALLED_WITH_HELP' >&2\n"
                "    exit 99\n"
                "    ;;\n"
                "  'cat /proc/mtd')\n"
                "    printf 'dev:    size   erasesize  name\\r\\n'\n"
                "    printf 'mtd0: 00000010 00020000 \"cferom\"\\r\\n'\n"
                "    if [ \"${FAIL_MTD1:-0}\" = \"1\" ]; then\n"
                "      printf 'mtd1: 00000008 00020000 \"badpart\"\\r\\n'\n"
                "    fi\n"
                "    printf 'mtd5: 0bc00000 00020000 \"firmware\"\\r\\n'\n"
                "    ;;\n"
                "  *'/dev/mtd0'*)\n"
                "    printf '0123456789abcdef'\n"
                "    ;;\n"
                "  *'/dev/mtd1'*)\n"
                "    exit 1\n"
                "    ;;\n"
                "  *'cferam.'*)\n"
                "    printf 'CFERAM_DATA'\n"
                "    ;;\n"
                "  *)\n"
                "    exit 1\n"
                "    ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            mock_ssh.chmod(0o755)

            env = dict(os.environ)
            env["PATH"] = f"{bindir}:{env.get('PATH', '/usr/bin:/bin')}"

            # 1. unlock-gui --help must show usage (exit 0) without calling ssh
            r = subprocess.run([script, "unlock-gui", "--help"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("SSH_CALLED_WITH_HELP", r.stderr)
            self.assertIn("Usage:", r.stdout)

            # 2. Successful backup with subdir + stale SHA256SUMS.tmp in outdir
            r = subprocess.run([script, "backup", "root@192.0.2.1", str(outdir)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((outdir / "mtd0_cferom.bin").read_bytes(), b"0123456789abcdef")
            self.assertEqual((outdir / "cferam_router.bin").read_bytes(), b"CFERAM_DATA")
            self.assertFalse((outdir / "SHA256SUMS.tmp").exists())
            chk = subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=outdir, capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)

            # 3. Failing mtd1 warns cleanly, removes partial file, still runs SHA256SUMS, and exits non-zero
            env_fail = dict(env)
            env_fail["FAIL_MTD1"] = "1"
            outdir2 = td / "backup_fail"
            r = subprocess.run([script, "backup", "root@192.0.2.1", str(outdir2)], env=env_fail, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Failed to dump mtd1", r.stderr)
            self.assertFalse((outdir2 / "mtd1_badpart.bin").exists())
            self.assertTrue((outdir2 / "mtd0_cferom.bin").exists())
            self.assertTrue((outdir2 / "SHA256SUMS").exists())


if __name__ == "__main__":
    unittest.main()
