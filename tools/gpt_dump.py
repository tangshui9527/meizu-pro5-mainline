#!/usr/bin/env python3
"""List partitions from an sgdisk --backup file.

Usage: gpt_dump.py [--sector-size N] BACKUP.bin

sgdisk writes a compact file of 512-byte sectors whatever the disk's logical
sector size is: protective MBR (0x0), primary header (0x200), secondary
header (0x400), then the partition entry arrays (0x600, primary first).
"""
import argparse
import struct
import sys
import uuid
import zlib


def parse_header(buf, off):
    """Decode the 92-byte GPT header at off. Field offsets are absolute within the header."""
    if buf[off:off + 8] != b"EFI PART":
        return None
    (rev, hsize, crc, _res, cur, bkp, first, last) = struct.unpack_from("<IIIIQQQQ", buf, off + 8)
    disk_guid = uuid.UUID(bytes_le=buf[off + 56:off + 72])
    ent_lba, num, esize, ecrc = struct.unpack_from("<QIII", buf, off + 72)
    zeroed = bytearray(buf[off:off + hsize])
    struct.pack_into("<I", zeroed, 16, 0)
    ok = zlib.crc32(zeroed) & 0xFFFFFFFF == crc
    return dict(rev=rev, hsize=hsize, crc=crc, current=cur, backup=bkp,
                first=first, last=last, disk=disk_guid, ent_lba=ent_lba,
                num=num, esize=esize, ecrc=ecrc, crc_ok=ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sector-size", type=int, default=4096)
    ap.add_argument("backup")
    args = ap.parse_args()
    with open(args.backup, "rb") as f:
        buf = f.read()
    ss = args.sector_size
    print(f"file: {len(buf)} bytes")
    pri = parse_header(buf, 512)
    if not pri:
        sys.exit("no primary GPT header at offset 0x200")
    print(f"primary: rev={pri['rev']:#x} header_crc_ok={pri['crc_ok']} entries={pri['num']}"
          f" x {pri['esize']} bytes  first_usable={pri['first']} last_usable={pri['last']}")
    ent_off = 1536
    ent_bytes = pri["num"] * pri["esize"]
    ecrc = zlib.crc32(buf[ent_off:ent_off + ent_bytes]) & 0xFFFFFFFF
    print(f"entries_crc_ok={ecrc == pri['ecrc']}")
    sec = parse_header(buf, 1024)
    if sec:
        print(f"secondary header @file 0x400: crc_ok={sec['crc_ok']} "
              f"first_usable={sec['first']} last_usable={sec['last']}")
    sec_ecrc = zlib.crc32(buf[ent_off + ent_bytes:ent_off + 2 * ent_bytes]) & 0xFFFFFFFF
    print(f"secondary_entries_crc_ok={sec_ecrc == pri['ecrc']}")
    # Linux names a partition after its 1-based GPT entry index, not its order on disk.
    print(f"{'device':8s} {'name':12s} {'first':>8s} {'last':>8s} {'MiB':>9s}  type GUID / attrs")
    for i in range(pri["num"]):
        e = buf[ent_off + i * pri["esize"]: ent_off + (i + 1) * pri["esize"]]
        if not any(e):
            continue
        tguid = uuid.UUID(bytes_le=e[0:16])
        first, last, attrs = struct.unpack_from("<QQQ", e, 32)
        nm = e[56:128].decode("utf-16le").split("\0")[0]
        mib = (last - first + 1) * ss / 1048576
        print(f"sda{i + 1:<5d} {nm:12s} {first:8d} {last:8d} {mib:9.3f}  {tguid} attrs=0x{attrs:x}")
    print()
    print(f"disk GUID: {pri['disk']}")
    print(f"usable range: LBA {pri['first']}..{pri['last']} x {ss} bytes = "
          f"{(pri['last'] - pri['first'] + 1) * ss / 1073741824:.2f} GiB")


if __name__ == "__main__":
    main()
