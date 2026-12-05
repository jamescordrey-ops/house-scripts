#!/usr/bin/env python3
"""Minimal web terminal for James: HTTP + websocket -> PTY -> bash.
Listens on 127.0.0.1:7681, basic auth, meant to sit behind the localhost.run tunnel.
Usage: vm-term-server.py  (runs in foreground; Ctrl-C to stop)
"""
import base64, hashlib, json, os, pty, select, socket, struct, threading, time

HOST, PORT = "127.0.0.1", 7681
USER, PASS = "james", os.environ.get("VM_TERM_PASSWORD", "")

HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>Muse VM</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/xterm@5.3.0/css/xterm.css">
<style>html,body{margin:0;height:100%;background:#000}#terminal{height:100%}</style>
</head><body><div id="terminal"></div>
<script src="https://cdn.jsdelivr.net/npm/xterm@5.3.0/lib/xterm.js"></script>
<script src="https://cdn.jsdelivr.net/npm/xterm-addon-fit@0.8.0/lib/xterm-addon-fit.js"></script>
<script>
const term = new Terminal({cursorBlink:true, fontSize:15});
const fit = new FitAddon.FitAddon();
term.loadAddon(fit);
term.open(document.getElementById('terminal'));
fit.fit();
window.addEventListener('resize', ()=>fit.fit());
const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
const ws = new WebSocket(proto + '//' + location.host + '/ws');
ws.binaryType = 'arraybuffer';
ws.onopen = ()=>term.write('\\r\\n\\x1b[32mConnected to Muse VM.\\x1b[0m\\r\\n');
ws.onmessage = (e)=>{
  if (typeof e.data === 'string') term.write(e.data);
  else term.write(new Uint8Array(e.data));
};
ws.onclose = ()=>term.write('\\r\\n\\x1b[31mConnection closed.\\x1b[0m\\r\\n');
term.onData((d)=>{ if(ws.readyState===1) ws.send(d); });
term.focus();
document.getElementById('terminal').addEventListener('click', ()=>term.focus());
</script></body></html>"""

def check_auth(headers):
    for h in headers.split("\r\n"):
        if h.lower().startswith("authorization: basic "):
            try:
                creds = base64.b64decode(h.split(" ", 2)[2]).decode()
                return creds == f"{USER}:{PASS}"
            except Exception:
                return False
    return False

def ws_accept(key):
    return base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()

def send_frame(conn, data):
    if isinstance(data, str):
        data = data.encode()
    n = len(data)
    if n < 126:
        hdr = struct.pack("!BB", 0x82, n)
    elif n < 65536:
        hdr = struct.pack("!BBH", 0x82, 126, n)
    else:
        hdr = struct.pack("!BBQ", 0x82, 127, n)
    conn.sendall(hdr + data)

def recv_frame(conn):
    hdr = conn.recv(2)
    if len(hdr) < 2:
        return None, None
    b1, b2 = hdr[0], hdr[1]
    opcode, masked, ln = b1 & 0x0F, (b2 & 0x80) != 0, b2 & 0x7F
    if ln == 126:
        ln = struct.unpack("!H", recvn(conn, 2))[0]
    elif ln == 127:
        ln = struct.unpack("!Q", recvn(conn, 8))[0]
    mask = recvn(conn, 4) if masked else None
    payload = recvn(conn, ln) if ln else b""
    if masked and mask:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return opcode, payload

def recvn(conn, n):
    buf = b""
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf

def handle_ws(conn):
    pid, pty_fd = pty.fork()
    if pid == 0:
        os.environ["TERM"] = "xterm-256color"
        os.execvp("bash", ["bash", "-i"])
        os._exit(1)
    stop = threading.Event()
    def pty_to_ws():
        try:
            while not stop.is_set():
                r, _, _ = select.select([pty_fd], [], [], 0.2)
                if r:
                    try:
                        data = os.read(pty_fd, 65536)
                    except OSError:
                        break
                    if not data:
                        break
                    send_frame(conn, data)
        except Exception:
            pass
        finally:
            stop.set()
    t = threading.Thread(target=pty_to_ws, daemon=True)
    t.start()
    try:
        conn.settimeout(0.5)
        while not stop.is_set():
            try:
                opcode, payload = recv_frame(conn)
            except (socket.timeout, ConnectionError):
                continue
            except Exception:
                break
            if opcode is None or opcode == 8:
                break
            if opcode == 9:  # ping -> pong
                conn.sendall(struct.pack("!BB", 0x8A, 0))
                continue
            if opcode in (1, 2) and payload:
                try:
                    os.write(pty_fd, payload)
                except OSError:
                    break
    finally:
        stop.set()
        try:
            os.close(pty_fd)
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

def handle(conn):
    try:
        req = b""
        while b"\r\n\r\n" not in req:
            chunk = conn.recv(4096)
            if not chunk:
                return
            req += chunk
            if len(req) > 65536:
                return
        headers = req.decode("iso-8859-1")
        line = headers.split("\r\n")[0]
        parts = line.split(" ")
        if len(parts) < 2:
            return
        method, path = parts[0], parts[1]
        if not check_auth(headers):
            conn.sendall(b"HTTP/1.1 401 Unauthorized\r\nWWW-Authenticate: Basic realm=\"Muse VM\"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        if path == "/ws":
            key = None
            for h in headers.split("\r\n"):
                if h.lower().startswith("sec-websocket-key:"):
                    key = h.split(":", 1)[1].strip()
            if not key:
                return
            resp = ("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                    "Connection: Upgrade\r\nSec-WebSocket-Accept: " + ws_accept(key) + "\r\n\r\n")
            conn.sendall(resp.encode())
            handle_ws(conn)
            return
        body = HTML.encode()
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: "
                    + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except OSError:
            pass

def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(20)
    print(f"listening on {HOST}:{PORT}", flush=True)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=handle, args=(conn,), daemon=True).start()

if __name__ == "__main__":
    main()
