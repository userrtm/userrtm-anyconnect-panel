#!/usr/bin/env bash
# Called inside the disposable hub namespace, after relay TCP/UDP 443 validation.
set -Eeuo pipefail
tmp_dir="${1:?test directory required}"
test -d "$tmp_dir"
[[ "$(ip netns identify)" == userrtm-test-hub ]] || { echo "Disposable namespace required" >&2; exit 1; }
server=
client=
active=()
load_ns=userrtm-test-capacity
created_load_ns=0
cleanup_vpn() {
    local rc=$?
    if [[ -n "$client" ]]; then kill "$client" 2>/dev/null || true; fi
    for pid in "${active[@]}"; do kill "$pid" 2>/dev/null || true; done
    for pid in "${active[@]}"; do wait "$pid" || true; done
    if [[ -n "$server" ]]; then kill "$server" 2>/dev/null || true; wait "$server" || true; fi
    if (( created_load_ns )); then
        iptables -t nat -D POSTROUTING -o hub-wan -s 203.0.113.10/32 -j MASQUERADE || true
        ip route del local 198.18.54.0/24 dev lo || true
        ip netns del "$load_ns" || true
    fi
    # Report counters only. No raw server/debug text, addresses, client
    # identities, certificates, session identifiers or credentials go to CI.
    if [[ -f "$tmp_dir/server.log" ]]; then
        python3 - "$tmp_dir" "$rc" <<'STATUS' || true
from pathlib import Path
import collections, sys

base = Path(sys.argv[1])
markers = {
    'new DTLS session from': 'initial',
    'DTLS timer fired': 'retry_timer',
    'Discarding DTLS packet': 'auth_pending',
    'received UDP connection too soon': 'arrival_limit',
    'passed UDP socket from': 'forwarded',
    'error passing UDP socket': 'forward_error',
    'bind UDP to': 'bind_error',
    'setting up DTLS': 'setup',
    'DTLS handshake completed': 'handshake',
    'error in DTLS handshake': 'handshake_error',
    'Established DTLS connection': 'established',
    'DTLS handshake failed': 'timeout_or_error',
    'CSTP connected': 'cstp',
    'error in DTLS receive': 'receive_error',
    'could not set TLS': 'init_error',
    'no DTLS ciphersuite': 'negotiation_error',
    'connection too soon': 'too_soon',
    'disabled for this client': 'disabled',
    'disabling UDP': 'disabled_after_login',
    'rehandshake': 'rehandshake',
    'reconnect': 'reconnect',
    'DTLS handshake timed out': 'client_timeout',
    'Initiating DTLS': 'client_start',
    'Attempt new DTLS connection': 'client_retry',
    'DTLS connection failed': 'connection_error',
    'client disconnected': 'client_gone',
}
for group, files in [('daemon', [base / 'server.log']), ('clients', sorted(base.glob('client*.log')))]:
    counts = collections.Counter()
    for path in files:
        with path.open(errors='replace') as stream:
            for line in stream:
                for word, counter in markers.items():
                    if word in line:
                        counts[counter] += 1
    print('Transport statistics', group, dict(counts))
STATUS
    fi
    return "$rc"
}
trap cleanup_vpn EXIT
password="$(openssl rand -hex 18)"
printf '%s\n%s\n' "$password" "$password" | ocpasswd -c "$tmp_dir/ocpasswd" -- fixture
printf '%s\n%s\n' "$password" "$password" | ocpasswd -c "$tmp_dir/ocpasswd" -- capacityfixture
for index in {1..100}; do
    printf '%s\n%s\n' "$password" "$password" | ocpasswd -c "$tmp_dir/ocpasswd" -- "load$index"
