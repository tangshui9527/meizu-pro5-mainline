#!/usr/bin/env python3
"""Print the applet names compiled into a BusyBox binary.

Usage: busybox-applets.py BINARY

BusyBox keeps the applet names as one table of NUL-separated strings, in
alphabetical order, so the table is the longest run of consecutive short
names in the file. The host cannot run an arm64 BusyBox to ask it, so this
is how the list is had on the host; the result is checked against a few
applets the initramfs cannot do without.
"""
import re
import sys

NAME = re.compile(rb"[A-Za-z0-9_.\[\]-]{1,24}")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], "rb") as f:
        data = f.read()

    best, run_start, run_len = (0, 0), 0, 0
    tokens = data.split(b"\0")
    for index, tok in enumerate(tokens):
        if NAME.fullmatch(tok):
            if run_len == 0:
                run_start = index
            run_len += 1
        else:
            if run_len > best[1]:
                best = (run_start, run_len)
            run_len = 0
    if run_len > best[1]:
        best = (run_start, run_len)

    begin, length = best
    names = [t.decode() for t in tokens[begin:begin + length]]
    if length < 100 or names != sorted(names):
        sys.exit(f"no applet table found (longest run: {length} names)")

    for needed in ("ash", "sh", "mount", "dmesg", "ifconfig", "telnetd", "udhcpd",
                   "setsid", "cttyhack", "hostname", "sleep", "mkdir", "ln"):
        if needed not in names:
            sys.exit(f"this busybox has no {needed}")
    for name in names:
        print(name)


if __name__ == "__main__":
    main()
