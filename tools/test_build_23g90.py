"""Small, synthetic build tests. No proprietary images, keys, network or device."""
from pathlib import Path
import plistlib
import struct
import tempfile
import unittest

import build_system as system
from dada_apfs import inode, read_tree, volume, write_image, materialize, digest
from build_payload import assemble
from check_v97i import unpack


class BuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.paths = [self.base / key for key in system.NAMES]
        root, osvol, app, ex = self.paths
        self.stage = self.base / 'stage0'
        self.out = self.base / 'system.apfs'
        self.stage.write_bytes(struct.pack('<10I', 0xfeedfacf, 0x100000c, 2, 2, 1, 8, 1, 0, 5, 8)
                               + b'/redwood/sbin/init\0')
        for path in [root / system.VERSION, root / 'sbin/launchd', root / 'Applications/test',
                     root / 'private/var/staged_system_apps/Sample.app/file',
                     app / 'usr/libexec/browserkitd', ex / system.CURSOR, self.base / 'jobs/demo.plist',
                     *[osvol / system.DYLD / n for n in system.REQUIRED | {system.CACHE + '.symbols'}]]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'test')
        (root / system.VERSION).write_bytes(plistlib.dumps(
            {'ProductVersion': '26.6.2', 'ProductBuildVersion': '23G90'}))
        self.jobs = read_tree(self.base / 'jobs')

    def test_round_trip(self):
        root = system.compose(self.paths, self.stage, self.jobs)
        write_image(root, 'System', self.out, system.verify)
        with volume(self.out) as v:
            self.assertEqual(inode(v, 'sbin/launchd.ios').contents(), b'test')
            self.assertIsNotNone(v.lookup('Applications/Sample.app/file'))
            self.assertIsNone(v.lookup(system.GRAFTS[0] + '/' + system.DYLD + '/' + system.CACHE + '.symbols'))
            scratch = self.base / 'files'
            scratch.mkdir()
            tree = materialize(v, '/', scratch)
            self.assertEqual(system.child(tree, 'sbin/launchd').source.read_bytes(), self.stage.read_bytes())
        before = digest(self.out)
        with self.assertRaises(ValueError):
            write_image(root, 'System', self.out, system.verify)
        self.assertEqual(digest(self.out), before)
        self.assertEqual((self.paths[0] / 'sbin/launchd').read_bytes(), b'test')

    def test_missing_runtime_cache_with_symbols(self):
        (self.paths[1] / system.DYLD / (system.CACHE + '.01')).unlink()
        with self.assertRaisesRegex(ValueError, 'missing cache'):
            system.compose(self.paths, self.stage, self.jobs)

    def test_wrong_build(self):
        (self.paths[0] / system.VERSION).write_bytes(plistlib.dumps({'ProductBuildVersion': 'wrong'}))
        with self.assertRaisesRegex(ValueError, 'SystemVersion'):
            system.compose(self.paths, self.stage, self.jobs)

    def test_failed_verification_leaves_no_image(self):
        root = system.compose(self.paths, self.stage, self.jobs)
        del root.children['sbin']
        with self.assertRaisesRegex(ValueError, 'launchd'):
            write_image(root, 'System', self.out, system.verify)
        self.assertFalse(self.out.exists())

    def test_dynamic_stage_fails(self):
        data = bytearray(self.stage.read_bytes())
        data[24] |= 4
        with self.assertRaises(ValueError):
            system.check_stage(data)

    def test_bad_payload_fails(self):
        with self.assertRaises(ValueError):
            assemble(b'bad', 'dsu')
        with self.assertRaises(ValueError):
            unpack(b'not a payload')


if __name__ == '__main__':
    unittest.main()
