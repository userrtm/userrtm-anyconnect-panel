#!/usr/bin/env bash
# Run as root only on an isolated Linux test runner. All network changes are in
# five new namespaces. The "public" IPv4 fixtures never have a route to the host.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
prefix="uyt-${tmp##*.}"
de="$prefix-de"
al="$prefix-al"
web="$prefix-web"
one="$prefix-one"
two="$prefix-two"
created=()
cleanup() {
    set +e
    for ns in "${created[@]}"; do
        ip netns pids "$ns" | xargs -r kill 2>/dev/null
    done
    for ns in "${created[@]}"; do
        ip netns del "$ns"
    done
    rm -rf -- "$tmp"
}
trap cleanup EXIT
for ns in "$web" "$de" "$al" "$one" "$two"; do
    ip netns add "$ns"
    created+=("$ns")
    ip -n "$ns" link set lo up
done

# An isolated router and two WAN links. No host interfaces or DNS are used.
for ns in "$de" "$al"; do
    if [[ "$ns" == "$de" ]]; then n=1; else n=5; fi
    ip link add wan netns "$ns" type veth peer name "link$n" netns "$web"
    ip -n "$web" addr add "9.77.0.$n/30" dev "link$n"
    ip -n "$web" link set "link$n" up
    ip -n "$ns" addr add "9.77.0.$((n+1))/30" dev wan
    ip -n "$ns" link set wan up
    ip -n "$ns" route add default via "9.77.0.$n"
done
ip netns exec "$web" sysctl -qw net.ipv4.ip_forward=1
ip -n "$web" route add 10.244.231.1/32 via 9.77.0.6
for n in 9 10 11 12 13; do ip -n "$web" addr add "9.77.0.$n/32" dev lo; done
ip netns exec "$al" sysctl -qw net.ipv4.ip_forward=0
ip netns exec "$al" iptables -P FORWARD DROP
ip netns exec "$de" iptables -P FORWARD DROP
openssl req -x509 -nodes -newkey rsa:2048 -subj /CN=www.youtube.com -days 1 \
    -addext subjectAltName=DNS:www.youtube.com -keyout "$tmp/tls.key" -out "$tmp/tls.crt" 2>/dev/null
ip netns exec "$web" python3 tests/check-yt-linux.py web "$tmp" &
ip netns exec "$web" dnsmasq --keep-in-foreground --conf-file=/dev/null --pid-file= \
    --no-hosts --no-resolv --bind-interfaces --listen-address=9.77.0.11 \
    --address=/youtube.com/9.77.0.9 --address=/googlevideo.com/9.77.0.12 \
    --address=/shared.example/9.77.0.9 --address=/#/9.77.0.10 &
resolver=$!

# Simulate two already-connected vpnsN links with real point-to-point interfaces.
# Only the occtl roster is synthetic. The source must verify both kernel peers.
make_client() {
    local ns="$1" dev="$2" base="$3" client="$4" port="$5" localkey peerkey
    ip link add "eth$base" netns "$de" type veth peer name eth0 netns "$ns"
    ip -n "$de" addr add "192.0.2.$base/30" dev "eth$base"
    ip -n "$de" link set "eth$base" up
    ip -n "$ns" addr add "192.0.2.$((base+1))/30" dev eth0
    ip -n "$ns" link set eth0 up
    wg genkey > "$tmp/$dev.key"
    wg genkey > "$tmp/$dev.client"
    localkey="$(wg pubkey < "$tmp/$dev.key")"
    peerkey="$(wg pubkey < "$tmp/$dev.client")"
    ip -n "$de" link add "$dev" type wireguard
    ip -n "$ns" link add vpn type wireguard
    ip netns exec "$de" wg set "$dev" private-key "$tmp/$dev.key" listen-port "$port" \
        peer "$peerkey" allowed-ips "$client/32"
    ip netns exec "$ns" wg set vpn private-key "$tmp/$dev.client" \
        peer "$localkey" endpoint "192.0.2.$base:$port" allowed-ips 0.0.0.0/0
    ip -n "$de" addr add 10.20.30.1 peer "$client/32" dev "$dev"
    ip -n "$ns" addr add "$client/32" dev vpn
    ip -n "$de" link set "$dev" mtu 1320 up
    ip -n "$ns" link set vpn mtu 1320 up
    ip -n "$ns" route add default dev vpn
}
make_client "$one" vpns100 1 10.20.30.2 52100
make_client "$two" vpns101 5 10.20.30.3 52101
for side in de al; do
    wg genkey > "$tmp/$side.key"
    wg pubkey < "$tmp/$side.key" > "$tmp/$side.pub"
done

# Keep the existing panel NAT and Smart DNS paths active during the test.
printf '%s\n' 'device = vpns' 'mtu = 1320' 'ipv4-network = 10.20.30.0/24' \
    'dns = 9.77.0.11' 'route = default' > "$tmp/ocserv.conf"
echo '{"enabled":true,"default_upstreams":["9.77.0.11"]}' > "$tmp/dns-routing.json"
sed -e "s|/etc/ocserv/ocserv.conf|$tmp/ocserv.conf|g" \
    -e "s|/etc/ocserv-panel/dns-routing.json|$tmp/dns-routing.json|g" \
    scripts/ocserv-nat > "$tmp/nat"
ip netns exec "$de" bash "$tmp/nat" --apply
ip netns exec "$de" python3 tests/check-yt-linux.py smart "$tmp" &
smart=$!
for _ in {1..50}; do
    if [[ -f "$tmp/web.ready" ]] && ip netns exec "$de" ss -H -ltn 'sport = :5353' | grep -q 5353; then break; fi
    sleep .1
done
kill -0 "$resolver" "$smart"
test -f "$tmp/web.ready"
timeout 150 ip netns exec "$de" python3 -u tests/check-yt-linux.py source "$tmp" "$al" "$one" "$two" "$web"
ip netns exec "$de" bash "$tmp/nat" --check
test "$(ip netns exec "$al" sysctl -n net.ipv4.conf.wan.forwarding)" = 0
test "$(ip netns exec "$al" sysctl -n net.ipv4.ip_forward)" = 0
echo 'YouTube namespace routing, isolation, fallback and recovery verified.'
