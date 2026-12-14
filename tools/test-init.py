#!/usr/bin/env python3
"""Run the initramfs /init on the host to exercise its control flow.

Usage: test-init.py INIT SCRIPT

The script runs unchanged except that every absolute path is pointed into a
temporary directory, and the programs it calls are stubs that log their
arguments. /proc, the configfs tree, the UDC and pstore are plain files and
directories, so the branches that matter for a board without a serial line
are covered before they cost a power cycle: both gadget modes, no UDC, no
gadget support, and a busybox without "dmesg -w".

SCRIPT is the shell to run it with; dash is the closest relative of the
busybox ash on the device.
"""
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

STUBS = {
    "busybox": "exit 0",
    "hostname": "exit 0",
    # dmesg: "dmesg" prints a line; "dmesg -w" follows (or fails when asked to)
    "dmesg": """
case "$1" in
	-w) if [ -n "$NO_DMESG_W" ]; then echo "dmesg: unrecognized option -w" >&2; exit 1; fi
	    echo follow >> "$T/calls"
	    echo "Linux version test"; exec sleep 3600 ;;
esac
echo "Linux version test"
""",
    "mount": """
echo "mount $*" >> "$T/calls"
case "$*" in
	*debugfs* | *pstore*) exit 32 ;;
esac
exit 0""",
    "ifconfig": 'echo "ifconfig $*" >> "$T/calls"',
    "udhcpd": """
echo "udhcpd $*" >> "$T/calls"
# udhcpd refuses an interface that does not exist, like the real one
[ -e "$T/cfg/$(sed -n 's/^interface //p' "$2")" ] || exit 1
exit 0""",
    "telnetd": 'echo "telnetd $*" >> "$T/calls"',
}

# (name, kernel cmdline, udc name, gadget support, dmesg -w, what the log must say)
SCENARIOS = [
    ("ecm (the default)", "", "15500000.dwc3", True, True,
     ["usb gadget mode: ecm, device 172.16.44.1/24, host 172.16.44.2",
      "gadget bound to UDC 15500000.dwc3 after 0s", "usb0: 172.16.44.1/24, host side 172.16.44.2",
      "telnetd started on port 23 (root shell, no password)"]),
    ("rndis", "gadget=rndis panic=10", "15500000.dwc3", True, True,
     ["usb gadget mode: rndis, device 172.16.43.1/24, host 172.16.43.2",
      "gadget bound to UDC 15500000.dwc3", "usb0: 172.16.43.1/24, host side 172.16.43.2"]),
    ("unknown gadget name falls back to ecm", "gadget=ether", "xhci-hcd.0.auto", True, True,
     ["usb gadget mode: ecm, device 172.16.44.1/24", "gadget bound to UDC xhci-hcd.0.auto"]),
    ("no UDC", "", "", True, True,
     ["no UDC after 60s: the USB controller driver did not probe",
      "telnetd started on port 23 (root shell, no password)"]),
    ("no gadget support", "", "15500000.dwc3", False, True,
     ["no USB gadget support in the kernel: usb_gadget is missing from configfs"]),
    ("busybox without dmesg -w", "", "15500000.dwc3", True, False,
     ["this busybox has no dmesg -w;", "gadget bound to UDC 15500000.dwc3"]),
]


def rewrite(text, root):
    lines = []
    for line in text.split("\n"):
        if line.startswith("export PATH="):
            line = f'export PATH={root}/stub:$PATH; T={root}; export T'
            continue
        for path in ("/proc/", "/sys/", "/dev/", "/etc/udhcpd.conf"):
            line = line.replace(path, root + path)
        # Every write to the real /dev/kmsg appends one record; the stand-in
        # is a plain file, so it has to be appended to by hand.
        line = line.replace("> " + root + "/dev/kmsg", ">> " + root + "/dev/kmsg")
        for path in ("/tmp", "/run"):
            # a whole path word: followed by a separator, not by more letters
            out, i = "", 0
            while True:
                j = line.find(path, i)
                if j < 0:
                    out += line[i:]
                    break
                end = j + len(path)
                if end == len(line) or line[end] in " \t;/":
                    out += line[i:j] + root + path
                else:
                    out += line[i:end]
                i = end
            line = out
        lines.append(line)
    return "\n".join(lines)


