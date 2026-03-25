# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

A Wake-on-LAN gateway for a GL.iNet GLKVM (or any always-on Tailscale node). Visit a URL → server wakes up → you get redirected. No traffic is proxied — the GLKVM only handles the initial bounce. Caddy provides valid TLS via Cloudflare DNS challenge.

## Architecture

```
servers.json (single source of truth, gitignored)
    ↓
deploy.sh (orchestrator)
    ├→ generate-caddyfile.py  → Caddyfile (generated, gitignored)
    ├→ sync-dns.py            → Cloudflare A records via API
    ├→ SCP to GLKVM           → uploads configs, scripts, init scripts
    ├→ SSH restart services   → nginx, wol-gateway, caddy
    └→ verify.py              → curls every domain, checks TLS
```

**On the GLKVM at runtime:**
- `wol-gateway.py` — HTTP server on port 8888: routes by Host header, sends WoL packets, serves waiting page or redirects
- `Caddy` — TLS termination on Tailscale IP :443, reverse proxies to wol-gateway
- `nginx` — KVM web UI on LAN/localhost (untouched by Caddy)

## Commands

```bash
./deploy.sh          # Generate configs → sync DNS → upload → restart → verify
./deploy.sh --full   # Same + rebuild Caddy binary (armv7 + cloudflare-dns plugin)

# Individual steps (run from repo root):
python3 generate-caddyfile.py   # Regenerate Caddyfile from servers.json
python3 sync-dns.py             # Create/update Cloudflare A records
python3 verify.py               # Check all domains are reachable with valid TLS
```

## Configuration

All config flows from two gitignored files:

- **`servers.json`** — IPs, MACs, domains, routes (copy from `servers.example.json`)
- **`.env`** — `CLOUDFLARE_API_TOKEN` and `GLKVM_SSH` (SSH target, defaults to `root@glkvm`)

## Key Constraints

- **Python stdlib only** — no external dependencies, all scripts use stdlib (`json`, `socket`, `http.server`, `subprocess`, `urllib`)
- **Target hardware** — GLKVM runs BusyBox Linux on ARMv7; init scripts use `start-stop-daemon`, not systemd
- **Caddy cross-compile** — `GOOS=linux GOARCH=arm GOARM=7` via `xcaddy` with `github.com/caddy-dns/cloudflare`
- **Port 443 split** — Caddy binds to the Tailscale IP only; nginx keeps LAN + localhost for the KVM UI
- **Never commit** `servers.json`, `.env`, `Caddyfile`, `nginx-kvmd.conf` — these contain real IPs, MACs, tokens
