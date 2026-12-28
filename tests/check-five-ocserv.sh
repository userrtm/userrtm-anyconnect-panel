#!/usr/bin/env bash
# Disposable Linux runner only. Five isolated client / relay pairs and one hub.
# OpenConnect's OS labels exercise server policy, not physical phones.
set +x
set -Eeuo pipefail
export LC_ALL=C
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
umask 077
cd "$(dirname "$0")/.."
[[ $EUID == 0 && -c /dev/net/tun && -f scripts/tunnel-agent.py ]]
export LAB_VERSION="${LAB_VERSION:-1.6.1}"
export LAB_ONECONNECT="${LAB_ONECONNECT:-0}"
export LAB_SLEEP="${LAB_SLEEP:-0}"
export LAB_MOBILE="${LAB_MOBILE:-0}"
export LAB_LONG_IDLE="${LAB_LONG_IDLE:-0}"
[[ $LAB_VERSION == 1.6.1 || $LAB_VERSION == 1.3.0 ]]
[[ $LAB_ONECONNECT == 0 || ( $LAB_ONECONNECT == 1 && $LAB_VERSION == 1.6.1 ) ]]
[[ $LAB_SLEEP == 0 || ( $LAB_SLEEP == 1 && $LAB_ONECONNECT == 1 ) ]]
[[ $LAB_MOBILE == 0 || ( $LAB_MOBILE == 1 && $LAB_SLEEP == 1 ) ]]
[[ ${LAB_RECOVERY:-0} == 0 || ( ${LAB_RECOVERY:-0} == 1 && $LAB_MOBILE == 1 ) ]]
[[ ${LAB_ADAPTIVE:-0} == 0 || ( ${LAB_ADAPTIVE:-0} == 1 && ${LAB_RECOVERY:-0} == 1 ) ]]
[[ $LAB_LONG_IDLE == 0 || ( $LAB_LONG_IDLE == 1 && $LAB_SLEEP == 1 ) ]]
version=$(ocserv --version 2>&1 || true)
[[ $(awk '/^(OpenConnect VPN Server|ocserv) / {print $NF; exit}' <<< "$version") == "$LAB_VERSION" ]]
echo "Testing ocserv $LAB_VERSION (OneConnect=$LAB_ONECONNECT, #808=$LAB_SLEEP, mobile=$LAB_MOBILE, prolonged idle=$LAB_LONG_IDLE) through five synthetic relays"
work=$(mktemp -d)
prefix="five-$$"
hub="$prefix-h"
namespaces=()
declare -a client secret pin clavister cisco
phase=setup
cleanup() {
    local rc=$? ns
    set +e
    if (( rc )); then
        echo "Five-ingress test failed during $phase" >&2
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

for n in {1..5}; do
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
    inside "$relay" python3 - "$peer" <<'PY'
import runpy, sys
agent = runpy.run_path('scripts/tunnel-agent.py')
rules = agent['hub_rules']('public', {'address': sys.argv[1], 'tcp_port': 443, 'udp_port': 443}, 1420)
agent['command']('nft', '-f', '-', text=rules)
PY
    secret[n]=$(openssl rand -hex 18)
    clavister[n]=$(openssl rand -hex 18)
    cisco[n]=$(openssl rand -hex 18)
    printf '%s\n%s\n' "${secret[n]}" "${secret[n]}" | ocpasswd -c "$work/accounts" -- "fixture$n"
    printf '%s\n%s\n' "${clavister[n]}" "${clavister[n]}" | ocpasswd -c "$work/accounts" -- "clavister$n"
    printf '%s\n%s\n' "${cisco[n]}" "${cisco[n]}" | ocpasswd -c "$work/accounts" -- "cisco$n"
done

phase='vhost migration and config validation'
inside "$hub" python3 - "$work" <<'PY'
import os, runpy, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
hub = runpy.run_path('scripts/tunnel-hub.py')
render = hub['vhost_config']
render.__globals__.update(LE=root, FIREWALL_LOCK=root / 'firewall.lock')
hub['reconcile_firewall'](443, 443, [f'10.78.0.{i}' for i in range(2, 7)])
recovery = runpy.run_path('helper/panel-traffic')['recovery_config']
domains = {f'relay{n}.example.test' for n in range(1, 6)}
# Exercise the exact per-account format generated by the installed panel.
# ocserv can accept the main config and only read these files at login.
set_limit = runpy.run_path('helper/ocserv-panel-helper')['set_connection_limit']
set_limit.__globals__['USER_CONFIG_DIR'] = root / 'limits'
for i in range(1, 6):
    for account in ('fixture', 'clavister', 'cisco'):
        set_limit(f'{account}{i}', 1)
for host in sorted(domains | {'hub.example.test'}):
    directory = hub['lineage'](host)
    directory.mkdir()
    subprocess.run(['openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048',
                    '-subj', f'/CN={host}', '-addext', f'subjectAltName=DNS:{host}', '-days', '1',
                    '-keyout', directory / 'privkey.pem', '-out', directory / 'fullchain.pem'],
                   check=True, stderr=subprocess.DEVNULL)
    (root / host).symlink_to(directory)
config = recovery(f'''auth = "plain[passwd={root}/accounts]"
listen-host = 10.78.0.1
tcp-port = 443
udp-port = 443
run-as-user = nobody
run-as-group = nogroup
socket-file = {root}/ocserv-socket
use-occtl = true
occtl-socket-file = {root}/control
server-cert = {root}/hub.example.test/fullchain.pem
server-key = {root}/hub.example.test/privkey.pem
device = vpns
max-clients = 16
max-same-clients = 1
config-per-user = {root}/limits/
ipv4-network = 10.20.30.0/24
mtu = 1320
route = default
''')
legacy = render(config, domains, copy_legacy_udp=True)
compat = hub['legacy_vhost_udp']()
assert compat == (os.environ['LAB_VERSION'] == '1.3.0')
assert legacy.count('udp-port = 443') == 6
previous = root / 'legacy.conf'
previous.write_text(legacy)
check = runpy.run_path('update_panel.py')['check_ocserv']
check.__globals__['CONFIG'] = previous
report = check('ocserv')
print('Panel preflight:', report)
assert report['version'] == os.environ['LAB_VERSION'] and report['vhosts'] == 5
assert report['udp_copies_removed'] == (0 if compat else 5) and previous.read_text() == legacy
current = render(legacy, domains, copy_legacy_udp=compat)
assert current.count('udp-port = 443') == (6 if compat else 1) and current.count('[vhost:') == 5
assert current.count(f'config-per-user = {root}/limits/') == 6
assert current == render(current, domains, copy_legacy_udp=compat) == recovery(current)
(root / 'vpn.conf').write_text(current)
PY
chmod 711 "$work"
inside "$hub" ocserv -t -c "$work/vpn.conf"
ip netns exec "$hub" ocserv -f -d 2 -c "$work/vpn.conf" -p "$work/vpn.pid" > "$work/server.log" 2>&1 &
server=$!
for n in {1..5}; do
    domain="relay$n.example.test"
    cert="$work/$domain/fullchain.pem"
    pin[n]=$(openssl x509 -in "$cert" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)
done

mobile_probes() {
    local n domain cert probe
    local -a probes=()
    for n in {1..5}; do
        phase="SNI and mobile HTTPS login form $n"
        domain="relay$n.example.test"
        cert="$work/$domain/fullchain.pem"
        printf '%s\n' "${clavister[n]}" "${cisco[n]}" | \
            ip netns exec "$prefix-c$n" python3 -I -u tests/mobile_login66.py "$n" "$cert" &
        probe=$!
        if [[ $LAB_SLEEP == 1 ]]; then
            # Overlap the idle checks across all five private networks.
            probes[n]=$probe
            sleep .5
        else
            wait "$probe"
        fi
    done
    for n in "${!probes[@]}"; do
        phase="mobile CSTP idle and DPD relay$n"
        wait "${probes[n]}"
    done
}
# Fail fast on data path errors before waiting for a long silent window.
# Lab accounts are independent. Verify the same build before and after.
LAB_LONG_IDLE=0 mobile_probes
kill -0 "$server"
[[ "$(readlink -f "/proc/$server/exe")" == "$(readlink -f "$(command -v ocserv)")" ]]
cat > "$work/connect.sh" <<'SCRIPT'
#!/bin/bash
set -eu
if [[ "$reason" == connect || "$reason" == reconnect ]]; then
    ip link set "$TUNDEV" mtu 1320 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace 198.18.1.1/32 dev "$TUNDEV"
fi
SCRIPT
chmod 700 "$work/connect.sh"

# Keep each client in its own namespace. A second login uses a different TUN
# so device-name collisions cannot masquerade as an account-limit rejection.
launch() {
    local id=$1 dev=$2 password=$3 log=$4
    local host="relay$id.example.test"
    local -a options=()
    # In one TLS case the server must enforce the policy on a DTLS-capable client.
    if [[ $channel == tcp && ( $policy != apple-ios || $id != 3 ) ]]; then
        options+=(--no-dtls)
    fi
    ip netns exec "$prefix-c$id" openconnect --protocol=anyconnect --os="$policy" "${options[@]}" \
        --user="fixture$id" --non-inter --passwd-on-stdin --servercert="pin-sha256:${pin[id]}" \
        --interface="$dev" --script="$work/connect.sh" --resolve="$host:192.0.2.$((4*id+1))" \
        "https://$host" <<< "$password" > "$log" 2>&1 &
    pid=$!
}
reject() {
    local log="$work/$1.log"
    launch 5 excess "$2" "$log"
    for _ in {1..120}; do
        if ! kill -0 "$pid" 2>/dev/null; then break; fi
        sleep .1
    done
    if kill -0 "$pid" 2>/dev/null || wait "$pid" || grep -qi 'Established DTLS connection' "$log"; then
        echo "Unexpected acceptance or stalled rejection: $1" >&2
        exit 1
    fi
    grep -Eiq 'login failed|authentication failed|failed to obtain webvpn cookie|HTTP/[0-9.]+ (401|403|503)|server rejected|failed to connect to HTTPS host|session limit|too many' "$log"
    echo "relay5: $1 rejected"
}
dtls_count() { grep -ic 'Established DTLS connection' "$1" || true; }
wait_client() {
    local id=$1 count=$2
    local log="$work/$policy-$channel-$id.log"
    # Allow one native DTLS retry, without restarting the client.
    for _ in {1..750}; do
        kill -0 "${client[id]}"
        if ip -n "$prefix-c$id" route get 198.18.1.1 2>/dev/null | grep -q 'dev phonevpn' &&
           (( $(dtls_count "$log") >= count )); then
            return
        fi
        sleep .1
    done
    echo "No $channel route on relay$id" >&2
    exit 1
}

# Read netlink counters in the server namespace. All five TCP application
# connections must be open before any reply, and each source must be the
# address occtl reported for that client. Check the actual outer transport too.
payload() {
    inside "$hub" python3 - "$work" "$prefix" "$channel" "$phase" <<'PY'
import json, os, runpy, socket, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

directory, prefix, channel, phase = sys.argv[1:]
control = Path(directory) / 'control'
traffic = runpy.run_path('helper/panel-traffic')
indexes = range(1, 6)
size = 65536
proto = 'udp' if channel == 'dtls' else 'tcp'

def read(*args):
    return subprocess.check_output(args, timeout=6, text=True)

def sessions():
    for _ in range(40):
        rows = json.loads(read('occtl', '-s', control, '--json', 'show', 'users'))
        active = [r for r in rows if r.get('State') == 'connected']
        by_name = {r['Username']: r for r in active}
        if (len(active) == 5 and set(by_name) == {f'fixture{i}' for i in indexes}
                and all(traffic['dtls_session'](row) == (channel == 'dtls') for row in active)):
            assert len({r['ID'] for r in active}) == len({r['IPv4'] for r in active}) == 5
            return {i: by_name[f'fixture{i}'] for i in indexes}
        time.sleep(.15)
    raise RuntimeError(f'{phase}: expected five {channel} sessions, found {len(active)} active')

def counters(i):
    relay = ('ip', 'netns', 'exec', f'{prefix}-r{i}')
    _, rx, tx = read(*relay, 'wg', 'show', 'userrtm', 'transfer').split()
    rules = json.loads(read(*relay, 'nft', '-j', 'list', 'table', 'ip', 'userrtm_relay'))
    counts = {c['name']: c['bytes'] for item in rules['nftables'] if (c := item.get('counter'))}
    return int(rx), int(tx), counts[proto + '_rx'], counts[proto + '_tx']

probe = """
import os, socket, sys
payload = os.urandom(int(sys.argv[2]))
with socket.create_connection(('198.18.1.1', int(sys.argv[1])), timeout=10) as stream:
    stream.sendall(payload)
    with stream.makefile('rb') as reply:
        assert reply.read(len(payload)) == payload, 'VPN payload mismatch'
"""

def exchange(i, port):
    read('ip', 'netns', 'exec', f'{prefix}-c{i}', sys.executable, '-c', probe, str(port), str(size))

before = sessions()
baseline = {i: counters(i) for i in indexes}
with socket.socket() as listener, ThreadPoolExecutor(max_workers=5) as pool, ExitStack() as stack:
    listener.bind(('198.18.1.1', 0))
    listener.settimeout(8)
    listener.listen()
    pending = [pool.submit(exchange, i, listener.getsockname()[1]) for i in indexes]
    streams = {}
    for _ in indexes:
        stream, (peer, _) = listener.accept()
        stream.settimeout(6)
        streams[peer] = stack.enter_context(stream)
    assert set(streams) == {row['IPv4'] for row in before.values()}
    for stream in streams.values():
        data = stack.enter_context(stream.makefile('rb')).read(size)
        assert len(data) == size
        stream.sendall(data)
    for job in pending:
        job.result()

after = sessions()
for i in indexes:
    assert before[i]['ID'] == after[i]['ID'], f'relay{i} restarted during transfer'
    usage = [traffic['byte_counter'](after[i].get(k)) for k in ('RX', 'TX')]
    assert all(usage), f'relay{i}: missing occtl traffic counters {usage}'
    delta = [a-b for a, b in zip(counters(i), baseline[i])]
    assert min(delta) >= size, f'relay{i}: insufficient WG/{proto} traffic {delta}'
    print(f'{phase} relay{i} echo={size} each way, occtl rx/tx={usage}, WG/{proto} deltas={delta}')

# A TCP echo alone cannot catch dropped unfragmented media datagrams. Force
# DF on the inner IPv4 packets, then validate each source and echoed payload.
datagrams = (64, 1200, 1200, 1200)
udp_probe = """
import os, socket, sys
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.settimeout(4)
    sock.setsockopt(socket.IPPROTO_IP, getattr(socket, 'IP_MTU_DISCOVER', 10), 2)
    sock.connect(('198.18.1.1', int(sys.argv[1])))
    for index, n in enumerate(sys.argv[2:]):
        payload = bytes([index]) + os.urandom(int(n) - 1)
        sock.send(payload)
        assert sock.recv(2048) == payload, 'VPN UDP payload mismatch'
"""

def send_udp(i, port):
    read('ip', 'netns', 'exec', f'{prefix}-c{i}', sys.executable, '-c', udp_probe,
         str(port), *map(str, datagrams))

baseline = {i: counters(i) for i in indexes}
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as echo, ThreadPoolExecutor(max_workers=5) as pool:
    echo.bind(('198.18.1.1', 0))
    echo.settimeout(5)
    pending = [pool.submit(send_udp, i, echo.getsockname()[1]) for i in indexes]
    seen = {row['IPv4']: 0 for row in before.values()}
    for _ in range(len(indexes) * len(datagrams)):
        data, peer = echo.recvfrom(2048)
        seq = seen[peer[0]]
        assert len(data) == datagrams[seq] and data[0] == seq, 'Unexpected UDP sequence or size'
        seen[peer[0]] += 1
        echo.sendto(data, peer)
    for job in pending:
        job.result()

after = sessions()
for i in indexes:
    assert before[i]['ID'] == after[i]['ID'], f'relay{i} restarted during UDP transfer'
    assert seen[after[i]['IPv4']] == len(datagrams), f'relay{i}: missing UDP data'
    delta = [a-b for a, b in zip(counters(i), baseline[i])]
    assert min(delta) >= sum(datagrams), f'relay{i}: insufficient WG/{proto} UDP echo traffic {delta}'
    print(f'{phase} relay{i} UDP echo={datagrams} DF each way, WG/{proto} deltas={delta}')

baseline = {i: counters(i) for i in indexes}
stream_down = runpy.run_path('tests/mobile_downlink66.py')['stream']
results = stream_down(prefix, before)
after = sessions()
for i, (rounds, delivered) in results.items():
    assert after[i]['ID'] == before[i]['ID'], f'relay{i} restarted during UDP downlink'
    delta = [a-b for a, b in zip(counters(i), baseline[i])]
    # Hub-to-client traffic enters relay WG and exits its public interface.
    assert min(delta[0], delta[3]) >= delivered, f'relay{i}: downlink transport mismatch {delta}'
    print(f'{phase} relay{i} paced downlink packets [64B,1200B] of [4,4] per pass={rounds}, '
          f'delivered={delivered} bytes, WG/{proto} deltas={delta}')

def verify_dtls_return():
    # OpenConnect can be waiting for its next DTLS attempt (60 seconds)
    # after the handshake itself hit the drop rule. Keep checking delivery
    # during this wait. A working TCP stream alone cannot pass this check.
    start = time.monotonic()
    resumed_at = {}
    while True:
        baseline = {i: counters(i) for i in indexes}
        resumed = stream_down(prefix, before)
        after = sessions()
        ready = set()
        for i in indexes:
            assert before[i]['ID'] == after[i]['ID'], f'relay{i} restarted during fallback'
            delta = [a-b for a, b in zip(counters(i), baseline[i])]
            assert delta[0] >= resumed[i][1], f'relay{i}: missing tunnel traffic'
            if delta[3] >= resumed[i][1]:
                ready.add(i)
                resumed_at.setdefault(i, time.monotonic() - start)
        elapsed = time.monotonic() - start
        if ready == set(indexes):
            for i in indexes:
                print(f'relay{i}: DTLS restored, same worker, first verified after {resumed_at[i]:.3f}s')
            break
        assert elapsed < 90, f'DTLS did not resume on relays {sorted(set(indexes)-ready)}'
        print(f'{elapsed:.2f}s: data delivered to all five, DTLS confirmed on {sorted(ready)}', flush=True)
        time.sleep(2)

if phase == 'apple-ios dtls after reconnect' and os.environ['LAB_MOBILE'] == '1':
    # DTLS delivery was verified above. Drop only the outer UDP transport,
    # then check the return to DTLS without a worker replacement.
    video = runpy.run_path('tests/video68.py')['exercise'](prefix, before)
    for i, (delay, drops, size) in sorted(video.items()):
        print(f'relay{i}: outer DTLS dropped={drops}, first TLS downlink={delay:.3f}s, '
              f'3 complete bursts={size} bytes', flush=True)
    verify_dtls_return()
    if os.environ.get('LAB_RECOVERY') == '1':
        downlink = runpy.run_path('tests/downlink72.py')['exercise'](prefix, before)
        for i, (delay, drops, upstream, received) in sorted(downlink.items()):
            print(f'relay{i}: dropped only downstream DTLS={drops}, uplink={upstream} frames, '
                  f'first TLS downlink={delay:.3f}s, delivered={received} frames', flush=True)
        verify_dtls_return()
    if os.environ.get('LAB_ADAPTIVE') == '1':
        runpy.run_path('tests/video77.py')['exercise'](prefix, before)
        current = sessions()
        for i in indexes:
            assert before[i]['ID'] == current[i]['ID'] and before[i]['IPv4'] == current[i]['IPv4']
        print('Selective loss, recovery and UDP handoff across five ongoing sessions verified.')

if (phase in ('apple-ios dtls after reconnect', 'android dtls after reconnect')
        and os.environ.get('LAB_ADAPTIVE') == '1' and os.environ.get('LAB_LONG_IDLE') == '1'):
    print(f'Starting sustained segment transfer for {phase}', flush=True)
    runpy.run_path('tests/mobile_video_loop77.py')['sustained'](prefix, before)
    current = sessions()
    for i in indexes:
        assert before[i]['ID'] == current[i]['ID'] and before[i]['IPv4'] == current[i]['IPv4']

if phase == 'android tcp':
    # Route only the control socket to the fixture. The panel chooses the
    # numeric worker from a fresh inventory and runs the real occtl binary.
    from types import SimpleNamespace
    def local_control(args, **kw):
        assert args[0] == 'occtl'
        return subprocess.run(['occtl', '-s', str(control), *args[1:]], **kw)

    disconnect = traffic['disconnect_sessions']
    disconnect.__globals__['subprocess'] = SimpleNamespace(run=local_control, TimeoutExpired=subprocess.TimeoutExpired)
    target = traffic['session_key'](after[5])
    assert target, 'Cannot identify test worker for relay5'
    assert disconnect({'fixture5': [target]}) == 1
    expected = {after[i]['ID'] for i in range(1, 5)}
    for _ in range(40):
        live = {row['ID'] for row in traffic['live_sessions']() if row.get('State') == 'connected'}
        if live == expected:
            break
        time.sleep(.1)
    assert live == expected, 'Unexpected workers after targeted disconnect'
    print('Panel disconnected relay5 via occtl and preserved the other four sessions.')
PY
}

set_lab_transport() {
    inside "$hub" python3 -I - "$work/limits" "$1" <<'PY'
import runpy, sys
from pathlib import Path
directory = Path(sys.argv[1])
mode = sys.argv[2]
original = b'max-same-clients = 1\n'
target = directory / 'fixture3'
if mode == 'tcp':
    assert target.read_bytes() == original
change = runpy.run_path('scripts/client-transport.py')['transport_file']
assert change(target, mode) == mode
if mode == 'auto':
    assert target.read_bytes() == original
else:
    assert original in target.read_bytes() and b'no-udp' in target.read_bytes()
for account in directory.iterdir():
    if account != target:
        assert account.read_bytes() == original
print(f'relay3 per-user transport={mode}, all other accounts unchanged')
PY
}

for policy in apple-ios android; do
    for channel in dtls tcp; do
        if [[ $policy-$channel == apple-ios-tcp ]]; then set_lab_transport tcp; fi
        if [[ $policy-$channel == apple-ios-dtls ]]; then
            phase='invalid password'
            reject invalid-password "$(openssl rand -hex 18)"
        fi
        phase="$policy $channel"
        for n in {1..5}; do
            launch "$n" phonevpn "${secret[n]}" "$work/$policy-$channel-$n.log"
            client[n]=$pid
        done
        for n in {1..5}; do
            if [[ $channel == dtls ]]; then wait_client "$n" 1; else wait_client "$n" 0; fi
            inside "$prefix-c$n" ping -n -q -M do -s 1180 -i .1 -W 2 -c 3 198.18.1.1 | grep '3 received'
        done
        if [[ $policy-$channel == apple-ios-dtls ]]; then reject excess-login "${secret[5]}"; fi
        payload
        if [[ $channel == dtls ]]; then
            for n in {5..1}; do
                phase="$policy reconnect relay$n"
                count=$(dtls_count "$work/$policy-$channel-$n.log")
                kill -USR2 "${client[n]}"
                wait_client "$n" "$((count+1))"
                # A reconnect must not evict another logged-in client.
                for i in {1..5}; do
                    kill -0 "${client[i]}"
                    inside "$prefix-c$i" ping -n -q -W 2 -c 1 198.18.1.1 >/dev/null
                done
            done
            phase="$policy $channel after reconnect"
            payload
        fi
        if [[ $policy-$channel == apple-ios-tcp ]]; then
            [[ $(dtls_count "$work/$policy-$channel-3.log") == 0 ]]
            echo 'relay3 verified server-side TLS-only policy without a client override'
        fi
        for pid in "${client[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
        for pid in "${client[@]}"; do wait "$pid" || true; done
        kill -0 "$server"
        sleep 1
        # The next Android DTLS phase must re-establish DTLS on this same account.
        if [[ $policy-$channel == apple-ios-tcp ]]; then set_lab_transport auto; fi
    done
done
if [[ $LAB_LONG_IDLE == 1 ]]; then
    mobile_probes
    kill -0 "$server"
fi
echo "ocserv $LAB_VERSION passed all five lab relays for both Linux OpenConnect policy labels."
