#!/usr/bin/env python3
"""Read-only r73 MFC status/clock snapshot; never attempts a power transition.

A vendor-sequence power-off experiment hung this board and required watchdog
recovery. Keep that failed experiment out of the supported tools.
"""
import json
import os
from pathlib import Path
from pro5_mmio import Mmio32


def main():
    if Path('/sys/firmware/devicetree/base/model').read_bytes().rstrip(b'\0') != b'Meizu Pro 5':
        raise RuntimeError('Unsupported board')
    addresses = [0x105c41a0, 0x105c41a4, 0x105c41a8, 0x10570804]
    addresses += [0x105c0000 + x for x in (0x1470, 0x14b0, 0x14f0, 0x1530, 0x1570, 0x15b0)]
    mfc_addresses = [0x15280000 + off for off in
                     (0x600, 0x200, 0x800, 0x804, 0x808, 0x80c, 0x810,
                      0x900, 0x904, 0x908, 0x90c, 0x910)]
    with Mmio32(addresses + mfc_addresses) as mmio:
        values = {hex(addr): hex(mmio.read(addr)) for addr in addresses}
        if int(values['0x105c41a4'], 16) & 15 == 15:
            values.update({hex(addr): hex(mmio.read(addr)) for addr in mfc_addresses})
        print(json.dumps(dict(kernel=os.uname().release, registers=values)))


if __name__ == '__main__':
    main()
