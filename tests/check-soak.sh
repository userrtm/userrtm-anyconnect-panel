#!/usr/bin/env bash
# Sourced only by check-openconnect.sh in the disposable hub namespace.
# Route one isolated client's payload only through the tunnel. A working listener
# or a surviving openconnect process alone is not proof of traffic flow.
set -Eeuo pipefail
[[ "$(ip netns identify)" == userrtm-test-hub ]]
seconds=${USERRTM_SOAK_SECONDS:?duration in seconds}
[[ "$seconds" =~ ^[0-9]+$ ]] && (( seconds >= 10 && seconds <= 3600 )) || exit 1
mobile=userrtm-test-client
ip netns add "$mobile"
cleanup_isolated_client() {
    local rc=$?
    if [[ -n "${echo_pid:-}" ]]; then kill "$echo_pid" 2>/dev/null || true; fi
    ip netns del "$mobile" || true
    (exit "$rc") || cleanup_vpn
    if (( rc == 0 )); then cleanup_vpn; fi
}
trap cleanup_isolated_client EXIT
mobile_run() { ip netns exec "$mobile" "$@"; }
ip link add lab-in type veth peer name lab-out netns "$mobile"
ip addr add 203.0.113.1/30 dev lab-in
ip link set lab-in up
mobile_run ip link set lo up
mobile_run ip addr add 203.0.113.2/30 dev lab-out
mobile_run ip link set lab-out up
mobile_run ip route add 192.0.2.2/32 via 203.0.113.1
sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -A POSTROUTING -o hub-wan -s 203.0.113.2/32 -j MASQUERADE
ip addr add 198.18.1.1/32 dev lo
cat > "$tmp_dir/connect.sh" <<'SCRIPT'
#!/bin/bash
set -eu
if [[ "$reason" == connect || "$reason" == reconnect ]]; then
    ip link set dev "$TUNDEV" mtu 1320 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace 198.18.1.1/32 dev "$TUNDEV"
fi
SCRIPT
chmod 700 "$tmp_dir/connect.sh"
python3 -u - <<'PY' &
import socket, threading
def echo(c):
    with c:
        while data := c.recv(16384):
            c.sendall(data)
with socket.socket() as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('198.18.1.1', 9300))
    s.listen()
    while True:
        c, addr = s.accept()
        if addr[0].startswith('10.20.30.'):
            threading.Thread(target=echo, args=(c,), daemon=True).start()
        else:
            c.close()
PY
echo_pid=$!
connect_mobile() {
    ip netns exec "$mobile" openconnect --protocol=anyconnect --user=fixture --non-inter --passwd-on-stdin \
        --servercert="pin-sha256:$pin" --script="$tmp_dir/connect.sh" --interface=soaktun \
        --resolve=relay.example.test:192.0.2.2 https://relay.example.test \
        <<< "$password" > "$tmp_dir/client-long.log" 2>&1 &
    client=$!
    for _ in {1..100}; do
        kill -0 "$client"
        if grep -qi 'Established DTLS connection' "$tmp_dir/client-long.log"; then break; fi
        sleep .2
    done
    grep -qi 'Established DTLS connection' "$tmp_dir/client-long.log"
    mobile_run ip route get 198.18.1.1 | grep -q 'dev soaktun'
    mobile_run ping -n -W 2 -c 2 198.18.1.1
}
# ICMP can recover before application traffic. Require a complete TCP
# exchange on the same route after each disruption as well.
verify_recovered_data() {
    mobile_run ip route get 198.18.1.1 | grep -q 'dev soaktun'
    mobile_run python3 -u - <<'PROBE'
import os, socket
payload = os.urandom(16384)
with socket.create_connection(('198.18.1.1', 9300), timeout=6) as stream:
    stream.sendall(payload)
    with stream.makefile('rb') as reply:
        if reply.read(len(payload)) != payload:
            raise SystemExit('Incomplete VPN echo after recovery')
print('Verified 16384 bytes each way after recovery')
PROBE
}
connect_mobile
echo "Checking traffic on a single VPN session for $seconds seconds"
mobile_run python3 -u - "$seconds" <<'PY'
import os, socket, sys, time
duration = int(sys.argv[1])
start = time.monotonic()
count = total = 0
# A high aggregate rate can hide short stalls. Track each application round
# trip separately from the pacing interval, including the slowest exchange.
round_trips = []
with socket.create_connection(('198.18.1.1',9300), timeout=4) as s:
    while time.monotonic()-start < duration:
        data = os.urandom(16384)
        began = time.monotonic()
        s.sendall(data)
        buf = bytearray()
        while len(buf) < len(data):
            chunk = s.recv(len(data)-len(buf))
            assert chunk, "Early EOF from VPN"
            buf.extend(chunk)
        assert buf == data, "Wrong data inside VPN"
        round_trips.append((time.monotonic() - began) * 1000)
        count += 1
        total += len(data)
        if count % 300 == 0:
            print(f"Echo OK after {time.monotonic()-start:.1f}s, {count} round trips")
        time.sleep(0.20)
assert count >= duration * 3, 'Unexpected stalls'
ordered = sorted(round_trips)
slow = sum(ms >= 1000 for ms in ordered)
print(f"Application echo 16 KiB, median {ordered[count//2]:.2f} ms, "
      f"p95 {ordered[(95*count-1)//100]:.2f} ms, max {ordered[-1]:.2f} ms, "
      f"exchanges taking at least a second: {slow}")
print(f"Verified continuous TCP payload via OpenConnect over WG: {count} round trips, {total} bytes each way in {time.monotonic()-start:.1f}s")
PY
kill -0 "$client"
# Drop encrypted transport and prove this is the only path to the echo server.
ip netns exec userrtm-test-relay ip link set userrtm down
if mobile_run ping -n -W 1 -c 2 198.18.1.1; then echo "Traffic bypassed tunnel" >&2; exit 1; fi
sleep 5
ip netns exec userrtm-test-relay ip link set userrtm up
ip netns exec userrtm-test-relay ip route replace 10.78.0.1/32 dev userrtm
mobile_run ping -n -w 25 -c 1 198.18.1.1
kill -0 "$client"
verify_recovered_data
echo "The same VPN client recovered traffic after transport interruption."
# Cold start the VPN daemon with identical accounts and certificate.
kill -TERM "$server"
wait "$server" || true
server=
kill -TERM "$client" 2>/dev/null || true
wait "$client" || true
client=
ocserv -f -d 2 -c "$tmp_dir/session.conf" -p "$tmp_dir/session.pid" >> "$tmp_dir/server.log" 2>&1 &
server=$!
for _ in {1..50}; do ss -H -ltn 'sport = :443' | grep -q . && break; sleep .1; done
kill -0 "$server"
connect_mobile
verify_recovered_data
echo "VPN server restart, new login and payload verified."
kill -TERM "$client"
wait "$client" || true
client=
if [[ -n "${LAB_VERSION:-}" ]]; then source tests/ocserv-mobile-lab.sh; fi
kill "$echo_pid"
wait "$echo_pid" || true
ip netns del "$mobile"
trap cleanup_vpn EXIT
