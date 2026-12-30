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
# Read values as data, including on minimal images without Python or lsb_release.
ubuntu_id=
ubuntu_version=unknown
while IFS='=' read -r name value; do
  if [[ "$name" == ID ]]; then
    case "$value" in ubuntu|'"ubuntu"'|"'ubuntu'") ubuntu_id=ubuntu ;; *) ubuntu_id=other ;; esac
  fi
  if [[ "$name" == VERSION_ID && "$value" =~ ^[\"\']?([0-9]+\.[0-9]+)[\"\']?$ ]]; then
    ubuntu_version="${BASH_REMATCH[1]}"
  fi
done < /etc/os-release
if [[ "$ubuntu_id" != ubuntu ]]; then echo "This installer supports Ubuntu only."; exit 1; fi
arch="$(dpkg --print-architecture 2>/dev/null || uname -m 2>/dev/null || echo unknown)"
case "$arch" in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; esac

APP_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROLE="${1:-}"
INSTALL_STATE=/var/lib/userrtm-panel-install.state
if [[ -e "$INSTALL_STATE" || -L "$INSTALL_STATE" ]]; then
  if [[ -z "$ROLE" ]]; then ROLE=--panel; fi
  [[ "$ROLE" == --panel ]] || { echo "A panel installation is pending. Finish it first." >&2; exit 1; }
fi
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
echo "Ubuntu $ubuntu_version / $arch"
case "$ubuntu_version/$arch" in
  22.04/amd64|24.04/amd64|26.04/amd64) ;;
  *) echo "Warning: this platform is outside the tested Ubuntu amd64 matrix. Check role and engine compatibility separately." >&2 ;;
esac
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
for tool in /usr/bin/python3 flock; do
  command -v "$tool" >/dev/null || { echo "Missing $tool. Install python3 and util-linux first." >&2; exit 1; }
done
exec 9>/run/userrtm-panel-install.lock
flock -n 9 || { echo "A panel installation is already running." >&2; exit 1; }
# Keep this dependency in a separate drop-in. Updating the generated unit
# must not remove ordering, nor should it change the DNS opt-in setting.
install_dns_guard() {
  local dir=/etc/systemd/system/userrtm-dns-router.service.d target tmp
  target="$dir/90-userrtm-nat.conf"
  [[ ! -L $dir && ! -L $target ]] || return 1
  install -d -o root -g root -m 0755 "$dir"
  tmp="$(mktemp "$dir/.nat.XXXXXX")"
  cat > "$tmp" <<'GUARD'
[Unit]
Requires=ocserv-nat.service
After=ocserv-nat.service

[Service]
ReadWritePaths=-/run/xtables.lock
ExecStartPre=/usr/local/sbin/ocserv-nat --check
GUARD
  chmod 0644 "$tmp"
  mv -fT "$tmp" "$target"
}
install_error() {
  case "${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}" in
    tr*) echo "$1" >&2 ;;
    ru*) echo "$3" >&2 ;;
    tk*) echo "$4" >&2 ;;
    *) echo "$2" >&2 ;;
  esac
  exit 1
}
# Check the private source before executing an updater or installing a helper.
PREFLIGHT="$APP_SRC/scripts/install-preflight.py"
/usr/bin/python3 -I "$PREFLIGHT" panel-source ||
  install_error 'Kurulum kaynağını ve izinlerini denetleyin.' 'Check the installer source and permissions.' \
    'Проверьте источник установки и права.' 'Gurnama çeşmesini we rugsatlaryny barlaň.'
