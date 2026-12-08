#!/usr/bin/env python3
"""Local SSH/tmux dashboard. Uses only the Python standard library."""
import base64
import hashlib
import concurrent.futures
import glob
import json
import os
import pty
import re
import shlex
import select
import shutil
import signal
import socket
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent
PORT = int(os.environ.get("GPU_DASH_PORT", "8765"))
SSH_USER = os.environ.get("GPU_DASH_SSH_USER", "HDCharles")

def ssh_config_path():
    configured = os.environ.get("SSH_CONFIG")
    if configured:
        return Path(os.path.expandvars(os.path.expanduser(configured)))
    return Path.home() / ".ssh" / "config"

def read_ssh_host_aliases(config, visited):
    try:
        config = Path(config).resolve()
        if config in visited:
            return []
        visited.add(config)
        lines = config.read_text().splitlines()
    except OSError:
        return []
    aliases = []
    for line in lines:
        try:
            fields = shlex.split(line, comments=True, posix=True)
        except ValueError:
            continue
        if not fields:
            continue
        directive = fields[0].lower()
        if directive == "include":
            for include in fields[1:]:
                pattern = os.path.expandvars(os.path.expanduser(include))
                if not os.path.isabs(pattern):
                    pattern = str(Path.home() / ".ssh" / pattern)
                for included_path in sorted(glob.glob(pattern)):
                    aliases.extend(read_ssh_host_aliases(included_path, visited))
        elif directive == "host":
            aliases.extend(alias for alias in fields[1:] if not any(c in alias for c in "*!?"))
    return aliases

def ssh_hosts():
    aliases = read_ssh_host_aliases(ssh_config_path(), set())
    unique, seen = [], set()
    for alias in aliases:
        key = alias.casefold()
        if key not in seen:
            unique.append(alias)
            seen.add(key)
    return unique

