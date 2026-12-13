#!/usr/bin/env python3
"""Print the parts of a compiled DTB that the first boot depends on.

Usage: verify_dtb.py DTB

Decompiles with the host dtc and reports each expected property as found or
NOT FOUND, so a typo in the board dts shows up before it reaches the device.
"""
import re
import subprocess
import sys

CHECKS = [
    ("model", r'model = "[^"]+";'),
    ("root compatible", r'/ \{.*?compatible = [^;]+;'),
    ("bootargs", r'bootargs = "[^"]+";'),
    ("memory", r'memory@40000000 \{.*?\};'),
    ("ramoops", r'ramoops@60000000 \{.*?\};'),
    ("fin_pll", r'clock \{[^}]*clock-frequency = [^;]+;'),
    ("timer", r'\t?timer \{.*?\};'),
    ("mct", r'timer@101c0000 \{.*?\};'),
    ("serial_2", r'serial@14c30000 \{.*?\};'),
    ("dwc3 core", r'usb@0 \{.*?\};'),
    ("usbdrd glue", r'usb@15400000 \{.*?\};'),
    ("tmu", r'tmu@10060000 \{.*?\};'),
    ("ufs", r'ufs@15570000 \{.*?status = "[a-z]+";'),
    ("pcie1 compatible", r'pcie@157b0000 \{[^}]*compatible = "samsung,exynos7420-pcie";'),
    ("pcie1 resources", r'pcie@157b0000 \{[^}]*reg-names = "dbi", "elbi", "phy", "block", "pmu", "cmu", "phy_pcs", "config";'),
    ("pcie1 clocks", r'pcie@157b0000 \{[^}]*sclk_combo_phy_wifi1_26m_gated'),
    ("pcie1 enabled", r'pcie@157b0000 \{[^}]*status = "okay";'),
    ("TF slot disabled", r'mmc@15560000 \{[^}]*status = "disabled";'),
    ("gpu", r'gpu@14ac0000 \{.*?status = "[a-z]+";'),
    ("reboot", r'syscon-reboot \{.*?\};'),
    ("poweroff", r'syscon-poweroff \{.*?\};'),
    ("psci", r'\tpsci \{.*?\};'),
]
COUNTS = [
    ("cpu nodes", r'device_type = "cpu"'),
    ("cpus with psci", r'enable-method = "psci"'),
]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    dts = subprocess.run(["dtc", "-I", "dtb", "-O", "dts", sys.argv[1]],
                         capture_output=True, text=True, check=True).stdout
    failed = False
    for title, pat in CHECKS:
        m = re.search(pat, dts, re.S)
        if not m:
            print(f"{title:14s} NOT FOUND")
            failed = True
            continue
        body = " ".join(m.group(0).split())
        print(f"{title:14s} {body[:330]}")
    for title, pat in COUNTS:
        print(f"{title:14s} {len(re.findall(pat, dts))}")
    print("RESULT:", "FAIL" if failed else "all expected nodes present")


if __name__ == "__main__":
    main()