if [[ ! -e "$INSTALL_STATE" && ! -L "$INSTALL_STATE" &&
      -f /opt/ocserv-panel/VERSION && -f /etc/systemd/system/ocserv-panel.service ]]; then
  # The privileged helper runs under the system interpreter, outside the panel venv.
  if ! /usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto 2>/dev/null; then
    echo "Checking the Ubuntu encryption package before updating the panel..."
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
    apt-get -o Acquire::Retries=3 update
    apt-get install -y --no-install-recommends --no-remove python3-cryptography
    /usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto
  fi
  # The updater owns the DNS guard and certificate copier on upgrades.
  # Do not overwrite local overrides after the rollback boundary.
  /usr/bin/python3 -I "$APP_SRC/update_panel.py" --local "$APP_SRC"
  echo "Existing panel updated."
  exit 0
fi
# The checkpoint is outside /var/lib/ocserv-panel (writable by the service).
# It contains only the next step, source release and the two public hostnames.
RELEASE="$(<"$APP_SRC/VERSION")"
VPN_PORT=443
PANEL_PORT=8443
stop_install() { echo "$*" >&2; exit 1; }
/usr/bin/python3 -I -c 'import ssl, sqlite3' 2>/dev/null ||
  stop_install "Install the complete Ubuntu python3 package with SSL and SQLite support first."
checkpoint() {
  local tmp
  tmp="$(mktemp "$INSTALL_STATE.XXXXXX")"
  printf '%s\n' "$1" "$RELEASE" "$DOMAIN" "$SUBSCRIPTION_HOST" > "$tmp"
  mv -fT "$tmp" "$INSTALL_STATE"
  STAGE="$1"
}
admin_status() { /usr/bin/python3 -I "$PREFLIGHT" panel-admin; }
incomplete() {
  stop_install "Incomplete panel installation detected. Restore the missing panel files before updating."
}
for path in /opt/ocserv-panel /var/lib/ocserv-panel /etc/ocserv-panel /opt/ocserv-panel/{VERSION,.venv} \
            /etc/ocserv /etc/ocserv/{ocserv.conf,ocpasswd,passwd} /etc/systemd/system/ocserv-panel.service \
            /var/lib/ocserv-panel/{panel.db,network.json} /etc/ocserv-panel/{users.json,api-token,secret_key,vpn-domain,tls}; do
  [[ ! -L "$path" ]] || incomplete
done
if [[ -e "$INSTALL_STATE" || -L "$INSTALL_STATE" ]]; then
  saved="$(/usr/bin/python3 -I "$PREFLIGHT" panel-state "$INSTALL_STATE" "$RELEASE")"
  read -r STAGE DOMAIN SUBSCRIPTION_HOST <<< "$saved"
  echo "Resuming panel installation for $DOMAIN at step: $STAGE"
else
  STAGE=packages
fi
if [[ "$STAGE" == packages || "$STAGE" == certificate ]]; then
  for path in /opt/ocserv-panel/{app.py,.venv} /etc/ocserv-panel/{secret_key,api-token,vpn-domain} \
              /var/lib/ocserv-panel/network.json /etc/ocserv-panel/tls/{fullchain,privkey}.pem; do
    [[ ! -e "$path" && ! -L "$path" ]] || incomplete
  done
fi
if [[ "$STAGE" != services ]]; then
  [[ ! -e /etc/ocserv-panel/users.json ]] || incomplete
fi
case "$STAGE" in
  admin|network|services) [[ -s /etc/systemd/system/ocserv-panel.service ]] || incomplete ;;
  *) [[ ! -e /var/lib/ocserv-panel/panel.db ]] || incomplete
     [[ "$STAGE" == units || ! -e /etc/systemd/system/ocserv-panel.service ]] || incomplete ;;
esac
case "$STAGE" in
  packages|certificate|configuration) [[ ! -e /opt/ocserv-panel/VERSION ]] || incomplete ;;
  *) [[ "$(cat /etc/ocserv-panel/vpn-domain)" == "$DOMAIN" &&
        -s /etc/ocserv-panel/secret_key && -s /etc/ocserv-panel/api-token &&
        -s /var/lib/ocserv-panel/network.json && -s /etc/ocserv-panel/tls/fullchain.pem &&
        -s /etc/ocserv-panel/tls/privkey.pem ]] || incomplete
     if [[ "$STAGE" != application || -e /opt/ocserv-panel/VERSION ]]; then
       [[ "$(cat /opt/ocserv-panel/VERSION)" == "$RELEASE" &&
          -x /opt/ocserv-panel/.venv/bin/gunicorn ]] || incomplete
     fi ;;
