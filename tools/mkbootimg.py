#!/usr/bin/env python3
"""Pack an Android boot image of header version 0, the layout the Meizu
Pro 5 bootloader boots.

Usage: mkbootimg.py --kernel FILE --ramdisk FILE --output FILE [options]

Options default to the values found in the boot image that ships with the
phone, so that the image is laid out exactly like the one the bootloader is
known to start:

  --pagesize 4096         --base 0x40000000
  --kernel-offset 0x80000 --ramdisk-offset 0x2000000
  --second-offset 0xf78000 --tags-offset 0x100

All four offsets are relative to the base, which gives kernel 0x40080000,
ramdisk 0x42000000, second 0x40f78000 and tags 0x40000100, the addresses of
the stock header. The numbers the board configuration files quote
(0x8000, 0x1f88000, 0xe88000, 0xfff88100) produce the same addresses through
a different arithmetic; only the result matters here.

The kernel must be an uncompressed arm64 Image: the bootloader starts the
kernel of an Android image as is. Nothing is added after the ramdisk, so the
file ends on the next page boundary and its size is the size that has to stay
below the 24 MiB of the bootimg partition.

The id field is filled with the AOSP digest (SHA-1 over kernel, its length,
ramdisk, its length; lengths little-endian 32-bit; zero-padded to 32 bytes).
--id HEX writes the given 32 bytes instead, which is what the positive
control needs: the stock image carries an id computed some other way.
"""
import argparse
import hashlib
import os
import struct
import sys

HEADER_SIZE = 1632
PAGE_MAGIC = b"ANDROID!"
PAD = b"\xff\x00"


def pad(data, size):
    return data + b"\0" * (-len(data) % size)


def build(kernel, ramdisk, second, a, ident):
    kernel_addr = a.base + a.kernel_offset
    ramdisk_addr = a.base + a.ramdisk_offset
    second_addr = a.base + a.second_offset
    tags_addr = a.base + a.tags_offset

    if len(kernel) >= 1 << 32 or len(ramdisk) >= 1 << 32:
        sys.exit("a section is larger than the 32-bit size fields allow")

    header = struct.pack(
        "<8s10I16s512s32s1024s",
        PAGE_MAGIC,
        len(kernel), kernel_addr,
        len(ramdisk), ramdisk_addr,
        len(second), second_addr,
        tags_addr,
        a.pagesize,
        0,                      # header version; "dt size" before that existed
        0,                      # os version and patch level
        a.board.encode()[:15],
        a.cmdline.encode()[:511],
        ident,
        a.extra_cmdline.encode()[:1023],
    )
    assert len(header) == HEADER_SIZE

    image = pad(header, a.pagesize) + pad(kernel, a.pagesize) + pad(ramdisk, a.pagesize)
    if second:
        image += pad(second, a.pagesize)
    return image, kernel_addr, ramdisk_addr, tags_addr


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--ramdisk", required=True)
    ap.add_argument("--second")
    ap.add_argument("--output", required=True)
    ap.add_argument("--pagesize", type=lambda x: int(x, 0), default=4096)
    ap.add_argument("--base", type=lambda x: int(x, 0), default=0x40000000)
    ap.add_argument("--kernel-offset", type=lambda x: int(x, 0), default=0x80000)
    ap.add_argument("--ramdisk-offset", type=lambda x: int(x, 0), default=0x2000000)
    ap.add_argument("--second-offset", type=lambda x: int(x, 0), default=0xf78000)
    ap.add_argument("--tags-offset", type=lambda x: int(x, 0), default=0x100)
    ap.add_argument("--cmdline", default="")
    ap.add_argument("--extra-cmdline", default="")
    ap.add_argument("--board", default="")
    ap.add_argument("--id", help="32 bytes as hex, written to the id field as they are")
    ap.add_argument("--max-size", type=lambda x: int(x, 0), default=24 * 1024 * 1024,
                    help="fail if the image is this large or larger (default: 24 MiB)")
    a = ap.parse_args()

    def read(path):
        with open(path, "rb") as f:
            return f.read()

    kernel, ramdisk = read(a.kernel), read(a.ramdisk)
    second = read(a.second) if a.second else b""

    if kernel[56:60] != b"ARM\x64":
        sys.exit("the kernel does not carry the arm64 Image magic at offset 56; "
                 "the bootloader needs an uncompressed Image")
    if a.pagesize < HEADER_SIZE or a.pagesize & (a.pagesize - 1):
        sys.exit("pagesize must be a power of two of at least 2048")

    if a.id:
        ident = bytes.fromhex(a.id.replace(":", ""))
        if len(ident) != 32:
            sys.exit("--id takes exactly 32 bytes")
    else:
        sha = hashlib.sha1()
        for blob in (kernel, ramdisk, second):
            sha.update(blob)
            sha.update(struct.pack("<I", len(blob)))
        ident = sha.digest() + b"\0" * 12

    image, kernel_addr, ramdisk_addr, tags_addr = build(kernel, ramdisk, second, a, ident)
    if len(image) >= a.max_size:
        sys.exit(f"the image is {len(image)} bytes, it has to stay below {a.max_size}")

    with open(a.output, "wb") as f:
        f.write(image)

    mib = 1024 * 1024
    print(f"kernel  {len(kernel):>9} bytes ({len(kernel) / mib:.2f} MiB) at 0x{kernel_addr:08x}")
    print(f"ramdisk {len(ramdisk):>9} bytes ({len(ramdisk) / mib:.2f} MiB) at 0x{ramdisk_addr:08x}")
    print(f"tags 0x{tags_addr:08x}, page {a.pagesize}, header {HEADER_SIZE} bytes")
    print(f"id     {ident.hex()}")
    print(f"output {os.path.abspath(a.output)}")
    print(f"size   {len(image)} bytes = {len(image) / mib:.2f} MiB "
          f"({a.max_size - len(image)} bytes below the limit)")
    print(f"sha256 {hashlib.sha256(image).hexdigest()}")


if __name__ == "__main__":
    main()
