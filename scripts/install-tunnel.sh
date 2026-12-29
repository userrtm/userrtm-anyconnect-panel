#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
disable_iperf_package_daemon() {
  printf 'iperf3 iperf3/start_daemon boolean false\n' | debconf-set-selections
}
GATEWAY_PACKAGES=(wireguard-tools nftables iproute2 ca-certificates python3 iperf3 iputils-ping)
install_tunnel_packages() {
for package in "${PACKAGES[@]}"; do
  if ! dpkg-query -W -f='${Status}\n' "$package" 2>/dev/null | grep -Fxq 'install ok installed'; then
    export DEBIAN_FRONTEND=noninteractive
    if [[ "$ROLE" == --gateway ]]; then disable_iperf_package_daemon; fi
    apt-get -o Acquire::Retries=3 update
    apt-get install -y --no-remove "${PACKAGES[@]}"
    break
  fi
done
}

install_gateway_units() {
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
}

if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then return; fi
ROLE="${1:?Use --gateway, --tunnel-exit or --tunnel-setup GATEWAY_DOMAIN.}"
shift
if [[ "$ROLE" == --tunnel-hub ]]; then
  if [[ ! -f /opt/ocserv-panel/VERSION ]]; then
    echo 'Kurulum komutunu ana AnyConnect panel VPS’inde çalıştır.' >&2
    exit 1
  fi
  /usr/bin/python3 -I "$SCRIPTS/install-preflight.py" hub "$@"
  export DEBIAN_FRONTEND=noninteractive
  apt-get -o Acquire::Retries=3 update
  disable_iperf_package_daemon
  apt-get install -y wireguard-tools nftables certbot ca-certificates openssl iperf3 iputils-ping
  install -m 0755 "$SCRIPTS/tunnel-hub.py" /usr/local/sbin/userrtm-tunnel-hub
  /usr/local/sbin/userrtm-tunnel-hub init "$@"
  cat > /etc/systemd/system/userrtm-tunnel-hub.service <<'UNIT'
[Unit]
Description=Reconcile the UserrTM ingress VPN peers and certificates
Wants=network-online.target
Requires=wg-quick@userrtm-hub.service
After=network-online.target wg-quick@userrtm-hub.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/sbin/userrtm-tunnel-hub sync
TimeoutStartSec=300
UMask=0077
UNIT
  cat > /etc/systemd/system/userrtm-tunnel-hub.timer <<'UNIT'
[Unit]
Description=Sync UserrTM ingress VPN peers and certificates
[Timer]
OnBootSec=5s
OnUnitInactiveSec=15s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload
  systemctl enable --now userrtm-tunnel-hub.timer certbot.timer
  systemctl start --no-block userrtm-tunnel-hub.service
  echo 'Ana panel çıkışı hazır. Ana panel VPS’inde 51821/UDP erişimine izin ver ve panelden giriş VPS’ini ekle.'
  exit 0
fi
if [[ "$ROLE" == --gateway ]]; then
  if [[ -f /opt/ocserv-panel/VERSION || -f /etc/systemd/system/ocserv-panel.service ]]; then
    echo 'Use a separate gateway VPS.' >&2
    exit 1
  fi
  exec 9>/run/userrtm-node-install.lock
  flock -n 9 || { echo "A VPN installation is already running." >&2; exit 1; }
  if [[ -e /etc/ocserv-node/node.json || -e /var/lib/userrtm-roles/active.json ]]; then
    exec /usr/bin/python3 -I "$SCRIPTS/convert-role.py" gateway "$@"
  fi
  if [[ ! -f /etc/userrtm-tunnel/gateway.json && ( -z "${1:-}" || "$1" == --* ) ]]; then
    read -rp "Panel HTTPS address: " ORIGIN
    set -- "$ORIGIN" "$@"
  fi
  /usr/bin/python3 -I "$SCRIPTS/install-preflight.py" gateway "$@"
  PACKAGES=("${GATEWAY_PACKAGES[@]}")
else
  if [[ ! -f /etc/ocserv-node/node.json && ! -f /opt/ocserv-panel/VERSION ]]; then
    echo 'Install the main panel or a managed VPN node on this exit first.' >&2
    exit 1
  fi
  PACKAGES=(wireguard-tools iproute2 python3)
fi
if [[ "$ROLE" == --tunnel-setup ]]; then
  GATEWAY="${1:?Enter the gateway DNS name after --tunnel-setup.}"
  shift
  if (( $# )) && [[ "$#" != 2 || "$1" != --cloudflare-credentials ]]; then
    echo 'Usage: install.sh --tunnel-setup GATEWAY_DOMAIN [--cloudflare-credentials FILE]' >&2
    exit 1
  fi
  /usr/bin/python3 -I "$SCRIPTS/install-preflight.py" exit --certificate "$GATEWAY"
  PACKAGES=("${PACKAGES[@]}" certbot openssl ca-certificates)
  if (( $# )); then PACKAGES+=(python3-certbot-dns-cloudflare); fi
fi
if [[ "$ROLE" == --tunnel-exit ]]; then GATEWAY=""; fi
if [[ "$ROLE" == --tunnel-exit && ! -f /etc/wireguard/userrtm.conf ]]; then
  read -rp "Public gateway hostname or IPv4: " GATEWAY
  /usr/bin/python3 -I "$SCRIPTS/install-preflight.py" exit "$GATEWAY"
fi
install_tunnel_packages
agent="$(mktemp /usr/local/sbin/.userrtm-tunnel.XXXXXXXX)"
trap 'rm -f -- "$agent"' EXIT
install -m 0755 "$SCRIPTS/tunnel-agent.py" "$agent"
if [[ "$ROLE" == --gateway ]]; then
  "$agent" setup-gateway "$@"
elif [[ "$ROLE" == --tunnel-setup ]]; then
  "$agent" setup-exit "$GATEWAY"
elif [[ -n "$GATEWAY" ]]; then
  "$agent" setup-exit --peer-host "$GATEWAY"
else
  "$agent" setup-exit
fi
mv -fT -- "$agent" /usr/local/sbin/userrtm-tunnel
trap - EXIT
systemctl enable --now wg-quick@userrtm.service
if [[ "$ROLE" == --gateway ]]; then
  install_gateway_units
  systemctl enable --now userrtm-tunnel.timer
  systemctl start --no-block userrtm-tunnel.service
  echo 'Gateway kaydı doğrulandı. Tünel durumunu ana panelde takip edebilirsin.'
  echo 'Otomatik tünel: girişte 80/TCP, 443/TCP ve 443/UDP açık olmalıdır. Önceki WireGuard kurulumu: 51820/UDP.'
elif [[ "$ROLE" == --tunnel-exit ]]; then
  echo 'On the gateway run: sudo userrtm-tunnel add-peer EXIT_WIREGUARD_IP EXIT_PUBLIC_KEY'
fi
printf 'WireGuard public key: '
wg show userrtm public-key
ip -br -4 addr show dev userrtm
if [[ "$ROLE" == --tunnel-setup ]]; then
  userrtm-tunnel issue-certificate "$GATEWAY" "$@"
  echo 'İlk kurulumda üstteki WireGuard IP ve açık anahtarı VPN tüneli kartına gir.'
  echo 'Panelde VPN tünelini doğrula, ardından Aktif VPN sunucusu olarak seç ve kaydet.'
fi
