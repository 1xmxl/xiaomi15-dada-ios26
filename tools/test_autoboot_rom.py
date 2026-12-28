"""Synthetic unit tests for build_autoboot_rom.py. No device, firmware, or network."""
import gzip
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

import build_autoboot_rom as tool


def make_xnup(cmdline="cpus=8 rd=md0 ufs=2 dada_system=darwin bootcpu=2", kernel=None, ramdisk=None):
    kernel = kernel if kernel is not None else (b"\xfe\xed\xfa\xcf" + b"\x00" * 12 + b"K" * 64)
    if ramdisk is None:
        ramdisk = bytearray(4096)
        ramdisk[32:36] = b"NXSB"
        ramdisk = bytes(ramdisk)
    return tool.pack_xnup({
        "kernel": kernel,
        "ramdisk": ramdisk,
        "cmdline": cmdline.encode("ascii") + b"\0",
    })


def make_boot_v4(inner_bytes):
    compressed = gzip.compress(inner_bytes)
    header = bytearray(4096)
    header[:8] = b"ANDROID!"
    struct.pack_into("<I", header, 8, len(compressed))
    struct.pack_into("<I", header, 40, 4)
    return bytes(header) + compressed


class AutobootRomTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_pack_verify_unpack_roundtrip(self):
        src = self.dir / "in.bin"
        rom = self.dir / "out.img"
        out = self.dir / "roundtrip.bin"
        payload = make_xnup()
        src.write_bytes(payload)

        tool.main(["pack", str(src), str(rom)])
        self.assertEqual(rom.stat().st_size % tool.BLOCK_SIZE, 0)
        tool.main(["verify", str(rom)])
        tool.main(["unpack", str(rom), str(out)])
        self.assertEqual(out.read_bytes(), payload)

    def test_standalone_cmdline_transform(self):
        src = self.dir / "in.bin"
        rom = self.dir / "standalone.img"
        src.write_bytes(make_xnup("cpus=8 rd=md0 ufs=2 dada_system=darwin bootcpu=2 var_store=1"))

        tool.main([
            "pack", str(src), str(rom),
            "--standalone",
            "--add-arg", "dadahaptic=1",
            "--remove-arg", "var_store",
        ])
        _, parts, _ = tool.unwrap_dadaboot(rom.read_bytes())
        tokens = parts["cmdline"].rstrip(b"\0").decode("ascii").split()
        self.assertFalse(any(t.startswith("bootcpu=") for t in tokens))
        self.assertIn("ufs_native_only=1", tokens)
        self.assertIn("dadahaptic=1", tokens)
        self.assertFalse(any(t.startswith("var_store=") for t in tokens))

    def test_corrupt_crc_and_padding_rejected(self):
        envelope = bytearray(tool.wrap_dadaboot(make_xnup()))
        bad_crc = bytearray(envelope)
        bad_crc[12] ^= 0xFF
        with self.assertRaisesRegex(ValueError, "CRC-32"):
            tool.unwrap_dadaboot(bytes(bad_crc))

        bad_pad = bytearray(envelope)
        bad_pad[-1] = 1
        with self.assertRaisesRegex(ValueError, "padding"):
            tool.unwrap_dadaboot(bytes(bad_pad))

        bad_hdr = bytearray(envelope)
        bad_hdr[32] = 1
        with self.assertRaisesRegex(ValueError, "reserved"):
            tool.unwrap_dadaboot(bytes(bad_hdr))

    def test_oversized_payload_rejected(self):
        big = b"X" * (tool.READ_LIMIT + 1)
        with self.assertRaisesRegex(ValueError, "outside"):
            tool.wrap_dadaboot(make_xnup(kernel=big))

    def test_refuses_overwrite_and_bad_cmdline(self):
        existing = self.dir / "exists.img"
        existing.write_bytes(b"keep")
        src = self.dir / "in.bin"
        src.write_bytes(make_xnup())
        with self.assertRaisesRegex(SystemExit, "already exists"):
            tool.main(["pack", str(src), str(existing)])
        self.assertEqual(existing.read_bytes(), b"keep")

        with self.assertRaisesRegex(ValueError, "exceeds limit"):
            tool.update_cmdline("a=" + "1" * (tool.MAX_CMDLINE_BYTES + 10))

    def test_inspect_boot_image_markers(self):
        auto_img = self.dir / "auto.img"
        manual_img = self.dir / "manual.img"
        auto_img.write_bytes(make_boot_v4(b"DADABOOT autoboot: oem write-rom oem run-disk"))
        manual_img.write_bytes(make_boot_v4(b"DADABOOT oem write-rom oem run-disk"))

        tool.main(["inspect-boot", str(auto_img), "--require-autoboot"])
        tool.main(["inspect-boot", str(manual_img)])
        with self.assertRaisesRegex(SystemExit, "autoboot"):
            tool.main(["inspect-boot", str(manual_img), "--require-autoboot"])


if __name__ == "__main__":
    unittest.main()
