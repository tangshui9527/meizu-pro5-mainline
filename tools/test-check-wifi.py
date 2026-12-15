#!/usr/bin/env python3
"""Exercise Wi-Fi health-check decisions without a device."""
import os
import pathlib
import subprocess
import tempfile
import unittest
KERNEL = 'kernel=7.3.8+cc972b4-dirty\n'
BASE = KERNEL + 'boot_id=fixture-boot\nufs=running\nsystemd=running\n'
class CheckWifiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pro5-check-wifi-')
        self.root = pathlib.Path(self.temp.name)
        self.fixture = self.root / 'state.txt'
        ssh = self.root / 'ssh'
        ssh.write_text('#!/bin/sh\ncat "$WIFI_CHECK_FIXTURE"\n')
        ssh.chmod(0o755)
        self.env = dict(os.environ)
        self.env['PATH'] = str(self.root) + os.pathsep + self.env['PATH']
        self.env['WIFI_CHECK_FIXTURE'] = str(self.fixture)
    def tearDown(self):
        self.temp.cleanup()
    def check(self, state):
        self.fixture.write_text(state)
        return subprocess.run(
            ['python3', 'tools/check-wifi.py', '--ssh-target', 'fixture',
             '--kernel', 'cc972b4'],
            env=self.env, capture_output=True, text=True, check=False)
    def test_healthy_system_passes(self):
        result = self.check(BASE + 'tainted=0\nwifi_carrier=1\nwifi_ipv4=1\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Wi-Fi associated with IPv4', result.stdout)
    def test_kernel_oops_fails_even_if_wifi_is_up(self):
        result = self.check(BASE + 'tainted=128\nwifi_carrier=1\nwifi_ipv4=1\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('TAINT_DIE', result.stderr)
    def test_missing_wifi_fails_without_oops(self):
        result = self.check(BASE + 'tainted=0\nwifi_carrier=0\nwifi_ipv4=0\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('wifi_carrier=0', result.stderr)
    def test_wrong_kernel_fails(self):
        self.fixture.write_text(BASE.replace('cc972b4', 'aca3a38')
                                + 'tainted=0\nwifi_carrier=1\nwifi_ipv4=1\n')
        result = subprocess.run(
            ['python3', 'tools/check-wifi.py', '--ssh-target', 'fixture',
             '--kernel', 'cc972b4'],
            env=self.env, capture_output=True, text=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unexpected kernel', result.stderr)
if __name__ == '__main__':
    unittest.main()
