#!/usr/bin/env python3
"""Check Wi-Fi and kernel health over an existing Pro 5 SSH connection."""
import argparse
import subprocess
import sys
import time


REMOTE = r"""
printf 'kernel='; uname -r
printf 'boot_id='; cat /proc/sys/kernel/random/boot_id
printf 'ufs='; cat /sys/block/sda/device/state
printf 'systemd='; systemctl is-system-running
printf 'tainted='; cat /proc/sys/kernel/tainted
printf 'wifi_carrier='; cat /sys/class/net/wlan0/carrier 2>/dev/null || echo missing
printf 'wifi_ipv4='
ip -4 -o addr show dev wlan0 scope global 2>/dev/null | awk 'END {print NR}'
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ssh-target', required=True)
    parser.add_argument('--kernel', default='', help='required uname -r substring')
    parser.add_argument('--samples', type=int, default=1)
    parser.add_argument('--interval', type=float, default=20)
    args = parser.parse_args()
    if args.samples < 1 or args.interval < 0:
        parser.error('samples must be positive and interval must be nonnegative')
    boot_id = None
    for index in range(args.samples):
        try:
            result = subprocess.run(
                ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5',
                 '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2',
                 args.ssh_target, REMOTE],
                capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f'FAIL: SSH health query failed: {exc}', file=sys.stderr)
            return 1
        if result.returncode:
            print(f'FAIL: SSH health query returned {result.returncode}', file=sys.stderr)
            return 1
        state = dict(line.split('=', 1) for line in result.stdout.splitlines()
                     if '=' in line)
        errors = []
        for key, expected in [('ufs', 'running'), ('systemd', 'running'),
                              ('wifi_carrier', '1')]:
            if state.get(key) != expected:
                errors.append(f'{key}={state.get(key, "missing")}')
        # TAINT_DIE is bit 7: an Oops can leave SSH and systemd functional.
        if not state.get('tainted', '').isdigit():
            errors.append('kernel taint unavailable')
        elif int(state['tainted']) & (1 << 7):
            errors.append('kernel has suffered an Oops (TAINT_DIE)')
        if not state.get('wifi_ipv4', '').isdigit() or int(state['wifi_ipv4']) < 1:
            errors.append('Wi-Fi has no global IPv4 address')
        if not state.get('boot_id'):
            errors.append('boot ID missing')
        elif boot_id is not None and state['boot_id'] != boot_id:
            errors.append('device rebooted during sampling')
        boot_id = state.get('boot_id')
        if args.kernel and args.kernel not in state.get('kernel', ''):
            errors.append(f'unexpected kernel: {state.get("kernel", "missing")}')
        if errors:
            print('FAIL: ' + '; '.join(errors), file=sys.stderr)
            return 1
        print(f'PASS {index + 1}/{args.samples}: {state["kernel"]}, '
              'Wi-Fi associated with IPv4, no kernel Oops, UFS/systemd running',
              flush=True)
        if index + 1 < args.samples:
            time.sleep(args.interval)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
