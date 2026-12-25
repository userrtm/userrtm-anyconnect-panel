#!/usr/bin/env bash
# Only for an ephemeral GitHub-hosted Ubuntu VM. No external ACME or real users.
set +x
set -Eeuo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] || {
    echo 'Disposable GitHub-hosted runner and root required' >&2
    exit 1
}
[[ -d /run/systemd/system && -f scripts/oc161-lab.sh && -f scripts/oc161-wg.sh ]]
domain=lab161.example.test
certdir=/etc/oc161-cert/$domain
ca=/usr/local/share/ca-certificates/ut161-fixture.crt
gateway=/etc/userrtm-tunnel/gateway.json
lab=/opt/userrtm-oc161/lab
unit=/run/systemd/system/userrtm-oc161.service
wg_lab=/run/userrtm-oc4444/lab
wg_unit=userrtm-oc4444.service
for p in "$certdir" "$ca" "$gateway" "${lab%/*}" "$unit" "${wg_lab%/*}" "/run/systemd/system/$wg_unit" \
         /run/netns/{ut161ns,ut4444in,ut4444out,labphone,labwire}; do
    [[ ! -e $p && ! -L $p ]] || { echo 'Test requires a clean runner' >&2; exit 1; }
done
if ip link show labwan161 >/dev/null 2>&1 || nft list table inet ut161lab >/dev/null 2>&1 ||
   nft list table inet ut4444lab >/dev/null 2>&1 || grep -Fq "$domain" /etc/hosts; then exit 1; fi

umask 077
tmp=$(mktemp -d)
forward=$(sysctl -n net.ipv4.ip_forward)
pids=()
fixture_rules=()
step=setup
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    if (( rc )); then echo "Smoke failed during $step. Client and installer logs kept private." >&2; fi
    if (( rc )); then
        for f in "$tmp/install" "$tmp/status" "$tmp/repeat-status" "$tmp/remove" "$tmp/simios" "$tmp/simandroid" /opt/userrtm-oc161/build.log; do
            if [[ -s $f ]]; then grep -Eiv "iphone:|android:|cookie|secret|password|token|key material|session.id|authorization|set-cookie|credential" "$f" | tail -18; fi
        done
        journalctl -u userrtm-oc161.service -n 16 --no-pager | grep -Eiv "cookie|secret|password|token|key material|session.id|authorization"
        # Only public status and diagnostic messages from the sandboxed services.
        for f in "$tmp/wg-install" "$tmp/wg-remove" "$tmp/wg-status"; do
            if [[ -s $f ]]; then
                grep -Eiv 'key|cookie|passwd|password|token|secret|session.id|authorization|credential|iphone:|android:' "$f" | tail -20
            fi
        done
        journalctl -u "$wg_unit" -n 25 --no-pager -o cat | grep -Eiv 'key|cookie|passwd|password|token|secret|session.id|authorization|credential|iphone:|android:'
        # Only known, non-sensitive failure labels from the disposable relay.
        grep -Eioh 'handshake failed|connection refused|timed out|address already in use|operation not supported|no route to host|syntax error|cannot find device|unknown option|unable to connect|authentication failed|no such file or directory|invalid argument|permission denied|certificate verification failed|no such device|network is unreachable|not permitted|connection reset|line [0-9]+|HATA|4444' \
            "$tmp"/wg-* "$tmp"/trial* 2>/dev/null | tail -12
        journalctl -u "$wg_unit" --no-pager -n 40 -o cat | grep -Eio 'failed with result|exit-code|address already in use|no such file or directory|operation not permitted|not supported|syntax error|no such device|invalid argument|permission denied|network is unreachable|cannot find device' | tail -12
    fi
    for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null; done
    if [[ -f $wg_lab ]]; then bash "$wg_lab" remove >"$tmp/cleanup-wg" 2>&1; fi
    if [[ -x $lab ]]; then "$lab" remove >"$tmp/cleanup.log" 2>&1; fi
    for pair in "${fixture_rules[@]}"; do
        iptables -w 5 -D FORWARD -i "${pair%:*}" -o "${pair#*:}" -j ACCEPT
    done
    ip netns del labphone 2>/dev/null
    ip netns del labwire 2>/dev/null
    ip link del labwan161 2>/dev/null
    sysctl -qw "net.ipv4.ip_forward=$forward"
    sed -i '/# ut161-ci-fixture$/d' /etc/hosts
    rm -f "$ca" "$gateway"
    rm -rf "$certdir" "$tmp"
    (umask 022; update-ca-certificates) >/dev/null 2>&1
    exit "$rc"
}
trap cleanup EXIT

