#!/usr/bin/env bash
# Independent of the ocserv and gateway installers. No customer accounts or VPN services are installed here.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID -eq 0 && -d /run/systemd/system ]] || { echo "Ubuntu ve systemd üzerinde root kullanın." >&2; exit 1; }
scripts="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
service=userrtm-youtube.service
unit=/etc/systemd/system/$service
target=/usr/local/lib/userrtm-youtube
state=/etc/userrtm-youtube
installing=/run/userrtm-youtube-installing
exec 9>/run/userrtm-youtube-install.lock
flock -n 9 || { echo "Başka bir YouTube kurulumu devam ediyor." >&2; exit 1; }
for item in "$unit" "$target" "$state"; do
  [[ ! -L "$item" ]] || { echo "Beklenmeyen sembolik bağlantı." >&2; exit 1; }
done
if [[ -e "$target" || -e "$unit" || -e "$state" ]]; then
  [[ -f "$target/.managed" && -f "$unit" && -f "$state/agent.json" && -f "$state/private" ]] ||
    { echo "Önceki YouTube kurulumu eksik. Mevcut dosyalar korundu." >&2; exit 1; }
fi

if [[ $# == 1 && "$1" == --remove ]]; then
  [[ -f "$target/.managed" ]] || exit 0
  systemctl disable --now "$service"
  /usr/bin/python3 -I "$target/youtube-agent.py" cleanup
  rm -f -- "$unit" "$state"/{agent.json,private} "$installing"
  find "$state" -maxdepth 1 -type f -name 'traffic-*.json' -delete
  rmdir "$state" 2>/dev/null || true
  rm -rf -- "$target"
  systemctl daemon-reload
  echo 'Yerel YouTube hizmeti, anahtarlar ve sayaçlar kaldırıldı. Paneldeki kaydı da kaldırın.'
  exit 0
fi
if [[ $# -lt 2 || $# -gt 3 || ( $# == 3 && "$3" != --reenroll ) ]]; then
  echo 'Usage: install.sh --youtube-source|--youtube-exit HTTPS_PANEL [--reenroll]' >&2
  exit 2
fi
case "$1" in
  --youtube-source)
    role=source
    if ! command -v occtl >/dev/null || [[ ! -f /etc/ocserv/ocserv.conf ]]; then
      echo "Kaynak rolü için oturumları yöneten AnyConnect sunucusunu kullanın." >&2
      exit 1
    fi
    ;;
  --youtube-exit)
    role=exit
    if [[ -f /etc/ocserv/ocserv.conf || -f /etc/userrtm-tunnel/gateway.json ]]; then
      echo "Çıkış için ayrı bir VPS kullanın." >&2
      exit 1
    fi
    ;;
  *) exit 2 ;;
esac
panel=$2
shift 2
/usr/bin/python3 -I "$scripts/youtube-agent.py" check "$role" "$panel"
packages=(ca-certificates wireguard-tools nftables iptables iproute2 iputils-ping)
if [[ "$role" == source ]]; then packages+=(dnsmasq-base curl conntrack); fi
missing=()
for package in "${packages[@]}"; do
  if ! dpkg-query -W -f='${Status}\n' "$package" 2>/dev/null | grep -Fxq 'install ok installed'; then
    missing+=("$package")
  fi
done
if (( ${#missing[@]} )); then
  export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
  apt-get -o Acquire::Retries=3 update
  apt-get install -y --no-install-recommends --no-remove --no-upgrade "${missing[@]}"
fi
if [[ "$role" == source ]] && ! dnsmasq --version | grep -qw nftset; then
  echo 'nftset destekli dnsmasq-base gerekiyor. Ubuntu 24.04 kullanın.' >&2
  exit 1
fi

work=$(mktemp -d /run/userrtm-youtube-setup.XXXXXXXX)
changed=0
was_active=0
was_enabled=0
restore() {
  local result=$?
  trap - EXIT INT TERM HUP
  set +e
  if (( changed )); then
    echo 'Kurulum tamamlanamadı. Önceki yerel YouTube ayarları geri yükleniyor.' >&2
    if ! systemctl stop "$service" >/dev/null 2>&1 && systemctl is-active --quiet "$service"; then
      echo "YouTube hizmeti durdurulamadı. Kurtarma dosyaları korundu: $work" >&2
      exit 1
    fi
    systemctl disable "$service" >/dev/null 2>&1
    rm -f -- "$installing"
    rm -rf -- "$target"
    if [[ -d "$work/previous" ]]; then
      cp -a -- "$work/previous" "$target" &&
      cp -a -- "$work/unit" "$unit" &&
      cp -a -- "$work/agent.json" "$work/private" "$state/" ||
        { echo "Kayıtlı dosyaları koruyun: $work" >&2; exit 1; }
    else
      rm -f -- "$unit" "$state"/{agent.json,private}
      # The first disabled sync can already have initialized its zero counters.
      if [[ -d "$state" ]]; then find "$state" -maxdepth 1 -type f -name 'traffic-*.json' -delete; fi
      rmdir "$state" 2>/dev/null || true
    fi
    systemctl daemon-reload
    if (( was_enabled )); then systemctl enable "$service"; fi
    systemctl reset-failed "$service" >/dev/null 2>&1
    if (( was_active )); then systemctl start "$service" || echo 'Önceki YouTube hizmetini kontrol edin.' >&2; fi
  fi
  rm -f -- "$installing"
  rm -rf -- "$work"
  exit "$result"
}
trap restore EXIT
trap 'exit 1' INT TERM HUP
mkdir "$work/new"
/usr/bin/python3 -I "$scripts/youtube-agent.py" stage "$role" "$panel" "$work/new" "$@" </dev/tty
if [[ -f "$target/.managed" ]]; then
  systemctl is-active --quiet "$service" && was_active=1
  systemctl is-enabled --quiet "$service" && was_enabled=1
  cp -a -- "$target" "$work/previous"
  cp -a -- "$unit" "$work/unit"
  cp -a -- "$state/agent.json" "$state/private" "$work/"
fi
changed=1
if [[ -d "$work/previous" ]]; then systemctl stop "$service"; fi
install -d -m 0700 "$target" "$state"
for file in youtube-agent.py yt_network.py yt_exit.py install-youtube.sh; do
  install -m 0700 "$scripts/$file" "$target/$file"
done
touch "$target/.managed"
install -m 0600 "$work/new/agent.json" "$work/new/private" "$state/"
cat > "$unit" <<'UNIT'
[Unit]
Description=UserrTM optional YouTube routing
After=network-online.target ocserv.service ocserv-nat.service
Wants=network-online.target

[Service]
Type=notify
ExecStart=/usr/bin/python3 -I /usr/local/lib/userrtm-youtube/youtube-agent.py serve
ExecStopPost=/usr/bin/python3 -I /usr/local/lib/userrtm-youtube/youtube-agent.py cleanup
Restart=on-failure
RestartSec=8
TimeoutStartSec=90
TimeoutStopSec=45
WatchdogSec=65
KillMode=control-group
UMask=0077
NoNewPrivileges=true
ProtectHome=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/etc/userrtm-youtube /run
# The Ubuntu wg profile reads keys under /etc/wireguard. Show only this
# service's key in a private, read-only view. No host tunnel files are changed.
TemporaryFileSystem=/etc/wireguard:ro,mode=0700
BindReadOnlyPaths=/etc/userrtm-youtube/private:/etc/wireguard/userrtm-youtube.key
Environment=USERRTM_WG_KEY_BIND=1

[Install]
WantedBy=multi-user.target
UNIT
chmod 0644 "$unit"
touch "$installing"
systemctl daemon-reload
systemctl enable --now "$service"
systemctl is-active --quiet "$service"
changed=0
echo 'YouTube hizmeti başladı. Eşleştirmeyi birkaç saniye sonra panelde doğrulayın.'
