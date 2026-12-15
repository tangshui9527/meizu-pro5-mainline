#!/usr/bin/env python3
"""Measure Wi-Fi TCP throughput while controlling the device over USB SSH."""

import argparse
import hashlib
import json
import shlex
import socket
import subprocess


REMOTE = r'''
import hashlib, json, socket, sys, time
address, port, mode, size = sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
def ticks():
    return list(map(int, open('/proc/stat').readline().split()[1:9]))
with socket.socket() as server:
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((address, port))
    server.listen(1)
    server.settimeout(20)
    print('READY', flush=True)
    conn, _ = server.accept()
    with conn:
        conn.settimeout(20)
        before = ticks()
        start = time.monotonic()
        digest = hashlib.sha256()
        count = 0
        chunk = b'P' * 65536
        while count < size:
            if mode == 'upload':
                data = chunk[:min(len(chunk), size-count)]
                conn.sendall(data)
            else:
                data = conn.recv(min(len(chunk), size-count))
                if not data:
                    raise RuntimeError('short transfer')
            digest.update(data)
            count += len(data)
        if mode == 'upload':
            conn.shutdown(socket.SHUT_WR)
            if conn.recv(1) != b'K':
                raise RuntimeError('missing receiver acknowledgment')
        else:
            conn.sendall(b'K')
        elapsed = time.monotonic() - start
        delta = [a-b for a,b in zip(ticks(), before)]
        busy = 100 * (sum(delta)-delta[3]-delta[4]) / max(1, sum(delta))
        print(json.dumps(dict(direction=mode, bytes=count, seconds=round(elapsed,3),
            MiB_s=round(count/1048576/elapsed,3), cpu_busy_pct=round(busy,1),
            sha256=digest.hexdigest())), flush=True)
'''


def transfer(args, mode):
    size = args.mib * 1024 * 1024
    command = shlex.join([
        'python3', '-u', '-c', REMOTE, args.device_address, str(args.port),
        mode, str(size),
    ])
    remote = subprocess.Popen([
        'ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
        '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=3',
        args.ssh_target, command,
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        if remote.stdout.readline().strip() != 'READY':
            raise RuntimeError('device server failed: ' + remote.stderr.read().strip())
        digest = hashlib.sha256()
        count = 0
        chunk = b'P' * 65536
        with socket.create_connection((args.device_address, args.port), 8) as conn:
            conn.settimeout(20)
            while count < size:
                if mode == 'upload':
                    data = conn.recv(min(len(chunk), size-count))
                    if not data:
                        raise RuntimeError('short transfer')
                else:
                    data = chunk[:min(len(chunk), size-count)]
                    conn.sendall(data)
                digest.update(data)
                count += len(data)
            if mode == 'upload':
                conn.sendall(b'K')
            else:
                conn.shutdown(socket.SHUT_WR)
                if conn.recv(1) != b'K':
                    raise RuntimeError('missing receiver acknowledgment')
        output, error = remote.communicate(timeout=30)
        if remote.returncode:
            raise RuntimeError(error.strip())
        result = json.loads(output)
        if result['bytes'] != size or result['sha256'] != digest.hexdigest():
            raise RuntimeError('length or SHA-256 mismatch')
        result['verified'] = True
        return result
    finally:
        if remote.poll() is None:
            remote.terminate()
            try:
                remote.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                remote.kill()
                remote.communicate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ssh-target', required=True, help='USB SSH user@host')
    parser.add_argument('--device-address', required=True, help='device Wi-Fi IPv4')
    parser.add_argument('--port', type=int, default=5209)
    parser.add_argument('--mib', type=int, default=32, help='MiB per direction')
    parser.add_argument('--direction', choices=('both', 'upload', 'download'), default='both',
                        help='upload is device to host; download is host to device')
    args = parser.parse_args()
    if args.mib <= 0 or not 1 <= args.port <= 65535:
        parser.error('mib must be positive and port must be 1..65535')
    for mode in ('upload', 'download') if args.direction == 'both' else (args.direction,):
        try:
            print(json.dumps(transfer(args, mode)), flush=True)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
            parser.exit(1, f'{mode}: {error}\n')


if __name__ == '__main__':
    main()
