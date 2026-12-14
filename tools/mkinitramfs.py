#!/usr/bin/env python3
"""Build the BusyBox initramfs: stage the files, then write a gzip'd newc cpio.

Usage: mkinitramfs.py SOURCE_DIR BUSYBOX_BINARY OUTPUT_CPIO_GZ [PRO5_REBOOT]

SOURCE_DIR is copied as it is (paths, permissions and symlinks kept) and
becomes the root of the initramfs; BusyBox is added as /bin/busybox with
/bin/sh linked to it. When PRO5_REBOOT is given, it is installed at
/bin/pro5-reboot. Device nodes are left out on purpose:
the kernel mounts devtmpfs over /dev and makes them.

The archive is reproducible: entries are sorted, owners are root, times are
zero and the gzip header carries neither timestamp nor file name.

Every path is an argument: the BusyBox binary is a downloaded artifact and is
only ever read as data.
"""
import gzip
import hashlib
import io
import os
import shutil
import stat
import sys


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def newc_entry(ino, name, mode, data=b""):
    """One entry of the ASCII "newc" cpio format, padded to 4 bytes."""
    name = name.encode() + b"\0"
    # ino, mode, uid, gid, nlink, mtime, filesize, devmajor, devminor,
    # rdevmajor, rdevminor, namesize, check: thirteen 8-digit fields.
    fields = (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0)
    out = b"070701" + b"".join(b"%08x" % f for f in fields) + name
    assert len(out) - len(name) == 110
    out += b"\0" * (-len(out) % 4)
    return out + data + b"\0" * (-len(data) % 4)


def stage(source, busybox, reboot_helper, root):
    """Copy the source tree, add BusyBox and the mount points; return its sha256."""
    shutil.copytree(source, root, symlinks=True,
                    ignore=shutil.ignore_patterns("applets.txt"))
    # Mount points have to exist before init can mount anything on them, and
    # an empty directory is not something the source tree can carry.
    for d in ("dev", "proc", "sys", "tmp", "run"):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    bb = os.path.join(root, "bin", "busybox")
    shutil.copyfile(busybox, bb)
    os.chmod(bb, 0o755)
    if reboot_helper:
        helper = os.path.join(root, "bin", "pro5-reboot")
        shutil.copyfile(reboot_helper, helper)
        os.chmod(helper, 0o755)
    # One link per applet, so that every command works even if this busybox
    # was built without "busybox --install". applets.txt is the list of names
    # in this very binary (tools/busybox-applets.py).
    with open(os.path.join(source, "applets.txt"), encoding="utf-8") as f:
        names = [line.strip() for line in f if line.strip()]
    if "sh" not in names or "ash" not in names:
        raise SystemExit("applets.txt does not list sh and ash")
    for name in names:
        link = os.path.join(root, "bin", name)
        if name != "busybox" and not os.path.lexists(link):
            os.symlink("busybox", link)
    return sha256(bb)


def collect(root):
    """(name, mode, data) for everything below root, in a stable order."""
    entries = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in dirnames + sorted(filenames):
            path = os.path.join(dirpath, name)
            st = os.lstat(path)
            if stat.S_ISLNK(st.st_mode):
                entries.append((os.path.relpath(path, root), stat.S_IFLNK | 0o777,
                                os.readlink(path).encode()))
            elif stat.S_ISDIR(st.st_mode):
                entries.append((os.path.relpath(path, root), stat.S_IFDIR | 0o755, b""))
            elif stat.S_ISREG(st.st_mode):
                with open(path, "rb") as f:
                    entries.append((os.path.relpath(path, root),
                                    stat.S_IFREG | (st.st_mode & 0o777), f.read()))
            else:
                raise SystemExit(f"unsupported file type in the initramfs: {path}")
    return sorted(entries)


def main():
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    source, busybox, output = sys.argv[1:4]
    reboot_helper = sys.argv[4] if len(sys.argv) == 5 else None
    root = os.path.join(os.path.dirname(os.path.abspath(output)), "initramfs-root")
    shutil.rmtree(root, ignore_errors=True)
    busybox_hash = stage(source, busybox, reboot_helper, root)

    entries = collect(root)
    blob = io.BytesIO()
    for ino, (name, mode, data) in enumerate(entries, start=7):
        blob.write(newc_entry(ino, name, mode, data))
    blob.write(newc_entry(0, "TRAILER!!!", 0))
    blob.write(b"\0" * (-blob.tell() % 512))

    with open(output, "wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", filename="", mtime=0, compresslevel=9) as gz:
            gz.write(blob.getvalue())

    for name, mode, data in entries:
        if name.startswith("bin/") and "/" not in name[4:]:
            continue
        kind = "l" if stat.S_ISLNK(mode) else "d" if stat.S_ISDIR(mode) else "-"
        print(f"{kind}{mode & 0o777:04o} {len(data):9d}  {name}"
              + (f" -> {data.decode()}" if kind == "l" else ""))
    links = sum(1 for _, mode, _ in entries if stat.S_ISLNK(mode))
    print(f"entries {len(entries)}, of which {links} are applet links in /bin")
    print(f"cpio {blob.tell()} bytes")
    print(f"gzip {os.path.getsize(output)} bytes")
    print(f"busybox sha256 {busybox_hash}")
    print(f"initramfs sha256 {sha256(output)}")


if __name__ == "__main__":
    main()
