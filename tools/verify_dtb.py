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
    ("tmu read-only", r'tmu@10060000 \{[^}]*samsung,read-only;[^}]*status = "okay";'),
    ("single-core boot", r'bootargs = "[^"\n]*\bmaxcpus=1\b[^"\n]*";'),
    ("ufs", r'ufs@15570000 \{.*?status = "[a-z]+";'),
    ("pcie1 compatible", r'pcie@157b0000 \{[^}]*compatible = "samsung,exynos7420-pcie";'),
    ("pcie1 resources", r'pcie@157b0000 \{[^}]*reg-names = "dbi", "elbi", "phy", "block", "cmu", "phy_pcs", "config";'),
    ("pcie1 clocks", r'pcie@157b0000 \{[^}]*sclk_combo_phy_wifi1_26m_gated'),
    ("pcie1 irq trigger", r'pcie@157b0000 \{[^}]*interrupts = <0x00 0xcd 0x04>;'),
    ("pcie1 enabled", r'pcie@157b0000 \{[^}]*status = "okay";'),
    ("TF slot disabled", r'mmc@15560000 \{[^}]*status = "disabled";'),
    ("gpu", r'gpu@14ac0000 \{.*?status = "[a-z]+";'),
    ("Fastboot reboot mode", r'reboot-mode \{.*?mask = <0xffffffff>;.*?mode-fastboot = <0x0*fc>;.*?\};'),
    ("bootloader reboot mode", r'reboot-mode \{.*?mode-bootloader = <0x0*fe>;.*?\};'),
    ("PMU software reset", r'syscon-reboot \{[^}]*offset = <0x0*400>;[^}]*mask = <0x0*1>;[^}]*value = <0x0*1>;[^}]*\};'),
    ("psci", r'\tpsci \{.*?\};'),
]
COUNTS = [
    ("cpu nodes", r'device_type = "cpu"'),
    ("cpus with psci", r'enable-method = "psci"'),
]


def check_pcie_pmu(dts):
    # A private mapping inside the PMU syscon made PCIe probe fail with -EBUSY.
    # The phandle is assigned by dtc and can change between builds.
    pmu = re.search(r'system-controller@105c0000 \{[^{}]*\bphandle = <(\w+)>;', dts)
    pcie = re.search(r'pcie@157b0000 \{([^{}]*)', dts)
    if not pmu or not pcie or f'samsung,pmu-syscon = <{pmu[1]}>;' not in pcie[1]:
        print("pcie1 PMU      missing or incorrect PMU syscon reference")
        return False
    reg = re.search(r'\breg = <([^>]+)>;', pcie[1])
    cells = [int(value, 0) for value in reg[1].split()] if reg else []
    if len(cells) != 7 * 4:
        print("pcie1 PMU      expected seven address/size pairs")
        return False
    for i in range(0, len(cells), 4):
        hi, lo, size_hi, size_lo = cells[i:i + 4]
        start = (hi << 32) | lo
        size = (size_hi << 32) | size_lo
        if start < 0x105c5000 and start + size > 0x105c0000:
            print(f"pcie1 PMU      resource at {start:#x} overlaps the PMU")
            return False
    print(f"pcie1 PMU      shared system-controller@105c0000 (phandle {pmu[1]})")
    return True


def check_tmu_zone_has_no_trips(dts):
    zone = re.search(r'cluster0-thermal\s*\{([^{}]*)\}', dts, re.S)
    if not zone or "thermal-sensors" not in zone[1] or "trips" in zone[1]:
        print("TMU thermal zone must exist without inherited trips")
        return False
    print("TMU thermal zone has no trips")
    return True


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    dts = subprocess.run(["dtc", "-I", "dtb", "-O", "dts", sys.argv[1]],
                         capture_output=True, text=True, check=True).stdout
    failed = not check_pcie_pmu(dts)
    failed |= not check_tmu_zone_has_no_trips(dts)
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
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
