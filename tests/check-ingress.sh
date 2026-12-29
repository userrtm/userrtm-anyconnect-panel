#!/usr/bin/env bash
# Real ocserv hooks and two authenticated WireGuard peers in check-tunnel-linux.sh's lab.
set -Eeuo pipefail
[[ "$(ip netns identify)" == userrtm-test-hub && "$1" == "${USERRTM_TEST_DIR:?}" ]]
umask 077
lab="$1/ingress"
mkdir -m 711 "$lab"
server=
client=
first=
second=
mobile=userrtm-test-ingress-client
created_mobile=0
cleanup_ingress() {
    local rc=$?
    for pid in "$client" "$first" "$second" "$server"; do
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
    done
    if (( created_mobile )); then
        iptables -t nat -D POSTROUTING -o hub-wan+ -s 203.0.113.6/32 -j MASQUERADE 2>/dev/null || true
        ip netns del "$mobile" || true
    fi
    if (( rc )); then
        echo "Ingress test failed at probe ${stage:-startup}."
        grep -hiE 'failed|error|refused|denied|Established DTLS connection' "$lab"/client*.log 2>/dev/null | grep -viE 'cookie|session|key|token|password' | tail -10 || true
        # The decision log contains only fixture names and namespace addresses.
        cat "$lab/decisions" 2>/dev/null || true
        grep -E 'Error|Traceback|line [0-9]+, in ' "$lab/server.log" | tail -15 || true
    fi
}
trap cleanup_ingress EXIT
password="$(openssl rand -hex 18)"
for user in alice bob unassigned; do
    printf '%s\n%s\n' "$password" "$password" | ocpasswd -c "$lab/ocpasswd" -- "$user"
done
openssl req -x509 -nodes -newkey rsa:2048 -days 1 -subj /CN=main.example.test \
    -addext subjectAltName=DNS:main.example.test,DNS:one.example.test,DNS:two.example.test \
    -keyout "$lab/privkey.pem" -out "$lab/fullchain.pem" 2>/dev/null

python3 - "$lab" "$2" "$3" <<'PY'
import json
import runpy
import sys
import time
from pathlib import Path

root = Path(sys.argv[1])
one, two = domains = ['one.example.test', 'two.example.test']
hub = runpy.run_path('scripts/tunnel-hub.py')['vhost_config'].__globals__
hub['LE'] = root
gateways = {}
for i, domain in enumerate(domains, start=2):
    lineage = hub['lineage'](domain)
    lineage.mkdir()
    for name in ('fullchain.pem', 'privkey.pem'):
        (lineage/name).symlink_to(root/name)
    applied = {'domain': domain, 'id': str(i)*24, 'target': 'local'}
    gateways[domain] = {'domain': domain, 'hub_address': f'10.78.0.{i}', 'hub_key': sys.argv[i],
                        'applied': applied, 'desired': applied, 'last_seen': int(time.time())}
