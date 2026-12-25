#!/usr/bin/env bash
# Temporary ocserv 1.6.1 for an existing UserrTM ingress. No production keys or packages.
set -Eeuo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset CDPATH BASH_ENV ENV
umask 077
D=/opt/userrtm-oc161
R=$D/os
S=userrtm-oc161.service
U=/run/systemd/system/$S
NS=ut161ns
V=ut161host
TABLE=ut161lab
PORT=4443
SELF=$(readlink -f "$0")
fatal() { printf 'HATA - %s\n' "$*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fatal 'sudo ile çalıştırın.'
cd /
owned() {
    [[ -d $D && ! -L $D && $(stat -c '%u:%a' "$D") == 0:700 &&
       -f $D/owner && $(cat "$D/owner") == userrtm-temp-161 ]] || fatal 'Deneme kurulumu bulunamadı.'
}
download() {
    local url=$1 file=$2 sum=$3
    curl -q --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 15 --max-time 300 -fsSL "$url" -o "$file.part" || return 1
    printf '%s  %s\n' "$sum" "$file.part" | sha256sum -c - || return 1
    mv -f "$file.part" "$file"
}
sandbox() {
    unshare --mount --propagation private --pid --fork --mount-proc bash "$SELF" __inside "$@"
}
inside() {
    # All mounts live only for this process and its children.
    local dev
    mkdir -p "$R"/{dev,proc,sys,run,tmp}
    mount -t proc -o nosuid,nodev,noexec proc "$R/proc"
    mount -t tmpfs -o mode=755,nosuid,size=8m tmpfs "$R/dev"
    mkdir -p "$R/dev/"{net,pts,shm}
    for dev in null zero random urandom tty net/tun; do
        touch "$R/dev/$dev"
        mount --bind "/dev/$dev" "$R/dev/$dev"
    done
    ln -s /proc/self/fd "$R/dev/fd"
    ln -s /proc/self/fd/0 "$R/dev/stdin"
    ln -s /proc/self/fd/1 "$R/dev/stdout"
    ln -s /proc/self/fd/2 "$R/dev/stderr"
    mount -t devpts -o newinstance,ptmxmode=0666,mode=0620,gid=5 devpts "$R/dev/pts"
    ln -s pts/ptmx "$R/dev/ptmx"
    chmod 1777 "$R/dev/shm" "$R/tmp"
    umask 022
    exec env -i HOME=/root TERM="${TERM:-xterm}" PATH="$PATH" LANG=C.UTF-8 LC_ALL=C.UTF-8 chroot "$R" "$@"
}
bootstrap_ca() {
    # Retry even on a previously unpacked lab. Only paths inside the lab
    # become traversable by _apt. Its parent on the gateway remains 0700.
    local bundle=/etc/ssl/certs/ca-certificates.crt
    [[ -s $bundle ]] && openssl x509 -in "$bundle" -noout >/dev/null 2>&1 ||
        fatal 'VPS üzerinde geçerli bir CA paketi bulunamadı. Doğrulama kapatılmadı.'
    [[ -d $R && ! -L $R && -d $R/etc && ! -L $R/etc && ! -L $R/etc/ssl && ! -L $R/etc/ssl/certs ]] ||
        fatal 'Beklenmeyen deneme dizini. Sertifikalar değiştirilmedi.'
    chmod 0755 "$R" "$R/etc"
    install -d -m 0755 "$R/etc/ssl" "$R/etc/ssl/certs"
    install -m 0644 "$bundle" "$R$bundle"
    chroot --userspec=_apt "$R" /bin/sh -ec 'test -r "$1" && test -s "$1" && head -c 1 "$1"' sh "$bundle" >/dev/null ||
        fatal 'Deneme ortamında _apt CA paketini okuyamıyor.'
    echo 'APT sertifika paketi doğrulandı. HTTPS güven denetimi açık.'
}
build() {
    local arch hash mirror pockets srcsum
    case "$(uname -m)" in
        x86_64) arch=amd64; hash=e77b6f10c2590cef872b33ee9f635a0e3fd1f57fb074c0e52b5c7f56147a0c86
            mirror=https://archive.ubuntu.com/ubuntu; pockets=https://security.ubuntu.com/ubuntu ;;
        aarch64) arch=arm64; hash=a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2
            mirror=https://ports.ubuntu.com/ubuntu-ports; pockets=$mirror ;;
        *) fatal 'Yalnız amd64 ve arm64 destekleniyor.' ;;
    esac
    if [[ -f $D/built ]]; then
        sandbox /usr/local/sbin/ocserv --version 2>&1 | grep -F 'OpenConnect VPN Server 1.6.1'
        return
    fi
    echo 'Ubuntu 24.04 deneme dizini hazırlanıyor. Sunucunun paketleri değişmez.'
    if [[ ! -f $D/unpacked ]]; then
        download "https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-$arch.tar.gz" "$D/base.tar.gz" "$hash" || fatal 'Ubuntu imajı indirilemedi veya imza özeti uyuşmadı.'
        mkdir -p "$R"
        chmod 755 "$R"
        (umask 022; tar --numeric-owner --same-permissions -xzf "$D/base.tar.gz" -C "$R")
        rm -f "$D/base.tar.gz"
        touch "$D/unpacked"
    fi
    rm -f "$R/etc/resolv.conf" "$R/etc/apt/sources.list" "$R/etc/apt/sources.list.d/"*.sources
    install -m 644 /etc/resolv.conf "$R/etc/resolv.conf"
    printf '127.0.0.1 localhost\n::1 localhost\n' > "$R/etc/hosts"
    chmod 644 "$R/etc/hosts"
    bootstrap_ca
    printf 'deb %s noble main universe\ndeb %s noble-updates main universe\ndeb %s noble-security main universe\n' "$mirror" "$mirror" "$pockets" > "$R/etc/apt/sources.list"
    chmod 644 "$R/etc/apt/sources.list"
    printf '#!/bin/sh\nexit 101\n' >"$R/usr/sbin/policy-rc.d"
    chmod 755 "$R/usr/sbin/policy-rc.d"
    srcsum=a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af
    if [[ -f $R/source.tar.xz && ! -L $R/source.tar.xz ]] &&
       printf '%s  %s\n' "$srcsum" "$R/source.tar.xz" | sha256sum --status -c -; then
        echo 'Mevcut ocserv 1.6.1 arşivi doğrulandı, indirme atlandı.'
    else
        download https://www.infradead.org/ocserv/download/ocserv-1.6.1.tar.xz "$R/source.tar.xz" "$srcsum" ||
        download https://archive.ubuntu.com/ubuntu/pool/universe/o/ocserv/ocserv_1.6.1.orig.tar.xz "$R/source.tar.xz" "$srcsum" ||
            fatal 'ocserv 1.6.1 kaynağı doğrulanamadı.'
    fi
    echo 'Yalnızca deneme ortamında derleniyor. Bu adım birkaç dakika sürebilir.'
    if ! sandbox /usr/bin/nice -n 15 /bin/bash -se >"$D/build.log" 2>&1 <<'BUILD'
