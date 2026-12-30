#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Root gerekli: sudo any"
  exit 1
fi

APP_DIR=/opt/ocserv-panel
DB_PATH=/var/lib/ocserv-panel/panel.db
NETWORK=/var/lib/ocserv-panel/network.json
API_TOKEN=/etc/ocserv-panel/api-token
UNIT=/etc/systemd/system/ocserv-panel.service

say() {
  case "${LC_ALL:-${LC_MESSAGES:-${LANG:-tr}}}" in
    en*) printf '%s\n' "$2" ;;
    ru*) printf '%s\n' "$3" ;;
    tk*) printf '%s\n' "$4" ;;
    *)   printf '%s\n' "$1" ;;
  esac
}
pause() { read -rp "Devam etmek için Enter..." _; }
panel_port() {
  awk '/^ExecStart=/{for (i=1;i<NF;i++) if ($i=="--bind" && $(i+1) ~ /^0[.]0[.]0[.]0:[0-9]+$/) {split($(i+1),a,":"); print a[2]; exit}}' "$UNIT"
}
show_status() {
  echo "AnyConnect panel: $(systemctl is-active ocserv-panel.service 2>/dev/null || true)"
  echo "ocserv VPN:      $(systemctl is-active ocserv.service 2>/dev/null || true)"
  echo "Panel portu:     $(panel_port)"
  if [[ -f $NETWORK ]]; then
    python3 - "$NETWORK" <<'PY'
import json, sys
try:
    d=json.load(open(sys.argv[1], encoding='utf-8'))
    print('Birincil VPN:    %s:%s' % (d.get('primary_host',''), d.get('primary_port',443)))
    print('Yedek VPN:       %s' % ((d.get('backup_host','') + ':' + str(d.get('backup_port',443))) if d.get('backup_host') else 'ayarlı değil'))
    print('Aktif profil:    %s' % d.get('active_endpoint','primary'))
    from urllib.parse import urlsplit
    base = urlsplit(d.get('subscription_base_url') or '')
    # Never echo saved credentials, profile paths or query strings.
    origin = ''
    if base.scheme == 'https' and base.hostname:
        name = f'[{base.hostname}]' if ':' in base.hostname else base.hostname
        origin = 'https://' + name + (f':{base.port}' if base.port else '')
    print('Ana abonelik URL: %s' % (origin or 'ayarlı değil'))
except Exception:
    print('Profil ayarları okunamadı.')
PY
  fi
  echo
}
admin_python() {
  "$APP_DIR/.venv/bin/python" /dev/fd/3 "$DB_PATH" "$@" 3<<'PY'
import getpass, hashlib, re, secrets, sqlite3, sys, unicodedata
from werkzeug.security import check_password_hash, generate_password_hash
db=sys.argv[1]
mode=sys.argv[2]
con=sqlite3.connect(db)
if mode == 'username':
    old=input('Mevcut yönetici kullanıcı adı: ').strip()
    new=input('Yeni yönetici kullanıcı adı: ').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{3,32}', new):
        raise SystemExit('Kullanıcı adı 3–32 karakter olmalı; harf, rakam, _ veya - kullan.')
    # Renew the SQLite row identity in the same transaction. Restoring an old
    # username must not revive its cookies, even when the password is unchanged.
    cur=con.execute('UPDATE admins SET username=?, rowid=? WHERE username=?',
                    (new, -1-secrets.randbits(63), old))
    if cur.rowcount != 1:
        raise SystemExit('Yönetici hesabı bulunamadı.')
    con.commit()
    print('Yönetici kullanıcı adı güncellendi.')
elif mode == 'password':
    username=input('Yönetici kullanıcı adı: ').strip()
    first=getpass.getpass('Yeni panel şifresi: ')
    second=getpass.getpass('Yeni panel şifresini tekrar yaz: ')
    if (len(first)>256 or len(first.strip())<15 or len(set(first.strip()))<2
            or any(unicodedata.category(c) in {'Cc','Cs'} for c in first)):
        raise SystemExit('15–256 karakter kullanın. Tek karakteri tekrarlamayın.')
    if first != second:
        raise SystemExit('Şifreler eşleşmiyor.')
    old=con.execute('SELECT password_hash FROM admins WHERE username=?', (username,)).fetchone()
    if not old:
        raise SystemExit('Yönetici hesabı bulunamadı.')
    if check_password_hash(old[0], first):
        raise SystemExit('Farklı bir şifre seçin.')
    cur=con.execute('UPDATE admins SET password_hash=? WHERE username=? AND password_hash=?',
                    (generate_password_hash(first), username, old[0]))
    if cur.rowcount != 1:
        raise SystemExit('Yönetici hesabı değişti. Tekrar deneyin.')
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='login_attempts'").fetchone():
        con.execute('DELETE FROM login_attempts WHERE ip=?', ('account:' + hashlib.sha256(username.encode()).hexdigest(),))
    con.commit()
    print('Panel şifresi güncellendi.')
else:
    raise SystemExit('Bilinmeyen işlem.')
con.close()
PY
}
rotate_api_token() {
  local confirm
  read -rp "API token değişecek; bayi panelindeki eski token çalışmayı durdurur. Devam için ROTATE yaz: " confirm
  [[ $confirm == ROTATE ]] || { echo "İptal edildi."; return; }
  # Do not truncate the working Seller token if generation or permissions fail.
  (
    tmp="$(mktemp "$API_TOKEN.XXXXXX")" || exit 1
    trap 'rm -f -- "$tmp"' EXIT
    openssl rand -hex 32 > "$tmp" &&
      grep -Eq '^[0-9a-f]{64}$' "$tmp" &&
      chown root:ocserv-panel "$tmp" &&
      chmod 0640 "$tmp" &&
      mv -fT -- "$tmp" "$API_TOKEN"
  ) || return 1
  say 'Yeni anahtarı Seller paneline kaydet.' 'Save the new token in Seller.' \
      'Сохраните новый ключ в Seller.' 'Täze açary Seller panelinde saklaň.'
  show_api_token
}
show_api_token() {
  local confirm
  if [[ ! -s $API_TOKEN || ! -f $API_TOKEN || -L $API_TOKEN ]]; then echo "API token bulunamadı."; return 1; fi
  echo 'API token: ********'
  if [[ -t 0 && -t 1 ]]; then
    say 'Anahtarı göstermek için SHOW yaz. Enter ile gizli tut.' \
        'Type SHOW to reveal the token or press Enter to keep it hidden.' \
        'Введите SHOW для показа ключа или нажмите Enter, чтобы скрыть его.' \
        'Açary görmek üçin SHOW ýazyň, gizlin saklamak üçin Enter basyň.'
    if read -r confirm && [[ $confirm == SHOW ]]; then cat "$API_TOKEN"; fi
  fi
  local host port
  host="$(cat /etc/ocserv-panel/vpn-domain 2>/dev/null || hostname)"
  port="$(panel_port)"
  echo "API temel adresi: https://${host}:${port}/api/v1"
}
activate_subscription_cert() {
  local vpn_domain="$1" lineage="$2" cert="$2/fullchain.pem" d
  shift 2
  python3 -I -c 'import ssl,sys; ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
      sys.argv[1], sys.argv[2], password=b"")' "$cert" "$lineage/privkey.pem" || return 1
  for d in "$vpn_domain" "$@"; do
    openssl verify -purpose sslserver -verify_hostname "$d" -untrusted "$cert" "$cert" >/dev/null || return 1
  done
  RENEWED_LINEAGE="$lineage" /usr/bin/python3 -I "$APP_DIR/update_panel.py" --renew-certificate "$vpn_domain" || return 1
  # The newer managed hook also reloads an already-running nginx. Never run a
  # legacy restart hook or assume that a custom hook has the same behavior.
  local hook=/etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services
  if [[ -f $hook && ! -L $hook ]] &&
     grep -Fxq "/usr/bin/python3 -I $APP_DIR/update_panel.py --renew-certificate $vpn_domain" "$hook" &&
     grep -Fxq 'if systemctl is-active --quiet nginx.service; then systemctl reload nginx.service; fi' "$hook" &&
     systemctl is-active --quiet nginx.service; then
    systemctl reload nginx.service || return 1
  fi
}
ensure_subscription_cert() {
  local base="$1" host vpn_domain email lineage cert names d listeners covered=0
  local -a domains cert_args=()
  [[ -n $base ]] || return 1
  host="$(python3 -I - "$base" <<'PY'
import re, sys
from urllib.parse import urlsplit
url = urlsplit(sys.argv[1])
host = url.hostname or ''
if (url.scheme != 'https' or url.username is not None or url.password is not None
        or url.path not in ('', '/') or url.query or url.fragment or not 1 <= len(host) <= 253
        or not all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
                   for label in host.split('.'))):
    raise SystemExit(1)