(root/'tunnel.json').write_text(json.dumps({'gateways': gateways, 'legacy': ''}))
(root/'vpn-domain').write_text('main.example.test\n')
(root/'network.json').write_text(json.dumps({'primary_host': 'main.example.test'}))
(root/'users.json').write_text(json.dumps({
    'users': {'alice': {'tunnel': one}, 'bob': {'tunnel': two, 'profile_token': 'b'*43}, 'unassigned': {}},
    'tunnel_policy': {'managed': domains, 'default': two},
}))
import secrets
(root/'preview-secret').write_text(secrets.token_hex(32))
# No node registry. A standalone hub must enforce its gateway policy too.
(root/'helper').write_text(Path('helper/ocserv-panel-helper').read_text() + f"""
CONFIG = Path('{root}/ocserv.conf')
PASSWD = Path('{root}/ocpasswd')
USER_CONFIG_DIR = Path('{root}/limits')
VPN_DOMAIN = Path('{root}/vpn-domain')
NETWORK = Path('{root}/network.json')
NODES = Path('{root}/nodes.json')
CUSTOMER_LOCK = Path('{root}/accounts.lock')
META = Path('{root}/users.json')
TUNNEL = Path('{root}/tunnel.json')
TRAFFIC = '{root}/hook'
CONFIG_LOCK = Path('{root}/config.lock')
SECRET_KEY = Path('{root}/preview-secret')
real_run = run
probe_calls = []
def run(args, timeout=5):
    # Allow exactly the read-only local socket query used by the manual probe.
    # Do not log its raw output or enable arbitrary fixture commands.
    if args == ['ss', '-HntieO', 'state', 'established', 'sport = :443']:
        result = real_run(args, timeout=timeout)
        probe_calls.append((args, result.returncode, [(k,result.stdout.count(k)) for k in ('ino:', 'sk:', 'bytes_sent:', 'bytes_received:')]))
        return result
    if args == ['ocpasswd', '-c', str(PASSWD), '-l', '--', 'bob']:
        return real_run(args, timeout=timeout)
    if (args[:5] in (['ip', '-j', '-4', 'addr', 'show'], ['ip', '-j', '-4', 'route', 'get'])
            or args[:6] == ['env', 'LC_ALL=C', 'ping', '-4', '-n', '-I']):
        result = real_run(args, timeout=timeout)
        probe_calls.append((args, result.returncode, result.stdout[:600]))
        return result
    assert args[0] == 'occtl'
    result = subprocess.run(['occtl', '-s', '{root}/control'] + args[1:], timeout=timeout, text=True, capture_output=True)
    if 'disconnect' in args:
        print('Fixture disconnect', args[2:], result.returncode, result.stdout[:100], result.stderr[:100])
    return result
""")
traffic = Path('helper/panel-traffic').read_text()
start = traffic.index('if __name__ == "__main__":')
hook = root/'hook'
hook.write_text(traffic[:start] + f"""
NODE_CONFIG = Path('{root}/no-node')
NODE_REGISTRY = Path('{root}/nodes.json')
PANEL_HELPER = '{root}/helper'
GRANTS = Path('{root}/grants')
DB = Path('{root}/traffic.db')
CONFIG = Path('{root}/ocserv.conf')
# This daemon owns only a private socket. Never start a host service watcher.
def watch_move_stops():
    return
check = check_admission
def check_admission(env):
    allowed = check(env)
    if env.get('REASON') == 'connect':
        with open('{root}/decisions', 'a') as log:
            print(env['USERNAME'], env.get('IP_REAL'), allowed, env.get('VHOST', '-'), file=log)
    return allowed
""" + traffic[start:])
hook.chmod(0o700)
config = f"""auth = "plain[passwd={root}/ocpasswd]"
listen-host = 10.78.0.1
tcp-port = 443
udp-port = 443
socket-file = {root}/socket
use-occtl = true
occtl-socket-file = {root}/control
run-as-user = nobody
run-as-group = nogroup
device = vpns
max-clients = 100
max-same-clients = 3
server-cert = {root}/fullchain.pem
server-key = {root}/privkey.pem
ipv4-network = 10.98.0.0/24
mtu = 1320
connect-script = {hook}
disconnect-script = {hook}
route = default
dns = 10.98.0.1
"""
config = runpy.run_path('helper/panel-traffic')['recovery_config'](config)
(root/'ocserv.conf').write_text(hub['vhost_config'](config, set(domains), copy_legacy_udp=hub['legacy_vhost_udp']()))
PY

# Keep Bob's private VPN address off the hub. The two relay endpoints
# are the client's only underlay routes. Echo replies must traverse his TUN.
ip netns add "$mobile"
created_mobile=1
ip link add probe-in type veth peer name probe-out netns "$mobile"
ip addr add 203.0.113.5/30 dev probe-in
ip link set probe-in up
ip -n "$mobile" link set lo up
ip -n "$mobile" addr add 203.0.113.6/30 dev probe-out
ip -n "$mobile" link set probe-out up
for address in 192.0.2.2 198.51.100.6; do
    ip -n "$mobile" route add "$address/32" via 203.0.113.5
done
sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -A POSTROUTING -o hub-wan+ -s 203.0.113.6/32 -j MASQUERADE
cat > "$lab/connect.sh" <<'SCRIPT'
#!/bin/bash
set -eu
if [[ "$reason" == connect || "$reason" == reconnect ]]; then
    ip link set dev "$TUNDEV" mtu 1320 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace 10.98.0.0/24 dev "$TUNDEV"
fi
SCRIPT
chmod 700 "$lab/connect.sh"

