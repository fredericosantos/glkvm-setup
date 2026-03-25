#!/usr/bin/env python3
"""Generate Caddyfile from servers.json. Run before deploy."""

import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent


def load_config():
    return json.loads((SCRIPT_DIR / "servers.json").read_text())


def get_wake_domains(data):
    domain = data["domain"]
    domains = []
    for key, srv in data["servers"].items():
        for subdomain in srv.get("routes", {}):
            domains.append(f"{subdomain}.{domain}")
    return domains


def generate():
    data = load_config()
    glkvm_ip = data["glkvm"]["tailscale_ip"]
    domain = data["domain"]
    glkvm_sub = data["glkvm"].get("subdomain", "glkvm")
    glkvm_fqdn = f"{glkvm_sub}.{domain}"

    domains = get_wake_domains(data)
    domain_list = ", ".join(domains)

    caddyfile = f"""\
{{
    default_bind {glkvm_ip}
    auto_https disable_redirects
}}

# Wake gate domains (auto-generated from servers.json)
{domain_list} {{
    tls {{
        dns cloudflare {{env.CLOUDFLARE_API_TOKEN}}
    }}
    reverse_proxy 127.0.0.1:8888
}}

{glkvm_fqdn} {{
    tls {{
        dns cloudflare {{env.CLOUDFLARE_API_TOKEN}}
    }}
    reverse_proxy https://127.0.0.1:443 {{
        transport http {{
            tls_insecure_skip_verify
        }}
    }}
}}
"""
    output = SCRIPT_DIR / "Caddyfile"
    output.write_text(caddyfile)
    print(f"Generated Caddyfile with domains: {domain_list}, {glkvm_fqdn}")


if __name__ == "__main__":
    generate()
