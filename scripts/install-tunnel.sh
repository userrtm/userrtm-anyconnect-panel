#!/usr/bin/env bash
set -Eeuo pipefail

ROLE="${1:?Use --gateway or --tunnel-exit.}"
SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$ROLE" == --gateway ]]; then
  if [[ -f /etc/ocserv-node/node.json || -f /opt/ocserv-panel/VERSION ]]; then
    echo 'Use a separate gateway VPS.' >&2
    exit 1
  fi
  if ss -H -lntu 'sport = :443' | grep -q .; then
    echo 'TCP or UDP port 443 is already in use.' >&2
    exit 1
  fi
  PACKAGES=(wireguard-tools nftables iproute2 ca-certificates python3)
else
  if [[ ! -f /etc/ocserv-node/node.json && ! -f /opt/ocserv-panel/VERSION ]]; then
    echo 'Install the main panel or a managed VPN node on this exit first.' >&2
    exit 1
  fi
  PACKAGES=(wireguard-tools iproute2 python3)
fi
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=3 update
apt-get install -y "${PACKAGES[@]}"
install -m 0755 "$SCRIPTS/tunnel-agent.py" /usr/local/sbin/userrtm-tunnel
if [[ "$ROLE" == --gateway ]]; then
  userrtm-tunnel setup-gateway
else
  userrtm-tunnel setup-exit
fi
systemctl enable --now wg-quick@userrtm.service
if [[ "$ROLE" == --gateway ]]; then
  printf 'net.ipv4.ip_forward=1\n' > /etc/sysctl.d/99-userrtm-tunnel.conf
  sysctl -q -p /etc/sysctl.d/99-userrtm-tunnel.conf
  cat > /etc/systemd/system/userrtm-tunnel.service <<'UNIT'
[Unit]
Description=Synchronize the UserrTM VPN gateway route
Wants=network-online.target
Requires=wg-quick@userrtm.service
After=network-online.target wg-quick@userrtm.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/sbin/userrtm-tunnel sync
TimeoutStartSec=35
UMask=0077
UNIT
  cat > /etc/systemd/system/userrtm-tunnel.timer <<'UNIT'
[Unit]
Description=Poll the panel for VPN gateway routes
[Timer]
OnBootSec=5s
OnUnitInactiveSec=15s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload
  systemctl enable --now userrtm-tunnel.timer
  systemctl start --no-block userrtm-tunnel.service
  echo 'Allow 443/TCP, 443/UDP and 51820/UDP at the VPS provider firewall.'
else
  echo 'On the gateway run: sudo userrtm-tunnel add-peer EXIT_WIREGUARD_IP EXIT_PUBLIC_KEY'
fi
printf 'WireGuard public key: '
wg show userrtm public-key
ip -br -4 addr show dev userrtm