set -eu
export DEBIAN_FRONTEND=noninteractive TZ=Etc/UTC
apt_flags=(-o Acquire::Retries=3 -o Acquire::https::CAInfo=/etc/ssl/certs/ca-certificates.crt
           -o Acquire::https::Verify-Peer=true -o Acquire::https::Verify-Host=true)
apt-get "${apt_flags[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_flags[@]}" install -y --no-install-recommends \
    ca-certificates build-essential meson ninja-build pkg-config xz-utils libgnutls28-dev libev-dev \
    libreadline-dev libtasn1-bin libtasn1-6-dev libpam0g-dev liblz4-dev libseccomp-dev \
    libnl-route-3-dev libprotobuf-c-dev libtalloc-dev protobuf-c-compiler gperf gnutls-bin \
    libhttp-parser-dev nettle-dev libcrypt-dev certbot iproute2 openssl
cd /tmp
mkdir -p build-oc161
cd build-oc161
tar -xJf /source.tar.xz --strip-components=1
meson setup build --prefix=/usr/local --buildtype=release --wrap-mode=nodownload
meson compile -C build -j 1
meson install -C build
ldconfig
test -x /usr/local/sbin/ocserv-worker
test -x /usr/local/bin/ocpasswd
test -x /usr/local/bin/occtl
/usr/local/sbin/ocserv --version 2>&1 | grep -F 'OpenConnect VPN Server 1.6.1'
cd /
rm -rf /tmp/build-oc161 /source.tar.xz /var/lib/apt/lists/*
apt-get clean
BUILD
    then
        tail -n 28 "$D/build.log" >&2
        fatal 'Derleme tamamlanamadı. Canlı VPN değiştirilmedi.'
    fi
    touch "$D/built"
    echo 'ocserv 1.6.1 doğrulandı.'
}


precheck() {
    local cmd details rules
    [[ -f /etc/userrtm-tunnel/gateway.json && ! -e /opt/ocserv-panel/VERSION && ! -e /etc/ocserv-node/node.json ]] ||
        fatal 'Bu komut yalnızca giriş VPS’i içindir. Panelde veya çıkış sunucusunda çalıştırmayın.'
    [[ -d /run/systemd/system && -c /dev/net/tun && $(cat /proc/sys/net/ipv4/ip_forward) == 1 ]] ||
        fatal 'systemd, TUN ve açık IPv4 yönlendirmesi gerekli.'
    for cmd in ip nft ss unshare python3 curl tar chroot openssl sha256sum mount systemctl flock findmnt; do
        command -v "$cmd" >/dev/null || fatal "$cmd eksik."
    done
    [[ "$HOST" =~ ^[a-z0-9][a-z0-9.-]{1,248}\.[a-z]{2,63}$ && "$HOST" != *..* ]] || fatal 'Geçersiz alan adı.'
    if [[ -e "$U" || -L "$U" ]] || systemctl cat "$S" >/dev/null 2>&1; then
        fatal "Deneme servisi zaten kayıtlı. sudo $D/lab status veya sudo $D/lab remove"
    fi
    [[ -z $(ss -H -lntu "sport = :$PORT") ]] || fatal "TCP/UDP $PORT dolu. Mevcut işlem durdurulmadı."
    [[ ! -e /run/netns/$NS && ! -e /sys/class/net/$V ]] || fatal 'Ağ adı kullanımda.'
    rules=$(nft list ruleset)
    if grep -Eq '(^table inet ut161lab |(^|[^0-9])4443([^0-9]|$).*(dnat|redirect|tproxy))' <<<"$rules"; then
        fatal 'Ağ tablosu veya port çevrimi çakışıyor.'
    fi
    details=$(python3 -I - "$HOST" <<'PY'
import ipaddress as ip, json, re, socket, subprocess, sys
def get(*args):
    return json.loads(subprocess.check_output(['ip','-j','-4',*args]))
def fail(reason): sys.exit('HATA - '+reason)
try:
    records={i[4][0] for i in socket.getaddrinfo(sys.argv[1],4443,0,socket.SOCK_STREAM)}
except OSError: fail('Alan adı çözümlenemedi.')
if len(records)!=1 or ':' in next(iter(records)):
    fail('Tek A kaydı olan, IPv6 adresi bulunmayan IPv4 giriş adı gerekiyor. Canlı DNS değiştirilmedi.')
addr=records.pop()
found=[nic['ifname'] for nic in get('addr','show') for a in nic['addr_info'] if a['local']==addr and a['scope']=='global']
if len(found)!=1 or not re.fullmatch('[a-zA-Z0-9_.-]{1,15}',found[0]):
    fail('Alan adı bu VPS’in yerel genel IPv4 adresine ait görünmüyor.')
for row in get('route','show','table','all'):
    if row.get('dst','default')=='default': continue
    net=ip.ip_network(row['dst'],strict=False)
    if any(net.overlaps(ip.ip_network(pool)) for pool in ('10.254.161.0/30','10.254.162.0/28')):
        fail('Deneme IP ağı mevcut bir rotayla çakışıyor.')
print(found[0],addr)
PY
    )
    read -r WAN ADDRESS <<<"$details"
    [[ -n "$WAN" && -n "$ADDRESS" ]] || fatal 'Giriş adresi doğrulanamadı.'
    if [[ ! -e $D/built ]]; then
        [[ $(df -Pk /opt | awk 'END {print $4}') -gt 2097152 ]] || fatal 'En az 2 GiB boş disk gerekli.'
    fi
}
cert() {
    local supplied=/etc/oc161-cert/$HOST live=/etc/letsencrypt/live/$HOST
    if [[ -f $supplied/fullchain.pem && -f $supplied/privkey.pem ]]; then
        [[ $(stat -Lc '%u:%a' "$supplied/privkey.pem") =~ ^0:(400|600)$ ]] || fatal 'Deneme özel anahtarı yalnız root tarafından okunabilmeli.'
        install -m 600 "$supplied/fullchain.pem" "$R/etc/test-chain.pem"
        install -m 600 "$supplied/privkey.pem" "$R/etc/test-key.pem"
    else
        if [[ ! -s $R$live/fullchain.pem ]] || ! openssl x509 -in "$R$live/fullchain.pem" -noout -checkend 25200 >/dev/null; then
            [[ -t 0 ]] || fatal 'DNS doğrulaması için etkileşimli bir SSH terminali gerekli.'
            printf '\nDNS doğrulaması • Certbot koşullarını okuyun. Sertifika yalnız bu deneme içindir.\n'
            printf 'DNS panelinde TXT kaydını ekleyin: _acme-challenge.%s\nDeğeri aşağıda Certbot gösterecek. Yayılmadan Enter tuşuna basmayın. Mevcut kayıtları silmeyin.\n\n' "$HOST"
            sandbox /usr/bin/certbot certonly --manual --preferred-challenges dns --key-type rsa \
                --cert-name "$HOST" -d "$HOST" --no-eff-email
        fi
        sandbox /bin/sh -ec 'umask 077; cp -L "$1/fullchain.pem" /etc/test-chain.pem; cp -L "$1/privkey.pem" /etc/test-key.pem' shell "$live"
    fi
    openssl x509 -in "$R/etc/test-chain.pem" -noout -checkend 25200 >/dev/null
    openssl verify -purpose sslserver -verify_hostname "$HOST" -CAfile /etc/ssl/certs/ca-certificates.crt \
        -untrusted "$R/etc/test-chain.pem" "$R/etc/test-chain.pem" >/dev/null || fatal 'Sertifika, alan adı veya güven zinciri doğrulanamadı.'
    openssl x509 -in "$R/etc/test-chain.pem" -pubkey -noout > "$D/cert.pub"
    openssl pkey -in "$R/etc/test-key.pem" -pubout -passin pass: > "$D/key.pub"
    cmp -s "$D/cert.pub" "$D/key.pub" || fatal 'Sertifika ve anahtar eşleşmiyor.'
}
configure() {
    local user pw
    rm -f "$R/etc/oc161.passwd"
    : > "$D/credentials"
    for user in iphone android; do
        pw=$(openssl rand -hex 10)
        printf '%s\n%s\n' "$pw" "$pw" | sandbox /usr/local/bin/ocpasswd -c /etc/oc161.passwd -- "$user" >/dev/null
        printf '%s: %s\n' "$user" "$pw" >> "$D/credentials"
    done
    chmod 600 "$R/etc/oc161.passwd"
    cat > "$R/etc/oc161.conf" <<'CONF'
auth = "plain[passwd=/etc/oc161.passwd]"
listen-host = 10.254.161.2
tcp-port = 4443
udp-port = 4443
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/oc161-socket
use-occtl = true
occtl-socket-file = /run/oc161-ctl
server-cert = /etc/test-chain.pem
server-key = /etc/test-key.pem
device = t161
max-clients = 4
max-same-clients = 2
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
ipv4-network = 10.254.162.0/28
dns = 1.1.1.1
dns = 1.0.0.1
route = default
tunnel-all-dns = true
CONF
    sandbox /usr/local/sbin/ocserv -t -c /etc/oc161.conf
}


namespace_id() {
    cat /proc/sys/kernel/random/boot_id
    stat -Lc '%d:%i' "/run/netns/$NS"
}
net_up() {
    local marker
    marker=owner_$(openssl rand -hex 12)
    read -r WAN ADDRESS < "$D/uplink"
    [[ -z $(ss -H -lntu "sport = :$PORT") ]] || fatal 'Deneme portu dolu.'
    ip netns add "$NS"
    namespace_id > "$D/ours-ns"
    ip link add "$V" type veth peer name ut161peer netns "$NS"
    ip addr add 10.254.161.1/30 dev "$V"
    ip link set "$V" up
    ip -n "$NS" link set lo up
    ip -n "$NS" addr add 10.254.161.2/30 dev ut161peer
    ip -n "$NS" link set ut161peer up
    ip -n "$NS" route add default via 10.254.161.1
    ip route add 10.254.162.0/28 via 10.254.161.2 dev "$V"
    ip netns exec "$NS" sysctl -qw net.ipv4.ip_forward=1
    ip netns exec "$NS" nft -f - <<'RULES'
table inet session_guard {
  chain input {
    type filter hook input priority -10; policy accept;
    iifname "t161*" drop
  }
  chain forward {
    type filter hook forward priority -10; policy drop;
    iifname "t161*" oifname "ut161peer" ip saddr 10.254.162.0/28 tcp flags & (syn | rst) == syn tcp option maxseg size > 1214 tcp option maxseg size set 1214
    iifname "ut161peer" oifname "t161*" tcp flags & (syn | rst) == syn tcp option maxseg size > 1214 tcp option maxseg size set 1214
    iifname "t161*" oifname "ut161peer" ip saddr 10.254.162.0/28 accept
    iifname "ut161peer" oifname "t161*" ct state established,related accept
  }
}
RULES
    printf '%s\n' "$marker" > "$D/ours-table"
    nft -f - <<RULES
create table inet $TABLE
table inet $TABLE {
  chain $marker { }
  chain inbound {
    type nat hook prerouting priority dstnat; policy accept;
    iifname "$WAN" ip daddr $ADDRESS tcp dport $PORT counter dnat ip to 10.254.161.2:$PORT
    iifname "$WAN" ip daddr $ADDRESS udp dport $PORT counter dnat ip to 10.254.161.2:$PORT
  }
  chain local {
    type filter hook input priority -15; policy accept;
    iifname "$V" drop
  }
  chain forward {
    type filter hook forward priority -15; policy accept;
    iifname "$WAN" oifname "$V" ip daddr 10.254.161.2 ct status dnat tcp dport $PORT counter accept
    iifname "$WAN" oifname "$V" ip daddr 10.254.161.2 ct status dnat udp dport $PORT counter accept
    iifname "$V" oifname "$WAN" ip saddr 10.254.161.2 ct state established,related accept
    iifname "$V" ip daddr { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3 } drop
    iifname "$V" oifname "$WAN" ip saddr 10.254.162.0/28 counter accept
    iifname "$V" drop
    oifname "$V" ct state established,related accept
    oifname "$V" drop
  }
  chain outbound {
    type nat hook postrouting priority srcnat; policy accept;
    oifname "$WAN" ip saddr 10.254.162.0/28 counter masquerade
  }
}
RULES
}
net_down() {
    local tables marker id
    if [[ -f $D/ours-ns && -e /run/netns/$NS ]]; then
        id=$(namespace_id)
        [[ $(cat "$D/ours-ns") == "$id" ]] || fatal 'Ağ kimliği değişmiş. Hiçbir ağ silinmedi.'
    fi
    if [[ -e $D/ours-table ]]; then
        tables=$(nft list tables)
        if grep -Fxq "table inet $TABLE" <<<"$tables"; then
            marker=$(cat "$D/ours-table")
            [[ $marker =~ ^owner_[0-9a-f]{24}$ ]] || fatal 'Kural kimliği geçersiz.'
            # One transaction. A different table with the same name is never removed.
            printf 'delete chain inet %s %s\ndelete table inet %s\n' "$TABLE" "$marker" "$TABLE" | nft -f -
        fi
        rm -f "$D/ours-table"
    fi
    if [[ -e $D/ours-ns ]]; then
        if [[ -e /run/netns/$NS ]]; then ip netns del "$NS"; fi
        rm -f "$D/ours-ns"
    fi
}
start_unit() {
    local tmpunit
    tmpunit=$(mktemp /run/systemd/system/.ut161.XXXXXXXX) || return 1
    cat > "$tmpunit" <<UNIT || { rm -f "$tmpunit"; return 1; }
[Unit]
Description=UserrTM isolated ocserv 1.6.1 test (six hours)
After=network.target
[Service]
Type=simple
ExecStartPre=/bin/bash $D/lab __up
ExecStart=/bin/bash $D/lab __serve
ExecStopPost=/bin/bash $D/lab __down
Restart=no
RuntimeMaxSec=6h
TimeoutStopSec=15s
KillMode=control-group
TasksMax=80
MemoryMax=384M
CPUQuota=80%
LimitCORE=0
UMask=0077
UNIT
    chmod 644 "$tmpunit" || { rm -f "$tmpunit"; return 1; }
    cp -- "$tmpunit" "$D/ours-unit" || { rm -f "$tmpunit"; return 1; }
    ln -T "$tmpunit" "$U" || { rm -f "$tmpunit" "$D/ours-unit"; return 1; }
    rm -f -- "$tmpunit" || return 1
    systemctl daemon-reload || return 1
    [[ $(systemctl show -p FragmentPath --value "$S") == "$U" ]] || return 1
    systemctl start "$S" || return 1
    local i
    for i in {1..40}; do
        if systemctl is-active --quiet "$S" &&
           ip netns exec "$NS" ss -H -uln "sport = :$PORT" | grep -q 10.254.161.2 &&
           ip netns exec "$NS" timeout 4 openssl s_client -connect 10.254.161.2:"$PORT" -servername "$HOST" \
               -verify_hostname "$HOST" -CAfile /etc/ssl/certs/ca-certificates.crt -verify_return_error -brief </dev/null >"$D/tls.log" 2>&1 &&
           grep -q 'Verification: OK' "$D/tls.log"; then return 0; fi
        sleep .25
    done
    return 1
}
stop_unit() {
    if [[ -f $D/ours-unit ]]; then
        if [[ -e $U || -L $U ]]; then
            [[ ! -L $U ]] && cmp -s "$D/ours-unit" "$U" || fatal 'Başka bir birim dosyasına dokunulmadı.'
            [[ $(systemctl show -p FragmentPath --value "$S") == "$U" ]] || fatal 'Servis konumu değişti. İşlem durduruldu.'
            systemctl stop "$S"
            systemctl reset-failed "$S" 2>/dev/null || true
            rm -f -- "$U"
            systemctl daemon-reload || exit 1
        fi
        rm -f "$D/ours-unit"
    fi
    net_down
}
status() {
    printf 'ocserv 1.6.1   %s:%s\n' "$(cat "$D/hostname")" "$PORT"
    if ! systemctl is-active --quiet "$S"; then echo 'Deneme kapalı.'; return 0; fi
    systemctl show "$S" -p ActiveEnterTimestamp -p RuntimeMaxUSec -p MemoryCurrent
    ip netns exec "$NS" ss -H -lntu "sport = :$PORT"
    echo 'Oturumlar (adresler ve kimlikler gizli)'
    sandbox /usr/local/bin/occtl -s /run/oc161-ctl --json show users |
        python3 -I -c 'import json,sys
for r in json.load(sys.stdin):
    print(" ".join(str(r.get(k, "-")) for k in ("Username","State","DTLS cipher","Connected at","RX","TX")))'
    nft list chain inet "$TABLE" forward | grep 'counter packets' || true
}


case "${1:-}" in
    __inside) owned; shift; inside "$@" ;;
    __up) owned; net_up; exit ;;
    __down) owned; net_down; exit ;;
    __serve)
        owned
        exec ip netns exec "$NS" unshare --mount --propagation private --pid --fork --mount-proc \
            bash "$D/lab" __inside /usr/local/sbin/ocserv -f -d 1 -c /etc/oc161.conf -p /run/oc161.pid ;;
esac
exec 9>/run/lock/userrtm-oc161.lock
flock -n 9 || fatal 'Deneme kurulumu zaten çalışıyor.'
case "${1:-}" in
    install)
        HOST=${2:-}
        precheck
        if [[ -e $D || -L $D ]]; then
            owned
            [[ $(cat "$D/hostname") == "$HOST" ]] || fatal 'Farklı bir test mevcut.'
        else
            mkdir -m 700 "$D"
            echo userrtm-temp-161 >"$D/owner"
            echo "$HOST" > "$D/hostname"
        fi
        if [[ $SELF != "$D/lab" ]]; then install -m 700 "$SELF" "$D/lab"; fi
        build
        cert
        configure
        precheck
        printf '%s %s\n' "$WAN" "$ADDRESS" > "$D/uplink"
        trap 'stop_unit' EXIT
        start_unit || { echo 'Deneme başlamadı. Servis ve ağ temizleniyor.' >&2; exit 1; }
        trap - EXIT
        printf '\nHAZIR • ocserv 1.6.1 • 6 saat • %s:%s (TCP + UDP)\n' "$HOST" "$PORT"
        printf 'Yalnız deneme parolası. Ekran görüntüsü göndermeyin.\n'
        cat "$D/credentials"
        rm -f "$D/credentials"
        printf 'Durum: sudo %s/lab status\nKaldır: sudo %s/lab remove\n' "$D" "$D"
        ;;
    status) owned; status ;;
    remove)
        owned
        stop_unit
        mounts=$(findmnt -rn -o TARGET) || fatal 'Bağlama noktaları sorgulanamadı. Silinmedi.'
        if grep -Eq "^$D(/|$)" <<<"$mounts"; then fatal 'Deneme dizininde bağlı dosya sistemi var.'; fi
        rm -rf --one-file-system -- "$D"
        echo 'Deneme kaldırıldı.'
        ;;
    *) fatal 'install ALAN_ADI | status | remove' ;;
esac

