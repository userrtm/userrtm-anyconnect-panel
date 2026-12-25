#!/usr/bin/env bash
# Temporary 4444 -> isolated WireGuard -> isolated ocserv 1.6.1.
# Reuses the existing 4443 lab's read-only binaries, test certificate and users.
# No production WireGuard configuration, API, credentials, DNS edits or APT operations.
set +x
set -Eeuo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset CDPATH BASH_ENV ENV
umask 077
D=/run/userrtm-oc4444
BASE=/opt/userrtm-oc161
R=$BASE/os
NS1=ut4444in
NS2=ut4444out
H1=ut44hin
H2=ut44hout
TABLE=ut4444lab
S=userrtm-oc4444.service
U=/run/systemd/system/$S
SELF=$(readlink -f "$0")
cd /
fatal() { printf 'HATA • %s\n' "$*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fatal 'sudo kullanın.'
owned() {
    [[ -d $D && ! -L $D && $(stat -c '%u:%a' "$D") == 0:700 &&
       -f $D/owner && $(cat "$D/owner") == ut4444-v1 &&
       -f $D/lab && ! -L $D/lab && $(stat -c '%u:%a' "$D/lab") == 0:700 ]] || fatal '4444 test kaydı doğrulanamadı.'
}
check_base() {
    local cmd path
    for cmd in unshare nft ip wg ss openssl python3 systemctl flock stat mount chroot findmnt timeout; do
        command -v "$cmd" >/dev/null || fatal "$cmd bulunamadı. Sunucu paketleri değiştirilmedi."
    done
    [[ -f /etc/userrtm-tunnel/gateway.json && ! -e /opt/ocserv-panel/VERSION && ! -e /etc/ocserv-node/node.json ]] ||
        fatal 'Yalnız giriş VPS’i desteklenir. Panel ve çıkış sunucusunda çalışmaz.'
    [[ -d /run/systemd/system && -c /dev/net/tun && $(cat /proc/sys/net/ipv4/ip_forward) == 1 ]] || fatal 'systemd, TUN ve etkin IPv4 yönlendirmesi gerekli.'
    [[ -d $BASE && ! -L $BASE && $(stat -c '%u:%a' "$BASE") == 0:700 && -f $BASE/owner &&
       $(cat "$BASE/owner") == userrtm-temp-161 && -f $BASE/built && -d $R && ! -L $R ]] ||
        fatal 'Önceki 1.6.1 deneme ortamı bulunamadı.'
    [[ "$HOST" =~ ^[a-z0-9][a-z0-9.-]{1,248}[.][a-z]{2,63}$ && "$HOST" != *..* &&
       "$HOST" == "$(cat "$BASE/hostname")" ]] || fatal 'Alan adı kurulu 1.6.1 denemesiyle eşleşmiyor.'
    for path in dev run tmp proc etc; do
        [[ -d $R/$path && ! -L $R/$path ]] || fatal 'Deneme dizini doğrulanamadı.'
    done
    for path in test-key.pem test-chain.pem oc161.passwd; do
        [[ -s $R/etc/$path && ! -L $R/etc/$path && $(stat -c '%u' "$R/etc/$path") == 0 ]] || fatal 'Deneme sertifikası veya hesap dosyası eksik.'
    done
    [[ -x $R/usr/local/sbin/ocserv && -x $R/usr/local/bin/occtl ]] || fatal 'ocserv bulunamadı.'
    [[ $(stat -c '%a' "$R/etc/test-key.pem") == 600 || $(stat -c '%a' "$R/etc/test-key.pem") == 400 ]] ||
        fatal 'Deneme anahtarının dosya izinlerini kontrol edin.'
    awk -F: '$1=="iphone"{a++} $1=="android"{b++} END{exit !(NR==2 && a==1 && b==1)}' "$R/etc/oc161.passwd" ||
        fatal 'Yalnız iphone ve android deneme hesapları kullanılabilir.'
    openssl x509 -in "$R/etc/test-chain.pem" -noout -checkend 22200 >/dev/null ||
        fatal 'Deneme sertifikasının geçerlilik süresi yetersiz.'
    openssl verify -purpose sslserver -verify_hostname "$HOST" -CAfile /etc/ssl/certs/ca-certificates.crt \
        -untrusted "$R/etc/test-chain.pem" "$R/etc/test-chain.pem" >/dev/null ||
        fatal 'Deneme sertifikası doğrulanamadı.'
}
network_free() {
    local n rules
    [[ $WAN =~ ^[a-zA-Z0-9_.-]{1,15}$ && $ADDRESS =~ ^[0-9.]+$ ]] || fatal 'Giriş ağı doğrulanamadı.'
    [[ $(ss -H -lntu 'sport = :4444') == '' ]] || fatal '4444 portu kullanımda.'
    for n in "$NS1" "$NS2"; do
        [[ ! -e /run/netns/$n && ! -L /run/netns/$n ]] || fatal 'Ağ adı kullanımda.'
    done
    for n in "$H1" "$H2"; do
        if ip link show dev "$n" >/dev/null 2>&1; then fatal 'Arayüz adı kullanımda.'; fi
    done
    rules=$(nft list ruleset)
    if grep -Eq '(^table inet ut4444lab |(^|[^0-9])4444([^0-9]|$).*(dnat|redirect|tproxy))' <<<"$rules"; then
        fatal '4444 kuralı veya test tablosu kullanımda.'
    fi
    python3 -I - "$WAN" "$ADDRESS" "$HOST" <<'PY'
import ipaddress as ip, json, socket, subprocess, sys
wan, addr, host = sys.argv[1:]
def query(*args):
    return json.loads(subprocess.check_output(['ip','-4','-j',*args]))
def fail(reason): sys.exit('HATA • '+reason)
if not ip.IPv4Address(addr) or not any(a.get('local')==addr and a.get('scope')=='global'
    for row in query('addr','show','dev',wan) for a in row.get('addr_info',[])):
    fail('Deneme IP adresi artık giriş VPS’ine bağlı değil.')
if {a[4][0] for a in socket.getaddrinfo(host,4444,0,socket.SOCK_STREAM)} != {addr}:
    fail('DNS bu girişin tek IPv4 adresini göstermiyor.')
nets=[ip.ip_network('10.254.%d.0/%d'%(n,28 if n==167 else 30)) for n in range(163,168)]
for row in query('route','show','table','all'):
    if row.get('dst','default')=='default': continue
    r=ip.ip_network(row['dst'],strict=False)
    if any(r.overlaps(n) for n in nets): fail('Ağ çakışması var. Yönlendirme değiştirilmedi.')
PY
}
ns_id() {
    cat /proc/sys/kernel/random/boot_id
    stat -Lc '%d:%i' "/run/netns/$1"
}
create_ns() {
    ip netns add "$1"
    ns_id "$1" > "$D/ours-$1"
}
check_ns() {
    [[ -s $D/ours-$1 && $(ns_id "$1") == "$(cat "$D/ours-$1")" ]] ||
        fatal 'Ağ kimliği değişmiş. Eşleşmeyen kaynaklara dokunulmadı.'
}
net_down() {
    local n marker tables
    if [[ -s $D/ours-table ]]; then
        tables=$(nft list tables)
        if grep -Fxq "table inet $TABLE" <<<"$tables"; then
            marker=$(cat "$D/ours-table")
            [[ $marker =~ ^owner_[0-9a-f]{24}$ ]] || fatal '4444 kural kimliği geçersiz.'
            printf 'delete chain inet %s %s\ndelete table inet %s\n' "$TABLE" "$marker" "$TABLE" | nft -f -
        fi
        rm -f -- "$D/ours-table"
    fi
    for n in "$NS1" "$NS2"; do
        if [[ -f $D/ours-$n ]]; then
            if [[ -e /run/netns/$n ]]; then
                check_ns "$n"
                ip netns del "$n"
            fi
            rm -f -- "$D/ours-$n"
        fi
    done
}
net_up() {
    local marker WAN ADDRESS ns h n i port_state pub1 pub2
    marker=owner_$(openssl rand -hex 12)
    read -r WAN ADDRESS < "$D/uplink"
    [[ $WAN =~ ^[a-zA-Z0-9_.-]{1,15}$ && $ADDRESS =~ ^[0-9.]+$ ]] ||
        fatal 'Deneme giriş bilgisi geçersiz.'
    [[ $(readlink /proc/self/ns/net) == "$(readlink /proc/1/ns/net)" ]] ||
        fatal 'Ana ağ alanı eşleşmiyor.'
    port_state=$(ss -H -lntu 'sport = :4444')
    [[ -z $port_state ]] || fatal '4444 portu dolu.'
    create_ns "$NS1"
    create_ns "$NS2"

    # Create both ends in a namespace we own. Deleting it also removes its
    # host veth and routes, even if a later setup step fails.
    for i in 163 164; do
        if [[ $i == 163 ]]; then ns=$NS1; h=$H1; n=front44; else ns=$NS2; h=$H2; n=exit44; fi
        ip -n "$ns" link set lo up
        ip -n "$ns" link add "$n" type veth peer name "$h"
        ip -n "$ns" link set "$h" netns 1
        ip addr add "10.254.$i.1/30" dev "$h"
        ip link set "$h" up
        ip -n "$ns" addr add "10.254.$i.2/30" dev "$n"
        ip -n "$ns" link set "$n" up
        ip -n "$ns" route add default via "10.254.$i.1" dev "$n"
    done
    ip route add 10.254.167.0/28 via 10.254.164.2 dev "$H2"

    # Private point-to-point underlay. No WireGuard socket on a host NIC.
    ip -n "$NS1" link add wire44a type veth peer name wire44b netns "$NS2"
    ip -n "$NS1" addr add 10.254.165.1/30 dev wire44a
    ip -n "$NS2" addr add 10.254.165.2/30 dev wire44b
    ip -n "$NS1" link set wire44a up
    ip -n "$NS2" link set wire44b up
    ip -n "$NS1" link add wg44in type wireguard
    ip -n "$NS2" link add wg44out type wireguard
    wg genkey | ip netns exec "$NS1" wg set wg44in private-key /dev/stdin listen-port 51144
    wg genkey | ip netns exec "$NS2" wg set wg44out private-key /dev/stdin listen-port 51144
    pub1=$(ip netns exec "$NS1" wg show wg44in public-key)
    pub2=$(ip netns exec "$NS2" wg show wg44out public-key)
    ip netns exec "$NS1" wg set wg44in peer "$pub2" allowed-ips 10.254.166.2/32 endpoint 10.254.165.2:51144
    ip netns exec "$NS2" wg set wg44out peer "$pub1" allowed-ips 10.254.166.1/32 endpoint 10.254.165.1:51144
    ip -n "$NS1" addr add 10.254.166.1/30 dev wg44in
    ip -n "$NS2" addr add 10.254.166.2/30 dev wg44out
    ip -n "$NS1" link set wg44in mtu 1420 up
    ip -n "$NS2" link set wg44out mtu 1420 up

    ip netns exec "$NS1" nft -f - <<'RULES'
table inet ingress44 {
  chain input {
    type filter hook input priority -10; policy drop;
    iifname "lo" accept
    iifname "wire44a" ip saddr 10.254.165.2 ip daddr 10.254.165.1 udp dport 51144 accept
    iifname "wg44in" ip saddr 10.254.166.2 ct state established,related accept
  }
  chain inbound {
    type nat hook prerouting priority dstnat; policy accept;
    iifname "front44" ip daddr 10.254.163.2 tcp dport 4444 dnat ip to 10.254.166.2:4444
    iifname "front44" ip daddr 10.254.163.2 udp dport 4444 dnat ip to 10.254.166.2:4444
  }
  chain forward {
    type filter hook forward priority -10; policy drop;
    iifname "front44" oifname "wg44in" tcp dport 4444 tcp flags & (syn | rst) == syn tcp option maxseg size > 1380 tcp option maxseg size set 1380
    iifname "wg44in" oifname "front44" tcp sport 4444 tcp flags & (syn | rst) == syn tcp option maxseg size > 1380 tcp option maxseg size set 1380
    iifname "front44" oifname "wg44in" ip daddr 10.254.166.2 ct status dnat tcp dport 4444 counter accept
    iifname "front44" oifname "wg44in" ip daddr 10.254.166.2 ct status dnat udp dport 4444 counter accept
    iifname "wg44in" oifname "front44" ip saddr 10.254.166.2 ct state established,related accept
  }
  chain outbound {
    type nat hook postrouting priority srcnat; policy accept;
    iifname "front44" oifname "wg44in" ip daddr 10.254.166.2 ct status dnat snat ip to 10.254.166.1
  }
}
RULES
    ip netns exec "$NS2" nft -f - <<'RULES'
table inet session44 {
  chain input {
    type filter hook input priority -10; policy drop;
    iifname "lo" accept
    iifname "wire44b" ip saddr 10.254.165.1 ip daddr 10.254.165.2 udp dport 51144 accept
    iifname "wg44out" ip saddr 10.254.166.1 ip daddr 10.254.166.2 tcp dport 4444 accept
    iifname "wg44out" ip saddr 10.254.166.1 ip daddr 10.254.166.2 udp dport 4444 accept
  }
  chain forward {
    type filter hook forward priority -10; policy drop;
    iifname "t44*" oifname "exit44" ip saddr 10.254.167.0/28 tcp flags & (syn | rst) == syn tcp option maxseg size > 1214 tcp option maxseg size set 1214
    iifname "exit44" oifname "t44*" tcp flags & (syn | rst) == syn tcp option maxseg size > 1214 tcp option maxseg size set 1214
    iifname "t44*" oifname "exit44" ip saddr 10.254.167.0/28 accept
    iifname "exit44" oifname "t44*" ip daddr 10.254.167.0/28 ct state established,related accept
  }
}
RULES
    # The only host-side NAT redirects use the lab's own public address and port.
    printf '%s\n' "$marker" > "$D/ours-table"
    nft -f - <<RULES
create table inet $TABLE
table inet $TABLE {
  chain $marker { }
  chain inbound {
    type nat hook prerouting priority dstnat; policy accept;
    iifname "$WAN" ip daddr $ADDRESS tcp dport 4444 counter dnat ip to 10.254.163.2:4444
    iifname "$WAN" ip daddr $ADDRESS udp dport 4444 counter dnat ip to 10.254.163.2:4444
  }
  chain local {
    type filter hook input priority -15; policy accept;
    iifname { "$H1", "$H2" } drop
  }
  chain forward {
    type filter hook forward priority -15; policy accept;
    iifname "$WAN" oifname "$H1" ip daddr 10.254.163.2 ct status dnat tcp dport 4444 counter accept
    iifname "$WAN" oifname "$H1" ip daddr 10.254.163.2 ct status dnat udp dport 4444 counter accept
    iifname "$H1" oifname "$WAN" ip saddr 10.254.163.2 ct state established,related accept
    iifname "$H2" ip daddr { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3 } drop
    iifname "$H2" oifname "$WAN" ip saddr 10.254.167.0/28 counter accept
    iifname "$WAN" oifname "$H2" ip daddr 10.254.167.0/28 ct state established,related accept
    iifname { "$H1", "$H2" } drop
    oifname { "$H1", "$H2" } drop
  }
  chain outbound {
    type nat hook postrouting priority srcnat; policy accept;
    oifname "$WAN" ip saddr 10.254.167.0/28 counter masquerade
  }
}
RULES
    ip netns exec "$NS1" sysctl -qw net.ipv4.ip_forward=1
    ip netns exec "$NS2" sysctl -qw net.ipv4.ip_forward=1
}
# Private mount and PID namespaces. A read-only second view of the existing
# distribution prevents writes to the original service's files/sockets.
inside() {
    local m=$D/os dev
    [[ $$ -eq 1 && $(readlink /proc/self/ns/mnt) != "$(cat "$D/host-mnt")" ]] || fatal 'Özel işlem ve bağlama alanı gerekli.'
    mount --bind "$R" "$m"
    mount -o remount,bind,ro "$m"
    mount --bind "$D/state" "$m/run"
    mount -t proc -o nosuid,nodev,noexec proc "$m/proc"
    mount -t tmpfs -o mode=1777,nosuid,nodev,size=8m tmpfs "$m/tmp"
    mount -t tmpfs -o mode=755,nosuid,size=8m tmpfs "$m/dev"
    mkdir -p "$m/dev/net"
    for dev in null zero random urandom tty net/tun; do
        touch "$m/dev/$dev"
        mount --bind "/dev/$dev" "$m/dev/$dev"
    done
    ln -s /proc/self/fd "$m/dev/fd"
    umask 077
    exec env -i HOME=/root PATH="$PATH" LANG=C.UTF-8 LC_ALL=C.UTF-8 chroot "$m" "$@"
}
sandbox() {
    unshare --mount --propagation private --pid --fork --mount-proc bash "$D/lab" __inside "$@"
}
in_lab() {
    check_ns "$NS2"
    ip netns exec "$NS2" unshare --mount --propagation private --pid --fork --mount-proc \
        bash "$D/lab" __inside "$@"
}
configure() {
    mkdir -m 755 "$D/state" "$D/os"
    readlink /proc/self/ns/mnt >"$D/host-mnt"
    printf '%s %s\n' "$WAN" "$ADDRESS" > "$D/uplink"
    printf '%s\n' "$HOST" > "$D/hostname"
    cat > "$D/state/oc4444.conf" <<'CONF'
auth = "plain[passwd=/etc/oc161.passwd]"
listen-host = 10.254.166.2
tcp-port = 4444
udp-port = 4444
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/oc4444-socket
use-occtl = true
occtl-socket-file = /run/oc4444-ctl
server-cert = /etc/test-chain.pem
server-key = /etc/test-key.pem
device = t44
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
ipv4-network = 10.254.167.0/28
dns = 1.1.1.1
dns = 1.0.0.1
route = default
tunnel-all-dns = true
CONF
    sandbox /usr/local/sbin/ocserv --version 2>&1 | grep -F 'OpenConnect VPN Server 1.6.1'
    sandbox /usr/local/sbin/ocserv -t -c /run/oc4444.conf
    cat > "$D/unit" <<UNIT
[Unit]
Description=Local WireGuard pair for ocserv 1.6.1 on 4444 only (6h)
After=network.target
[Service]
Type=simple
ExecStartPre=/bin/bash $D/lab __up
ExecStart=/bin/bash $D/lab __serve
ExecStopPost=/bin/bash $D/lab __down
Restart=no
RuntimeMaxSec=6h
TimeoutStartSec=45s
TimeoutStopSec=15s
KillMode=control-group
TasksMax=80
MemoryMax=384M
CPUQuota=80%
LimitCORE=0
UMask=0077
UNIT
    chmod 644 "$D/unit"
    ln -T "$D/unit" "$U"
    systemctl daemon-reload
    verify_unit
    systemctl start "$S"
}
verify_unit() {
    [[ ! -L $U && -f $D/unit && $U -ef $D/unit && $(systemctl show -p FragmentPath --value "$S") == "$U" ]] ||
        fatal 'Servis kimliği doğrulanamadı. Mevcut servislere dokunulmadı.'
}
probe() {
    local i
    for i in {1..30}; do
        if systemctl is-active --quiet "$S" &&
           ip netns exec "$NS2" ss -H -uln 'sport = :4444' | grep -q '10.254.166.2:4444' &&
           ip netns exec "$NS1" timeout 3 openssl s_client -connect 10.254.166.2:4444 -servername "$HOST" \
             -verify_hostname "$HOST" -CAfile /etc/ssl/certs/ca-certificates.crt -verify_return_error -brief \
             </dev/null >"$D/tls.log" 2>&1 && grep -q 'Verification: OK' "$D/tls.log" &&
           ip netns exec "$NS1" wg show wg44in latest-handshakes | awk '$2>0 {yes=1} END{exit !yes}' &&
           in_lab /usr/local/bin/occtl -n -s /run/oc4444-ctl show status >/dev/null; then return 0; fi
        sleep .25
    done
    return 1
}
status() {
    local host
    host=$(cat "$D/hostname")
    printf 'WireGuard • ocserv 1.6.1 • %s:4444 (TCP + UDP)\n' "$host"
    if ! systemctl is-active --quiet "$S"; then echo '4444 testi kapalı.'; return 0; fi
    verify_unit
    check_ns "$NS1"
    check_ns "$NS2"
    systemctl show "$S" -p ActiveEnterTimestamp -p RuntimeMaxUSec
    ip netns exec "$NS1" wg show wg44in latest-handshakes |
        awk '$2>0 {print "WG handshake OK (" systime()-$2 " s)"}'
    ip netns exec "$NS1" wg show wg44in transfer |
        awk '{print "WG RX:", $2, "TX:", $3, "bytes"}'
    ip netns exec "$NS1" nft list chain inet ingress44 forward |
        awk '/dport 4444 counter packets/{for(i=1;i<=NF;i++) if($i=="packets") print $(i-4),$(i+1),"packets",$(i+3),"bytes"}'
    in_lab /usr/local/bin/occtl -n -s /run/oc4444-ctl --json show users |
        python3 -I -c 'import json,sys,re
for r in json.load(sys.stdin):
    user=r.get("Username")
    if user not in ("iphone","android"): continue
    cipher=str(r.get("DTLS cipher") or "-")
    if not re.fullmatch(r"[a-zA-Z0-9._() -]{1,140}",cipher): cipher="-"
    print(user, "connected" if r.get("State")=="connected" else "pending",cipher)'
}
cleanup() {
    local mounts
    owned
    if [[ -f $D/unit && -e $U && $U -ef $D/unit ]]; then
        verify_unit
        systemctl stop "$S"
        systemctl reset-failed "$S" 2>/dev/null || true
        rm -f -- "$U"
        systemctl daemon-reload
    elif [[ -e $U || -L $U ]]; then
        fatal 'Servis dosyası değişmiş. Hiçbir servis silinmedi.'
    fi
    net_down
    mounts=$(findmnt -rn -o TARGET) || fatal 'Bağlama noktaları okunamadı.'
    if grep -Eq "^$D(/|$)" <<<"$mounts"; then fatal 'Deneme bağlama noktası kullanımda.'; fi
    rm -rf --one-file-system -- "$D"
}
rollback() {
    trap - EXIT
    echo '4444 kurulamadı. Yalnız bu denemenin kaynakları temizleniyor.' >&2
    cleanup
}
case "${1:-}" in
    __inside) owned; shift; inside "$@" ;;
    __up) owned; net_up; exit ;;
    __down) owned; net_down; exit ;;
    __serve)
        owned
        check_ns "$NS2"
        exec ip netns exec "$NS2" unshare --mount --propagation private --pid --fork --mount-proc \
             bash "$D/lab" __inside /usr/local/sbin/ocserv -f -d 1 -c /run/oc4444.conf -p /run/oc4444.pid ;;
