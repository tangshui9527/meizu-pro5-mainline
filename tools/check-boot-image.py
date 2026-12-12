#!/usr/bin/env python3
"""Check a finished boot image against what it was supposed to be made of.

Usage: check-boot-image.py IMAGE KERNEL RAMDISK DTB [LIMIT]

Every check prints one line and the last line is the verdict:

  header      Android boot image header version 0, 4096-byte pages, and the
              addresses of the stock image (kernel 0x40080000, ramdisk
              0x42000000, tags 0x40000100)
  kernel      the kernel section is the given file, byte for byte
  ramdisk     the ramdisk section is the given file, byte for byte
  device tree the DTB is inside the kernel, exactly once: it is built in
              (patch 0001) and this is what shows the option took effect
  initramfs   the ramdisk is gzip'd newc cpio with an executable /init
  size        the file ends on a page boundary and is below LIMIT bytes
              (default 24 MiB, the size of the bootimg partition)
"""
import gzip
import hashlib
import struct
import sys

STOCK = {"kernel": 0x40080000, "ramdisk": 0x42000000, "second": 0x40F78000, "tags": 0x40000100}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def cpio_entries(blob):
    """(name, mode) for every entry of a newc cpio archive; raises on bad layout.

    Headers and data have to be 4-byte aligned and only zero padding may
    follow the trailer, which is what the kernel's unpacker expects.
    """
    out, off = [], 0
    while True:
        head = blob[off:off + 110]
        if len(head) != 110 or head[:6] != b"070701":
            raise ValueError(f"no newc header at {off:#x}")
        fields = [int(head[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        size, namesize = fields[6], fields[11]
        name = blob[off + 110:off + 110 + namesize]
        if not name.endswith(b"\0"):
            raise ValueError("name is not NUL terminated")
        name = name[:-1].decode()
        data = off + 110 + namesize
        data += -data % 4
        off = data + size + (-size % 4)
        if name == "TRAILER!!!":
            if any(blob[off:]):
                raise ValueError(f"{len(blob) - off} non-zero bytes after the trailer")
            return out
        out.append((name, fields[1]))


def main():
    if len(sys.argv) not in (5, 6):
        sys.exit(__doc__)
    image, kernel, ramdisk, dtb = (open(p, "rb").read() for p in sys.argv[1:5])
    limit = int(sys.argv[5], 0) if len(sys.argv) == 6 else 24 * 1024 * 1024
    failed = []

    def check(name, ok, detail):
        print(f"{name:12s} {'ok  ' if ok else 'FAIL'} {detail}")
        if not ok:
            failed.append(name)

    magic, ksz, kaddr, rsz, raddr, ssz, saddr, tags, page, ver, _os, board, cmdline, ident, _extra = \
        struct.unpack("<8s10I16s512s32s1024s", image[:1632])
    cmdline_text = cmdline.split(b"\0")[0].decode(errors="replace")
    check("header",
          magic == b"ANDROID!" and page == 4096 and ver == 0 and ssz == 0
          and {"kernel": kaddr, "ramdisk": raddr, "second": saddr, "tags": tags} == STOCK,
          f"page {page}, version {ver}, kernel 0x{kaddr:08x}, ramdisk 0x{raddr:08x}, "
          f"tags 0x{tags:08x}, cmdline '{cmdline_text}'")

    ramdisk_at = page + (ksz + page - 1) // page * page
    end = ramdisk_at + (rsz + page - 1) // page * page
    check("kernel", image[page:page + ksz] == kernel and kernel[56:60] == b"ARMd",
          f"{ksz} bytes, sha256 {sha256(image[page:page + ksz])[:16]}…")
    check("ramdisk", image[ramdisk_at:ramdisk_at + rsz] == ramdisk,
          f"{rsz} bytes, sha256 {sha256(ramdisk)[:16]}…")

    off = kernel.find(dtb)
    check("device tree", off >= 0 and kernel.find(dtb, off + 1) < 0,
          f"{len(dtb)} bytes at kernel offset {off:#x}" if off >= 0 else "DTB is not in the kernel")

    try:
        entries = dict(cpio_entries(gzip.decompress(image[ramdisk_at:ramdisk_at + rsz])))
        ok = entries.get("init", 0) & 0o111 == 0o111 and "bin/busybox" in entries
        detail = f"newc cpio, {len(entries)} entries, /init is executable" if ok \
            else f"newc cpio, /init missing or not executable: {entries.get('init')}"
    except (OSError, ValueError, IndexError) as e:
        ok, detail = False, f"not a readable gzip'd newc cpio ({e})"
    check("initramfs", ok, detail)

    check("size", len(image) == end and len(image) < limit,
          f"{len(image)} bytes ({len(image) / 1048576:.2f} MiB), {limit - len(image)} below the limit")

    print(f"image sha256 {sha256(image)}")
    print("RESULT:", "FAIL, " + ", ".join(failed) if failed else "the image is what it was built from")


if __name__ == "__main__":
    main()
