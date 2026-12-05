#!/usr/bin/env python3
"""HTTP CONNECT proxy helper for ssh ProxyCommand through the tailnet tunnel proxy.

Usage: ssh-proxy-connect.py <target_host> <target_port>
Reads TUNNEL_PROXY env var (http://user:pass@host:port).
"""
import socket
import os
import sys
import base64
import select


def main():
    target_host = sys.argv[1]
    target_port = int(sys.argv[2])
    proxy_url = os.environ.get("TUNNEL_PROXY", "")
    if proxy_url.startswith("http://"):
        proxy_url = proxy_url[len("http://"):]
    auth, _, hostport = proxy_url.partition("@")
    proxy_host, _, proxy_port = hostport.partition(":")
    proxy_port = int(proxy_port or 80)

    s = socket.create_connection((proxy_host, proxy_port), timeout=25)
    basic = base64.b64encode(auth.encode()).decode()
    req = (
        f"CONNECT {target_host}:{target_port} HTTP/1.1\r\n"
        f"Host: {target_host}:{target_port}\r\n"
        f"Proxy-Authorization: Basic {basic}\r\n"
        f"\r\n"
    )
    s.sendall(req.encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        chunk = s.recv(4096)
        if not chunk:
            sys.stderr.write("proxy: no response\n")
            sys.exit(1)
        resp += chunk
    status_line = resp.split(b"\r\n", 1)[0]
    if b" 200 " not in status_line:
        sys.stderr.write(f"proxy: CONNECT failed: {status_line!r}\n")
        sys.exit(1)
    s.setblocking(False)
    try:
        while True:
            r, _, _ = select.select([0, s], [], [], 60)
            if not r:
                sys.stderr.write("proxy: idle timeout\n")
                break
            if 0 in r:
                d = os.read(0, 65536)
                if not d:
                    break
                # Handle non-blocking send with retry
                view = memoryview(d)
                while view:
                    try:
                        sent = s.send(view)
                        view = view[sent:]
                    except BlockingIOError:
                        # Wait for socket to be writable
                        _, w, _ = select.select([], [s], [], 60)
                        if not w:
                            sys.stderr.write("proxy: send timeout\n")
                            break
            if s in r:
                try:
                    d = s.recv(65536)
                except BlockingIOError:
                    continue
                if not d:
                    break
                os.write(1, d)
    except BrokenPipeError:
        pass
    finally:
        try:
            s.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