ocserv -t -c "$lab/ocserv.conf"
ocserv -f -d 2 -c "$lab/ocserv.conf" -p "$lab/server.pid" > "$lab/server.log" 2>&1 &
server=$!
for _ in {1..50}; do
    if compgen -G "$lab/socket*" >/dev/null && ss -H -ltn 'sport = :443' | grep -q '10.78.0.1:443'; then break; fi
    sleep .1
done
kill -0 "$server"
ss -H -ltn 'sport = :443' | grep -q '10.78.0.1:443'
pin="$(openssl x509 -in "$lab/fullchain.pem" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)"
probe() {
    local index="$1" user="$2" name="$3" public="$4" source="$5" expect="$6"
    stage="$index"
    local log="$lab/client-$index.log"
    local connect_script=/bin/true
    local -a runner=()
    if [[ "$index" == 8 || "$index" == 10 ]]; then
        runner=(ip netns exec "$mobile")
        connect_script="$lab/connect.sh"
    fi
    : > "$lab/decisions"
    "${runner[@]}" openconnect --protocol=anyconnect --non-inter --passwd-on-stdin --user="$user" \
        --servercert="pin-sha256:$pin" --script="$connect_script" --interface="probe$index" \
        --resolve="$name:$public" "https://$name" <<< "$password" > "$log" 2>&1 &
    client=$!
    for _ in {1..100}; do
        if ! kill -0 "$client" 2>/dev/null || grep -qi 'Established DTLS connection' "$log"; then break; fi
        sleep .1
    done
    # A transport or password failure must never masquerade as an access refusal.
    grep -Fq "$user $source $expect " "$lab/decisions"
    if [[ "$expect" == True ]]; then
        grep -qi 'Established DTLS connection' "$log"
        kill -0 "$client"
        if [[ "$user" == alice ]]; then first="$client"; client=; return; fi
        if [[ "$index" == 8 || "$index" == 10 ]]; then second="$client"; client=; return; fi
        kill -TERM "$client"
        wait "$client" || true
    else
        if grep -Eqi 'Established DTLS connection|CSTP connected' "$log" || kill -0 "$client" 2>/dev/null; then
            echo "Unexpected connection via $public for $user" >&2
            exit 1
        fi
        if wait "$client"; then exit 1; fi
    fi
    client=
}

