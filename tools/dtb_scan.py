#!/usr/bin/env python3
"""Scan a raw partition dump for Flattened Device Tree blobs and extract them.

Usage: dtb_scan.py [--extract-dir DIR] [--prefix NAME] IMAGE

Standard library only. Reads the image as opaque data.
"""
import argparse
import hashlib
import os
import struct
import sys

FDT_MAGIC = b"\xd0\x0d\xfe\xed"
SAMSUNG_MAGIC = b"\xd0\xd0\xfe\xed"


def looks_like_fdt(buf, off):
    if off + 40 > len(buf) or buf[off:off + 4] != FDT_MAGIC:
        return None
    (totalsize, off_struct, off_strings, off_mem_rsv, version,
     last_comp) = struct.unpack_from(">6I", buf, off + 4)
    sane = (0x100 <= totalsize <= 0x200000 and 0x28 <= off_struct < totalsize
            and off_strings < totalsize and version in (16, 17))
    return totalsize if sane else None


def printable(buf, limit=600):
    out, cur = [], []
    for b in buf:
        if 32 <= b < 127:
            cur.append(chr(b))
        else:
            if len(cur) >= 4:
                out.append("".join(cur))
            cur = []
    if len(cur) >= 4:
        out.append("".join(cur))
    return out[:limit]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract-dir")
    ap.add_argument("--prefix", default="dtb")
    ap.add_argument("image")
    args = ap.parse_args()
    with open(args.image, "rb") as f:
        data = f.read()
    print(f"== {os.path.basename(args.image)}: {len(data)} bytes, "
          f"sha256 {hashlib.sha256(data).hexdigest()}")
    print(f"   first 64 bytes: {data[:64].hex()}")
    nonff = len(data.rstrip(b"\xff"))
    print(f"   content up to offset 0x{nonff:x} before all-0xff padding")

    blobs = []
    pos = 0
    while True:
        i = data.find(FDT_MAGIC, pos)
        if i < 0:
            break
        size = looks_like_fdt(data, i)
        if size:
            blobs.append((i, size))
        pos = i + 4
    print(f"   FDT blobs (sane header): {len(blobs)}")
    for n, (off, size) in enumerate(blobs):
        blob = data[off:off + size]
        root_strings = printable(blob)
        model = [s for s in root_strings if "board" in s.lower() or "MEIZU" in s or "SAMSUNG" in s]
        print(f"   [{n}] @0x{off:x} totalsize={size} sha256={hashlib.sha256(blob).hexdigest()[:16]}"
              f" model-ish={model[:3]}")
        if args.extract_dir:
            os.makedirs(args.extract_dir, exist_ok=True)
            out = os.path.join(args.extract_dir, f"{args.prefix}-{n}.dtb")
            with open(out, "wb") as f:
                f.write(blob)
            print(f"        -> {out}")
    sm = data.find(SAMSUNG_MAGIC)
    print(f"   Samsung DTBH container magic (d0d0feed): "
          f"{'@0x%x' % sm if sm >= 0 else 'not found'}")
    words = printable(data[:0x200], limit=20)
    print(f"   leading strings: {words}")


if __name__ == "__main__":
    main()