esac

for tool in ss openssl systemctl apt-get; do
  command -v "$tool" >/dev/null || stop_install "Missing $tool. Install iproute2, openssl, systemd and apt before setup."
done
if [[ ! -e "$INSTALL_STATE" ]]; then
  for unit in ocserv.service ocserv.socket ocserv-panel.service; do
    status="$(systemctl show -p LoadState -p ActiveState "$unit")"
    if ! grep -Eq '^LoadState=(loaded|not-found)$' <<< "$status" ||
       ! grep -Eq '^ActiveState=(inactive|failed)$' <<< "$status"; then
      stop_install "Cannot safely install while $unit is running, masked or unavailable. Use a separate VPS or plan an offline migration."
    fi
  done
  # Distinguish a pre-existing server from the stock ocserv config installed by apt.
  if [[ -e /etc/ocserv/ocserv.conf || -e /etc/ocserv/ocpasswd || -e /etc/ocserv/passwd ]]; then
    [[ -s /etc/ocserv/ocserv.conf ]] || stop_install "Existing ocserv credentials without a configuration. Restore it first."
    echo "Existing ocserv configuration found. Migration backs it up and changes authentication, TLS, ports and routes."
    read -rp "Type MIGRATE to convert this offline server, or Enter to cancel: " consent
    [[ "$consent" == MIGRATE ]] || stop_install "Installation cancelled. Existing files preserved."
  fi
  read -rp "VPN domain (for example vpn.example.com): " DOMAIN
  read -rp "Stable profile/subscription hostname [${DOMAIN}]: " SUBSCRIPTION_HOST
  SUBSCRIPTION_HOST="${SUBSCRIPTION_HOST:-$DOMAIN}"
fi
if [[ ! "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ || ! "$SUBSCRIPTION_HOST" =~ ^[A-Za-z0-9.-]+$ ]]; then
  stop_install "Invalid domain."
fi

check_firewall() {
  UFW_ACTIVE=no
  HTTP_BLOCKED=no
  UFW_RULES=
  if command -v ufw >/dev/null 2>&1; then
    local status
    status="$(LC_ALL=C ufw status)" || stop_install "Unable to inspect UFW. Check the firewall before setup."
    case "$status" in
      'Status: active'*) UFW_ACTIVE=yes ;;
      'Status: inactive'*) ;;
      *) stop_install "Unable to determine UFW status." ;;
    esac
    if [[ "$UFW_ACTIVE" == yes ]]; then
      UFW_RULES="$status"
      if grep -Eq '^(443|8443)(/(tcp|udp))?[[:space:]].*(DENY|REJECT|LIMIT)' <<< "$status"; then
        install_error 'Mevcut 443 veya 8443 kısıtlaması korundu. Güvenlik duvarını kontrol edin.' \
          'An existing 443 or 8443 restriction was preserved. Review the firewall.' \
          'Ограничение порта 443 или 8443 сохранено. Проверьте сетевой экран.' \
          '443 ýa-da 8443 portunyň çäklendirmesi saklandy. Gorag diwaryny barlaň.'
      fi
    fi
    if [[ "$UFW_ACTIVE" == yes ]] && grep -Eq '^80(/tcp)?[[:space:]].*(DENY|REJECT)' <<< "$status"; then
      HTTP_BLOCKED=yes
      if [[ "${1:-}" == acme ]]; then
        stop_install "UFW blocks 80/TCP. Review this rule before using Let's Encrypt."
      fi
    fi
  fi
}
allow_unconfigured_port() {
  # Do not broaden an existing source-specific ALLOW rule.
  if ! grep -Eq "^${1%/*}(/${1#*/})?[[:space:]]" <<< "$UFW_RULES"; then
    ufw allow "$1"
  fi
}
certificate_covers_profile() {
  local host
  [[ -s "$LINEAGE/fullchain.pem" && -s "$LINEAGE/privkey.pem" ]] || return 1
  LC_ALL=C openssl x509 -in "$LINEAGE/fullchain.pem" -noout -checkend 0 >/dev/null || return 1
  for host in "$DOMAIN" "$SUBSCRIPTION_HOST"; do
    LC_ALL=C openssl x509 -in "$LINEAGE/fullchain.pem" -noout -checkhost "$host" |
      grep -Fq ' does match certificate' || return 1
  done
}
LINEAGE="/etc/letsencrypt/live/$DOMAIN"
check_panel() {
  local preflight=(panel "$DOMAIN" "$SUBSCRIPTION_HOST") http=optional
  if ! certificate_covers_profile; then preflight+=(--acme); http=acme; fi
  /usr/bin/python3 -I "$PREFLIGHT" "${preflight[@]}"
  check_firewall "$http"
}
if [[ "$STAGE" == packages ]]; then
  check_panel
  checkpoint packages
  echo "Checking panel package availability..."
  export DEBIAN_FRONTEND=noninteractive
  packages=(ocserv certbot iptables iproute2 iputils-ping python3 python3-venv python3-pip python3-cryptography sudo curl openssl ca-certificates)
  apt-get -o Acquire::Retries=3 -o Acquire::ForceIPv4=true update
  apt-get --simulate --no-remove install "${packages[@]}"
  echo "Installing packages..."
  apt-get --no-remove install -y "${packages[@]}"
  /usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto
  checkpoint certificate
