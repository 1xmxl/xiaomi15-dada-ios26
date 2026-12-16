"""Offline tests. Run with python3 tools/test_v97i.py."""
import contextlib
import io
from pathlib import Path
import struct
import tempfile
import unittest

from check_v97i import unpack, compare_args, check_files, REF
from prepare_v97i import prepare


def payload(parts):
    body = b"".join(struct.pack("<16sII", name, len(data), 0) + data +
                    bytes(-len(data) % 16) for name, data in parts) + bytes(24)
    return struct.pack("<4sI", b"XNUP", len(body)) + body


class ArchiveTests(unittest.TestCase):
    parts = [(b"kernel", b"abc"), (b"ramdisk", b"data"), (b"cmdline", b"flag=1\0")]

    def test_parse(self):
        self.assertEqual(unpack(payload(self.parts))["kernel"], b"abc")

    def test_bad_inputs(self):
        valid = payload(self.parts)
        for data in (b"", b"IPSW", valid[:-1], valid + b"x", payload(self.parts[:2]),
                     payload(self.parts * 2), valid[:24] + bytes([255])*4 + valid[28:],
                     valid[:-1] + b"x"):
            with self.assertRaises(ValueError):
                unpack(data)

    def test_no_values_in_report(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            compare_args(b"a=private a=2 b=hidden\0", "a=1 c=1")
        self.assertNotIn("private", stream.getvalue())
        self.assertNotIn("hidden", stream.getvalue())
        self.assertIn("duplicate keys: 1", stream.getvalue())
        self.assertIn("missing: c", stream.getvalue())
        self.assertIn("changed: a", stream.getvalue())
        with self.assertRaises(ValueError):
            compare_args(b"a=1", "a=1")

    def test_profiles(self):
        self.assertEqual(set(REF["payloads"]), {"daily", "bridge-a", "bridge-b",
                                               "registration-a", "registration-b"})
        for name, meta in REF["payloads"].items():
            args = meta["cmd"].split()
            self.assertIn("dadacpu_profile=2", args)
            self.assertIn("dadawifi=4", args)
            self.assertEqual("bb=1" in args, name.startswith("bridge-"))
            self.assertEqual("dada_cc=1" in args, name.startswith("bridge-"))

    def test_existing_output_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                prepare(Path(d) / "source", Path(d))

    def test_missing_files(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(check_files(Path(d).resolve()))


if __name__ == "__main__":
    unittest.main()
