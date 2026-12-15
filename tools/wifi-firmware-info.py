#!/usr/bin/env python3
"""Read brcmfmac firmware/CLM versions and country without changing settings."""
import argparse
import json
import struct
import subprocess


def read_iovar(interface, name, size):
    # brcmf_vndr_dcmd_hdr, BRCMF_C_GET_VAR, offset immediately after header.
    request = struct.pack('=IiIII', 262, size, 20, 0, 0) + name.encode() + b'\0'
    result = subprocess.run(
        ['iw', 'dev', interface, 'vendor', 'recvbin', '0x001018', '0x1', '-'],
        input=request, capture_output=True, timeout=10, check=True)
    data = result.stdout
    offset = 0
    payload = bytearray()
    while offset + 4 <= len(data):
        length, kind = struct.unpack_from('=HH', data, offset)
        if length < 4 or offset + length > len(data):
            raise ValueError('malformed vendor response')
        if kind == 2:  # BRCMF_NLATTR_DATA
            payload.extend(data[offset + 4:offset + length])
        offset += (length + 3) & ~3
    if len(payload) != size:
        raise ValueError(f'{name}: expected {size} bytes, got {len(payload)}')
    return bytes(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interface', default='wlan0')
    args = parser.parse_args()
    try:
        abbreviation, revision, code = struct.unpack(
            '=4si4s', read_iovar(args.interface, 'country', 12))
        result = dict(
            country=abbreviation.rstrip(b'\0').decode('ascii'),
            firmware_country=code.rstrip(b'\0').decode('ascii'),
            revision=revision)
        for name, size in [('ver', 512), ('clmver', 1024)]:
            result[name] = read_iovar(args.interface, name, size).rstrip(b'\0').decode()
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'firmware query failed: {error}\n')


if __name__ == '__main__':
    main()