fi
if [[ "$STAGE" == certificate ]]; then
  # Recheck listeners and firewall after packages may have started services.
  check_panel
  if ! certificate_covers_profile; then
    CERT_DOMAINS=(-d "$DOMAIN")
    [[ "$SUBSCRIPTION_HOST" == "$DOMAIN" ]] || CERT_DOMAINS+=(-d "$SUBSCRIPTION_HOST")
    [[ ! -f "$LINEAGE/fullchain.pem" ]] || CERT_DOMAINS+=(--expand --cert-name "$DOMAIN")
    EMAIL="$(/usr/bin/python3 -I "$APP_SRC/helper/ocserv-panel-helper" --acme-email)"
    echo "Let's Encrypt needs inbound 80/TCP at the VPS provider firewall."
    if [[ "$UFW_ACTIVE" == yes ]]; then allow_unconfigured_port 80/tcp; fi
    certbot certonly --standalone --non-interactive --agree-tos --email "$EMAIL" "${CERT_DOMAINS[@]}"
    certificate_covers_profile || stop_install "Certificate validation failed. Check $LINEAGE before retrying."
  else
    echo "Using existing Let's Encrypt certificate for ${DOMAIN} and ${SUBSCRIPTION_HOST}."
  fi
  checkpoint configuration
fi

if [[ "$STAGE" == configuration ]]; then
certificate_covers_profile || stop_install "Certificate unavailable. Check $LINEAGE before retrying."
/usr/bin/python3 -I "$PREFLIGHT" panel "$DOMAIN" "$SUBSCRIPTION_HOST"
mkdir -p /etc/ocserv
if [[ -f /etc/ocserv/ocserv.conf ]]; then
  backup="$(mktemp /etc/ocserv/ocserv.conf.backup.XXXXXX)"
  cp /etc/ocserv/ocserv.conf "$backup"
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
tls=/etc/ocserv-panel/tls
stage="$(mktemp -d "$tls/.sync.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
for pem in fullchain.pem privkey.pem; do
  [[ ! -L "$tls/$pem" ]]
  install -o root -g ocserv-panel -m 0640 "$LINEAGE/$pem" "$stage/$pem"
