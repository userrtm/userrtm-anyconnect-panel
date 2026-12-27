#!/usr/bin/env bash
# Disposable GitHub-hosted VM only. All data paths remain in private namespaces.
# The same receiver, content and access RTT are shared by all four paths.
# Test fixture adapted from tests/check-five-ocserv.sh.
set -Eeuo pipefail
set +x
export LC_ALL=C
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
umask 077
cd "$(dirname "$0")/.."
[[ $EUID == 0 && -c /dev/net/tun && $GITHUB_ACTIONS == true && $RUNNER_ENVIRONMENT == github-hosted ]]
case "$1" in
    legacy) cap=1380 ;;
    stock|mobile|mobile-recovery|sleep) cap=1360 ;;
    *) exit 2 ;;
esac
export CLIP_MODE=$1
[[ "$(command -v ocserv)" == /opt/userrtm-ocserv/*/sbin/ocserv ]]
work=$(mktemp -d)
prefix="clips-$$"
hub="$prefix-h"
namespaces=()
declare -a client secret port server
phase=setup
cleanup() {
    local rc=$? ns
    set +e
    if (( rc )); then
        echo "Isolated clip test failed during $phase" >&2
        # Strict allowlist. Do not copy client logs, cookies or keys into CI.
        grep -Eio 'authentication failed|handshake failed|connection refused|connection reset|timed out|no such file or directory|no route to host|permission denied|address already in use|unknown option|certificate verification failed|operation not permitted|invalid argument|network is unreachable|login failed|established DTLS connection' "$work"/*.log 2>/dev/null | tail -24 >&2
    fi
    for n in {1..4}; do systemctl stop "clip-fixture-$$-$n" 2>/dev/null; done
    for ns in "${namespaces[@]}"; do
        ip netns pids "$ns" | xargs -r kill -TERM 2>/dev/null
    done
    sleep .3
    for ns in "${namespaces[@]}"; do
        ip netns pids "$ns" | xargs -r kill -KILL 2>/dev/null
        ip netns del "$ns" || rc=1
    done
    rm -rf -- "$work"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
new_ns() {
    ip netns add "$1"
    namespaces+=("$1")
    ip -n "$1" link set lo up
}
inside() { ip netns exec "$@"; }
address() {
    ip -n "$1" addr add "$3" dev "$2"
    ip -n "$1" link set "$2" up
}
new_ns "$hub"
ip -n "$hub" link add userrtm-hub type wireguard
wg genkey > "$work/hub.key"
hub_pub=$(wg pubkey < "$work/hub.key")
inside "$hub" wg set userrtm-hub private-key "$work/hub.key" listen-port 51821
ip -n "$hub" link set userrtm-hub mtu 1420
address "$hub" userrtm-hub 10.78.0.1/24
address "$hub" lo 198.18.1.1/32

for n in {1..4}; do
    phase="relay $n"
    relay="$prefix-r$n"
    phone="$prefix-c$n"
    peer="10.78.0.$((n+1))"
    new_ns "$relay"
    new_ns "$phone"
    # No link to the host network, no default route and no public DNS.
    ip link add "wan$n" netns "$hub" type veth peer name uplink netns "$relay"
    address "$hub" "wan$n" "198.51.100.$((4*n+1))/30"
    address "$relay" uplink "198.51.100.$((4*n+2))/30"
    ip link add public netns "$relay" type veth peer name mobile netns "$phone"
    address "$relay" public "192.0.2.$((4*n+1))/30"
    address "$phone" mobile "192.0.2.$((4*n+2))/30"
    ip -n "$relay" link add userrtm type wireguard
    wg genkey > "$work/$n.key"
    pub=$(wg pubkey < "$work/$n.key")
    inside "$hub" wg set userrtm-hub peer "$pub" allowed-ips "$peer/32"
    inside "$relay" wg set userrtm private-key "$work/$n.key" peer "$hub_pub" \
        allowed-ips 10.78.0.1/32 endpoint "198.51.100.$((4*n+1)):51821" persistent-keepalive 25
    ip -n "$relay" link set userrtm mtu 1420
    address "$relay" userrtm "$peer/32"
    ip -n "$relay" route add 10.78.0.1/32 dev userrtm
    inside "$relay" sysctl -qw net.ipv4.ip_forward=1
    port[n]=443
    if (( n % 2 == 0 )); then port[n]=4444; fi
    # The server must advertise the port the client can reach over UDP.
    inside "$relay" python3 - "$peer" "${port[n]}" "$cap" <<'PY'
import runpy,sys
agent=runpy.run_path('scripts/tunnel-agent.py')
peer,port,cap=sys.argv[1:]
dest=port
rules=agent['hub_rules']('public',dict(address=peer,tcp_port=int(dest),udp_port=int(dest)),1420)
assert rules.count("dport 443 dnat")==2
rules=rules.replace('dport 443 dnat', 'dport '+port+' dnat')
if cap=='1380':
    rules=rules.replace('size > 1360 tcp option maxseg size set 1360',
                        'size > 1380 tcp option maxseg size set 1380')
agent['command']('nft','-f','-',text=rules)
PY
    secret[n]=$(openssl rand -hex 18)
    printf '%s\n%s\n' "${secret[n]}" "${secret[n]}" | ocpasswd -c "$work/accounts" -- "fixture$n"
done

case "$2:$3" in
    1200:mixed|1200:reuse|3000:mixed) ;;
    *) exit 2 ;;
esac
up=$2
mode=$3
phase='synthetic origin'
origin="$prefix-o"
new_ns "$origin"
ip link add backend netns "$hub" type veth peer name content netns "$origin"
address "$hub" backend 198.18.9.1/30
address "$origin" content 198.18.9.2/30
ip -n "$origin" route add 10.20.30.0/24 via 198.18.9.1
inside "$hub" sysctl -qw net.ipv4.ip_forward=1
for d in 'vpns+ backend' 'backend vpns+'; do
    read -r i o <<< "$d"
    mss=(--clamp-mss-to-pmtu)
    if [[ $cap == 1380 ]]; then mss=(--set-mss 1214); fi
    inside "$hub" iptables -t mangle -A FORWARD -i "$i" -o "$o" -p tcp --tcp-flags SYN,RST SYN -j TCPMSS "${mss[@]}"
done
# Same certificate and origin in all cases. Keys stay in this temporary directory.
openssl req -x509 -nodes -newkey rsa:2048 -subj /CN=relay.example.test \
    -addext subjectAltName=DNS:relay.example.test -days 1 -keyout "$work/key" -out "$work/cert" 2>/dev/null
pin=$(openssl x509 -in "$work/cert" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)
chmod 711 "$work"
# Different listener ports need different VPN workers and disjoint address pools.
for listen in 443 4444; do
    if [[ $listen == 443 ]]; then
        network=10.20.30.0/25
    else
        network=10.20.30.128/25
    fi
    cat > "$work/vpn-$listen.conf" <<CONF
auth = "plain[passwd=$work/accounts]"
listen-host = 10.78.0.1
tcp-port = $listen
udp-port = $listen
run-as-user = nobody
run-as-group = nogroup
socket-file = $work/sock-$listen
use-occtl = true
occtl-socket-file = $work/control-$listen
server-cert = $work/cert
server-key = $work/key
device = vpns${listen}p
max-clients = 16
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
ipv4-network = $network
route = default
CONF
    phase="isolated VPN launch $listen"
    inside "$hub" ocserv -t -c "$work/vpn-$listen.conf"
    inside "$hub" ocserv -f -d 2 -c "$work/vpn-$listen.conf" -p "$work/vpn-$listen.pid" > "$work/server-$listen.log" 2>&1 &
    server[$listen]=$!
done
inside "$origin" python3 -I -u mixedlab/traffic.py server &
sleep 1
kill -0 "${server[443]}" "${server[4444]}"
cat > "$work/connect.sh" <<'SCRIPT'
#!/bin/bash
set -eu
if [[ $reason == connect || $reason == reconnect ]]; then
    ip link set "$TUNDEV" mtu 1254 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace 198.18.9.2/32 dev "$TUNDEV"
fi
SCRIPT
chmod 700 "$work/connect.sh"
phase='four independent clients'
for n in {1..4}; do
    ip netns exec "$prefix-c$n" openconnect --protocol=anyconnect --os=apple-ios \
      --user="fixture$n" --non-inter --passwd-on-stdin --servercert="pin-sha256:$pin" \
      --interface=phonevpn --script="$work/connect.sh" --resolve="relay.example.test:192.0.2.$((4*n+1))" \
      "https://relay.example.test:${port[n]}" <<< "${secret[n]}" > "$work/client$n.log" 2>&1 &
    client[n]=$!
done
for n in {1..4}; do
    for _ in {1..300}; do
        kill -0 "${client[n]}"
        if grep -qi 'Established DTLS connection' "$work/client$n.log" && ip -n "$prefix-c$n" route get 198.18.9.2 | grep -q 'dev phonevpn'; then break; fi
        sleep .1
    done
    grep -qi 'Established DTLS connection' "$work/client$n.log"
    inside "$prefix-c$n" ping -n -q -M do -s 1226 -W 2 -c 2 -i .1 198.18.9.2 | grep '2 received'
    # Before impairments, both ports must carry real tunneled packets.
    inside "$prefix-r$n" wg show userrtm transfer | awk '{ if ($2<=0 || $3<=0) exit 1 }'
    inside "$prefix-c$n" tc qdisc add dev mobile root netem limit 150 delay 90ms rate "$up"kbit
    inside "$prefix-r$n" tc qdisc add dev public root netem limit 200 delay 90ms rate 4500kbit
    inside "$hub" tc qdisc add dev "wan$n" root netem delay 3ms
    inside "$prefix-r$n" tc qdisc add dev uplink root netem delay 3ms
done
# Only a newly-created disposable VM namespace. No host routing or shaping.
phase='fixture origin NAT and per-client queues'
inside "$hub" iptables -t nat -A POSTROUTING -o backend -s 10.20.30.0/24 -d 198.18.9.2 -j MASQUERADE
declare -a src pid
ht() { inside "$hub" tc "$@"; }
# Test a virtual queue specific to one synthetic subscriber on the VPN hub.
# Do not install a queue on backend or touch the other clients' interfaces.
declare -a vdev
test "$RUNNER_ENVIRONMENT" = github-hosted
[[ "$hub" == "clips-$$-h" ]]
[[ "$4" == 65 || "$4" == 80 ]]
ratio=$4
for n in {1..4}; do
    src[n]=$(ip -n "$prefix-c$n" -j -4 addr show dev phonevpn | python3 -c 'import json,sys,ipaddress; a=json.load(sys.stdin)[0]["addr_info"][0]["local"]; assert ipaddress.ip_address(a) in ipaddress.ip_network("10.20.30.0/24"); print(a)')
    vdev[n]=$(ip -n "$hub" -j -4 route get "${src[n]}" | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["dev"])')
    [[ ${vdev[n]} =~ ^vpns(443|4444)p[0-9]*$ ]] || { echo "unexpected lab interface"; exit 1; }
done
test "$(printf '%s\n' "${src[@]}" | sort -u | wc -l)" = 4
test "$(printf '%s\n' "${vdev[@]}" | sort -u | wc -l)" = 4
before_tree=$(ht qdisc show dev backend)
mark() {
    local dev=${vdev[$2]} mock=ifblab$2 unit="clip-fixture-$$-$2"
    if [[ $1 == -A ]]; then
        systemd-run --collect --quiet --service-type=notify --unit="$unit" \
          -p "NetworkNamespacePath=/run/netns/$hub" -p TimeoutStartSec=20s -p TimeoutStopSec=30s \
          -p KillMode=mixed -p RuntimeMaxSec=135s /usr/bin/python3 -I -B -u -c "$(cat mixedlab/queue_case.py)" \
          "$hub" "$dev" "${src[$2]}" "$2" "${client[$2]}" || {
             journalctl -u "$unit" -n 8 --no-pager -o cat | grep -E '^([A-Z][a-z]+Error|Oturum|Kural|Sistem komutu|wrong|test )' || true
             exit 1
          }
        systemctl is-active --quiet "$unit"
        ip -n "$hub" link show "$mock" >/dev/null
    else
        if [[ "$2" == 1 ]]; then
            # Fault injection only in the throw-away helper. VPN processes remain up.
            systemctl kill --kill-whom=main --signal=KILL "$unit"
            for _ in {1..80}; do
                if ! ip -n "$hub" link show "$mock" >/dev/null 2>&1; then break; fi
                sleep .15
            done
        else
            systemctl stop "$unit"
        fi
        if ip -n "$hub" link show "$mock" >/dev/null 2>&1; then exit 1; fi
        if ht qdisc show dev "$dev" | grep -Eq 'clsact|ingress'; then exit 1; fi
    fi
}
classbytes() {
    if ! ip -n "$hub" link show "ifblab$1" >/dev/null 2>&1; then echo 0; return; fi
    ht -s class show dev "ifblab$1" | awk '
        $1=="class" { match_id=($3=="1:1") }
        match_id && $1=="Sent" {print $2; found=1}
        END {if(!found) exit 1}'
}
one() {
    local lane=$1 pace=$2 mix=$3 step=$4 before after
    before=$(classbytes "$lane")
    inside "$prefix-c$lane" timeout 98s python3 -I -u mixedlab/traffic.py client "$mix" "$mode" > "$work/result-$lane"
    after=$(classbytes "$lane")
    python3 - "$work/result-$lane" "$lane" "${port[$lane]}" "$pace" "$step" "$before" "$after" "$up" "$CLIP_MODE" "$ratio" <<'PYRESULT'
import json,sys
_,f,lane,port,pace,step,before,after,rate,build,ratio=sys.argv
record=json.load(open(f))
amount=int(after)-int(before)
record.update(lane=int(lane),port=int(port),paced=int(pace),step=int(step),
              ratio=int(ratio),class_bytes=amount,rate=int(rate),build=build)
assert (amount>0) if int(pace) else (amount==0)
print('MIXED_RESULT '+json.dumps(record,sort_keys=True),flush=True)
PYRESULT
}
for step in 1 2; do
    phase="traffic step $step"
    mix=0
    if ((step==1)); then mix=1; fi
    declare -a pace
    for n in {1..4}; do
        pace[n]=0
        if ((step==1)); then
            pace[n]=1
            mark -A "$n"
        fi
    done
    for n in {1..4}; do
        one "$n" "${pace[n]}" "$mix" "$step" &
        pid[n]=$!
    done
    good=1
    for n in {1..4}; do
        wait "${pid[n]}" || good=0
    done
    [[ $good == 1 ]]
    sleep 4
    for n in {1..4}; do
        if ((pace[n])); then mark -D "$n"; fi
        kill -0 "${client[n]}"
        inside "$prefix-c$n" ping -n -q -c 1 -W 4 198.18.9.2 | grep -q '1 received'
        test "$(grep -ic 'Established DTLS connection' "$work/client$n.log")" = 1
    done
done
test "$(ht qdisc show dev backend)" = "$before_tree"
for n in {1..4}; do
    test -z "$(ht filter show dev "${vdev[n]}" ingress 2>/dev/null || true)"
    if ip -n "$hub" link show "ifblab$n" >/dev/null 2>&1; then exit 1; fi
done
echo 'MIXED_OK four sessions connected after three normal stops and one abrupt queue-helper exit'
