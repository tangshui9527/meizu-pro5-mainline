#!/usr/bin/env python3
"""Compare identical online CPUs with C2 disabled/enabled; always restore."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import signal
import time

from pro5_mmio import Mmio32

ROOT = Path('/sys/devices/system/cpu')
TEMP = Path('/sys/class/thermal/thermal_zone0/temp')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cpus', default='5,6,7')
    parser.add_argument('--baseline', type=int, default=120)
    parser.add_argument('--seconds', type=int, default=300)
    parser.add_argument('--after', type=int, default=120)
    args = parser.parse_args()
    cpus = [int(n) for n in args.cpus.split(',')]
    if not cpus or len(set(cpus)) != len(cpus) or not set(cpus) <= {0, 5, 6, 7}:
        raise SystemExit('Unsupported CPU set')
    if os.uname().release not in ('7.3.8+7b74301-dirty', '7.3.8+66d5476-dirty'):
        raise SystemExit('Unexpected kernel')
    if not all(0 <= n <= 900 for n in (args.baseline, args.seconds, args.after)):
        raise SystemExit('Unbounded duration')
    if (ROOT / 'online').read_text().strip() != '0,5-7':
        raise SystemExit('Unexpected online CPU set')
    if Path('/sys/devices/system/clockevents/broadcast/current_device').read_text().strip() != 'pro5-mct-broadcast':
        raise SystemExit('Hardware broadcast missing')
    with open('/dev/sda26', 'rb') as f:
        if hashlib.sha256(f.read(17502208)).hexdigest() != '88f27fa8af48b3f7c4e0667e2adf54293b8051c0ee2e5dd181e4be461870572b':
            raise SystemExit('r76 rollback is not armed')
    states = {cpu: ROOT / f'cpu{cpu}/cpuidle/state1' for cpu in cpus}
    for state in states.values():
        if (state / 'disable').read_text().strip() != '1':
            raise SystemExit('C2 already enabled')
    registers = {cpu: 0x105c2204 + (0 if cpu == 0 else cpu - 4) * 0x80 for cpu in cpus}
    os.sched_setaffinity(0, {5} if 0 in cpus else {0})
    def stop(signum, frame):
        raise KeyboardInterrupt(f'signal {signum}')
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    def counters():
        return {cpu: {key: int((state / key).read_text())
                      for key in ('disable', 'usage', 'time', 'rejected')}
                for cpu, state in states.items()}
    def phase(mmio, name, seconds):
        counts = {cpu: collections.Counter() for cpu in cpus}
        start = time.monotonic()
        report = start
        while time.monotonic() - start < seconds:
            for cpu, addr in registers.items():
                counts[cpu][hex(mmio.read(addr))] += 1
            now = time.monotonic()
            if now >= report:
                temp = int(TEMP.read_text())
                print(json.dumps(dict(phase=name, elapsed=round(now-start, 3),
                                      temp_mC=temp, states=counters(),
                                      online=(ROOT / 'online').read_text().strip())), flush=True)
                if temp >= 70000:
                    raise RuntimeError('Diagnostic temperature ceiling')
                report += 10
            time.sleep(0.2)
        print(json.dumps(dict(phase=name, histograms=counts, states=counters())), flush=True)
    print(json.dumps(dict(kernel=os.uname().release, cpus=cpus, before=counters())), flush=True)
    with Mmio32(registers.values()) as mmio:
        try:
            phase(mmio, 'disabled-before', args.baseline)
            for state in states.values():
                (state / 'disable').write_text('0\n')
            phase(mmio, 'enabled', args.seconds)
        finally:
            for state in states.values():
                (state / 'disable').write_text('1\n')
            print(json.dumps(dict(restored=counters())), flush=True)
        phase(mmio, 'disabled-after', args.after)

if __name__ == '__main__':
    main()
