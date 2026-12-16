#!/usr/bin/env python3
"""Bounded CPU5 C2 trial; read-only PMU sampling and guaranteed sysfs restore."""
import collections
import json
import os
import signal
from pathlib import Path
import time

from pro5_mmio import Mmio32

STATE = Path('/sys/devices/system/cpu/cpu5/cpuidle/state1')
TEMP = Path('/sys/class/thermal/thermal_zone0/temp')
REGS = {
    'cpu1_config': 0x105c2280,
    'cpu1_status': 0x105c2284,
    'cpu1_option': 0x105c2288,
    'cpu1_duration': 0x105c2290,
    'apollo_l2_option': 0x105c2628,
}

def snapshot():
    return {key: (STATE / key).read_text().strip()
            for key in ('name', 'disable', 'usage', 'time', 'rejected')}

def phase(mmio, label, seconds):
    counts = {name: collections.Counter() for name in REGS}
    start = time.monotonic()
    end = start + seconds
    next_report = start
    while time.monotonic() < end:
        for name, addr in REGS.items():
            counts[name][f'{mmio.read(addr):#010x}'] += 1
        now = time.monotonic()
        if now >= next_report:
            print(json.dumps({'phase': label, 'elapsed': round(now-start, 3),
                              'temp': int(TEMP.read_text()), 'state': snapshot()}),
                  flush=True)
            next_report += 1
        time.sleep(0.02)
    print(json.dumps({'phase': label, 'register_histograms': counts}), flush=True)

def main():
    if os.uname().release != '7.3.8+7b74301-dirty':
        raise SystemExit('Unexpected kernel; trial refused')
    if Path('/sys/devices/system/clockevents/broadcast/current_device').read_text().strip() != 'pro5-mct-broadcast':
        raise SystemExit('Hardware broadcast is missing; trial refused')
    def stop(signum, frame):
        raise KeyboardInterrupt(f'signal {signum}')
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    os.sched_setaffinity(0, {0})
    if (STATE / 'disable').read_text().strip() != '1':
        raise SystemExit('C2 was already enabled; trial refused')
    for cpu in (6, 7):
        if Path(f'/sys/devices/system/cpu/cpu{cpu}/cpuidle/state1/disable').read_text().strip() != '1':
            raise SystemExit('Another C2 state was enabled; trial refused')
    print(json.dumps({'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                      'kernel': os.uname().release, 'before': snapshot()}), flush=True)
    with Mmio32(REGS.values()) as mmio:
        phase(mmio, 'baseline-disabled', 5)
        try:
            (STATE / 'disable').write_text('0\n')
            phase(mmio, 'cpu5-enabled', 20)
        finally:
            (STATE / 'disable').write_text('1\n')
            print(json.dumps({'restored': snapshot()}), flush=True)
        phase(mmio, 'after-disabled', 5)

if __name__ == '__main__':
    main()
