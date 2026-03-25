#!/usr/bin/env python3
"""
WoL Gateway — multi-server wake gate for the GLKVM.
Reads server definitions from servers.json. Routes requests by Host header.

For each configured domain:
  - If server is up and redirect is set → 302 redirect (no proxying)
  - If server is up and redirect is null → show "server is online" page
  - If server is down → send WoL + show waiting page that polls until up
  - /api/status → JSON health check
"""

import http.server
import json
import os
import socket
import subprocess
import sys
import threading
import time

CONFIG_PATH = os.environ.get(
    "WOL_CONFIG", os.path.join(os.path.dirname(__file__), "servers.json")
)
LISTEN_PORT = 8888
CHECK_TIMEOUT = 2
COOLDOWN_SECONDS = 30

# Per-server WoL cooldown tracking
last_wol_times = {}
lock = threading.Lock()


def load_config():
    """Load servers.json and build a domain→server mapping.
    Each route in a server's 'routes' map becomes '{subdomain}.{domain}'
    with its own redirect URL (or null for wake-only)."""
    with open(CONFIG_PATH) as f:
        raw = json.load(f)
    domain = raw["domain"]
    result = {}
    for key, server in raw["servers"].items():
        for subdomain, redirect in server.get("routes", {}).items():
            entry = dict(server)
            entry["redirect"] = redirect
            result[f"{subdomain}.{domain}"] = entry
    return result


def is_server_up(host, port):
    try:
        s = socket.create_connection((host, port), timeout=CHECK_TIMEOUT)
        s.close()
        return True
    except (socket.timeout, ConnectionRefusedError, OSError):
        return False


def send_wol(mac, server_key):
    with lock:
        now = time.time()
        if now - last_wol_times.get(server_key, 0) < COOLDOWN_SECONDS:
            return False
        try:
            subprocess.run(["wakeonlan", mac], check=True, capture_output=True)
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print(f"[WoL] Failed for {server_key}: {e}", flush=True)
            return False
        last_wol_times[server_key] = now
        return True


def get_server(host_header):
    """Match Host header to a server config."""
    servers = load_config()
    # Strip port from Host header
    domain = (host_header or "").split(":")[0]
    return servers.get(domain), domain


WAITING_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{NAME}} — Starting up</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: #101014; color: #e0e0e0;
      display: flex; align-items: center; justify-content: center;
      min-height: 100vh;
    }
    .card {
      text-align: center; padding: 3rem 2rem;
      background: #1a1a22; border-radius: 16px;
      box-shadow: 0 4px 24px rgba(0,0,0,.4);
      max-width: 420px; width: 90%;
    }
    .spinner {
      width: 48px; height: 48px; margin: 0 auto 1.5rem;
      border: 4px solid #333; border-top-color: #00a4dc;
      border-radius: 50%; animation: spin 1s linear infinite;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    h1 { font-size: 1.4rem; margin-bottom: .5rem; color: #fff; }
    p { font-size: .95rem; color: #999; line-height: 1.5; }
    .status { margin-top: 1.5rem; font-size: .85rem; color: #666; }
    .status.online { color: #4caf50; }
  </style>
</head>
<body>
  <div class="card">
    <div class="spinner" id="spinner"></div>
    <h1>Waking up {{NAME}}</h1>
    <p>A magic packet has been sent. The server should be ready in about 30–60 seconds.</p>
    <p class="status" id="status">Checking...</p>
  </div>
  <script>
    const POLL_MS = 5000;
    const REDIRECT = '{{REDIRECT}}';
    async function check() {
      try {
        const r = await fetch('/api/status');
        const d = await r.json();
        const el = document.getElementById('status');
        if (d.online) {
          el.textContent = 'Server is online!' + (REDIRECT ? ' Redirecting...' : '');
          el.className = 'status online';
          document.getElementById('spinner').style.borderTopColor = '#4caf50';
          if (REDIRECT) {
            setTimeout(function() { window.location.href = REDIRECT; }, 1500);
          }
        } else {
          el.textContent = 'Still waking up... (' + new Date().toLocaleTimeString() + ')';
          setTimeout(check, POLL_MS);
        }
      } catch {
        setTimeout(check, POLL_MS);
      }
    }
    setTimeout(check, POLL_MS);
  </script>
</body>
</html>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        server, domain = get_server(self.headers.get("Host"))

        if not server:
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(f"Unknown domain: {domain}".encode())
            return

        host = server["host"]
        port = server["port"]
        mac = server["mac"]
        name = server["name"]
        redirect = server.get("redirect")
        online = is_server_up(host, port)

        if self.path == "/api/status":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(json.dumps({"online": online}).encode())

        elif self.path == "/api/wake":
            sent = send_wol(mac, domain)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"wol_sent": sent, "online": online}).encode())

        elif online and redirect:
            self.send_response(302)
            self.send_header("Location", redirect + self.path)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        elif online and not redirect:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f"<h1>{name} is online.</h1>".encode())

        else:
            send_wol(mac, domain)
            page = WAITING_PAGE.replace("{{NAME}}", name)
            page = page.replace("{{REDIRECT}}", redirect or "")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(page.encode())

    def do_POST(self):
        self.do_GET()

    def log_message(self, fmt, *args):
        print(f"[{time.strftime('%H:%M:%S')}] {args[0]}", flush=True)


if __name__ == "__main__":
    servers = load_config()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else LISTEN_PORT
    server = http.server.HTTPServer(("0.0.0.0", port), Handler)
    print(f"WoL gateway listening on :{port}")
    for domain, cfg in servers.items():
        redir = cfg.get('redirect') or '(wake only)'
        print(f"  {domain} → {cfg['host']}:{cfg['port']} ({cfg['name']}) → {redir}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()