done
cat >> "$tmp_dir/session.conf" <<CONF
auth = "plain[passwd=$tmp_dir/ocpasswd]"
listen-host = 10.78.0.1
tcp-port = 443
udp-port = 443
run-as-user = nobody
run-as-group = nogroup
socket-file = $tmp_dir/ocserv-socket
use-occtl = true
occtl-socket-file = $tmp_dir/control
server-cert = $tmp_dir/fullchain.pem
server-key = $tmp_dir/privkey.pem
device = vpns
max-clients = 16
max-same-clients = 1
config-per-user = $tmp_dir/limits/
ipv4-network = 10.20.30.0/24
mtu = 1320
route = default
dns = 10.20.30.1
CONF
python3 - "$tmp_dir/session.conf" <<'PY'
from pathlib import Path
import runpy, sys
config = Path(sys.argv[1])
set_limit = runpy.run_path('helper/ocserv-panel-helper')['set_connection_limit']
set_limit.__globals__['USER_CONFIG_DIR'] = config.parent / 'limits'
set_limit('fixture', 10)
set_limit('capacityfixture', 7)
config.write_text(runpy.run_path('helper/panel-traffic')['recovery_config'](config.read_text()))
PY
# The unprivileged worker has to reach sec-mod's Unix socket through mktemp's 0700 directory.
chmod 600 "$tmp_dir"/{ocpasswd,privkey.pem}
chmod 711 "$tmp_dir"
ocserv -t -c "$tmp_dir/session.conf"
install -m 600 /dev/null "$tmp_dir/server.log"
ocserv -f -d 7 -c "$tmp_dir/session.conf" -p "$tmp_dir/session.pid" > "$tmp_dir/server.log" 2>&1 &
server=$!
for _ in {1..50}; do ss -H -ltn 'sport = :443' | grep -q . && break; sleep .1; done
kill -0 "$server"
for _ in {1..50}; do compgen -G "$tmp_dir/ocserv-socket*" >/dev/null && break; sleep .1; done
ss -H -ltn 'sport = :443' | grep -q '10.78.0.1:443'
pin="$(openssl x509 -in "$tmp_dir/fullchain.pem" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)"
start_vpn_client() {
    local interface="$1" log="$2" account="${3:-fixture}"
    openconnect --protocol=anyconnect --user="$account" --non-inter --passwd-on-stdin \
        --servercert="pin-sha256:$pin" --script=/bin/true --interface="$interface" \
        --resolve=relay.example.test:192.0.2.2 https://relay.example.test \
        <<< "$password" > "$log" 2>&1 &
    client=$!
}
wait_for_dtls() {
    local interface="$1" log="$2"
    local -a ns=()
    if [[ -n "${3:-}" ]]; then ns=(-n "$3"); fi
    # A transient handshake failure in the isolated lab can put the same
    # process to sleep until its next DTLS attempt. Require actual DTLS.
    for _ in {1..375}; do
        if ! kill -0 "$client" 2>/dev/null; then break; fi
        if grep -qi 'Established DTLS connection' "$log" && ip "${ns[@]}" link show "$interface" >/dev/null 2>&1; then
            return 0
        fi
        sleep .2
    done
    # Report the failing client, not the last log in alphabetical order.
    echo "DTLS readiness failed for $interface, ${#active[@]} clients already started." >&2
    grep -Eio 'CSTP connected|Established DTLS connection|DTLS handshake failed|DTLS setup failed|authentication failed|login failed|connection timed out|connection refused|too many clients|address already in use|connection reset|no address available|no free IP|resource temporarily unavailable|cannot assign requested address|failed to bind|handshake was interrupted|DTLS connection failed|failed to connect|cannot open tun' "$log" 2>/dev/null | tail -10 >&2 || true
    if [[ -n "${3:-}" && "$interface" =~ ^load[0-9]+$ ]]; then
        local port ns
        # The capacity fixture assigns one fixed UDP port per test process.
        # Read only per-port counters from this machine's private namespaces.
        port=$((21000 + ${interface#load}))
        grep -Eio 'Attempt new DTLS connection|DTLS handshake timed out|DTLS handshake failed|DTLS setup failed|DTLS connection failed|Initiating DTLS|UDP send failed|UDP receive failed|Failed to bind|Established DTLS connection' "$log" | tail -15 || :
        python3 - "$tmp_dir/control" "$interface" <<'EVIDENCE' || :
import json, os, runpy, subprocess, sys
control, name = sys.argv[1:]
raw = subprocess.check_output(['occtl', '-s', control, '--json', 'show', 'users'], timeout=5)
rows = [r for r in json.loads(raw) if r.get('Username') == name and r.get('State') == 'connected']
print("Worker still connected:", len(rows), "using DTLS:", sum(bool(runpy.run_path('helper/panel-traffic')['dtls_session'](r)) for r in rows))
# Only allow-listed events for this synthetic connection, never raw lines.
markers = ['new UDP socket failed', 'error passing UDP', 'DTLS handshake completed',
           'DTLS timer fired', 'setting up DTLS', 'passed UDP socket', 'error in DTLS',
           'could not set TLS', 'received UDP connection too soon', 'DPD received',
           'DTLS session', 'DTLS data', 'fatal alert', 'disabling UDP', 'CSTP state']
keep = []
with open(os.path.join(os.path.dirname(control), 'server.log'), errors='replace') as f:
    for line in f:
        if name + '/' in line or name + ']' in line or '[' + name + ' ' in line:
            keep += [m for m in markers if m in line]
print('Worker stages', keep[-25:])
EVIDENCE
        for ns in "$load_ns" userrtm-test-hub; do
            ip netns exec "$ns" nstat -asz 2>/dev/null | awk -v ns="$ns" '/^Udp(NoPorts|InErrors|RcvbufErrors|SndbufErrors|InCsumErrors)/{print ns,$1,$2}' || :
            ip netns exec "$ns" ss -uanH |
              awk -v ns="$ns" -v p="$port" '$0 ~ (":" p "([[:space:]]|$)") {print "UDP socket", ns, $1, "recvq",$2, "sendq",$3}' || :
            ip netns exec "$ns" iptables -w -t mangle -nvxL |
              awk -v ns="$ns" -v p="$port" '/^Chain /{direction=$2} $0 ~ ("[sd]pt:" p "([^0-9]|$)") {print "UDP trace", ns, direction, $1, "packets", $2, "bytes"}' || :
        done
    fi
    return 1
}

# The test doesn't install client routes or change the runner's DNS.
for attempt in 1 2; do
    start_vpn_client fixturetun "$tmp_dir/client-fixture-$attempt.log"
    wait_for_dtls fixturetun "$tmp_dir/client-fixture-$attempt.log"
    if (( attempt == 1 )); then python3 tests/check-gateway-reload.py "$tmp_dir" "$server" "$client" <<< "$password"; fi
    kill -TERM "$client"
    wait "$client" || true
    client=
    echo "OpenConnect via gateway, DTLS connection $attempt verified."
done

if [[ -n "${USERRTM_SOAK_SECONDS:-}" ]]; then source tests/check-soak.sh; fi

# One account, ten active sessions through the same gateway and one excess login.
for index in {1..10}; do
    start_vpn_client "sim$index" "$tmp_dir/client-$index.log"
    wait_for_dtls "sim$index" "$tmp_dir/client-$index.log"
    active+=("$client")
    client=
done
start_vpn_client sim11 "$tmp_dir/client-11.log"
for _ in {1..50}; do
    if ! kill -0 "$client" 2>/dev/null; then break; fi
    sleep .2
done
if kill -0 "$client" 2>/dev/null || wait "$client"; then
    echo "Excess session was not rejected by ocserv." >&2
    exit 1
fi
client=
if grep -qi 'Established DTLS connection' "$tmp_dir/client-11.log"; then exit 1; fi
for index in {1..10}; do
    kill -0 "${active[index-1]}"
    ip link show "sim$index" >/dev/null
done
echo "10 concurrent OpenConnect DTLS sessions stayed connected, 11th refused."
# The same login must work again when the last account slot becomes free.
kill -TERM "${active[9]}"
wait "${active[9]}" || true
unset 'active[9]'
sleep .5
start_vpn_client sim11 "$tmp_dir/client-retry.log"
wait_for_dtls sim11 "$tmp_dir/client-retry.log"
echo "The refused client successfully connected after releasing a slot."

# Verify the running daemon accepted the new limit, not just the file on disk.
active+=("$client")
client=
for index in {1..7}; do
    start_vpn_client "cap$index" "$tmp_dir/client-cap-$index.log" capacityfixture
    wait_for_dtls "cap$index" "$tmp_dir/client-cap-$index.log"
    active+=("$client")
    client=
done
kill -0 "$server"
[[ "${#active[@]}" == 17 ]]
for pid in "${active[@]}"; do kill -0 "$pid"; done
for interface in sim{1..9} sim11 cap{1..7}; do ip link show "$interface" >/dev/null; done
echo "17 concurrent OpenConnect DTLS sessions across two accounts exceeded the old global limit of 16."

# Keep the same live daemon after its 16 -> 100 reload. Release the previous
# test accounts, then connect a hundred distinct one-device accounts.
for pid in "${active[@]}"; do kill -TERM "$pid"; done
for pid in "${active[@]}"; do wait "$pid" || true; done
active=()
ip netns add "$load_ns"
created_load_ns=1
ip link add load-in type veth peer name load-out netns "$load_ns"
ip addr add 203.0.113.9/30 dev load-in
ip link set load-in up
ip -n "$load_ns" link set lo up
ip -n "$load_ns" addr add 203.0.113.10/30 dev load-out
ip -n "$load_ns" link set load-out up
ip -n "$load_ns" route add 192.0.2.2/32 via 203.0.113.9
sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -A POSTROUTING -o hub-wan -s 203.0.113.10/32 -j MASQUERADE
ip route add local 198.18.54.0/24 dev lo

# Give each tunnel its own echo destination, reachable only via that TUN.
cat > "$tmp_dir/load.sh" <<'SCRIPT'
#!/bin/bash
set -eu
if [[ "$reason" == connect || "$reason" == reconnect ]]; then
    ip link set dev "$TUNDEV" mtu 1320 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace "198.18.54.${TUNDEV#load}/32" dev "$TUNDEV"
fi
SCRIPT
chmod 700 "$tmp_dir/load.sh"
# This network namespace sends all 100 clients through the same two NAT
# steps as the earlier login tests. Use distinct UDP ports outside the
# ephemeral range so the load stage cannot reuse earlier test tuples.
# Non-terminating accounting only. Never change packet routing or filtering.
# Both namespaces are disposable fixtures created and checked above.
for ns in "$load_ns" userrtm-test-hub; do
    ip netns exec "$ns" python3 - "$ns" <<'COUNTERS'
import subprocess, sys
incoming, outgoing = ('INPUT', 'OUTPUT') if sys.argv[1] == 'userrtm-test-hub' else ('OUTPUT', 'INPUT')
rules = ['*mangle']
for port in range(21001, 21101):
    rules.extend([f'-A {incoming} -p udp --sport {port} --dport 443',
                  f'-A {outgoing} -p udp --sport 443 --dport {port}'])
subprocess.run(['iptables-restore', '-n'], input='\n'.join(rules + ['COMMIT', '']), text=True, check=True)
COUNTERS
done
for index in {1..100}; do
    log="$tmp_dir/client-load-$index.log"
    install -m 600 /dev/null "$log"
    ip netns exec "$load_ns" openconnect -v --protocol=anyconnect --user="load$index" \
        --non-inter --passwd-on-stdin --servercert="pin-sha256:$pin" \
        --script="$tmp_dir/load.sh" --interface="load$index" --dtls-local-port="$((21000 + index))" \
        --resolve=relay.example.test:192.0.2.2 https://relay.example.test \
        <<< "$password" > "$log" 2>&1 &
    client=$!
    wait_for_dtls "load$index" "$log" "$load_ns"
    active+=("$client")
    client=
    if (( index % 25 == 0 )); then echo "Established $index capacity test sessions."; fi
done
python3 tests/check-capacity.py
kill -0 "$server"
for pid in "${active[@]}"; do kill -0 "$pid"; done
