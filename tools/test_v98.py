"""Set V98_ASSETS to the local test folder to run the offline integration tests."""
from hashlib import sha256
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import v98_dsu as v98


class Options(unittest.TestCase):
    def test_unknown_profile(self):
        with self.assertRaisesRegex(ValueError, "unknown profile"):
            v98.variant(b"", None, "daily")


@unittest.skipUnless(os.environ.get("V98_ASSETS"), "set V98_ASSETS for real payloads")
class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = Path(os.environ["V98_ASSETS"])
        cls.kernel = cls.assets / "radio98-kernel"

    def test_rollback(self):
        self.assertEqual(v98.digest(self.assets / "dada92-usb.img"), v98.LOADER)
        raw = v98.reference(self.assets / "dada97i-daily.bin")
        fallback = (self.assets / "dsu.bin").read_bytes()
        self.assertEqual(sha256(fallback).hexdigest(), v98.DSU)
        self.assertEqual(fallback, v98.assemble(raw, "dsu"))
        v98.verify(fallback, fallback, False)

    def test_single_switch(self):
        raw = v98.reference(self.assets / "dada97i-daily.bin")
        three = (self.assets / "v98-three.bin").read_bytes()
        six = (self.assets / "v98-six.bin").read_bytes()
        self.assertEqual(three, v98.variant(raw, self.kernel, "three"))
        self.assertEqual(six, v98.variant(raw, self.kernel, "six"))
        self.assertEqual(three.count(b"dadascan_dd=0"), 1)
        self.assertEqual(three.replace(b"dadascan_dd=0", b"dadascan_dd=1"), six)
        parts = v98.unpack(three)
        self.assertEqual(parts["kernel"], self.kernel.read_bytes())
        self.assertEqual(parts["ramdisk"], v98.unpack(raw)["ramdisk"])
        self.assertNotIn(b"bb=1", parts["cmdline"].split())

    def test_reject_mislabeled_package(self):
        with patch.object(v98, "boot") as boot, patch("sys.argv", [
                "v98_dsu", "--assets", str(self.assets), "--kernel", str(self.kernel),
                "--mode", "three", "--file", str(self.assets / "v98-six.bin"),
                "--boot-installed-dsu"]):
            with self.assertRaisesRegex(ValueError, "payload mismatch"):
                v98.main()
            boot.assert_not_called()


if __name__ == "__main__":
    unittest.main()