def run(script, init, name, cmdline, udc, gadget, dmesg_w, must_say, wait_seconds):
    root = tempfile.mkdtemp(prefix="pro5-init-test-")
    failed = []
    try:
        for d in ("bin", "stub", "etc", "proc", "dev/pts", "run", "tmp", "sys/fs/pstore",
                  "sys/kernel/debug", "sys/class/tty/ttyGS0", "cfg"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        if gadget:
            os.makedirs(os.path.join(root, "sys/kernel/config/usb_gadget"))
        udc_dir = os.path.join(root, "sys/class/udc")
        os.makedirs(udc_dir)
        if udc:
            open(os.path.join(udc_dir, udc), "w").close()

        with open(os.path.join(root, "proc/cmdline"), "w") as f:
            f.write("console=ttyGS0 rdinit=/init " + cmdline)
        with open(os.path.join(root, "proc/version"), "w") as f:
            f.write("Linux version 7.3.8 test\n")
        with open(os.path.join(root, "dev/kmsg"), "w") as f:
            f.write("")
        open(os.path.join(root, "dev/null"), "w").close()
        with open(os.path.join(root, "sys/class/tty/ttyGS0/carrier"), "w") as f:
            f.write("0\n")
        with open(os.path.join(root, "calls"), "w") as f:
            f.write("")
        open(os.path.join(root, "cfg/usb0"), "w").close()

        for prog, body in STUBS.items():
            path = os.path.join(root, "stub", prog)
            with open(path, "w") as f:
                f.write('#!/bin/sh\n. "$T/stub/env"\n' + body + "\n")
            os.chmod(path, 0o755)
        with open(os.path.join(root, "stub/env"), "w") as f:
            f.write(f'T={root}\nexport T\nNO_DMESG_W={"" if dmesg_w else "1"}\nexport NO_DMESG_W\n')
        # The stubs write the interface name back, as the kernel's configfs does.
        with open(os.path.join(root, "stub/write-ifname"), "w") as f:
            pass

        with open(init, encoding="utf-8") as f:
            text = rewrite(f.read(), root)
        # There is no userdata block device in the host fixture. Keep the
        # missing-device branch, but avoid spending 30 seconds polling it.
        text = text.replace(
            'while [ ! -b "$USERDATA" ] && [ "$i" -lt 30 ]; do\n'
            '\tsleep 1\n'
            '\ti=$((i + 1))\n'
            'done\nDATA_OK=0',
            'while [ ! -b "$USERDATA" ] && [ "$i" -lt 30 ]; do\n'
            '\tsleep 0.01\n'
            '\ti=$((i + 1))\n'
            'done\nDATA_OK=0')
        # "echo usb0 > ifname" lands in a plain file, so the name reads back as usb0
        patched = root + "/init"
        with open(patched, "w") as f:
            f.write(text)

        # The no-UDC path waits a full minute, so that scenario runs with the
        # clock sped up: 60 sleeps of one second become 60 of a tenth.
        if not udc:
            text = text.replace("\n\t\tsleep 1\n\t\ti=$((i + 1))", "\n\t\tsleep 0.1\n\t\ti=$((i + 1))")
            with open(patched, "w") as f:
                f.write(text)

        proc = subprocess.Popen([script, patched], cwd=root,
                                env={"PATH": f"{root}/stub:{os.environ['PATH']}", "T": root,
                                     "NO_DMESG_W": "" if dmesg_w else "1"},
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        deadline = time.time() + wait_seconds
        while time.time() < deadline and proc.poll() is None:
            with open(os.path.join(root, "dev/kmsg"), encoding="utf-8") as f:
                if "telnetd" in f.read():
                    break
            time.sleep(0.2)
        time.sleep(3)   # gives the DHCP loop and the dmesg follower time to run
        alive = proc.poll() is None
        # Its own session, like PID 1: the group holds everything it started
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()

        with open(os.path.join(root, "dev/kmsg"), encoding="utf-8") as f:
            kmsg = f.read()
        with open(os.path.join(root, "calls"), encoding="utf-8") as f:
            calls = f.read()

        for line in must_say:
            if line not in kmsg:
                failed.append(f"log lacks: {line}")
        if "pro5-init: write failed" in kmsg:
            failed.append("a configfs write failed: " + kmsg[kmsg.find("write failed"):].strip())
        if "started: Linux version 7.3.8 test" not in kmsg:
            failed.append("the start line is missing")
        if alive is False:
            failed.append(f"PID 1 exited with {proc.returncode} (it must never exit)")
        if "telnetd -p 23 -l /bin/sh" not in calls:
            failed.append("telnetd was not started")

        g = os.path.join(root, "sys/kernel/config/usb_gadget/pro5")
        if gadget:
            mode = "rndis" if "gadget=rndis" in cmdline else (
                "ncm" if "gadget=ncm" in cmdline else "ecm")
            for link in (f"{mode}.usb0", "acm.usb0"):
                if not os.path.islink(os.path.join(g, "configs/c.1", link)):
                    failed.append(f"{link} is not linked into the configuration")
            for other in ("ecm", "ncm", "rndis"):
                if other != mode and os.path.exists(
                        os.path.join(g, "functions", f"{other}.usb0")):
                    failed.append(f"the {other} function exists in {mode} mode")
            if udc:
                with open(os.path.join(g, "UDC")) as f:
                    if f.read().strip() != udc:
                        failed.append("UDC does not hold the controller name")
                ip = {"rndis": "172.16.43.1", "ncm": "172.16.42.1",
                      "ecm": "172.16.44.1"}[mode]
                if f"ifconfig usb0 {ip} netmask 255.255.255.0 up" not in calls:
                    failed.append("the network interface was not configured")
                with open(os.path.join(root, "etc/udhcpd.conf")) as f:
                    dhcp = f.read()
                for line in ("interface usb0", f"opt router {ip}",
                             f"start {ip.rsplit('.', 1)[0]}.10", f"end {ip.rsplit('.', 1)[0]}.20",
                             "opt subnet 255.255.255.0"):
                    if line not in dhcp:
                        failed.append(f"udhcpd.conf lacks: {line}")
                if "udhcpd " + root + "/etc/udhcpd.conf" not in calls:
                    failed.append("udhcpd was not started")
            else:
                if "UDC" in os.listdir(g):
                    failed.append("the gadget was bound although there is no UDC")
        if dmesg_w and os.path.getsize(os.path.join(root, "tmp/dmesg.log")) == 0:
            failed.append("dmesg.log is empty although the follower was asked to log")
        if dmesg_w and "no dmesg -w" in kmsg:
            failed.append("the follower was replaced although dmesg -w works")

        extra = [l for l in kmsg.split("\n") if "pro5-init:" in l and l not in must_say]
        print(f"{'ok  ' if not failed else 'FAIL'} {name}")
        for line in extra:
            print(f"       {line.strip()}")
        for line in failed:
            print(f"       {line}")
        return not failed
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    init, script = sys.argv[1:]
    if not stat.S_ISREG(os.stat(script).st_mode):
        sys.exit(f"{script} is not a program")
    results = [run(script, init, *s, wait_seconds=30) for s in SCENARIOS]
    print(f"RESULT: {sum(results)} of {len(results)} scenarios passed under {script}")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
