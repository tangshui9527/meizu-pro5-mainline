#!/usr/bin/env python3
"""Check that every option a defconfig asks for survived Kconfig expansion.

Usage: check-defconfig.py MINIMAL_DEFCONFIG GENERATED_CONFIG [REQUIRED ...]

Kconfig drops an option silently when its dependencies are not met, so a
defconfig that names a symbol that was renamed or that depends on something
left out still "works" and just leaves the symbol off. This compares each
line of the defconfig with what the generated .config says, and additionally
requires every symbol named on the command line to be =y (or the value a
"SYM=VALUE" argument gives).
"""
import sys


def load(path):
    cfg = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line.startswith("CONFIG_") and "=" in line:
                name, value = line.split("=", 1)
                cfg[name] = value
            elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
                cfg[line[2:-len(" is not set")]] = "n"
    return cfg


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    want, got = load(sys.argv[1]), load(sys.argv[2])

    failed = []
    for name, value in want.items():
        if got.get(name, "n") != value:
            failed.append(f"{name}: defconfig wants {value}, .config has {got.get(name, 'n')}")

    for req in sys.argv[3:]:
        name, _, value = req.partition("=")
        value = value or "y"
        if got.get("CONFIG_" + name, "n") != value:
            failed.append(f"{name}: required {value}, .config has {got.get('CONFIG_' + name, 'n')}")

    print(f"{len(want)} options checked from {sys.argv[1]}")
    for line in failed:
        print("MISMATCH", line)
    print("RESULT:", "FAIL" if failed else "all options took effect")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
