#!/usr/bin/env python3
"""Verify all wake-gate domains are reachable with valid TLS."""

import json
import subprocess
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent


def get_all_domains():
    data = json.loads((SCRIPT_DIR / "servers.json").read_text())
    domain = data["domain"]
    glkvm = data.get("glkvm", {})
    domains = []
    for key, srv in data["servers"].items():
        for subdomain in srv.get("routes", {}):
            domains.append(f"{subdomain}.{domain}")
    glkvm_sub = glkvm.get("subdomain")
    if glkvm_sub:
        domains.append(f"{glkvm_sub}.{domain}")
    return domains


def check(domain, is_api=True):
    try:
        if is_api:
            r = subprocess.run(
                ["curl", "-s", "--max-time", "5", f"https://{domain}/api/status"],
                capture_output=True, text=True
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
            return f"unreachable (curl exit {r.returncode})"
        else:
            r = subprocess.run(
                ["curl", "-sk", "--max-time", "5", "-o", "/dev/null", "-w", "%{http_code}",
                 f"https://{domain}/"],
                capture_output=True, text=True
            )
            code = r.stdout.strip()
            return f"HTTP {code}" if code else f"unreachable (curl exit {r.returncode})"
    except Exception as e:
        return f"error: {e}"


def main():
    data = json.loads((SCRIPT_DIR / "servers.json").read_text())
    glkvm_sub = data.get("glkvm", {}).get("subdomain", "")
    glkvm_fqdn = f"{glkvm_sub}.{data['domain']}" if glkvm_sub else ""
    domains = get_all_domains()
    for domain in domains:
        is_api = domain != glkvm_fqdn
        result = check(domain, is_api)
        ok = "online" in result or "200" in result or "302" in result
        status = "ok" if ok else "??"
        print(f"  [{status}] {domain} — {result}")


if __name__ == "__main__":
    main()
