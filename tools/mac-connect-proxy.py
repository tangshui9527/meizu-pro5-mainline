#!/usr/bin/env python3
"""Minimal HTTP forward proxy (CONNECT + absolute-form GET/POST) so the phone
can reach the internet through the ECM cable while the Mac keeps its routing.

Usage: python3 tools/mac-connect-proxy.py [BIND] [PORT]
"""
import select, socket, sys, threading
from urllib.parse import urlsplit

BIND = sys.argv[1] if len(sys.argv) > 1 else "172.16.44.2"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8080

DROP_HEADERS = {b"proxy-connection", b"proxy-authorization", b"connection", b"keep-alive"}


def pipe(a, b):
    try:
        while True:
            r, _, _ = select.select([a, b], [], [], 30)
            if not r:
                break
            for s in r:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)
    except Exception:
        pass
    finally:
        a.close(); b.close()


def handle(conn):
    try:
        req = b""
        while b"\r\n\r\n" not in req:
            chunk = conn.recv(4096)
            if not chunk:
                conn.close(); return
            req += chunk
        head, _, rest = req.partition(b"\r\n\r\n")
        lines = head.split(b"\r\n")
        method, target, version = lines[0].decode().split(" ", 2)

        if method.upper() == "CONNECT":
            host, port = target.split(":")
            upstream = socket.create_connection((host, int(port)), timeout=15)
            conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            if rest:
                upstream.sendall(rest)
            pipe(conn, upstream)
            return

        # absolute-form: "GET http://host:port/path HTTP/1.1"
        parts = urlsplit(target)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n"); conn.close(); return
        port = parts.port or 80
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        upstream = socket.create_connection((parts.hostname, port), timeout=15)
        keep = [lines[0].split(b" ")[0] + b" " + path.encode() + b" " + lines[0].split(b" ")[2]]
        for ln in lines[1:]:
            name = ln.split(b":", 1)[0].strip().lower()
            if name in DROP_HEADERS:
                continue
            keep.append(ln)
        keep.append(b"Connection: close")
        upstream.sendall(b"\r\n".join(keep) + b"\r\n\r\n" + rest)
        pipe(conn, upstream)
    except Exception:
        try: conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
        except Exception: pass
        conn.close()


srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind((BIND, PORT)); srv.listen(32)
print(f"proxy on {BIND}:{PORT}", flush=True)
while True:
    c, _ = srv.accept()
    threading.Thread(target=handle, args=(c,), daemon=True).start()
