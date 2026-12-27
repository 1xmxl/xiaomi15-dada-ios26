"""Exercise USB selection and command ordering without touching a device."""
import unittest
from unittest.mock import call, patch
import phone_test


class PhoneTests(unittest.TestCase):
    def setUp(self):
        mock = patch.object(phone_test, 'fastboot')
        self.fb = mock.start()
        self.addCleanup(mock.stop)

    def run_boot(self, profile='dsu', allow=False):
        phone_test.boot('fb', 'loader.img', 'chosen.bin', profile, allow)

    def test_daily_requires_consent(self):
        with self.assertRaisesRegex(ValueError, 'enables writes'):
            self.run_boot('daily')
        self.fb.assert_not_called()

    def test_ambiguous(self):
        for output in ['', 'one fastboot\ntwo fastboot', 'xnuloader fastboot']:
            self.fb.return_value = output
            with self.assertRaisesRegex(ValueError, 'exactly one'):
                self.run_boot()
        self.assertEqual(self.fb.call_args_list, [call('fb', 'devices')] * 3)

    def test_other_product(self):
        self.fb.side_effect = ['one fastboot', 'product: dada_other']
        with self.assertRaisesRegex(ValueError, 'Xiaomi'):
            self.run_boot()
        self.assertEqual(self.fb.call_count, 2)

    def test_device_changed(self):
        self.fb.side_effect = ['one fastboot', 'product: dada', 'two fastboot']
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.run_boot()
        self.assertEqual(self.fb.call_count, 3)

    def test_disconnect(self):
        self.fb.side_effect = ['one fastboot', 'product: dada', 'one fastboot', '',
                               'xnuloader fastboot', '', '']
        with self.assertRaisesRegex(ValueError, 'disconnected'):
            self.run_boot()
        self.assertEqual(self.fb.call_count, 7)

    def test_temporary_boot(self):
        self.fb.side_effect = ['one fastboot', '(bootloader) product: dada\nOKAY',
                               'one fastboot', '', 'xnuloader fastboot', '',
                               'xnuloader fastboot', '']
        self.run_boot()
        devices = call('fb', 'devices')
        self.assertEqual(self.fb.call_args_list, [
            devices, call('fb', '-s', 'one', 'getvar', 'product'), devices,
            call('fb', '-s', 'one', 'boot', 'loader.img'), devices,
            call('fb', '-s', 'xnuloader', 'stage', 'chosen.bin'), devices,
            call('fb', '-s', 'xnuloader', 'oem', 'run')])


if __name__ == '__main__':
    unittest.main()
