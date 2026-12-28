#!/usr/bin/env bash
set -Eeuo pipefail

# Reject retired roles before downloads, package changes, or panel auto-detection.
for option in "$@"; do
  case "$option" in
    --adguard-*|--youtube-*)
      echo 'Özel DNS ajanı kurulumu kaldırıldı. Mevcut ayarlar korundu.' >&2
      exit 2
      ;;
  esac
done

if [[ $EUID -ne 0 ]]; then echo "Run as root: sudo bash install.sh"; exit 1; fi
if ! grep -qi ubuntu /etc/os-release; then echo "This installer supports Ubuntu only."; exit 1; fi

APP_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROLE="${1:-}"
# Maintenance commands are independent from --panel and never run during an online update.
case "$ROLE" in
  --ocserv-dependencies) exec bash "$APP_SRC/scripts/prepare-ocserv-161.sh" --dependencies ;;
  --ocserv-prepare|--ocserv-check|--ocserv-trial|--ocserv-confirm|--ocserv-rollback|--ocserv-status)
    [[ $# == 1 && -f /opt/ocserv-panel/VERSION && -f /etc/systemd/system/ocserv-panel.service ]] ||
      { echo "Requires the installed main panel and one action."; exit 2; }
    if [[ "$ROLE" == --ocserv-prepare ]]; then
      exec bash "$APP_SRC/scripts/prepare-ocserv-161.sh"
    fi
    exec /usr/bin/python3 -I "$APP_SRC/scripts/ocserv-transition.py" "${ROLE#--ocserv-}"
    ;;
esac
if [[ -z "$ROLE" ]]; then
  if [[ -f /opt/ocserv-panel/VERSION && -f /etc/systemd/system/ocserv-panel.service ]]; then
    ROLE=--panel
  elif [[ -f /etc/ocserv-node/node.json ]]; then
    ROLE=--node
  elif [[ -f /etc/userrtm-tunnel/gateway.json ]]; then
    ROLE=--gateway
  else
    echo "1) Ana panel / Main panel"
    echo "2) VPN node"
    echo "3) VPN tünel girişi / VPN gateway"
    read -rp "Kurulum türü / Installation role [1/2/3]: " CHOICE
    case "$CHOICE" in
      1) ROLE=--panel ;;
      2) ROLE=--node ;;
      3) ROLE=--gateway ;;
      *) echo "Choose 1, 2 or 3."; exit 1 ;;
    esac
  fi
