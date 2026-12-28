#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]] || ! grep -qi ubuntu /etc/os-release; then
  echo "Run this installer as root on Ubuntu."
  exit 1
fi
if [[ -f /etc/userrtm-tunnel/gateway.json ]]; then
  echo "This VPS is already an ingress gateway." >&2
  exit 1
fi
if [[ -f /opt/ocserv-panel/VERSION || -f /etc/systemd/system/ocserv-panel.service ]]; then
  echo "This VPS already hosts the main panel. Use another VPS for the node."
  exit 1
fi
exec 9>/run/userrtm-node-install.lock
flock -n 9 || { echo "A VPN node installation is already running."; exit 1; }

SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NODE_CONFIG=/etc/ocserv-node/node.json
AGENT=/usr/local/sbin/any-node
if (( $# > 1 )) || [[ $# == 1 && "$1" != https://* ]]; then
  echo "Usage: --node [HTTPS_PANEL_URL]. Enter the setup code only at the hidden prompt." >&2
  exit 2
fi
if [[ ! -f "$NODE_CONFIG" && -f /etc/ocserv/ocserv.conf ]]; then
  echo "An unmanaged ocserv configuration already exists. Use a new VPS for the node."
  exit 1
fi
FRESH_NODE=0
if [[ $# == 1 && ! -f "$NODE_CONFIG" && ! -x "$AGENT" ]]; then
  FRESH_NODE=1
fi

echo "[1/4] Checking node registration, DNS and VPN ports..."
/usr/bin/python3 -I "$SCRIPTS/node-agent.py" enroll --preflight "$@"
echo "[2/4] Installing the VPN node software..."
if [[ ! -x "$AGENT" ]]; then
  export DEBIAN_FRONTEND=noninteractive
  systemctl mask ocserv.service ocserv.socket
  apt-get -o Acquire::Retries=3 -o Acquire::ForceIPv4=true update
  apt-get install -y ocserv certbot iptables iproute2 ca-certificates openssl
  systemctl unmask ocserv.service ocserv.socket
  systemctl disable ocserv.service
  if systemctl cat ocserv.socket >/dev/null 2>&1; then
    systemctl disable ocserv.socket
  fi
fi
/usr/bin/python3 -I "$SCRIPTS/../update_panel.py" --node-local "$SCRIPTS/.."
for program in any-node ocserv-nat ocserv-panel-traffic ocserv-node-connectivity; do
  ln -sfnT "/usr/local/lib/userrtm-node/current/$program" "/usr/local/sbin/$program"
done
# Reload only the node's active direct certificate, leaving unrelated lineages
# (including the separate tunnel hook) and stopped services alone.
install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
node_hook=/etc/letsencrypt/renewal-hooks/deploy/userrtm-ocserv-node
if [[ ! -e "$node_hook" && ! -L "$node_hook" ]]; then
  cat > "$node_hook" <<'HOOK'
#!/bin/sh
set -eu
[ -n "${RENEWED_LINEAGE:-}" ] || exit 0
[ "$RENEWED_LINEAGE" = "/etc/letsencrypt/live/$(/usr/bin/python3 -I -c 'import json; print(json.load(open("/etc/ocserv-node/node.json"))["host"])')" ] || exit 0
grep -Fqx "server-cert = $RENEWED_LINEAGE/fullchain.pem" /etc/ocserv/ocserv.conf || exit 0
systemctl is-active --quiet ocserv.service || exit 0
ocserv -t -c /etc/ocserv/ocserv.conf
systemctl kill --kill-who=main --signal=HUP ocserv.service
systemctl is-active --quiet ocserv.service
HOOK
  chmod 0755 "$node_hook"
fi
install -d -m 0755 /etc/systemd/system/ocserv.service.d
cat > /etc/systemd/system/ocserv.service.d/userrtm-node.conf <<'UNIT'
[Unit]
Requires=ocserv-nat.service
After=ocserv-nat.service
[Service]
ExecStartPre=/usr/local/sbin/any-node prepare
UNIT
install -d -m 0755 /etc/sysctl.d
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-ocserv-node.conf
sysctl -q -p /etc/sysctl.d/99-ocserv-node.conf

cat > /etc/systemd/system/ocserv-nat.service <<'UNIT'
[Unit]
Description=Network rules for the managed ocserv node
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/ocserv-nat
UNIT

cat > /etc/systemd/system/userrtm-node-sync.service <<'UNIT'
[Unit]
Description=Synchronize managed VPN accounts with the main panel
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/any-node sync
TimeoutStartSec=40
UMask=0077
UNIT

cat > /etc/systemd/system/userrtm-node-update.service <<'UNIT'
[Unit]
Description=Update the managed VPN node from the official release
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/lib/userrtm-node/current/update_panel.py --node-online
TimeoutStartSec=120
UMask=0077
UNIT

cat > /etc/systemd/system/userrtm-node-sync.timer <<'UNIT'
[Unit]
Description=Refresh managed VPN accounts
[Timer]
OnBootSec=5s
OnUnitInactiveSec=15s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT

PORT="$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["port"])' "$NODE_CONFIG")"
if command -v ufw >/dev/null 2>&1 && LC_ALL=C ufw status | grep -q '^Status: active'; then
  ufw allow 80/tcp
  ufw allow "$PORT/tcp"
  ufw allow "$PORT/udp"
fi
systemctl daemon-reload
echo "[3/4] Starting the connection to the panel..."
echo "Applying VPN idle-connection recovery settings..."
if grep -q 'passwd=/run/ocserv-node/ocpasswd' /etc/ocserv/ocserv.conf 2>/dev/null; then
  "$AGENT" repair-transport
fi
"$AGENT" enable-telemetry
systemctl enable --now userrtm-node-sync.timer
systemctl start --no-block userrtm-node-sync.service

echo "[4/4] Point the registered node hostname to this VPS. Open 80/TCP for Let's Encrypt and $PORT/TCP+UDP for VPN at the provider firewall."
echo "For manual TLS setup or retry, use sudo any-node certificate."
if ! grep -q 'passwd=/run/ocserv-node/ocpasswd' /etc/ocserv/ocserv.conf; then
  if [[ "$FRESH_NODE" == 1 ]] && /usr/bin/python3 -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("guided") else 1)' "$NODE_CONFIG"; then
    if [[ -t 0 || -s /etc/userrtm-acme-email || -n "${USERRTM_ACME_EMAIL:-}" ]] &&
       /usr/bin/python3 -I "$SCRIPTS/install-preflight.py" node-acme; then
      echo "Requesting the TLS certificate. Enter your contact email if prompted."
      "$AGENT" certificate
      systemctl start --no-block userrtm-node-sync.service
    else
      echo "TLS pending. Check DNS, TCP/80 and the contact email. Retry with sudo any-node certificate."
    fi
  elif [[ -t 0 ]] && read -rp "Request a Let's Encrypt certificate now? [y/N]: " CERT_NOW &&
       [[ "$CERT_NOW" =~ ^[yYeE]$ ]]; then
    "$AGENT" certificate
  fi
fi
echo "Check TLS, VPN and account sync in the panel. For a replacement, verify the new address and confirm the switch there."