done
/usr/bin/python3 -I -c 'import ssl,sys; ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
    sys.argv[1], sys.argv[2], password=b"")' "$stage/fullchain.pem" "$stage/privkey.pem"
openssl x509 -in "$stage/fullchain.pem" -noout -checkend 0 >/dev/null
if [[ -f $tls/fullchain.pem ]]; then cp -p "$tls/fullchain.pem" "$stage/previous"; fi
mv -fT "$stage/fullchain.pem" "$tls/fullchain.pem"
if ! mv -fT "$stage/privkey.pem" "$tls/privkey.pem"; then
  if [[ -f $stage/previous ]]; then mv -fT "$stage/previous" "$tls/fullchain.pem"
  else rm -f "$tls/fullchain.pem"; fi
  exit 1
fi
SYNC_CERT
chmod 0750 /usr/local/sbin/ocserv-panel-sync-cert
/usr/local/sbin/ocserv-panel-sync-cert "/etc/letsencrypt/live/${DOMAIN}"
if [[ ! -s /etc/ocserv-panel/secret_key ]]; then
  umask 027
  openssl rand -hex 48 > /etc/ocserv-panel/secret_key
fi
chown root:ocserv-panel /etc/ocserv-panel/secret_key
chmod 0640 /etc/ocserv-panel/secret_key

checkpoint application
fi

if [[ "$STAGE" == application ]]; then
install -d -o root -g root -m 0755 /opt/ocserv-panel
cp -a "$APP_SRC/app.py" "$APP_SRC/update_panel.py" "$APP_SRC/requirements.txt" "$APP_SRC/templates" "$APP_SRC/static" /opt/ocserv-panel/
python3 -m venv --clear /opt/ocserv-panel/.venv
/opt/ocserv-panel/.venv/bin/pip install --upgrade pip
/opt/ocserv-panel/.venv/bin/pip install -r /opt/ocserv-panel/requirements.txt
chown -R root:root /opt/ocserv-panel
# The panel service account must be able to traverse and execute the venv.
chmod -R a+rX /opt/ocserv-panel
chmod 0755 /opt/ocserv-panel/.venv/bin/gunicorn
install -m 0644 "$APP_SRC/VERSION" /opt/ocserv-panel/.VERSION.new
mv -fT /opt/ocserv-panel/.VERSION.new /opt/ocserv-panel/VERSION

checkpoint units
fi

if [[ "$STAGE" == units ]]; then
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
# --setup converts the compatibility template to the locked reload hook.
# Never make this intermediate template executable, even if setup is interrupted.
hook=/etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services
[[ ! -L $hook ]] || incomplete
hook_tmp="$(mktemp "$hook.XXXXXX")"
cat > "$hook_tmp" <<HOOK
#!/bin/sh
set -eu
if [ "\${RENEWED_LINEAGE:-}" = "/etc/letsencrypt/live/${DOMAIN}" ]; then
  /usr/local/sbin/ocserv-panel-sync-cert "\$RENEWED_LINEAGE"
fi
systemctl restart ocserv.service ocserv-panel.service nginx.service
HOOK
mv -fT "$hook_tmp" "$hook"

/usr/bin/python3 -I "$APP_SRC/update_panel.py" --setup
if ! /usr/bin/python3 -I "$APP_SRC/update_panel.py" --speed-sysctl auto; then
  echo "Optional FQ/BBR tuning was unavailable; installation will continue with the kernel defaults."
fi
# Jammy's 1.1.3 worker can exit during TLS with glibc's futex error.
# Only prepare a service-local replacement on the fresh setup path.
if [[ "$ubuntu_version" == 22.04 && "$(dpkg-query -W -f='${Version}' ocserv)" == 1.1.3-* ]]; then
  /usr/bin/python3 -I "$APP_SRC/scripts/jammy-engine.py"
