#!/usr/bin/env python3
"""Compare idle temperature with four versus two A53 CPUs; always restore CPUs."""
import json
from pathlib import Path
import signal
import time

ONLINE = Path('/sys/devices/system/cpu/online')
TEMP = Path('/sys/class/thermal/thermal_zone0/temp')
CORES = [Path(f'/sys/devices/system/cpu/cpu{n}/online') for n in (6, 7)]

def emit(**data):
    print(json.dumps(dict(monotonic=round(time.monotonic(), 3), **data)), flush=True)

def sample(phase, seconds):
    end = time.monotonic() + seconds
    while True:
        online = ONLINE.read_text().strip()
        temp = int(TEMP.read_text())
        emit(phase=phase, temp_mC=temp, online=online)
        if online != ('0,5-7' if phase != 'two-core' else '0,5'):
            raise RuntimeError(f'unexpected online CPU set during {phase}: {online}')
        if temp >= 70000:
            raise RuntimeError('diagnostic temperature ceiling reached')
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(15, remaining))

def set_online(path, online):
    path.write_text('1' if online else '0')
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if path.read_text().strip() == ('1' if online else '0'):
            return
        time.sleep(0.1)
    raise RuntimeError(f'CPU hotplug did not complete: {path}')

def stop(signum, frame):
    raise KeyboardInterrupt(f'signal {signum}')

def main():
    if Path('/sys/firmware/devicetree/base/model').read_bytes().rstrip(b'\0') != b'Meizu Pro 5':
        raise RuntimeError('unsupported board')
    if ONLINE.read_text().strip() != '0,5-7':
        raise RuntimeError('expected four-core r73 baseline')
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    changed = []
    try:
        sample('four-core-baseline', 120)
        for core in CORES:
            set_online(core, False)
            changed.append(core)
        sample('two-core', 300)
    finally:
        for core in reversed(changed):
            if core.read_text().strip() == '0':
                set_online(core, True)
        emit(event='restored', online=ONLINE.read_text().strip())
    sample('four-core-restored', 120)

if __name__ == '__main__':
    main()