# Public NIC, phone, and fake internet share a private L2 switch. Only the
# runner has a route to the four echo targets. The phone has no default route.
ip netns add labphone
ip netns add labwire
ip link add labwan161 type veth peer name fromhost netns labwire
ip link add phonewan type veth peer name fromphone netns labwire
ip link set phonewan netns labphone
ip -n labwire link add sw type bridge
for iface in fromhost fromphone; do
    ip -n labwire link set "$iface" master sw
    ip -n labwire link set "$iface" up
done
ip -n labwire link set sw up
ip -n labwire link set lo up
ip -n labwire addr add 192.0.2.3/24 dev sw
ip -n labphone link set lo up
ip -n labphone link set phonewan up
ip -n labphone addr add 192.0.2.2/24 dev phonewan
ip link set labwan161 up
ip addr add 192.0.2.1/24 dev labwan161
for ip4 in 198.51.100.{5..8}; do
    ip -n labwire addr add "$ip4/32" dev lo
    ip route add "$ip4/32" via 192.0.2.3 dev labwan161
    if ip -n labphone route get "$ip4" >/dev/null 2>&1; then exit 1; fi
done
sysctl -qw net.ipv4.ip_forward=1
# Hosted runners with Docker can have a second, default-deny FORWARD chain
# after the lab's own nftables chain. Restrict its exception to these veths.
if command -v iptables >/dev/null && iptables -w 5 -S FORWARD | grep -Fx -- '-P FORWARD DROP'; then
    for pair in labwan161:{ut161host,ut44hin,ut44hout} {ut161host,ut44hin,ut44hout}:labwan161; do
        iptables -w 5 -I FORWARD 1 -i "${pair%:*}" -o "${pair#*:}" -j ACCEPT
        fixture_rules+=("$pair")
    done
fi
printf '\n192.0.2.1 %s # ut161-ci-fixture\n' "$domain" >> /etc/hosts
install -d -m 700 "${gateway%/*}" "$certdir"
echo '{}' >"$gateway"

step=certificates
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=Disposable UT161 test CA' \
    -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -keyout "$tmp/ca.key" -out "$ca" 2>/dev/null
chmod 644 "$ca"
(umask 022; update-ca-certificates) >/dev/null
openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$domain" \
    -keyout "$certdir/privkey.pem" -out "$tmp/server.csr" 2>/dev/null
chmod 600 "$certdir/privkey.pem"
printf 'subjectAltName=DNS:%s\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n' "$domain" >"$tmp/ext"
openssl x509 -req -in "$tmp/server.csr" -CA "$ca" -CAkey "$tmp/ca.key" -set_serial 161 \
    -extfile "$tmp/ext" -days 1 -out "$certdir/fullchain.pem"
openssl verify -verify_hostname "$domain" "$certdir/fullchain.pem"
if openssl verify -verify_hostname other.example.test "$certdir/fullchain.pem" >/dev/null 2>&1; then exit 1; fi

step=legacy-listeners
python3 -u - "$tmp/ready" <<'PY' &
import selectors, socket, sys
from pathlib import Path
poll = selectors.DefaultSelector()
for port, kind in [(80, socket.SOCK_STREAM), (443, socket.SOCK_STREAM), (443, socket.SOCK_DGRAM)]:
    s = socket.socket(socket.AF_INET, kind)
    s.bind(('192.0.2.1', port))
    if kind == socket.SOCK_STREAM:
        s.listen(10)
    poll.register(s, selectors.EVENT_READ)