print(host)
PY
)" || return 1
  vpn_domain="$(cat /etc/ocserv-panel/vpn-domain)" || return 1
  [[ $vpn_domain =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || return 1
  lineage="/etc/letsencrypt/live/$vpn_domain"
  cert="$lineage/fullchain.pem"
  [[ -s $cert && -s $lineage/privkey.pem ]] || { echo "VPN sertifikası bulunamadı."; return 1; }
  if LC_ALL=C openssl x509 -in "$cert" -noout -checkhost "$host" |
      grep -Fq ' does match certificate'; then
    if cmp -s "$cert" /etc/ocserv-panel/tls/fullchain.pem &&
        cmp -s "$lineage/privkey.pem" /etc/ocserv-panel/tls/privkey.pem; then return 0; fi
    covered=1
  fi
  if ! timeout 5s occtl --json show users 2>/dev/null |
      python3 -I -c 'import json,sys; sys.exit(json.load(sys.stdin) != [])' 2>/dev/null; then
    say 'Açık VPN oturumu var veya oturumlar doğrulanamadı. Sertifika işlemi ertelendi.' \
        'VPN sessions are active or unknown. Certificate expansion deferred.' \
        'Есть активные сеансы VPN или их статус неизвестен. Расширение сертификата отложено.' \
        'VPN birikmeleri işjeň ýa-da ýagdaýy näbelli. Şahadatnamany giňeltmek yza süýşürildi.'
    return 1
  fi
  if (( covered )); then
    # Certbot already finished but an earlier deploy may have failed.
    activate_subscription_cert "$vpn_domain" "$lineage" "$host"
    return $?
  fi
  if python3 -I - "$host" <<'PY' >/dev/null 2>&1
import ipaddress,sys
ipaddress.ip_address(sys.argv[1])
PY
  then echo "Sabit HTTPS aboneliği için sertifikalı bir domain kullan; bu host IP adresi."; return 1; fi
  listeners="$(ss -H -lnt 'sport = :80')" || return 1
  if [[ -n $listeners ]]; then
    echo "Sertifikayı genişletmek için Let's Encrypt doğrulama sırasında TCP 80 boş olmalı."; return 1
  fi
  # Only expand DNS-only lineages that can be retained in full with standalone HTTP.
  names="$(LC_ALL=C openssl x509 -in "$cert" -noout -ext subjectAltName |
    python3 -I -c 'import re, sys
items = "".join(sys.stdin.read().splitlines()[1:]).split(",")
if not all(re.fullmatch(r"DNS:[A-Za-z0-9][A-Za-z0-9.-]*", item.strip()) for item in items):
    sys.exit(1)
for item in items:
    print(item.strip()[4:])')" || return 1
  mapfile -t domains <<<"$names"
  domains+=("$host")
  for d in "${domains[@]}"; do cert_args+=(-d "$d"); done
  email="$(/usr/local/sbin/ocserv-panel-helper --acme-email)" || return 1
  # Deploy once through the locked renewal path. A new session can arrive during ACME.
  certbot certonly --standalone --no-directory-hooks --non-interactive --agree-tos \
    --email "$email" --expand --cert-name "$vpn_domain" "${cert_args[@]}" || return 1
  activate_subscription_cert "$vpn_domain" "$lineage" "${domains[@]}"
}
save_network() {
  local primary_host primary_port backup_host backup_port active base payload result provision reason
  read -rp "Birincil VPN domain/IP: " primary_host
  read -rp "Birincil VPN portu [443]: " primary_port; primary_port=${primary_port:-443}
  read -rp "Yedek VPN domain/IP (boş bırakılabilir): " backup_host
  read -rp "Yedek VPN portu [443]: " backup_port; backup_port=${backup_port:-443}
  read -rp "Profilde önce gösterilecek uç (primary/backup) [primary]: " active; active=${active:-primary}
  read -rp "Ana HTTPS abonelik adresi: " base
  [[ -n $base ]] || { echo "Ana abonelik adresini gir."; return 1; }
  payload="$(python3 - "$primary_host" "$primary_port" "$backup_host" "$backup_port" "$active" "$base" <<'PY'
import json, sys
print(json.dumps({'op':'save_network','primary_host':sys.argv[1],'primary_port':int(sys.argv[2]),'backup_host':sys.argv[3],'backup_port':int(sys.argv[4]),'active_endpoint':sys.argv[5],'subscription_base_url':sys.argv[6]}))
PY
)"
  if ! result="$(printf '%s' "$payload" | /usr/local/sbin/ocserv-panel-helper)"; then
    reason="$(printf '%s' "$result" | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("error","Ayarlar kaydedilemedi."))')" || return 1
    printf '%s\n' "$reason"
    [[ $reason == 'Could not verify this subscription URL.'* ]] || return 1
    read -rp "Bu alan adı doğrudan bu VPS'e yönleniyorsa yerel sertifika almayı denemek ister misin? [e/H] " provision
    [[ $provision == [eE] ]] || return 1
    ensure_subscription_cert "$base" || return 1
    if ! result="$(printf '%s' "$payload" | /usr/local/sbin/ocserv-panel-helper)"; then
      printf '%s' "$result" | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("error","Ayarlar kaydedilemedi."))'
      return 1
    fi
  fi
  echo "$result" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("data",{}).get("message") or d.get("error"))'
}
change_panel_port() {
  /usr/bin/python3 -I "$APP_DIR/update_panel.py" --panel-port
}
uninstall_panel() {
  local confirm unit file jobs line tables rules hub=no restore_pam=no
  local units=/etc/systemd/system hook=/etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services
  local -a timers=() services=() enabled=() files=()
  local -a running=(systemctl list-units --plain --full --no-legend --no-pager --state=activating,active,reloading,deactivating)
  say 'Panel ve yönetilen VPN duracak. Açık bağlantılar kesilecek. Kullanıcı verileri ve sertifikalar korunacak.' \
      'The panel and managed VPN will stop. Sessions will disconnect. User data and certificates will be kept.' \
      'Панель и управляемый VPN остановятся. Сеансы прервутся. Данные и сертификаты сохранятся.' \
      'Panel we dolandyrylýan VPN durar. Baglanyşyklar kesiler. Maglumatlar we şahadatnamalar saklanar.'
  read -rp "DELETE ANYCONNECT PANEL > " confirm
  [[ $confirm == 'DELETE ANYCONNECT PANEL' ]] || { say 'İptal edildi.' 'Cancelled.' 'Отменено.' 'Ýatyryldy.'; return; }
  trap 'say "Kaldırma tamamlanamadı. Servisleri kontrol edin." "Removal incomplete. Check the services." "Удаление не завершено. Проверьте службы." "Aýyrmak tamamlanmady. Hyzmatlary barlaň." >&2' ERR
  exec 9>/run/userrtm-panel-install.lock 8>/run/ocserv-panel-update.lock
  flock -n 9
  flock -n 8
  # Do not interrupt a recovery, an engine trial, or a concurrent restore.
  for file in /var/lib/userrtm-panel-install.state /etc/ocserv/userrtm-panel-update-backup-pending.json; do
    [[ ! -e $file && ! -L $file ]]
  done
  jobs="$("${running[@]}" 'userrtm-panel-restore-*.service' 'userrtm-panel-rollback-*.service' \
          'userrtm-panel-timer-config-*.service' 'userrtm-panel-unit-repair-*.service' \
          'userrtm-ocserv-revert-*' ocserv.socket)"
  [[ -z $jobs ]]

  # Refuse a replacement or symlink before changing anything. Optional roles
  # need not be installed. Never target a gateway, another WG instance or Certbot.
  local -A marker=(
    [ocserv-panel.service]='/opt/ocserv-panel/.venv/bin/gunicorn'
    [ocserv-nat.service]='ExecStart=/usr/local/sbin/ocserv-nat'
    [ocserv-panel-expire.timer]='Description=Check ocserv customer expiry'
    [ocserv-panel-expire.service]='/usr/local/sbin/ocserv-panel-helper --expire'
    [ocserv-panel-update.service]='/opt/ocserv-panel/update_panel.py --online'
    [userrtm-panel-resume.service]='--resume-boot'
    [userrtm-dns-router.service]='/usr/local/sbin/userrtm-dns-router'
    [userrtm-panel-backup.timer]='Unit=userrtm-panel-backup.service'
    [userrtm-panel-backup.service]='/usr/local/sbin/ocserv-panel-helper --telegram-backup'
    [userrtm-tunnel-hub.timer]='Description=Sync UserrTM ingress VPN peers'
    [userrtm-tunnel-hub.service]='/usr/local/sbin/userrtm-tunnel-hub sync'
  )
  [[ -f $UNIT && -f $APP_DIR/VERSION && ! -L $APP_DIR ]]
  for file in "$units"/{ocserv,ocserv-panel,userrtm-dns-router}.service.d "$APP_DIR"/{templates,static} \
              /etc/ocserv/ocserv.conf /etc/ocserv-panel /usr/local/sbin/ocserv-nat; do
    [[ ! -L $file ]]
  done
  grep -Eq '^[[:space:]]*(dis)?connect-script[[:space:]]*=[[:space:]]*"?/usr/local/sbin/ocserv-panel-traffic"?[[:space:]]*($|#)' /etc/ocserv/ocserv.conf
  if [[ -f /etc/pam.d/ocserv ]] && grep -Fq 'ocserv-panel-web-login' /etc/pam.d/ocserv; then
    cmp -s /etc/pam.d/ocserv <(printf 'auth include ocserv-panel-web-login\naccount include ocserv-panel-web-login\n')
    [[ -f /etc/ocserv-panel/pam-ocserv.original && ! -L /etc/ocserv-panel/pam-ocserv.original && ! -L /etc/pam.d/ocserv ]]
    restore_pam=yes
  fi
  for unit in "${!marker[@]}"; do
    file="$units/$unit"
    [[ ! -L $file ]]
    [[ -e $file ]] || continue
    [[ -f $file ]]
    grep -Fq -- "${marker[$unit]}" "$file"
    files+=("$file")
    if [[ $unit == *.timer ]]; then timers+=("$unit"); else services+=("$unit"); fi
    case "$unit" in
      *.timer|ocserv-panel.service|ocserv-nat.service|userrtm-dns-router.service|userrtm-panel-resume.service)
        enabled+=("$unit") ;;
    esac
  done
  if [[ -f /etc/ocserv-panel/tunnel-hub.json || -f $units/userrtm-tunnel-hub.service ]]; then
    [[ ! -L /etc/wireguard/userrtm-hub.conf ]]
    grep -Fxq 'Address = 10.78.0.1/24' /etc/wireguard/userrtm-hub.conf
    grep -Fxq 'ListenPort = 51821' /etc/wireguard/userrtm-hub.conf
    hub=yes
    enabled+=(wg-quick@userrtm-hub.service)
    services+=(wg-quick@userrtm-hub.service)
  fi
  services+=(ocserv.service)
  enabled+=(ocserv.service)
  if (( ${#timers[@]} )); then systemctl stop "${timers[@]}"; fi
  systemctl stop "${services[@]}"
  # No panel requests or timers can enqueue more work now.
  jobs="$("${running[@]}" 'userrtm-panel-manual-backup-*.service' userrtm-tunnel-speed.service)"
  while read -r unit line; do
    if [[ $unit =~ ^userrtm-panel-manual-backup-[a-f0-9]{16}\.service$ ||
          ( $hub == yes && $unit == userrtm-tunnel-speed.service ) ]]; then
      systemctl stop "$unit"
      services+=("$unit")
    fi
  done <<< "$jobs"
  # Include missing unit files here. A loaded service can outlive its file.
  jobs="$("${running[@]}" "${!marker[@]}" "${services[@]}")"
  [[ -z $jobs ]]
  systemctl disable "${enabled[@]}"

  # DNS must be down before removing its INPUT protection. No generic
  # iptables or UFW deletions: other applications may share these ports.
  if [[ -x /usr/local/sbin/ocserv-nat ]]; then /usr/local/sbin/ocserv-nat --remove; fi
  if [[ $hub == yes ]]; then
    tables="$(nft list tables)"
    if grep -Fxq 'table ip userrtm_hub' <<< "$tables"; then
      rules="$(nft list table ip userrtm_hub)"
      if [[ $rules == *'comment "userrtm-hub-v2/'* ]]; then nft delete table ip userrtm_hub; fi
    fi
  fi
  if [[ $restore_pam == yes ]]; then
    mv -fT /etc/ocserv-panel/pam-ocserv.original /etc/pam.d/ocserv
  fi
  if [[ -f $hook ]] && grep -Eq 'ocserv-panel-sync-cert|ocserv-panel/update_panel.py --renew-certificate' "$hook"; then
    rm -f "$hook"
  fi
  rm -f "${files[@]}" "$units"/ocserv.service.d/{40-userrtm-recovery,80-userrtm-jammy,90-userrtm-mtu,95-userrtm-161}.conf \
        "$units/ocserv-panel.service.d/90-userrtm-speed.conf" "$units/userrtm-dns-router.service.d/90-userrtm-nat.conf"
  systemctl daemon-reload
  rm -f /usr/local/sbin/{ocserv-panel-traffic,ocserv-panel-helper,ocserv-nat,ocserv-panel-sync-cert,userrtm-dns-router,userrtm-tunnel-hub} \
        /etc/sudoers.d/ocserv-panel /etc/pam.d/ocserv-panel-web-login
  # Only installer-owned code. Keep the system package, accounts, databases,
  # credentials, backups and configuration, including migrated ocserv files.
  rm -rf "$APP_DIR"/{.venv,__pycache__}
  rm -f "$APP_DIR"/templates/{index,login}.html \
        "$APP_DIR"/static/{app.js,style.css,cisco-secure-client-icon.png,openconnect-icon.png,userrtm-vpn-logo.svg}
  rm -f "$APP_DIR"/{app.py,update_panel.py,requirements.txt,VERSION} /usr/local/bin/any
  say 'Panel kaldırıldı. Veriler ve güvenlik duvarı izinleri korundu.' \
      'Panel removed. Data and firewall permissions were kept.' \
      'Панель удалена. Данные и правила межсетевого экрана сохранены.' \
      'Panel aýryldy. Maglumatlar we gorag diwarynyň düzgünleri saklandy.'
  exit 0
}

while true; do
  clear || true
  echo "UserrTM AnyConnect Panel · $(cat /opt/ocserv-panel/VERSION 2>/dev/null || echo unknown)"
  echo "1) Durum ve sunucu uçları"
  echo "2) Birincil/yedek VPN ve abonelik URL ayarla"
  echo "3) Panel yöneticisi kullanıcı adını değiştir"
  echo "4) Panel yöneticisi parolasını değiştir"
  echo "5) Web panel portunu değiştir"
  echo "6) Seller API tokenını göster"
  echo "7) Seller API tokenını yenile"
  say '8) Paneli kaldır, kullanıcı verilerini koru' '8) Remove panel and keep user data' \
      '8) Удалить панель и сохранить данные' '8) Paneli aýyr, ulanyjy maglumatlaryny sakla'
  echo "9) Web üzerinden tek kullanımlık giriş kodunu aç veya kapat"
  echo "0) Çıkış"
  read -rp "Seçim: " choice
  case "$choice" in
    1) show_status; pause ;;
    2) save_network || true; pause ;;
    3) admin_python username && systemctl restart ocserv-panel.service; pause ;;
    4) admin_python password && systemctl restart ocserv-panel.service; pause ;;
    5) change_panel_port || echo "Port işlemi tamamlanamadı. Durumu yeniden kontrol edin."; pause ;;
    6) show_api_token; pause ;;
    7) rotate_api_token; pause ;;
    8) uninstall_panel ;;
    9)
      echo "Bu ayar değiştiğinde VPN servisi yeniden başlar ve açık bağlantılar kısa süre kesilir."
      read -rp "1) Aç   2) Kapat   0) Vazgeç: " web_login
      case "$web_login" in
        1) /usr/local/sbin/ocserv-panel-helper --enable-web-login && echo "Web giriş kodu etkin." ;;
        2) /usr/local/sbin/ocserv-panel-helper --disable-web-login && echo "Web giriş kodu kapalı." ;;
      esac
      pause ;;
    0) exit 0 ;;
    *) echo "Geçersiz seçim."; pause ;;
  esac
done
