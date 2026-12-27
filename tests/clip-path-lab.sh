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
inside "$origin" python3 -I -u tests/clip-path.py origin "$work" &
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
    inside "$prefix-c$n" tc qdisc add dev mobile root netem delay 50ms
    inside "$prefix-r$n" tc qdisc add dev public root netem delay 50ms
    if ((n>=3)); then
        inside "$hub" tc qdisc add dev "wan$n" root netem delay 35ms
        inside "$prefix-r$n" tc qdisc add dev uplink root netem delay 35ms
    fi
done
phase='video transfer timings'
inside "$hub" python3 -I -u tests/clip-path.py probe "$work" "$prefix"
echo "Verified four synthetic paths for $CLIP_MODE"