# The transfer changes the assignment before Bob reconnects. A presence
# report must show his real peer, then no session, then the new peer.
verify_presence() {
    python3 - "$lab" "$1" "$mobile" <<'PYPRESENCE'
import json
from pathlib import Path
import runpy
import subprocess
import sys
import time

h = runpy.run_path(str(Path(sys.argv[1]) / 'helper'))
bob_peer = sys.argv[2]
mobile = sys.argv[3]
expected = {'one.example.test': {'alice': 1}, 'two.example.test': {}}
if bob_peer != 'offline':
    expected[bob_peer]['bob'] = 1
revision = h['locked_action']({'op': 'tunnel_policy'})['revision']
for _ in range(30):
    report = h['locked_action']({'op': 'server_presence'})
    assert report['revision'] == revision
    servers = report['servers']
    peers = {s['id']: s['users'] for s in servers if s['kind'] == 'tunnel' and s['available']}
    details = {s['id']: s.get('details', {}) for s in servers if s['kind'] == 'tunnel'}
    ready = all(details.get(peer, {}).get(user, {}).get('dtls') == 1
                for peer, users in expected.items() for user in users)
    if report['coverage_complete'] and peers == expected and ready:
        local, = [s for s in servers if s['kind'] != 'tunnel']
        assert local['kind'] == 'local' and local['host'] == 'main.example.test' and not local['users']
        print('Live gateway customer lists and DTLS verified:', peers)
        break
    time.sleep(0.1)
else:
    raise AssertionError((expected, peers, details, report['coverage_complete']))

def packets(interface):
    output = subprocess.check_output(['ip', '-n', mobile, '-j', '-s', 'link', 'show', 'dev', interface])
    link, = json.loads(output)
    counters = link.get('stats64') or link['stats']
    return [counters[direction]['packets'] for direction in ('rx', 'tx')]

for peer in expected:
    h['probe_calls'].clear()
    request = {'op': 'client_probe', 'username': 'bob', 'expected_profile': 'b'*43, 'gateway': peer}
    if peer != bob_peer:
        result = h['locked_action'](request)
        assert result['status'] == 'unavailable' and result['tested'] == 0 and not result['samples'], result
        assert not any(args[0] == 'env' for args, _, _ in h['probe_calls'])
        assert 'bob' not in details[peer]
        continue
    info = details[peer]['bob']
    assert info['tls'] == 0 and len(info['mtus']) == 1, info
    interface = 'probe8' if peer == 'two.example.test' else 'probe10'
    before = packets(interface)
    # Generate independent traffic during the passive sample in this namespace.
    row, = [r for r in h['read_tunnel_sessions']() if r.get('Username') == 'bob' and r.get('State') == 'connected']
    import ipaddress
    peer_ip = ipaddress.ip_address(row['IPv4'])
    assert peer_ip in ipaddress.ip_network('10.98.0.0/24')
    with subprocess.Popen(['ping', '-4', '-n', '-I', row['Device'], '-i', '0.2', '-w', '3',
                           '-c', '12', str(peer_ip)], stdout=subprocess.DEVNULL) as stream:
        result = h['locked_action'](request)
        assert stream.wait(timeout=5) == 0
    after = packets(interface)
    if result['status'] != 'ok':
        fields = ('Username', 'Device', 'MTU', 'IPv4', 'P-t-P IPv4', 'State')
        print('Fixture inventory:', [{k: row.get(k) for k in fields} for row in h['read_tunnel_sessions']()])
        print('Fixture interface, route and ping:', h['probe_calls'])
    assert result['status'] == 'ok' and result['total'] == result['tested'] == 1, result
    sample, = result['samples']
    assert sample['received'] == sample['sent'] > 0 and sample['loss_pct'] == 0, sample
    assert sample['latency_ms'] >= 0 and sample['jitter_ms'] >= 0, sample
    assert sample['mtu'] == info['mtus'][0] and sample['mtu_ok'] is True, sample
    assert sample['mtu_received'] == sample['mtu_sent'] == 2 and sample['negotiated'] == 'dtls', sample
    flow = sample['flow']
    assert flow['state'] == 'both' and min(flow['down_bytes'], flow['up_bytes']) > 0, flow
    assert 2900 <= flow['duration_ms'] <= 5000 and flow['transport'] == 'unknown', flow
    if flow['tcp_sent_bytes'] is None or flow['tcp_received_bytes'] is None:
        print('TCP field counts', [c[2] for c in h['probe_calls'] if c[0][0] == 'ss'],
              'worker socket count', len(h['worker_socket_inodes'](str(row['ID']))))
        raise AssertionError('Expected stable kernel TCP socket counters under the isolated hub')
    assert all(end - start >= sample['received'] for start, end in zip(before, after)), (before, after)
    print('Real client echo and MTU over DTLS via', peer, 'verified:', sample)
PYPRESENCE
}

probe 1 alice one.example.test 192.0.2.2 10.78.0.2 True
probe 2 bob one.example.test 192.0.2.2 10.78.0.2 False
probe 3 bob two.example.test 192.0.2.2 10.78.0.2 False
probe 4 bob two.example.test 10.78.0.1 10.78.0.1 False
probe 5 unassigned one.example.test 192.0.2.2 10.78.0.2 False
probe 6 bob one.example.test 198.51.100.6 10.78.0.3 False
probe 7 bob two.example.test 198.51.100.6 10.78.0.3 True
probe 8 bob two.example.test 198.51.100.6 10.78.0.3 True
kill -0 "$first"
ip link show probe1 >/dev/null
echo 'Both assigned gateways carried DTLS. Wrong peer, wrong SNI, direct and unassigned logins refused. Second account reconnected while first stayed up.'

# Widen access without bouncing either worker. The second account may now
# also authenticate on the first gateway, but never directly at the hub.
stage=multi
python3 - "$lab" <<'PYMULTI'
from pathlib import Path
import runpy
import sys
h = runpy.run_path(str(Path(sys.argv[1]) / 'helper'))
action = h['locked_action']
before = h['load_meta']()
request = dict(op='set_tunnel_access', mode='add', tunnels=['one.example.test'],
               members=[dict(username='bob', expected_profile='b'*43)],
               revision=action(dict(op='tunnel_policy'))['revision'])
