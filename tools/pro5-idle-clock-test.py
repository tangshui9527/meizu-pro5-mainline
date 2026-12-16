#!/usr/bin/env python3
"""Pro 5 Apollo L2 clock-down diagnostic; read-only unless --test is set."""
import argparse
import json
import os
from pathlib import Path
import signal
import time
from pro5_mmio import Mmio32

BASE = 0x11901000
OFFSET = 0x20
BIT = 1 << 14
TEMP = Path('/sys/class/thermal/thermal_zone0/temp')


def emit(**values):
    print(json.dumps(dict(monotonic=round(time.monotonic(), 3), **values)), flush=True)


def sample(phase, seconds):
    end = time.monotonic() + seconds
    while True:
        temperature = int(TEMP.read_text())
        online = Path('/sys/devices/system/cpu/online').read_text().strip()
        emit(phase=phase, temp_mC=temperature, online=online)
        if temperature >= 70000:
            raise RuntimeError('Diagnostic temperature ceiling reached')
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(15, remaining))


def interrupted(signum, frame):
    raise KeyboardInterrupt(f'Signal {signum}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--test', action='store_true', help='temporarily enable bit 14 and restore it')
    args = parser.parse_args()
    model = Path('/sys/firmware/devicetree/base/model').read_bytes().rstrip(b'\0')
    if model != b'Meizu Pro 5':
        raise RuntimeError('Unsupported board')
    midr = int(Path('/sys/devices/system/cpu/cpu0/regs/identification/midr_el1').read_text(), 16)
    if (midr >> 4) & 0xfff != 0xd03 or (midr >> 24) & 0xff != 0x41:
        raise RuntimeError('Boot CPU must be ARM Cortex-A53')
    if args.test and not os.uname().release.startswith('7.3.8+4ad13c9'):
        raise RuntimeError('This experiment was reviewed for r73 only')
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, interrupted)
    with Mmio32([BASE + OFFSET], writable=args.test) as mmio:
        original = mmio.read(BASE + OFFSET)
        emit(event='initial', register=hex(BASE + OFFSET), value=hex(original), kernel=os.uname().release)
        if not args.test:
            return
        if original & BIT:
            raise RuntimeError('Bit already enabled; no controlled baseline')
        # No PLL, voltage, other CMU word, or other PWR_CTRL bit is changed.
        try:
            sample('baseline', 120)
            if mmio.read(BASE + OFFSET) != original:
                raise RuntimeError('Register changed during baseline')
            mmio.write(BASE + OFFSET, original | BIT)
            actual = mmio.read(BASE + OFFSET)
            emit(event='enabled', value=hex(actual))
            if actual != original | BIT:
                raise RuntimeError('Enable readback mismatch')
            sample('enabled', 300)
        finally:
            current = mmio.read(BASE + OFFSET)
            restore = (current & ~BIT) | (original & BIT)
            mmio.write(BASE + OFFSET, restore)
            actual = mmio.read(BASE + OFFSET)
            emit(event='restored', value=hex(actual), expected=hex(restore))
            if actual != restore:
                raise RuntimeError('Restore readback mismatch')
        sample('restored', 120)


if __name__ == '__main__':
    main()