esac
exec 8>/run/lock/userrtm-oc4444.lock
flock -n 8 || fatal '4444 işlemi zaten çalışıyor.'
case "${1:-}" in
    install)
        HOST=${2:-}
        [[ ! -e $D && ! -L $D && ! -e $U && ! -L $U ]] ||
            fatal '4444 testi mevcut. Önce sudo bash /run/userrtm-oc4444/lab status'
        if systemctl cat "$S" >/dev/null 2>&1; then fatal 'Servis adı kullanımda.'; fi
        [[ ! -e /etc/systemd/system/$S.d && ! -e /run/systemd/system/$S.d ]] || fatal 'Servis eki çakışıyor.'
        exec 9>/run/lock/userrtm-oc161.lock
        flock -n 9 || fatal 'Diğer testin işlemi devam ediyor.'
        check_base
        read -r WAN ADDRESS < "$BASE/uplink"
        network_free
        mkdir -m 700 "$D"
        echo ut4444-v1 > "$D/owner"
        install -m 700 "$SELF" "$D/lab"
        trap rollback EXIT
        configure
        probe || fatal 'WireGuard, TLS veya UDP ön kontrolü başarısız.'
        status
        trap - EXIT
        echo 'HAZIR • 4444 • Aynı VPS içinde WireGuard + ocserv 1.6.1 • 6 saat'
        echo 'Mevcut 4443 test hesaplarını kullanın. Parolaları paylaşmayın.'
        ;;
    status) owned; status ;;
    remove) cleanup; echo 'Yalnız 4444 testi kaldırıldı.' ;;
    *) fatal 'install ALAN_ADI | status | remove' ;;
esac
