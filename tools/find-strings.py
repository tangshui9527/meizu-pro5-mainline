#!/usr/bin/env python3
"""Print printable strings from a binary that match any of the given keywords.

Usage: find-strings.py BINARY MIN_LEN KEYWORD [KEYWORD ...]

macOS `strings` lacks -e and cannot take regular expressions, so this is the
portable way to look for a set of words in a firmware image. Case-insensitive
substring match; output is one line per string, deduplicated.
"""
import re
import sys


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    path, min_len, words = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    with open(path, "rb") as f:
        data = f.read()

    seen = set()
    pat = re.compile(rb"[\x20-\x7e]{%d,}" % min_len)
    for m in pat.finditer(data):
        s = m.group().decode("ascii")
        low = s.lower()
        if any(w.lower() in low for w in words) and s not in seen:
            seen.add(s)
            print(f"{m.start():#09x}  {s[:150]}")


if __name__ == "__main__":
    main()
