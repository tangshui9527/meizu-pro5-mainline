#!/usr/bin/env python3
"""Check and drive Pro 5 Linux lifecycle transitions over SSH/Fastboot.

This tool never opens the USB ACM console and never calls fastboot getvar.
Fastboot mode requires direct host USB access; run that subcommand from the
host environment that can see the phone.

Examples:
  lifecycle-check.py normal-reboot --ssh-target root@HOST --kernel CONTAINS
  lifecycle-check.py wait-linux --ssh-target root@HOST --since BOOT_ID
  lifecycle-check.py fastboot-roundtrip --ssh-target root@HOST --kernel CONTAINS \
      --fastboot-serial SERIAL --reboot-command '/dev/pro5-reboot fastboot'
  lifecycle-check.py initramfs-roundtrip --ssh-target root@HOST --kernel CONTAINS
"""
import argparse
import shlex
import subprocess
import sys
import threading
import time


def ssh_args(target, timeout):
    return [
        "ssh", "-o", "BatchMode=yes", "-o",
        f"ConnectTimeout={max(2, int(timeout))}", target,
    ]


def query_linux(target, timeout):
    remote = (
        "cat /proc/sys/kernel/random/boot_id; uname -r; "
        "cat /sys/block/sda/device/state; systemctl is-system-running; "
        "findmnt -no SOURCE /; cat /sys/class/tty/console/active"
    )
    try:
        result = subprocess.run(
            [*ssh_args(target, timeout), remote],
            capture_output=True, text=True, timeout=timeout + 2, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    fields = result.stdout.splitlines()
    if len(fields) < 6:
        return None
    return {
        "boot_id": fields[0].strip(),
        "kernel": fields[1].strip(),
        "ufs": fields[2].strip(),
        "systemd": fields[3].strip(),
        "root": fields[4].strip(),
        "consoles": fields[5].strip(),
    }


def wait_for_linux(args, since=None):
    deadline = time.monotonic() + args.timeout
    last = None
    while time.monotonic() < deadline:
        state = query_linux(args.ssh_target, args.ssh_timeout)
        if state:
            last = state
            changed = since is None or state["boot_id"] != since
            ready = (
                changed
                and state["ufs"] == "running"
                and state["systemd"] == "running"
                and state["root"].startswith("/dev/sda44")
                and (not args.kernel or args.kernel in state["kernel"])
            )
            if ready:
                print("Linux ready")
                for key, value in state.items():
                    print(f"{key}: {value}")
                return state
        time.sleep(2)
    print(f"timeout waiting for Linux; last state: {last}", file=sys.stderr)
    return None


def run_ssh_action(target, command, timeout):
    try:
        return subprocess.run(
            [*ssh_args(target, timeout), command],
            capture_output=True, text=True, timeout=timeout + 2, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def initramfs_roundtrip(args, initial):
    if args.timeout < 60:
        print("initramfs-roundtrip requires --timeout >= 60", file=sys.stderr)
        return 2
    # Refuse an existing escape flag: it may express the operator's intent.
    create = run_ssh_action(args.ssh_target, (
        "set -e; test \"$(findmnt -no SOURCE -T /data)\" = /dev/sda44; "
        "test ! -e /data/pro5/stay-init.flag; "
        "touch /data/pro5/stay-init.flag; sync"
    ), 12)
    if create is None or create.returncode:
        print("could not create a new escape flag", file=sys.stderr)
        return 1
    passed = False
    try:
        action = run_ssh_action(args.ssh_target, "/usr/sbin/reboot", 12)
        if action is not None and action.returncode not in (0, 255):
            print((action.stdout + action.stderr).strip(), file=sys.stderr)
            return 1
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            result = run_ssh_action(args.ssh_target, (
                "cat /proc/sys/kernel/random/boot_id; cat /proc/1/comm; "
                "cut -d. -f1 /proc/uptime; "
                "test -f /proc/1/root/data/pro5/stay-init.flag && echo flag-present; "
                "dmesg | grep -F 'stay-init.flag present:' >/dev/null && echo stay-log"
            ), args.ssh_timeout)
            fields = result.stdout.splitlines() if result is not None else []
            if (len(fields) == 5 and fields[0] != initial["boot_id"]
                    and fields[1] == "init" and fields[2].isdigit()
                    and int(fields[2]) >= 50
                    and fields[3:] == ["flag-present", "stay-log"]):
                print(f"escape mode verified: boot_id={fields[0]}, uptime={fields[2]}s")
                passed = True
                break
            time.sleep(2)
    finally:
        # Both views are valid at different stages of the transition. Only
        # this tool's newly created flag is removed, then request hand-over.
        restore = run_ssh_action(args.ssh_target, (
            "if [ \"$(cat /proc/1/comm)\" = init ]; then "
            "rm -f /proc/1/root/data/pro5/stay-init.flag; sync; "
            "touch /proc/1/root/run/boot-ubuntu; else "
            "rm -f /data/pro5/stay-init.flag; sync; fi"
        ), 12)
        if restore is None or restore.returncode not in (0, 255):
            print("escape flag cleanup unconfirmed; inspect the phone before another reboot", file=sys.stderr)
            passed = False
    if not passed:
        print("initramfs escape check failed", file=sys.stderr)
        return 1
    return 0 if wait_for_linux(args, initial["boot_id"]) else 1


def fastboot_watcher(args, stop, outcome):
    deadline = time.monotonic() + args.timeout
    while not stop.is_set() and time.monotonic() < deadline:
        try:
            result = subprocess.run(
                [args.fastboot, "devices"], capture_output=True,
                text=True, timeout=2, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            outcome["error"] = str(exc)
            time.sleep(0.2)
            continue
        found = any(
            len(row.split()) >= 2
            and row.split()[0] == args.fastboot_serial
            and row.split()[1] == "fastboot"
            for row in result.stdout.splitlines()
        )
        if found:
            outcome["seen"] = True
            try:
                reboot = subprocess.run(
                    [args.fastboot, "-s", args.fastboot_serial, "reboot"],
                    capture_output=True, text=True, timeout=12, check=False,
                )
                outcome["reboot_rc"] = reboot.returncode
                outcome["reboot_output"] = (reboot.stdout + reboot.stderr).strip()
            except (OSError, subprocess.TimeoutExpired) as exc:
                outcome["error"] = str(exc)
            return
        time.sleep(0.1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "wait-linux", "normal-reboot", "fastboot-roundtrip", "initramfs-roundtrip"))
    parser.add_argument("--ssh-target", required=True, help="SSH destination, such as root@HOST")
    parser.add_argument("--kernel", default="", help="required substring in uname -r")
    parser.add_argument("--timeout", type=int, default=150, help="transition timeout in seconds")
    parser.add_argument("--ssh-timeout", type=int, default=4)
    parser.add_argument("--since", default="", help="require a different boot ID (wait-linux)")
    parser.add_argument("--fastboot", default="fastboot", help="host fastboot executable")
    parser.add_argument("--fastboot-serial", default="")
    parser.add_argument("--reboot-command", default="/dev/pro5-reboot fastboot", help="Linux helper and argument, e.g. /dev/pro5-reboot fastboot")
    args = parser.parse_args()

    if args.action == "status":
        state = query_linux(args.ssh_target, args.ssh_timeout)
        if not state:
            print("Linux is not reachable over SSH", file=sys.stderr)
            return 1
        for key, value in state.items():
            print(f"{key}: {value}")
        return 0

    if args.action == "wait-linux":
        return 0 if wait_for_linux(args, args.since or None) else 1

    initial = query_linux(args.ssh_target, args.ssh_timeout)
    if (not initial or initial["ufs"] != "running"
            or initial["systemd"] != "running"
            or not initial["root"].startswith("/dev/sda44")
            or (args.kernel and args.kernel not in initial["kernel"])):
        print(f"preflight failed: {initial}", file=sys.stderr)
        return 1
    print(f"before boot_id: {initial['boot_id']}")

    if args.action == "initramfs-roundtrip":
        return initramfs_roundtrip(args, initial)

    if args.action == "normal-reboot":
        action = run_ssh_action(args.ssh_target, "systemctl reboot", 12)
        if action and action.returncode not in (0, 255):
            print((action.stdout + action.stderr).strip(), file=sys.stderr)
            return 1
        result = wait_for_linux(args, initial["boot_id"])
        return 0 if result else 1

    if not args.fastboot_serial:
        parser.error("fastboot-roundtrip requires --fastboot-serial")
    command = shlex.split(args.reboot_command)
    if len(command) != 2 or command[1] != "fastboot":
        parser.error("--reboot-command must be a helper followed by fastboot")
    stop = threading.Event()
    outcome = {}
    watcher = threading.Thread(
        target=fastboot_watcher, args=(args, stop, outcome), daemon=True,
    )
    watcher.start()
    time.sleep(0.3)
    action = run_ssh_action(args.ssh_target, shlex.join(command), 15)
    if action and action.returncode not in (0, 255):
        print((action.stdout + action.stderr).strip(), file=sys.stderr)
    watcher.join(timeout=args.timeout + 2)
    stop.set()
    print(f"fastboot seen: {outcome.get('seen', False)}")
    print(f"fastboot reboot result: {outcome.get('reboot_output', outcome.get('error', 'none'))}")
    if not outcome.get("seen") or outcome.get("reboot_rc") != 0:
        print("Fastboot transition did not complete", file=sys.stderr)
        return 1
    result = wait_for_linux(args, initial["boot_id"])
    return 0 if result else 1


if __name__ == "__main__":
    raise SystemExit(main())