def ssh_base(batch=True):
    args = ["ssh"]
    if os.environ.get("SSH_CONFIG"):
        args += ["-F", str(ssh_config_path())]
    args += ["-l", SSH_USER, "-o", "ConnectTimeout=4", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=1"]
    if batch:
        args += ["-o", "BatchMode=yes"]
    return args

def discover_host(host):
    # Pick the session with the earliest creation timestamp on this host.
    command = "tmux list-sessions -F '#{session_created} #{session_name}' 2>/dev/null || true; printf '\\n__GPU_DASH_SETTINGS__\\n'; cat ~/.vscode-server/data/Machine/settings.json 2>/dev/null || true"
    try:
        run = subprocess.run(ssh_base() + [host, command], text=True, capture_output=True, timeout=9)
        session_text, marker, settings_text = run.stdout.partition("__GPU_DASH_SETTINGS__")
        sessions = []
        for line in session_text.splitlines():
            fields = line.split(None, 1)
            if len(fields) == 2:
                try: sessions.append((int(fields[0]), fields[1]))
                except ValueError: pass
        created, session = min(sessions) if sessions else (None, None)
        title = ""
        raw = settings_text.strip() if marker else ""
        if raw:
            try:
                # VS Code settings are JSONC; discard comments and trailing commas.
                cleaned = re.sub(r"(?m)^\s*//.*$", "", raw)
                cleaned = re.sub(r"/\*[\s\S]*?\*/", "", cleaned)
                cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
                settings = json.loads(cleaned)
                title = str(settings.get("window.title", "")).strip()
            except (ValueError, AttributeError):
                pass
        # VS Code settings can contain title-format placeholders that are not
        # expanded in the settings file; keep the useful literal part as the label.
        title = re.sub(r"\$\{[^}]*\}", "", title).strip(" \t:|/\\-")
        return {
            "host": host,
            "name": title or host,
            "session": session,
            "session_created": created,
            "reachable": run.returncode == 0,
        }
    except (subprocess.TimeoutExpired, OSError):
        return {"host": host, "name": host, "session": None, "session_created": None, "reachable": False}

def discover_hosts():
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        return list(pool.map(discover_host, ssh_hosts()))

def ws_send(sock, lock, data, opcode=1):
    payload = data if isinstance(data, bytes) else data.encode()
    n = len(payload)
    header = bytes([0x80 | opcode]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack("!H", n) if n < 65536 else bytes([127]) + struct.pack("!Q", n))
    with lock:
        sock.sendall(header + payload)

def ws_recv(sock):
    def exact(n):
        out = b""
        while len(out) < n:
            b = sock.recv(n-len(out))
            if not b: raise ConnectionError()
            out += b
        return out
    first = exact(2)
    opcode, masked, n = first[0] & 15, first[1] & 128, first[1] & 127
    if n == 126: n = struct.unpack("!H", exact(2))[0]
    elif n == 127: n = struct.unpack("!Q", exact(8))[0]
    mask = exact(4) if masked else b""
    payload = exact(n)
    if masked: payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
    return opcode, payload

class Handler(BaseHTTPRequestHandler):
    # WebSocket upgrades require an HTTP/1.1 handshake. Chrome tolerated the
    # BaseHTTPRequestHandler default (HTTP/1.0), but Firefox rejects it.
    protocol_version = "HTTP/1.1"

    def log_message(self, *_): pass
    def do_POST(self):
        if self.path != "/api/status": self.send_error(404); return
        args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        host = args.get("host", "")
        if host not in ssh_hosts(): self.send_error(400, "Unknown SSH host"); return
        try:
            command = "if chg status; then chg_status=0; else chg_status=$?; fi; printf '\\n__GPU_DASH_GPU_MODELS__\\n'; nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null || true; exit \"$chg_status\""
            run = subprocess.run(ssh_base() + [host, command], text=True, capture_output=True, timeout=9)
            status_text, marker, models_text = run.stdout.partition("__GPU_DASH_GPU_MODELS__")
            models = [line.strip() for line in models_text.splitlines() if line.strip()] if marker else []
            body = json.dumps({"text": status_text.strip() or run.stderr.strip(), "models": models, "ok": run.returncode == 0}).encode()
        except Exception as e: body = json.dumps({"text": str(e), "models": [], "ok": False}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
            key = self.headers.get("Sec-WebSocket-Key", "")
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.send_response(101, "Switching Protocols"); self.send_header("Upgrade", "websocket"); self.send_header("Connection", "Upgrade"); self.send_header("Sec-WebSocket-Accept", accept); self.end_headers()
            self.connection.settimeout(None); self.websocket(); return
        if self.path == "/api/discover":
            body = json.dumps({"hosts": discover_hosts(), "ssh_user": SSH_USER}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        path = ROOT / ("index.html" if self.path in ("/", "/index.html") else self.path.lstrip("/"))
        if not path.is_file() or ROOT not in path.resolve().parents: self.send_error(404); return
        data = path.read_bytes(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def websocket(self):
        sock, lock = self.connection, threading.Lock(); child = None; master = None; alive = True
        def read_pty():
            while alive and master is not None:
                try:
                    ready, _, _ = select.select([master], [], [], 0.2)
                    if ready:
                        data = os.read(master, 8192)
                        if data: ws_send(sock, lock, json.dumps({"type":"output", "data":base64.b64encode(data).decode()}))
                        else: break
                except (OSError, ConnectionError): break
            if alive:
                try:
                    _, status = os.waitpid(child, 0)
                    code = os.waitstatus_to_exitcode(status)
                except (ChildProcessError, OSError):
                    code = -1
                try:
                    ws_send(sock, lock, json.dumps({"type": "exit", "code": code}))
                    ws_send(sock, lock, "", opcode=8)
                except OSError:
                    pass
        try:
            while True:
                op, raw = ws_recv(sock)
                if op == 8: break
                if op != 1: continue
                msg = json.loads(raw)
                if msg.get("type") == "connect":
                    host = msg.get("host", "")
                    if host not in ssh_hosts(): ws_send(sock, lock, json.dumps({"type":"error", "text":"Unknown SSH host"})); continue
                    mode = msg.get("mode", "tmux")
                    if mode not in ("tmux", "shell"):
                        ws_send(sock, lock, json.dumps({"type":"error", "text":"Unknown terminal mode"})); continue
                    if child:
                        try: os.kill(child, signal.SIGTERM)
                        except OSError: pass
                    ssh_args = ssh_base(batch=False) + ["-tt", host]
                    if mode == "tmux":
                        target = "=" + str(msg.get("session", ""))
                        remote_command = "exec tmux attach-session -t " + shlex.quote(target)
                        ssh_args.append(remote_command)
                    ssh_args[0] = shutil.which("ssh") or "ssh"
                    ssh_env = os.environ.copy()
                    # xterm.js implements xterm capabilities even when the server
                    # itself was launched from a TERM=dumb shell.
                    ssh_env["TERM"] = "xterm-256color"
                    ssh_env.setdefault("COLORTERM", "truecolor")
                    child, master = pty.fork()
                    if child == 0:
                        os.execve(ssh_args[0], ssh_args, ssh_env)
                    fcntl_set_size(master, msg.get("cols", 100), msg.get("rows", 28))
                    threading.Thread(target=read_pty, daemon=True).start()
                    ws_send(sock, lock, json.dumps({"type":"connected", "host":host}))
                elif msg.get("type") == "input" and master is not None: os.write(master, base64.b64decode(msg["data"]))
                elif msg.get("type") == "resize" and master is not None: fcntl_set_size(master, msg.get("cols", 100), msg.get("rows", 28))
        except (ConnectionError, OSError, ValueError, json.JSONDecodeError): pass
        finally:
            alive = False
            if child:
                try: os.kill(child, signal.SIGTERM)
                except OSError: pass
            if master is not None:
                try: os.close(master)
                except OSError: pass

def fcntl_set_size(fd, cols, rows):
    import fcntl, termios
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", int(rows), int(cols), 0, 0))

if __name__ == "__main__":
    if not shutil.which("ssh"): raise SystemExit("OpenSSH client (ssh) is required")
    print(f"GPU dashboard: http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
