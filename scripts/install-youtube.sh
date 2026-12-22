#!/usr/bin/env bash
# Legacy agent uninstaller only. This file is never invoked by a panel update.
set -Eeuo pipefail
if [[ $# != 1 || "${1:-}" != --remove ]]; then
  echo 'Özel DNS ajanı kurulumu kaldırıldı. Mevcut ayarlar korundu.' >&2
  exit 2
fi
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID -eq 0 && -d /run/systemd/system ]] || { echo "Ubuntu ve systemd üzerinde root kullanın." >&2; exit 1; }
service=userrtm-youtube.service
unit=/etc/systemd/system/$service
target=/usr/local/lib/userrtm-youtube
state=/etc/userrtm-youtube
installing=/run/userrtm-youtube-installing
exec 9>/run/userrtm-youtube-install.lock
flock -n 9 || { echo "Başka bir özel DNS kurulumu devam ediyor." >&2; exit 1; }
for item in "$unit" "$target" "$state"; do
  [[ ! -L "$item" ]] || { echo "Beklenmeyen sembolik bağlantı." >&2; exit 1; }
done
if [[ -e "$target" || -e "$unit" || -e "$state" ]]; then
  [[ -f "$target/.managed" && -f "$unit" && -f "$state/agent.json" && -f "$state/private" ]] ||
    { echo "Önceki özel DNS kurulumu eksik. Mevcut dosyalar korundu." >&2; exit 1; }
fi

[[ -f "$target/.managed" ]] || exit 0
# Keep the keys and control utility needed to diagnose or remove an old binding.
if [[ -e /etc/userrtm-tiran-dns || -e /usr/local/lib/userrtm-tiran-dns ]]; then
  echo 'Önce eski özel DNS bağlantısını kontrol edin. Ajan ve dosyalar korundu.' >&2
  exit 1
fi
systemctl disable --now "$service"
/usr/bin/python3 -I "$target/youtube-agent.py" cleanup
rm -f -- "$unit" "$state"/{agent.json,private} "$installing"
find "$state" -maxdepth 1 -type f -name 'traffic-*.json' -delete
rmdir "$state" 2>/dev/null || true
rm -f -- "$target"/{.managed,youtube-agent.py,yt_network.py,yt_exit.py,tiran-dns.py,install-youtube.sh}
rmdir "$target" 2>/dev/null || true
systemctl daemon-reload
echo 'Eski özel DNS ajanı kaldırıldı.'

# Archived service metadata used by the isolated WireGuard compatibility test.
# No systemd unit is written or enabled.
: <<'UNIT'
[Unit]
Description=UserrTM optional private DNS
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
