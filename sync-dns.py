#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""
Sync DNS records for all GLKVM wake-gate domains.
Reads domains from servers.json and creates/updates Cloudflare A records.
Creates/updates Cloudflare A records pointing to the GLKVM's Tailscale IP.

Usage:
    python3 sync-dns.py              # sync all domains
    python3 sync-dns.py --force      # force update even if cached
    python3 sync-dns.py watch        # sync a single subdomain
"""

import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent


def load_env():
    env_file = SCRIPT_DIR / ".env"
    if not env_file.exists():
        print("Error: .env not found", file=sys.stderr)
        sys.exit(1)
    env = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            env[key.strip()] = val.strip()
    return env


def load_config():
    servers_file = SCRIPT_DIR / "servers.json"
    if not servers_file.exists():
        print("Error: servers.json not found", file=sys.stderr)
        sys.exit(1)
    return json.loads(servers_file.read_text())


def get_all_domains():
    data = load_config()
    domain = data["domain"]
    glkvm = data.get("glkvm", {})
    domains = []
    # Wake gate domains
    for key, server in data.get("servers", {}).items():
        for subdomain in server.get("routes", {}):
            domains.append(f"{subdomain}.{domain}")
    # GLKVM UI domain
    glkvm_sub = glkvm.get("subdomain")
    if glkvm_sub:
        domains.append(f"{glkvm_sub}.{domain}")
    return sorted(set(domains))


def get_glkvm_ip():
    data = load_config()
    return data["glkvm"]["tailscale_ip"]


def api_request(url, method="GET", data=None, headers=None):
    request_headers = headers or {}
    payload = data
    if isinstance(data, dict):
        payload = json.dumps(data).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=payload, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"HTTP Error: {e.code} {e.reason}", file=sys.stderr)
        print(e.read().decode("utf-8"), file=sys.stderr)
        sys.exit(1)


def get_zone_id(token):
    domain = load_config()["domain"]
    url = "https://api.cloudflare.com/client/v4/zones?" + urllib.parse.urlencode({"name": domain})
    data = api_request(url, headers={"Authorization": f"Bearer {token}"})
    if not data["result"]:
        print(f"Zone {domain} not found", file=sys.stderr)
        sys.exit(1)
    return data["result"][0]["id"]


def load_cache():
    cache_file = SCRIPT_DIR / ".dns_cache.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text())
    return {}


def save_cache(cache):
    cache_file = SCRIPT_DIR / ".dns_cache.json"
    cache_file.write_text(json.dumps(cache, indent=2))


def sync_record(token, zone_id, name, ip, cache, force=False):
    if not force and cache.get(name) == ip:
        print(f"  {name} — already set to {ip}, skipping")
        return

    url = f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records"
    headers = {"Authorization": f"Bearer {token}"}
    params = urllib.parse.urlencode({"name": name, "type": "A"})
    records = api_request(f"{url}?{params}", headers=headers)["result"]

    payload = {"type": "A", "name": name, "content": ip, "ttl": 1, "proxied": False}

    if records:
        record_id = records[0]["id"]
        result = api_request(f"{url}/{record_id}", method="PUT", data=payload, headers=headers)
        action = "Updated"
    else:
        result = api_request(url, method="POST", data=payload, headers=headers)
        action = "Created"

    if not result["success"]:
        print(f"  Error for {name}: {result}", file=sys.stderr)
        return

    print(f"  {name} — {action} → {ip}")
    cache[name] = ip


def main():
    force = "--force" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("-")]

    env = load_env()
    token = env.get("CLOUDFLARE_API_TOKEN")
    if not token:
        print("Error: CLOUDFLARE_API_TOKEN not found in .env", file=sys.stderr)
        sys.exit(1)

    ip = get_glkvm_ip()
    zone_id = get_zone_id(token)
    cache = load_cache()
    domain = load_config()["domain"]

    if args:
        # Single subdomain mode
        domains = [f"{args[0]}.{domain}" if "." not in args[0] else args[0]]
    else:
        domains = get_all_domains()

    print(f"GLKVM Tailscale IP: {ip}")
    print(f"Syncing {len(domains)} domain(s):\n")

    for domain in domains:
        sync_record(token, zone_id, domain, ip, cache, force)

    save_cache(cache)
    print("\nDone.")


if __name__ == "__main__":
    main()
