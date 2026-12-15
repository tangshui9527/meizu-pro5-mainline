#!/usr/bin/env python3
"""Exercise the config checker's CLI contract, including failure exit codes."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

CHECKER = pathlib.Path(__file__).with_name("check-defconfig.py")


class ConfigCheckCLI(unittest.TestCase):
    def check_configs(self, wanted, generated, *required):
        with tempfile.TemporaryDirectory(prefix="pro5-kconfig-test-") as directory:
            root = pathlib.Path(directory)
            (root / "defconfig").write_text(wanted)
            (root / "config").write_text(generated)
            return subprocess.run(
                [sys.executable, "-I", str(CHECKER), str(root / "defconfig"),
                 str(root / "config"), *required],
                capture_output=True, text=True, check=False,
            )

    def test_valid_config_exits_zero(self):
        result = self.check_configs(
            'CONFIG_A=y\n# CONFIG_B is not set\nCONFIG_NAME="board"\n',
            'CONFIG_A=y\nCONFIG_NAME="board"\nCONFIG_EXTRA=y\n',
            'A', 'B=n', 'NAME="board"',
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("MISMATCH", result.stdout)

    def test_dropped_defconfig_option_fails(self):
        result = self.check_configs("CONFIG_NEEDED=y\n", "")
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONFIG_NEEDED: defconfig wants y", result.stdout)

    def test_missing_required_option_fails(self):
        result = self.check_configs("", "", "USB_GADGET")
        self.assertEqual(result.returncode, 1)
        self.assertIn("USB_GADGET: required y", result.stdout)

    def test_wrong_required_value_fails(self):
        result = self.check_configs("CONFIG_NR_CPUS=4\n", "CONFIG_NR_CPUS=4\n", "NR_CPUS=8")
        self.assertEqual(result.returncode, 1)
        self.assertIn("NR_CPUS: required 8", result.stdout)


if __name__ == "__main__":
    unittest.main()
