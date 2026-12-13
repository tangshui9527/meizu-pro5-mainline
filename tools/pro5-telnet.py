#!/usr/bin/env python3
"""Run one command over the initramfs telnetd and print what comes back."""
import socket, sys, time

HOST, PORT = "172.16.44.1", 23

def clean(data):
    out, i = [], 0
    while i < len(data):
        c = data[i]
        if c == 255 and i + 1 < len(data):          # IAC
            if data[i+1] == 255:
                out.append(255); i += 2; continue
            if data[i+1] in (251, 252, 253, 254):   # WILL/WONT/DO/DONT opt
                i += 3; continue
            if data[i+1] == 250:                    # subnegotiation
                j = data.find(b"\xff\xf0", i)
                i = (len(data) if j < 0 else j + 2); continue
            i += 2; continue
        out.append(c); i += 1
    return bytes(out).decode(errors="replace")

def run(cmd, wait=6.0, host=HOST, port=PORT):
    s = socket.create_connection((host, port), timeout=6)
    s.settimeout(wait)
    time.sleep(0.6)
    s.sendall(cmd.encode() + b"\r\n")
    buf = b""
    end = time.time() + wait
    while time.time() < end:
        try:
            b = s.recv(65536)
        except socket.timeout:
            break
        if not b:
            break
        buf += b
    s.close()
    return clean(buf)

if __name__ == "__main__":
    print(run(sys.argv[1] if len(sys.argv) > 1 else "id"))