preview = action(dict(request, preview=True))
assert not preview['disconnect_count'] and h['load_meta']() == before
assert preview['changes'][0]['after'] == ['two.example.test', 'one.example.test']
view = action(dict(request, preview=False, preview_token=preview['preview_token']))
assert [row['count'] for row in view['gateways']] == [2, 1]
PYMULTI
probe 11 bob one.example.test 192.0.2.2 10.78.0.2 True
probe 12 bob two.example.test 10.78.0.1 10.78.0.1 False
kill -0 "$first"
kill -0 "$second"

# Request a transfer while both clients are active and prove that neither worker is forced off.
stage=transfer
verify_presence two.example.test
python3 - "$lab" <<'PYMOVE'
import json
from pathlib import Path
import runpy
import sys
import time
root = Path(sys.argv[1])
h = runpy.run_path(str(root/'helper'))
def live():
    rows = json.loads(h['run'](['occtl','--json','show','users']).stdout)
    return {r['Username']:r for r in rows if r.get('State') == 'connected'}
def verify_metrics(second):
    expected = {'one.example.test': (1, 1), 'two.example.test': (second, second)}
    for _ in range(10):
        samples = h['locked_action']({'op':'tunnel_metrics'})['gateways']
        counts = {row['id']: (row['online'], row['sessions']) for row in samples}
        if counts == expected:
            print('Observed unique customers and active sessions per WireGuard peer:', counts)
            return
        time.sleep(0.1)
    raise AssertionError((expected, counts))
sessions = live()
assert {'alice','bob'} == set(sessions), sorted(sessions)
# The split-routing selector must interpret real occtl rows and kernel TUN addresses.
selector = runpy.run_path('scripts/yt_network.py')['sessions']
selector.__globals__['occtl'] = lambda: json.loads(h['run'](['occtl','--json','show','users']).stdout)
for names in (['alice'], ['bob'], ['alice', 'bob'], ['unassigned']):
    matches = selector(names)
    assert {ip for _, ip in matches} == {sessions[n]['IPv4'] for n in names if n in sessions}, (names, matches)
print('YouTube selection verified with two live OpenConnect sessions on separate gateways.')
verify_metrics(1)
# The test gateways do not run the periodic agent. Refresh their fixture
# heartbeats after verifying that both OpenConnect clients are still up.
registry = h['load_tunnels']()
for gate in registry['gateways'].values():
    gate['last_seen'] = int(time.time())
h['TUNNEL'].write_text(json.dumps(registry))
view = h['locked_action']({'op':'tunnel_policy'})
assert view['hook_ready']
assert not h['incompatible_tunnel_sessions'](h['load_meta'](), h['load_tunnels']()['gateways']), [
    {k:v for k,v in row.items() if k in ('vhost','IP','Remote IP','Username')} for row in sessions.values()]
move = {'op':'set_user_tunnel', 'username':'bob', 'expected_profile':'b'*43,
        'tunnel':'one.example.test', 'revision':view['revision']}
review = h['locked_action'](move)
assert review['review_required'] and review['disconnect_count'] == 0 and not review['changes']
assert [(r['username'], r['sessions']) for r in review['pending']] == [('bob', 1)]
new = h['locked_action'](dict(move, preview_token=review['preview_token']))
assert new['queued'] == 1 and [row['count'] for row in new['gateways']] == [2,1]
queued = h['load_meta']()['users']['bob']
assert queued['tunnel'] == 'two.example.test' and queued['pending_move']['grant'] == {'tunnel':'one.example.test'}
remaining = live()
assert {name: row['ID'] for name, row in remaining.items()} == {name: row['ID'] for name, row in sessions.items()}
verify_metrics(1)
print('Both original DTLS workers are still present after the transfer was queued.')
PYMOVE
kill -0 "$first"
kill -0 "$second"
# Only the customer's OpenConnect process terminates its own session.
kill -TERM "$second"
wait "$second" || true
second=
verify_presence offline
python3 - "$lab" <<'PYIDLE'
import runpy
import sys
import time
from pathlib import Path
from types import SimpleNamespace
h = runpy.run_path(str(Path(sys.argv[1]) / 'helper'))
sweep = h['sweep_server_moves']
traffic = runpy.run_path(h['TRAFFIC'])
# This daemon has a private control socket and no ocserv.service journal.
# Use its real inventory and supply only the missing explicit client-stop event.
traffic['live_sessions'] = h['read_tunnel_sessions']
stops = {}
traffic['move_stops'] = lambda names, now: stops
sweep.__globals__['runpy'] = SimpleNamespace(run_path=lambda path: traffic if path == h['TRAFFIC'] else runpy.run_path(path))
assert sweep() == 0
assert h['load_meta']()['users']['bob']['pending_move']['status'] == 'unavailable'
stops['bob'] = {'at': int(time.time()), 'reason':'user'}
assert sweep() == 0
row = h['load_meta']()['users']['bob']
assert row['tunnel'] == 'two.example.test' and row['pending_move']['status'] == 'waiting'
time.sleep(h['MOVE_QUIET_SECONDS'] + 1)
assert sweep() == 1 and sweep() == 0
row = h['load_meta']()['users']['bob']
assert row['tunnel'] == 'one.example.test' and 'pending_move' not in row
view = h['locked_action']({'op':'tunnel_policy'})
assert [r['count'] for r in view['gateways']] == [2, 0]
report = h['locked_action']({'op':'tunnel_metrics'})
assert {r['id']: (r['online'],r['sessions']) for r in report['gateways']} == {
    'one.example.test': (1,1), 'two.example.test': (0,0)}
