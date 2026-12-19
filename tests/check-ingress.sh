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
cleanup_ingress() {
    local rc=$?
    for pid in "$client" "$first" "$second" "$server"; do
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
    done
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
# No node registry. A standalone hub must enforce its gateway policy too.
(root/'helper').write_text(Path('helper/ocserv-panel-helper').read_text() + f"""
CONFIG = Path('{root}/ocserv.conf')
PASSWD = Path('{root}/ocpasswd')
VPN_DOMAIN = Path('{root}/vpn-domain')
NETWORK = Path('{root}/network.json')
NODES = Path('{root}/nodes.json')
CUSTOMER_LOCK = Path('{root}/accounts.lock')
META = Path('{root}/users.json')
TUNNEL = Path('{root}/tunnel.json')
TRAFFIC = '{root}/hook'
CONFIG_LOCK = Path('{root}/config.lock')
def run(args, timeout=5):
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
connect-script = {hook}
disconnect-script = {hook}
route = default
dns = 10.98.0.1
"""
config = runpy.run_path('helper/panel-traffic')['recovery_config'](config)
(root/'ocserv.conf').write_text(hub['vhost_config'](config, set(domains), copy_legacy_udp=hub['legacy_vhost_udp']()))
PY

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
    : > "$lab/decisions"
    openconnect --protocol=anyconnect --non-inter --passwd-on-stdin --user="$user" \
        --servercert="pin-sha256:$pin" --script=/bin/true --interface="probe$index" \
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
    python3 - "$lab" "$1" <<'PYPRESENCE'
from pathlib import Path
import runpy
import sys
import time

h = runpy.run_path(str(Path(sys.argv[1]) / 'helper'))
bob_peer = sys.argv[2]
expected = {'one.example.test': {'alice': 1}, 'two.example.test': {}}
if bob_peer != 'offline':
    expected[bob_peer]['bob'] = 1
revision = h['locked_action']({'op': 'tunnel_policy'})['revision']
for _ in range(10):
    report = h['locked_action']({'op': 'server_presence'})
    assert report['revision'] == revision
    servers = report['servers']
    peers = {s['id']: s['users'] for s in servers if s['kind'] == 'tunnel' and s['available']}
    if report['coverage_complete'] and peers == expected:
        local, = [s for s in servers if s['kind'] != 'tunnel']
        assert local['kind'] == 'local' and local['host'] == 'main.example.test' and not local['users']
        print('Live gateway customer lists verified:', peers)
        break
    time.sleep(0.1)
else:
    raise AssertionError((expected, peers, report['coverage_complete']))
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

# Commit a real account transfer and verify only its previous live worker leaves.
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
verify_metrics(1)
view = h['locked_action']({'op':'tunnel_policy'})
assert view['hook_ready']
assert not h['incompatible_tunnel_sessions'](h['load_meta'](), h['load_tunnels']()['gateways']), [
    {k:v for k,v in row.items() if k in ('vhost','IP','Remote IP','Username')} for row in sessions.values()]
new = h['locked_action']({'op':'set_user_tunnel', 'username':'bob', 'expected_profile':'b'*43,
                          'tunnel':'one.example.test', 'revision':view['revision']})
assert [row['count'] for row in new['gateways']] == [2,0]
print('Old sessions pending immediately after transfer:', bool(new.get('sessions_pending')))
for _ in range(100):
    if 'bob' not in live():
        break
    time.sleep(0.1)
remaining = live()
assert set(remaining) == {'alice'} and remaining['alice']['ID'] == sessions['alice']['ID'], [
    {k:v for k,v in row.items() if k in ('vhost','IP','ID','Username','State')} for row in remaining.values()]
verify_metrics(0)
PYMOVE
kill -TERM "$second" 2>/dev/null || true
wait "$second" || true
second=
verify_presence offline
probe 9 bob two.example.test 198.51.100.6 10.78.0.3 False
probe 10 bob one.example.test 192.0.2.2 10.78.0.2 True
verify_presence one.example.test
kill -0 "$second"
kill -0 "$first"
ip link show probe1 >/dev/null
echo 'Live account moved to the first gateway. Only its old session closed. Old login refused, new DTLS login verified.'