fi
echo "Checking ocserv configuration..."
ocserv -t -c /etc/ocserv/ocserv.conf

checkpoint admin
fi

if [[ "$STAGE" == admin ]]; then
  status="$(admin_status)"
  if [[ "$status" == missing ]]; then
    echo "Set the panel administrator account."
    cd /opt/ocserv-panel
    sudo -u ocserv-panel -g ocserv-panel -- /bin/sh -c '
      test -x /opt/ocserv-panel && test -r /opt/ocserv-panel/app.py &&
      test -r /etc/ocserv-panel/secret_key && test -w /var/lib/ocserv-panel
    ' || stop_install "The panel account cannot access its files. Check panel permissions before retrying."
    unset PANEL_DB
    sudo -u ocserv-panel -g ocserv-panel -- /opt/ocserv-panel/.venv/bin/python app.py bootstrap
  fi
  [[ "$(admin_status)" == saved ]] || incomplete
  chown -R ocserv-panel:ocserv-panel /var/lib/ocserv-panel
  checkpoint network
fi
[[ "$(admin_status)" == saved ]] || incomplete
certificate_covers_profile || stop_install "Certificate unavailable. Check $LINEAGE before retrying."
if [[ "$STAGE" == network ]]; then
  /usr/bin/python3 -I "$PREFLIGHT" panel "$DOMAIN" "$SUBSCRIPTION_HOST"
  check_firewall
  if [[ "$UFW_ACTIVE" == yes ]]; then
    if [[ "${HTTP_BLOCKED:-no}" != yes ]]; then allow_unconfigured_port 80/tcp; fi
    allow_unconfigured_port 443/tcp
    allow_unconfigured_port 443/udp
    allow_unconfigured_port 8443/tcp
  fi
  # The distribution package may already have launched a stock daemon.
  # Start the configured service only once, without an enable --now/restart pair.
  /usr/bin/python3 -I "$PREFLIGHT" panel-idle ||
    install_error 'VPN oturumları etkin veya durum bilinmiyor. Kurulum durduruldu.' \
      'VPN sessions are active or unknown. Installation paused.' \
      'Сеансы VPN активны или их состояние неизвестно. Установка приостановлена.' \
      'VPN birikmeleri işjeň ýa-da ýagdaýy näbelli. Gurnama saklandy.'
  systemctl daemon-reload
  systemctl enable ocserv-nat.service ocserv.service
  systemctl restart ocserv-nat.service
  systemctl restart ocserv.service
  checkpoint services
fi
# Also handle a reboot between service activation and the final health check.
install_dns_guard
systemctl daemon-reload
systemctl start ocserv-nat.service
systemctl start ocserv.service
systemctl enable --now ocserv-panel.service
systemctl enable --now ocserv-panel-expire.timer
systemctl enable userrtm-dns-router.service
/usr/bin/python3 -I "$PREFLIGHT" panel-ready "$RELEASE" ||
  install_error 'Kurulum tamamlanmadı. Sertifikayı, HTTPS sürümünü ve hizmetleri kontrol edin. Kayıt korundu.' \
    'Installation incomplete. Check the certificate, HTTPS version and services. Checkpoint retained.' \
    'Установка не завершена. Проверьте сертификат, версию HTTPS и службы. Этап сохранён.' \
    'Gurnama tamamlanmady. Şahadatnamany, HTTPS wersiýasyny we hyzmatlary barlaň. Ädim saklandy.'
rm -f "$INSTALL_STATE"

echo
echo "Installation complete."
echo "Panel: https://${DOMAIN}:${PANEL_PORT}"
echo "VPN: ${DOMAIN}:${VPN_PORT} (TCP/UDP)"
echo "Next: sign in to the web panel and add VPN customers there. Each customer gets a personal Cisco profile URL."
echo "Open 80/TCP, 443/TCP+UDP and 8443/TCP in the VPS provider firewall."