PYIDLE
probe 9 bob two.example.test 198.51.100.6 10.78.0.3 False
probe 10 bob one.example.test 192.0.2.2 10.78.0.2 True
verify_presence one.example.test
kill -0 "$second"
kill -0 "$first"
ip link show probe1 >/dev/null
echo 'Queued transfer applied after customer exit with a fixture stop event. Old login refused, new DTLS login verified.'

# Cross the subscription deadline while both DTLS sessions remain up.
# The login hook must refuse Bob even before the next timer pass.
stage=expiry
python3 - "$lab" <<'PYDUE'
import fcntl
from pathlib import Path
import runpy
import sys
import time
h = runpy.run_path(str(Path(sys.argv[1]) / 'helper'))
with h['CUSTOMER_LOCK'].open('a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    meta = h['load_meta']()
    meta['users']['bob']['expires_at'] = int(time.time()) - 1
    h['save_meta'](meta)
PYDUE
probe 13 bob one.example.test 192.0.2.2 10.78.0.2 False
stage=revocations
python3 - "$lab" <<'PYREVOKE'
from pathlib import Path
import runpy
import sys
import time
h = runpy.run_path(str(Path(sys.argv[1]) / 'helper'))

def connected():
    return sorted((row['Username'], str(row['ID'])) for row in h['read_tunnel_sessions']()
                  if row.get('State') == 'connected')

def wait_for(expected):
    for i in range(60):
        if i % 10 == 0:
            h['fast_expiry_sweep']()
        if connected() == expected and not h['pending_revocations'](h['load_meta']()):
            return
        time.sleep(0.1)
    raise AssertionError((expected, connected()))

before = connected()
assert [name for name, _ in before] == ['alice', 'bob'], before
wait_for([before[0]])
assert h['load_meta']()['users']['bob']['status'] == 'expired'
assert h['users_list']()['bob'].rsplit(':', 1)[-1].startswith('!')
h['locked_action']({'op': 'delete_user', 'username': 'alice'})
wait_for([])
assert 'alice' not in h['users_list']() and 'alice' not in h['load_meta']()['users']
print('Bob expired without bouncing Alice. Deletion closed Alice; occtl confirms neither is connected.')
PYREVOKE

# Test the credential layer independently of the already verified connect
# hook, with a working control on the same address. Never log cookies.
stage=credential-check
authenticate_fixture() {
    timeout 15 openconnect --protocol=anyconnect --authenticate --non-inter --passwd-on-stdin --user="$1" \
        --servercert="pin-sha256:$pin" --resolve=one.example.test:192.0.2.2 https://one.example.test \
        <<< "$password" >/dev/null 2>"$lab/auth-$1.log"
}
for user in alice bob; do
    rc=0
    authenticate_fixture "$user" || rc=$?
    (( rc > 0 && rc < 124 ))
done
authenticate_fixture unassigned
kill -0 "$server"
echo 'Both revoked credentials refused. Control authentication succeeded on the same running daemon.'
