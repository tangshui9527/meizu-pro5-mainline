#!/usr/bin/env python3
"""Check the board/CPU guards and TMU bind failure in the boot helper."""
import pathlib
import subprocess
import tempfile

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "initramfs/bin/pro5-hardware-start"


def scenario(board=True, a53=True, bind_ok=True):
    with tempfile.TemporaryDirectory() as temp:
        root = pathlib.Path(temp)

        def put(name, value):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
            return path

        put("sys/firmware/devicetree/base/compatible",
            b"meizu,m86\0" if board else b"other,board\0")
        for cpu in (5, 6, 7):
            base = f"sys/devices/system/cpu/cpu{cpu}"
            put(base + "/of_node/compatible",
                b"arm,cortex-a53\0" if a53 else b"arm,cortex-a57\0")
            put(base + "/online", b"0\n")
        put("sys/devices/system/cpu/online", b"0\n")
        gate = put("sys/module/exynos_thermal/parameters/read_only_probe", b"N\n")
        bind = root / "sys/bus/platform/drivers/exynos-tmu/bind"
        bind.parent.mkdir(parents=True)
        if bind_ok:
            bind.write_bytes(b"")
        else:
            bind.mkdir()
        put("dev/kmsg", b"")
        text = SOURCE.read_text().replace("/sys/", str(root / "sys") + "/")
        text = text.replace("/dev/kmsg", str(root / "dev/kmsg"))
        script = put("helper.sh", text.encode())
        result = subprocess.run(["sh", str(script)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        for cpu in (5, 6, 7):
            online = (root / f"sys/devices/system/cpu/cpu{cpu}/online").read_text().strip()
            assert online == ("1" if board and a53 else "0")
        assert gate.read_text().strip() == ("Y" if board and bind_ok else "N")
        if board and bind_ok:
            assert bind.read_text().strip() == "10060000.tmu"
        print(f"PASS board={board} a53={a53} bind_ok={bind_ok}")


if __name__ == "__main__":
    scenario()
    scenario(board=False)
    scenario(a53=False)
    scenario(bind_ok=False)
