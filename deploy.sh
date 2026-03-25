#!/bin/bash
# Deploy all GLKVM config from Mac.
# Usage: ./deploy.sh          (deploy configs + sync DNS)
#        ./deploy.sh --full   (also rebuild and upload Caddy binary)
set -e
cd "$(dirname "$0")"

# Load .env for GLKVM_SSH (default: root@glkvm)
set -a; source .env; set +a
GLKVM="${GLKVM_SSH:-root@glkvm}"

echo "=== Generating Caddyfile ==="
python3 generate-caddyfile.py

echo "=== Syncing DNS records ==="
python3 sync-dns.py

echo ""
echo "=== Uploading configs ==="
ssh $GLKVM 'mkdir -p /opt/jellyfin-gateway /etc/caddy'
scp servers.json wol-gateway.py $GLKVM:/opt/jellyfin-gateway/
scp Caddyfile $GLKVM:/etc/caddy/Caddyfile
scp .env $GLKVM:/etc/caddy/.env
scp wakeonlan $GLKVM:/usr/bin/wakeonlan
scp nginx-kvmd.conf $GLKVM:/etc/kvmd/nginx-kvmd.conf
scp S98wol-gateway S99caddy $GLKVM:/etc/init.d/
ssh $GLKVM 'chmod +x /usr/bin/wakeonlan /etc/init.d/S98wol-gateway /etc/init.d/S99caddy && chmod 600 /etc/caddy/.env'

if [ "$1" = "--full" ]; then
    echo ""
    echo "=== Building Caddy (armv7 + cloudflare-dns) ==="
    GOOS=linux GOARCH=arm GOARM=7 ~/go/bin/xcaddy build --with github.com/caddy-dns/cloudflare
    scp caddy $GLKVM:/usr/bin/caddy
    ssh $GLKVM 'chmod +x /usr/bin/caddy'
    rm caddy
fi

echo ""
echo "=== Restarting services ==="
ssh $GLKVM '/etc/init.d/S99kvmd-nginx stop; /etc/init.d/S99kvmd-nginx start'
ssh $GLKVM '/etc/init.d/S98wol-gateway stop; /etc/init.d/S98wol-gateway start'
ssh $GLKVM '/etc/init.d/S99caddy stop; /etc/init.d/S99caddy start'

echo ""
echo "=== Verifying ==="
sleep 2
python3 verify.py

echo ""
echo "=== Done ==="