Path(sys.argv[1]).touch()
while True:
    for event, _ in poll.select():
        s = event.fileobj
        if s.type == socket.SOCK_STREAM:
            conn, peer = s.accept()
            with conn:
                conn.sendall(b'fixture')
        else:
            data, peer = s.recvfrom(1024)
            s.sendto(data, peer)
PY
pids+=("$!")
for _ in {1..50}; do [[ -e $tmp/ready ]] && break; sleep .1; done
[[ -e $tmp/ready ]]
check_legacy() {
    ip netns exec labphone python3 - <<'PY'
import socket
for port in (80, 443):
    with socket.create_connection(('192.0.2.1', port), 3) as s:
        assert s.recv(7, socket.MSG_WAITALL) == b'fixture'
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    s.settimeout(3)
    s.connect(('192.0.2.1',443))
    s.send(b'original')
    assert s.recv(1024) == b'original'
PY
}
check_legacy
port_conflict() {
    python3 - "$domain" "$1" "$2" <<'PY'
import socket, subprocess, sys
for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(('192.0.2.1',int(sys.argv[2])))
        if kind == socket.SOCK_STREAM:
            s.listen(1)
        p = subprocess.run(['bash',sys.argv[3],'install',sys.argv[1]],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        assert p.returncode and sys.argv[2].encode() in p.stdout+p.stderr
PY
}
step=port-conflict
port_conflict 4443 scripts/oc161-lab.sh
check_legacy
if [[ ${SCENARIO:-fresh} == resume ]]; then
    step=simulate-incomplete-bootstrap
    # Model a failed initial apt update before the VPN or ACME ever starts.
    # Only the disposable lab's copy of /etc/ssl is affected.
    python3 - "$tmp/interrupted" <<'PY'
import pathlib,sys
src=pathlib.Path('scripts/oc161-lab.sh').read_text()
anchor='    if ! sandbox /usr/bin/nice'
assert src.count(anchor) == 1
pathlib.Path(sys.argv[1]).write_text(src[:src.index(anchor)] + '''
    chmod 0700 "$R/etc/ssl"
    if chroot --userspec=_apt "$R" /bin/sh -c 'test -r /etc/ssl/certs/ca-certificates.crt'; then exit 90; fi
    sandbox /usr/bin/apt-get -o Acquire::Retries=0 -o APT::Update::Error-Mode=any update >"$D/build.log" 2>&1 || true
    exit 91
}
''' + src[src.index('precheck() {'):])
PY
    rc=0
    bash "$tmp/interrupted" install "$domain" </dev/null >"$tmp/install" 2>&1 || rc=$?
    [[ $rc == 91 && -f ${lab%/*}/unpacked && ! -e ${lab%/*}/built && ! -e $unit ]]
    grep -Ei 'No system certificates available|Certificate verification failed' "${lab%/*}/build.log" | head -1 || true
    grep -Eiq 'No system certificates available|Certificate verification failed' "${lab%/*}/build.log"
    inode=$(stat -c '%d:%i' "${lab%/*}/os/source.tar.xz")
    check_legacy
fi
step=install
bash scripts/oc161-lab.sh install "$domain" </dev/null >"$tmp/install" 2>&1
grep -q 'APT sertifika paketi doğrulandı' "$tmp/install"
if [[ ${SCENARIO:-fresh} == resume ]]; then
    grep -q 'indirme atlandı' "$tmp/install"
    [[ -n $inode && $(stat -c %a "${lab%/*}") == 700 ]]
    echo 'APT HTTPS recovered using the existing extracted system and verified ocserv source.'
fi
[[ -x $lab && -e $unit && -e /run/netns/ut161ns ]]
"$lab" status >"$tmp/status" 2>&1
systemctl is-active --quiet userrtm-oc161.service
nft list table inet ut161lab >/dev/null
check_legacy
echo 'Existing HTTP, HTTPS and UDP listeners survived installation.'
step=protection
for what in ns table; do
    tag="${lab%/*}/ours-$what"
    cp "$tag" "$tmp/marker"
    echo owner_000000000000000000000000 >"$tag"
    if "$lab" __down >"$tmp/refused" 2>&1; then exit 1; fi
    cp "$tmp/marker" "$tag"
    nft list table inet ut161lab >/dev/null
    ip netns exec ut161ns ss -H -ltn "sport = :4443" | grep -q 10.254.161.2
done
echo 'Cleanup correctly refused mismatched network and firewall identities.'
check_tls() {
    ip netns exec labphone python3 - "$domain" "$1" <<'PY'
import socket, ssl, sys
ctx = ssl.create_default_context()
with socket.create_connection(('192.0.2.1',int(sys.argv[2])), 5) as conn:
    try:
        ctx.wrap_socket(conn, server_hostname='wrong.example.test')
    except ssl.SSLCertVerificationError as err:
        assert err.verify_code == 62
    else:
        raise SystemExit('Incorrect TLS name accepted')
with socket.create_connection(('192.0.2.1',int(sys.argv[2])), 5) as conn:
    with ctx.wrap_socket(conn, server_hostname=sys.argv[1]) as tls:
        assert tls.version()
PY
}
step=TLS-hostname
check_tls 4443

cat >"$tmp/up" <<'UP'
#!/usr/bin/env bash
set -eu
case "$reason" in connect|reconnect)
    case "$TUNDEV" in
        simios) target=198.51.100.5;;
        simandroid) target=198.51.100.6;;
        trialios) target=198.51.100.7;;
        trialandroid) target=198.51.100.8;;
        *) exit 1;;
    esac
    ip link set "$TUNDEV" mtu 1250 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace "$target/32" dev "$TUNDEV"
esac
UP
chmod 700 "$tmp/up"
connect_pair() {
    local port=$1 prefix=$2 user os tun secret pid
    for user in iphone android; do
        step="OpenConnect-$port-$user"
        if [[ $user == iphone ]]; then os=apple-ios; tun=${prefix}ios; else os=android; tun=${prefix}android; fi
        secret=$(awk -v key="$user:" '$1==key && NF==2 {print $2}' "$tmp/install")
        [[ -n $secret && $secret != *$'\n'* ]]
        ip netns exec labphone openconnect --protocol=anyconnect --os="$os" --user="$user" \
            --non-inter --passwd-on-stdin --cafile="$ca" --interface="$tun" --script="$tmp/up" \
            --resolve="$domain:192.0.2.1" "https://$domain:$port" <<<"$secret" >"$tmp/$tun" 2>&1 &
        pid=$!
        unset secret
        pids+=("$pid")
        for _ in {1..160}; do
            kill -0 "$pid"
            grep -qi 'Established DTLS connection' "$tmp/$tun" && break
            sleep .15
        done
        grep -qi 'Established DTLS connection' "$tmp/$tun"
    done
}

check_payload() {
    local prefix=$1 ip4
    ip -n labphone route get "$2" | grep -qw "${prefix}ios"
    ip -n labphone route get "$3" | grep -qw "${prefix}android"
    for ip4 in "$2" "$3"; do
        ip netns exec labphone ping -n -W 2 -i .2 -c 4 -s 1150 -M do "$ip4"
    done
    check_legacy
}
connect_pair 4443 sim
step=repeat-install
pid_before=$(systemctl show -p MainPID --value userrtm-oc161.service)
if bash scripts/oc161-lab.sh install "$domain" </dev/null >"$tmp/repeat" 2>&1; then exit 1; fi
[[ $pid_before != 0 && $(systemctl show -p MainPID --value userrtm-oc161.service) == "$pid_before" ]]
"$lab" status >"$tmp/repeat-status" 2>&1
grep -q '^iphone connected ' "$tmp/repeat-status"
grep -q '^android connected ' "$tmp/repeat-status"
step=traffic
check_payload sim 198.51.100.5 198.51.100.6
echo 'The two direct Linux OpenConnect clients passed DTLS and routed payload checks.'

assert_wg_absent() {
    [[ ! -e /run/netns/ut4444in && ! -e /run/netns/ut4444out ]]
    [[ ! -e /sys/class/net/ut44hin && ! -e /sys/class/net/ut44hout ]]
    if nft list table inet ut4444lab >/dev/null 2>&1 || systemctl is-active --quiet "$wg_unit"; then exit 1; fi
}
wg_bytes() {
    ip netns exec "$1" wg show "$2" transfer | awk 'NF==3 {rx+=$2; tx+=$3} END{if(NR!=1)exit 1; print rx,tx}'
}

step=wg-refusals
if bash scripts/oc161-wg.sh install wrong.example.test </dev/null >"$tmp/wrong-host" 2>&1; then exit 1; fi
assert_wg_absent
port_conflict 4444 scripts/oc161-wg.sh
assert_wg_absent
step=wg-install
bash scripts/oc161-wg.sh install "$domain" </dev/null >"$tmp/wg-install" 2>&1
systemctl is-active --quiet "$wg_unit"
nft list table inet ut4444lab >/dev/null
check_tls 4444
check_payload sim 198.51.100.5 198.51.100.6

step=wg-repeat
wg_pid=$(systemctl show -p MainPID --value "$wg_unit")
bash scripts/oc161-wg.sh install "$domain" </dev/null >"$tmp/wg-repeat" 2>&1 || true
[[ $wg_pid != 0 && $(systemctl show -p MainPID --value "$wg_unit") == "$wg_pid" ]]
[[ $(systemctl show -p MainPID --value userrtm-oc161.service) == "$pid_before" ]]
connect_pair 4444 trial
step=wg-status
bash "$wg_lab" status >"$tmp/wg-status" 2>&1
grep -Eq '^iphone connected .*DTLS' "$tmp/wg-status"
grep -Eq '^android connected .*DTLS' "$tmp/wg-status"

step=wg-handshake
for pair in ut4444in:wg44in ut4444out:wg44out; do
    ip netns exec "${pair%:*}" wg show "${pair#*:}" latest-handshakes | awk 'NF==2 && $2>0 {ok=1} END{exit !ok}'
done
read -r rx1 tx1 < <(wg_bytes ut4444in wg44in)
read -r rx2 tx2 < <(wg_bytes ut4444out wg44out)
step=wg-traffic
check_payload trial 198.51.100.7 198.51.100.8
read -r rx3 tx3 < <(wg_bytes ut4444in wg44in)
read -r rx4 tx4 < <(wg_bytes ut4444out wg44out)
# Two clients, four echo pairs each. Require more than handshake/keepalive noise.
(( rx3-rx1 >= 8000 && tx3-tx1 >= 8000 && rx4-rx2 >= 8000 && tx4-tx2 >= 8000 ))
for pid in "${pids[@]}"; do kill -0 "$pid"; done
echo 'Both WireGuard peers exchanged the DTLS payload, with two clients on 4444 and two on 4443.'

step=wg-remove
# Keep the fixture listener and the two direct clients (the first three PIDs).
for pid in "${pids[@]:3}"; do kill -TERM "$pid"; done
for pid in "${pids[@]:3}"; do wait "$pid" || true; done
pids=("${pids[@]:0:3}")
bash "$wg_lab" remove >"$tmp/wg-remove" 2>&1
assert_wg_absent
[[ $(systemctl show -p MainPID --value userrtm-oc161.service) == "$pid_before" ]]
check_tls 4443
check_payload sim 198.51.100.5 198.51.100.6
echo 'Removing 4444 left the original two direct clients and TCP 80, TCP/UDP 443 working.'

step=remove
"$lab" remove >"$tmp/remove" 2>&1
[[ ! -e ${lab%/*} && ! -e $unit && ! -e /run/netns/ut161ns ]]
if nft list table inet ut161lab >/dev/null 2>&1 || systemctl is-active --quiet userrtm-oc161.service; then exit 1; fi
check_legacy
echo 'Disposable VPN removed. TCP 80, TCP 443 and UDP 443 still reachable.'