fi
echo "Installation role: ${ROLE#--}"
if [[ "$ROLE" == --node ]]; then
  if (( $# )); then shift; fi
  exec bash "$APP_SRC/scripts/install-node.sh" "$@"
fi
if [[ "$ROLE" == --gateway || "$ROLE" == --tunnel-exit || "$ROLE" == --tunnel-setup || "$ROLE" == --tunnel-hub ]]; then
  if (( $# )); then shift; fi
  exec bash "$APP_SRC/scripts/install-tunnel.sh" "$ROLE" "$@"
fi
if [[ "$ROLE" != --panel ]]; then
  echo "Usage: install.sh [--panel|--node [PANEL_URL]|--gateway [PANEL_URL] [--panel-ip IPV4|--panel-dns]|--tunnel-exit|--tunnel-setup GATEWAY_DOMAIN|--tunnel-hub [MAIN_PUBLIC_ADDRESS]]"
  exit 1
fi
if [[ -f /etc/userrtm-tunnel/gateway.json ]]; then
  echo "This VPS is already an ingress gateway." >&2
  exit 1
fi
if [[ -f /etc/ocserv-node/node.json ]]; then
  echo "This VPS is registered as a VPN node. Install the main panel on a separate VPS."
  exit 1
fi
if [[ -f /opt/ocserv-panel/VERSION && -f /etc/systemd/system/ocserv-panel.service ]]; then
  # The privileged helper runs under the system interpreter, outside the panel venv.
  if ! /usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto 2>/dev/null; then
    echo "Checking the Ubuntu encryption package before updating the panel..."
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
    apt-get -o Acquire::Retries=3 update
    apt-get install -y --no-install-recommends --no-remove python3-cryptography
    /usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto
  fi
  /usr/bin/python3 -I "$APP_SRC/update_panel.py" --local "$APP_SRC"
  echo "Existing panel updated."
  exit 0
fi
# Never bootstrap over an incomplete installation or replace its TLS/admin state.
if [[ -e /opt/ocserv-panel/VERSION || -e /etc/systemd/system/ocserv-panel.service ||
      -e /var/lib/ocserv-panel/panel.db || -e /etc/ocserv-panel/users.json ]]; then
  echo "Incomplete panel installation detected. Restore the missing panel files before updating." >&2
  exit 1
fi
VPN_PORT=443
PANEL_PORT=8443
read -rp "VPN domain (for example vpn.example.com): " DOMAIN
read -rp "Stable profile/subscription hostname [${DOMAIN}]: " SUBSCRIPTION_HOST
SUBSCRIPTION_HOST="${SUBSCRIPTION_HOST:-$DOMAIN}"

if [[ ! "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ || ! "$SUBSCRIPTION_HOST" =~ ^[A-Za-z0-9.-]+$ ]]; then echo "Invalid domain."; exit 1; fi

certificate_covers_profile() {
  local cert="/etc/letsencrypt/live/${DOMAIN}/fullchain.pem"
  [[ -f "$cert" ]] && LC_ALL=C openssl x509 -in "$cert" -noout -checkhost "$SUBSCRIPTION_HOST" 2>/dev/null |
    grep -Fq ' does match certificate'
}
preflight=(panel "$DOMAIN" "$SUBSCRIPTION_HOST")
if ! certificate_covers_profile; then preflight+=(--acme); fi
/usr/bin/python3 -I "$APP_SRC/scripts/install-preflight.py" "${preflight[@]}"

echo "Installing packages..."
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=3 -o Acquire::ForceIPv4=true update
apt-get install -y ocserv certbot iptables iproute2 iputils-ping python3 python3-venv python3-pip python3-cryptography sudo curl
/usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto

systemctl stop ocserv-panel.service 2>/dev/null || true
if ss -H -lntup "sport = :${VPN_PORT}" 2>/dev/null | grep -q .; then
  if ! ss -H -lntup "sport = :${VPN_PORT}" 2>/dev/null | grep -q ocserv; then
    echo "Port 443 is already used by another service. Resolve the conflict before installing."
    ss -lntup "sport = :${VPN_PORT}"
    exit 1
  fi
fi

CERT_DOMAINS=(-d "$DOMAIN")
[[ "$SUBSCRIPTION_HOST" == "$DOMAIN" ]] || CERT_DOMAINS+=(-d "$SUBSCRIPTION_HOST")
if [[ ! -f "/etc/letsencrypt/live/${DOMAIN}/fullchain.pem" ]]; then
  if ss -H -lnt 'sport = :80' 2>/dev/null | grep -q .; then
    echo "Port 80 is in use; stop its service before requesting the certificate."
    exit 1
  fi
  EMAIL="$(/usr/bin/python3 -I "$APP_SRC/helper/ocserv-panel-helper" --acme-email)"
  certbot certonly --standalone --non-interactive --agree-tos --email "$EMAIL" "${CERT_DOMAINS[@]}"
else
  if ! certificate_covers_profile; then
    if ss -H -lnt 'sport = :80' 2>/dev/null | grep -q .; then
      echo "Port 80 is in use; stop its service before extending the certificate."; exit 1
    fi
    EMAIL="$(/usr/bin/python3 -I "$APP_SRC/helper/ocserv-panel-helper" --acme-email)"
    certbot certonly --standalone --non-interactive --agree-tos --email "$EMAIL" --expand --cert-name "$DOMAIN" "${CERT_DOMAINS[@]}"
  else
    echo "Using existing Let's Encrypt certificate for ${DOMAIN} and ${SUBSCRIPTION_HOST}."
  fi
fi

if ss -H -lnt "sport = :${PANEL_PORT}" 2>/dev/null | grep -q .; then
  echo "Panel port ${PANEL_PORT} is already in use. Resolve the conflict and rerun."
  exit 1
fi

mkdir -p /etc/ocserv
if [[ -f /etc/ocserv/ocserv.conf ]]; then
  cp /etc/ocserv/ocserv.conf "/etc/ocserv/ocserv.conf.backup.$(date +%Y%m%d%H%M%S)"
  echo "Existing ocserv config backed up and preserved."
  # The panel writes customer credentials to this password file. Keep ocserv's
  # plain authentication source aligned with the file the panel manages.
  if [[ -s /etc/ocserv/passwd && ! -s /etc/ocserv/ocpasswd ]]; then
    install -m 0600 /etc/ocserv/passwd /etc/ocserv/ocpasswd
  fi
  python3 - /etc/ocserv/ocserv.conf "$DOMAIN" "$APP_SRC/update_panel.py" "$APP_SRC/helper/panel-traffic" <<'PY'
from pathlib import Path
import re
import runpy
import sys

path = Path(sys.argv[1])
domain = sys.argv[2]
lines = path.read_text(encoding='utf-8').splitlines()
# Keep all per-domain TLS and routing directives out of the global migration.
end = next((i for i, line in enumerate(lines) if line.lstrip().startswith('[')
            or line.startswith('# BEGIN UserrTM ingress vhosts')), len(lines))
lines, vhosts = lines[:end], lines[end:]
settings = {
    'tcp-port': 'tcp-port = 443',
    'udp-port': 'udp-port = 443',
    'auth': 'auth = "plain[passwd=/etc/ocserv/ocpasswd]"',
    'server-cert': f'server-cert = /etc/letsencrypt/live/{domain}/fullchain.pem',
    'server-key': f'server-key = /etc/letsencrypt/live/{domain}/privkey.pem',
    'config-per-user': 'config-per-user = /etc/ocserv/config-per-user/',
    'max-same-clients': 'max-same-clients = 1',
}
found = set()
for index, line in enumerate(lines):
    match = re.match(r'^\s*(auth|tcp-port|udp-port|server-cert|server-key|config-per-user|max-same-clients|route)\s*=', line)
    if match:
        key = match.group(1)
        if key == 'route':
            # Existing split routes bypass ordinary Internet traffic.
            lines[index] = ''
        elif key not in found:
            pam = Path('/etc/pam.d/ocserv')
            default_web_auth = line.strip() == 'auth = "pam"' and pam.is_file() and pam.read_text() == (
                'auth include ocserv-panel-web-login\naccount include ocserv-panel-web-login\n'
            )
            if key != 'auth' or not (default_web_auth or line.strip() == 'auth = "pam[service=ocserv-panel-web-login]"'):
                lines[index] = settings[key]
            found.add(key)
        else:
            lines[index] = ''
for key, value in settings.items():
    if key not in found:
        lines.append(value)
lines = [line for line in lines if line]
lines.append('route = default')
if not any(re.match(r'^\s*device\s*=', line) for line in lines):
    lines.append('device = vpns')
lines.extend(vhosts)
configure = runpy.run_path(sys.argv[3])['ocserv_configuration']
recover = runpy.run_path(sys.argv[4])['recovery_config']
path.write_text(recover(configure('\n'.join(lines) + '\n')), encoding='utf-8')
PY
else
cat > /etc/ocserv/ocserv.conf <<CONF
auth = "plain[passwd=/etc/ocserv/ocpasswd]"
tcp-port = ${VPN_PORT}
udp-port = ${VPN_PORT}
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/ocserv-socket
server-cert = /etc/letsencrypt/live/${DOMAIN}/fullchain.pem
server-key = /etc/letsencrypt/live/${DOMAIN}/privkey.pem
device = vpns
max-clients = 100
config-per-user = /etc/ocserv/config-per-user/
max-same-clients = 1
keepalive = 30
dpd = 90
mobile-dpd = 300
switch-to-tcp-timeout = 25
idle-timeout = 0
mobile-idle-timeout = 0
session-timeout = 0
cookie-timeout = 300
deny-roaming = false
persistent-cookies = false
try-mtu-discovery = false
mtu = 1320
compression = false
ipv4-network = 10.20.30.0
ipv4-netmask = 255.255.255.0
dns = 1.1.1.1
dns = 8.8.8.8
route = default
tunnel-all-dns = true
use-occtl = true
connect-script = /usr/local/sbin/ocserv-panel-traffic
disconnect-script = /usr/local/sbin/ocserv-panel-traffic
CONF
fi

if [[ ! -e /etc/ocserv/ocpasswd ]]; then
  install -m 0600 /dev/null /etc/ocserv/ocpasswd
fi
chmod 0600 /etc/ocserv/ocpasswd
install -d -o root -g root -m 0750 /etc/ocserv/config-per-user

cat > /etc/sysctl.d/99-ocserv.conf <<'SYSCTL'
net.ipv4.ip_forward=1
SYSCTL
sysctl --system >/dev/null

install -m 0755 "$APP_SRC/helper/ocserv-panel-helper" /usr/local/sbin/ocserv-panel-helper
install -m 0755 "$APP_SRC/helper/dns-router.py" /usr/local/sbin/userrtm-dns-router
install -m 0755 "$APP_SRC/scripts/tunnel-hub.py" /usr/local/sbin/userrtm-tunnel-hub
install -m 0755 "$APP_SRC/helper/panel-traffic" /usr/local/sbin/ocserv-panel-traffic
install -m 0755 "$APP_SRC/scripts/any-menu.sh" /usr/local/bin/any
cat > /etc/sudoers.d/ocserv-panel <<'SUDOERS'
ocserv-panel ALL=(root) NOPASSWD: /usr/local/sbin/ocserv-panel-helper
SUDOERS
chmod 0440 /etc/sudoers.d/ocserv-panel
visudo -cf /etc/sudoers.d/ocserv-panel

id -u ocserv-panel >/dev/null 2>&1 || useradd --system --home-dir /var/lib/ocserv-panel --create-home --shell /usr/sbin/nologin ocserv-panel
getent group ssl-cert >/dev/null 2>&1 && usermod -aG ssl-cert ocserv-panel || true
install -d -o ocserv-panel -g ocserv-panel -m 0750 /var/lib/ocserv-panel
install -d -o root -g ocserv-panel -m 0750 /etc/ocserv-panel
install -d -o root -g ocserv-panel -m 0750 /etc/ocserv-panel/tls
printf '%s\n' "$DOMAIN" > /etc/ocserv-panel/vpn-domain
chown root:ocserv-panel /etc/ocserv-panel/vpn-domain
chmod 0640 /etc/ocserv-panel/vpn-domain
if [[ ! -s /var/lib/ocserv-panel/network.json ]]; then
  python3 - "$DOMAIN" "$VPN_PORT" "$SUBSCRIPTION_HOST" "$PANEL_PORT" <<'PY'
import json, os, sys, tempfile
from pathlib import Path
path=Path('/var/lib/ocserv-panel/network.json')
data={'primary_host':sys.argv[1],'primary_port':int(sys.argv[2]),'backup_host':'','backup_port':int(sys.argv[2]),'active_endpoint':'primary','subscription_base_url':f'https://{sys.argv[3]}:{sys.argv[4]}'}
fd,name=tempfile.mkstemp(prefix='.network.',dir=str(path.parent),text=True)
with os.fdopen(fd,'w',encoding='utf-8') as f:
    json.dump(data,f,ensure_ascii=False,indent=2); f.write('\n'); f.flush(); os.fsync(f.fileno())
os.chmod(name,0o640); os.replace(name,path)
PY
fi
if [[ ! -s /etc/ocserv-panel/api-token ]]; then openssl rand -hex 32 > /etc/ocserv-panel/api-token; fi
chown root:ocserv-panel /etc/ocserv-panel/api-token /var/lib/ocserv-panel/network.json
chmod 0640 /etc/ocserv-panel/api-token /var/lib/ocserv-panel/network.json
cat > /usr/local/sbin/ocserv-panel-sync-cert <<'SYNC_CERT'
#!/usr/bin/env bash
set -Eeuo pipefail
LINEAGE="${1:?Usage: ocserv-panel-sync-cert /etc/letsencrypt/live/<domain>}"
[[ -r "$LINEAGE/fullchain.pem" && -r "$LINEAGE/privkey.pem" ]] || {
  echo "Certificate or private key is unavailable in $LINEAGE" >&2
  exit 1
}
install -o root -g ocserv-panel -m 0640 "$LINEAGE/fullchain.pem" /etc/ocserv-panel/tls/fullchain.pem
install -o root -g ocserv-panel -m 0640 "$LINEAGE/privkey.pem" /etc/ocserv-panel/tls/privkey.pem
SYNC_CERT
chmod 0750 /usr/local/sbin/ocserv-panel-sync-cert
/usr/local/sbin/ocserv-panel-sync-cert "/etc/letsencrypt/live/${DOMAIN}"
if [[ ! -f /etc/ocserv-panel/secret_key ]]; then
  umask 027
  openssl rand -hex 48 > /etc/ocserv-panel/secret_key
fi
chown root:ocserv-panel /etc/ocserv-panel/secret_key
chmod 0640 /etc/ocserv-panel/secret_key

install -d -o root -g root -m 0755 /opt/ocserv-panel
cp -a "$APP_SRC/app.py" "$APP_SRC/update_panel.py" "$APP_SRC/VERSION" "$APP_SRC/requirements.txt" "$APP_SRC/templates" "$APP_SRC/static" /opt/ocserv-panel/
python3 -m venv /opt/ocserv-panel/.venv
/opt/ocserv-panel/.venv/bin/pip install --upgrade pip
/opt/ocserv-panel/.venv/bin/pip install -r /opt/ocserv-panel/requirements.txt
chown -R root:root /opt/ocserv-panel
# The panel service account must be able to traverse and execute the venv.
chmod -R a+rX /opt/ocserv-panel
chmod 0755 /opt/ocserv-panel/.venv/bin/python /opt/ocserv-panel/.venv/bin/gunicorn

install -m 0755 "$APP_SRC/scripts/ocserv-nat" /usr/local/sbin/ocserv-nat

cat > /etc/systemd/system/ocserv-panel-expire.service <<'UNIT'
[Unit]
Description=Expire overdue ocserv customer accounts
After=ocserv.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/ocserv-panel-helper --expire
UNIT

cat > /etc/systemd/system/ocserv-panel-expire.timer <<'TIMER'
[Unit]
Description=Check ocserv customer expiry every five minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true
[Install]
WantedBy=timers.target
TIMER

cat > /etc/systemd/system/ocserv-nat.service <<'UNIT'
[Unit]
Description=Network rules for ocserv
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/ocserv-nat
[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/ocserv-panel.service <<UNIT
[Unit]
Description=OpenConnect administration panel
After=network-online.target ocserv.service
Wants=network-online.target
[Service]
User=ocserv-panel
Group=ocserv-panel
WorkingDirectory=/opt/ocserv-panel
ExecStart=/opt/ocserv-panel/.venv/bin/gunicorn --workers 2 --bind 0.0.0.0:${PANEL_PORT} --certfile /etc/ocserv-panel/tls/fullchain.pem --keyfile /etc/ocserv-panel/tls/privkey.pem app:app
Restart=on-failure
RestartSec=3
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/ocserv-panel /etc/ocserv /etc/ocserv-panel /run
[Install]
WantedBy=multi-user.target
UNIT

mkdir -p /etc/letsencrypt/renewal-hooks/deploy
cat > /etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services <<HOOK
#!/bin/sh
set -eu
if [ "\${RENEWED_LINEAGE:-}" = "/etc/letsencrypt/live/${DOMAIN}" ]; then
  /usr/local/sbin/ocserv-panel-sync-cert "\$RENEWED_LINEAGE"
fi
systemctl restart ocserv.service ocserv-panel.service nginx.service
HOOK
chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services

/usr/bin/python3 -I "$APP_SRC/update_panel.py" --setup
if ! /usr/bin/python3 -I "$APP_SRC/update_panel.py" --speed-sysctl auto; then
  echo "Optional FQ/BBR tuning was unavailable; installation will continue with the kernel defaults."
fi
echo "Checking ocserv configuration..."
ocserv -t -c /etc/ocserv/ocserv.conf

echo "Set the panel administrator account."
cd /opt/ocserv-panel
/opt/ocserv-panel/.venv/bin/python app.py bootstrap
chown -R ocserv-panel:ocserv-panel /var/lib/ocserv-panel

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp
  ufw allow 443/tcp
  ufw allow 443/udp
  ufw allow 8443/tcp
fi

systemctl daemon-reload
systemctl enable --now ocserv-nat.service
systemctl restart ocserv-nat.service
systemctl enable --now ocserv.service
systemctl restart ocserv.service
systemctl enable --now ocserv-panel.service
systemctl enable --now ocserv-panel-expire.timer
systemctl enable userrtm-dns-router.service

echo
echo "Installation complete."
echo "Panel: https://${DOMAIN}:${PANEL_PORT}"
echo "VPN: ${DOMAIN}:${VPN_PORT} (TCP/UDP)"
echo "Next: sign in to the web panel and add VPN customers there. Each customer gets a personal Cisco profile URL."
echo "Open 80/TCP, 443/TCP+UDP and 8443/TCP in the VPS provider firewall."

