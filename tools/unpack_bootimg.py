#!/usr/bin/env python3
"""Parse Android boot images and report what each section actually is.

Usage: unpack_bootimg.py [--extract DIR] IMAGE [IMAGE ...]

Standard library only. Images are read as opaque data and never executed.
"""
import argparse
import hashlib
import os
import struct
import sys

FDT_MAGIC = b"\xd0\x0d\xfe\xed"
SIGNATURES = [
    ("gzip", b"\x1f\x8b\x08", 0),
    ("xz", b"\xfd7zXZ\x00", 0),
    ("bzip2", b"BZh", 0),
    ("lz4-legacy", b"\x02\x21\x4c\x18", 0),
    ("lz4-frame", b"\x04\x22\x4d\x18", 0),
    ("lzo", b"\x89LZO\x00\r\n\x1a\n", 0),
    ("zstd", b"\x28\xb5\x2f\xfd", 0),
    ("fdt", FDT_MAGIC, 0),
    ("samsung-dtbh", b"\xd0\xd0\xfe\xed", 0),
    ("cpio-newc", b"070701", 0),
    ("uimage", b"\x27\x05\x19\x56", 0),
    ("arm64-Image", b"ARM\x64", 56),
    ("arm-zImage", b"\x18\x28\x6f\x01", 36),
]


def align(n, page):
    return (n + page - 1) // page * page


def find_signatures(buf, base=0, limit=40):
    """Return sorted (absolute offset, name) for every signature hit in buf."""
    hits = []
    for name, magic, at in SIGNATURES:
        start = 0
        while len(hits) < limit:
            i = buf.find(magic, start)
            if i < 0:
                break
            if at == 0 or i == at:
                hits.append((i + base, name))
            start = i + 1
        if len(hits) >= limit:
            break
    return sorted(hits)


def fdt_totalsize(buf, off):
    """Return totalsize if buf[off:] looks like an FDT header, else None."""
    if off + 40 > len(buf) or buf[off:off + 4] != FDT_MAGIC:
        return None
    totalsize, off_struct, off_strings = struct.unpack_from(">III", buf, off + 4)
    if 0x100 <= totalsize <= 0x200000 and off_struct < totalsize and off_strings < totalsize:
        return totalsize
    return None


def parse(path, extract):
    with open(path, "rb") as f:
        data = f.read()
    name = os.path.basename(path)
    print(f"== {name}: {len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}")
    if data[:8] != b"ANDROID!":
        print(f"   not an ANDROID! image; first 32 bytes: {data[:32].hex()}")
        return
    (ksize, kaddr, rsize, raddr, ssize, saddr, tags, page, field28,
     field2c) = struct.unpack_from("<10I", data, 8)
    board = data[48:64].split(b"\0")[0].decode("latin1")
    cmdline = data[64:576].split(b"\0")[0].decode("latin1")
    extra = data[608:1632].split(b"\0")[0].decode("latin1")
    image_id = data[576:608]
    print(f"   page={page}  board={board!r}")
    print(f"   kernel : size={ksize} ({ksize/1048576:.2f} MiB)  addr=0x{kaddr:08x}")
    print(f"   ramdisk: size={rsize} ({rsize/1048576:.2f} MiB)  addr=0x{raddr:08x}")
    print(f"   second : size={ssize}  addr=0x{saddr:08x}")
    print(f"   tags   : addr=0x{tags:08x}")
    print(f"   offset 0x28 (dt_size / header_version) = {field28}; offset 0x2c = {field2c}")
    print(f"   cmdline={cmdline!r}")
    if extra.strip("\x00"):
        print(f"   extra_cmdline={extra!r}")
    print(f"   id={image_id.hex()}")

    pos = page
    sections = []
    for label, size in (("kernel", ksize), ("ramdisk", rsize), ("second", ssize)):
        if size:
            sections.append((label, pos, size))
            pos += align(size, page)
    for label, off, size in sections:
        blob = data[off:off + size]
        kinds = find_signatures(blob, off)
        desc = ", ".join(f"{n}@0x{o - off:x}" for o, n in kinds[:8]) or "no known magic"
        print(f"   {label:7s} @0x{off:07x}..0x{off + size:07x}: {desc}")
        if extract:
            os.makedirs(extract, exist_ok=True)
            with open(os.path.join(extract, f"{label}.bin"), "wb") as f:
                f.write(blob)
    rest = data[pos:]
    rest_kinds = find_signatures(rest, pos, limit=8)
    content = len(rest.strip(b"\xff\x00"))
    print(f"   after last section: {len(rest)} bytes, of which {content} are not 0x00/0xff padding"
          + (", magic: " + ", ".join(f"{n}@0x{o:x}" for o, n in rest_kinds) if rest_kinds else ""))

    # The AOSP digest, the one mkbootimg.py writes: kernel, ramdisk and
    # second, each followed by its 32-bit length, the second even when empty.
    sha = hashlib.sha1()
    for _, off, size in sections:
        sha.update(data[off:off + size])
        sha.update(struct.pack("<I", size))
    if not ssize:
        sha.update(struct.pack("<I", 0))
    print(f"   id recomputed the AOSP way = {sha.hexdigest()}"
          f" -> {'MATCH' if sha.digest() == image_id[:20] else 'differs'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", metavar="DIR",
                    help="write each section to DIR (one image per invocation)")
    ap.add_argument("images", nargs="+")
    args = ap.parse_args()
    if args.extract and len(args.images) != 1:
        sys.exit("--extract takes exactly one image")
    for p in args.images:
        parse(p, args.extract)


if __name__ == "__main__":
    main()
