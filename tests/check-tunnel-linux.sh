#!/usr/bin/env bash
# Run only on a Linux test host with root and network namespace support.
set -Eeuo pipefail
tmp_dir="$(mktemp -d)"
hub_namespace=userrtm-test-hub
relay_namespace=userrtm-test-relay
other_namespace=userrtm-test-second-relay
created_hub=0
created_relay=0
created_other=0
listener=
transport=
cleanup() {
  if [[ -n "$listener" ]]; then kill "$listener" 2>/dev/null || true; fi
  if [[ -n "$transport" ]]; then kill "$transport" 2>/dev/null || true; fi
  if (( created_relay )); then ip netns del "$relay_namespace"; fi
  if (( created_other )); then ip netns del "$other_namespace"; fi
  if (( created_hub )); then ip netns del "$hub_namespace"; fi
  rm -r "$tmp_dir"
}
trap cleanup EXIT
hub() { ip netns exec "$hub_namespace" "$@"; }
relay() { ip netns exec "$relay_namespace" "$@"; }
other() { ip netns exec "$other_namespace" "$@"; }

ip netns add "$hub_namespace"
created_hub=1
ip netns add "$relay_namespace"
created_relay=1
ip link add hub-wan netns "$hub_namespace" type veth peer name relay-wan netns "$relay_namespace"
hub ip addr add 192.0.2.1/24 dev hub-wan
relay ip addr add 192.0.2.2/24 dev relay-wan
hub ip link set hub-wan up
relay ip link set relay-wan up
hub ip link set lo up
relay ip link set lo up
hub ip link add userrtm-hub type wireguard
relay ip link add userrtm type wireguard
(umask 077; wg genkey > "$tmp_dir/hub.key"; wg genkey > "$tmp_dir/relay.key")
hub_pub="$(wg pubkey < "$tmp_dir/hub.key")"
relay_pub="$(wg pubkey < "$tmp_dir/relay.key")"
hub wg set userrtm-hub private-key "$tmp_dir/hub.key" listen-port 51821 peer "$relay_pub" allowed-ips 10.78.0.2/32
relay wg set userrtm private-key "$tmp_dir/relay.key" peer "$hub_pub" \
  allowed-ips 10.78.0.1/32 endpoint 192.0.2.1:51821 persistent-keepalive 25
hub ip addr add 10.78.0.1/24 dev userrtm-hub
relay ip addr add 10.78.0.2/32 dev userrtm
hub ip link set userrtm-hub mtu 1420 up
relay ip link set userrtm mtu 1420 up
relay ip route add 10.78.0.1/32 dev userrtm
relay sysctl -qw net.ipv4.ip_forward=1

# Test the production rules in the two disposable namespaces.
hub python3 - <<'PY'
import runpy
module = runpy.run_path('scripts/tunnel-hub.py')
module['reconcile_firewall'](443, 443, [])
# Simulate an existing v2 installation for the next reconciliation.
old = module['access_rules'](443, 443).replace(module['HEALTH_REPLY'], '')
module['command']('nft', '-f', '-', data='delete table ip userrtm_hub\n' + old)
PY
relay python3 - <<'PY'
import runpy
module = runpy.run_path('scripts/tunnel-agent.py')
rules = module['hub_rules']('relay-wan', {'address': '10.78.0.2', 'tcp_port': 443, 'udp_port': 443}, 1420)
module['command']('nft', '-c', '-f', '-', text=rules)
module['command']('nft', '-f', '-', text=rules)
PY
if relay ping -n -W 1 -c 1 10.78.0.1; then
  echo 'An unregistered peer reached private ping.' >&2
  exit 1
fi
hub python3 - <<'PY'
import runpy
module = runpy.run_path('scripts/tunnel-hub.py')
assert not module['reconcile_firewall'](443, 443, ['10.78.0.2'])
PY
relay ping -n -W 1 -c 2 10.78.0.1
hub python3 - <<'PYLOSS'
import runpy
helper = runpy.run_path('helper/ocserv-panel-helper')
assert helper['health_echo']('10.78.0.2') == (5, 5)
print('WireGuard health probe received 5/5 replies through the restricted hub firewall.')
PYLOSS
# Exercise the production peer reconciler after loss of runtime state.
hub wg set userrtm-hub peer "$relay_pub" remove
hub python3 - "$relay_pub" <<'PYWG'
import runpy, sys
sync = runpy.run_path('scripts/tunnel-hub.py')['reconcile_peers']
for _ in range(2):
    sync({sys.argv[1]: '10.78.0.2'})
PYWG
relay wg set userrtm peer "$hub_pub" remove
relay wg set userrtm peer "$hub_pub" allowed-ips 10.78.0.1/32 endpoint 192.0.2.1:51821 persistent-keepalive 25
# Exact inner IP packet size = 1,292 payload + 28 ICMP/IPv4.
relay ping -n -M do -s 1292 -W 2 -c 3 10.78.0.1

ip netns exec "$hub_namespace" python3 - <<'PY' &
import socket
from concurrent.futures import ThreadPoolExecutor

def echo(kind):
    with socket.socket(type=kind) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('10.78.0.1', 443))
        listener.settimeout(8)
        if kind == socket.SOCK_STREAM:
            listener.listen()
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(4)
                connection.sendall(connection.recv(32))
                # Leave TIME_WAIT on the ephemeral client port, not the VPN listener.
                assert connection.recv(1) == b''
        else:
            data, client = listener.recvfrom(32)
            listener.sendto(data, client)

with ThreadPoolExecutor() as pool:
    list(pool.map(echo, (socket.SOCK_STREAM, socket.SOCK_DGRAM)))
PY
transport=$!
sleep 1
hub python3 - <<'PY'
import socket
for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
    with socket.socket(type=kind) as connection:
        connection.settimeout(3)
        connection.connect(('192.0.2.2', 443))
        connection.sendall(b'UserrTM test')
        if kind == socket.SOCK_STREAM:
            connection.shutdown(socket.SHUT_WR)
        assert connection.recv(32) == b'UserrTM test'
PY
wait "$transport"
transport=

ip netns exec "$hub_namespace" iperf3 -s -B 10.78.0.1 -p 5202 --server-bitrate-limit 80M > "$tmp_dir/iperf.log" 2>&1 &
listener=$!
sleep 1
kill -0 "$listener"
if relay iperf3 -c 10.78.0.1 -p 5202 --connect-timeout 900 -t 1; then
  echo 'The speed port accepted a connection without a diagnostic lease.' >&2
  exit 1
fi
hub python3 - <<'PY'
import runpy
module = runpy.run_path('scripts/tunnel-hub.py')
module['speed_lease']('10.78.0.2', open_port=True)
module['reconcile_firewall'](443, 443, ['10.78.0.2'])
PY
relay python3 - <<'PY'
import runpy
module = runpy.run_path('scripts/tunnel-agent.py')
for udp in (False, True):
    for reverse in (False, True):
        sample = module['measure_iperf']('10.78.0.2', udp=udp, reverse=reverse)
        print(udp, reverse, sample)
        assert sample['mbps'] > 1, sample
PY
hub python3 - <<'PY'
import runpy
runpy.run_path('scripts/tunnel-hub.py')['speed_lease']('10.78.0.2', open_port=False)
PY
if relay iperf3 -c 10.78.0.1 -p 5202 --connect-timeout 900 -t 1; then
  echo 'The speed port remained accessible after revocation.' >&2
  exit 1
fi

export USERRTM_TEST_DIR="$tmp_dir"
openssl req -x509 -nodes -newkey rsa:2048 -subj /CN=relay.example.test -addext subjectAltName=DNS:relay.example.test -days 1 \
  -keyout "$tmp_dir/privkey.pem" -out "$tmp_dir/fullchain.pem" 2>/dev/null
hub python3 - <<'PYTLS'
import os
import runpy
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

root = Path(os.environ['USERRTM_TEST_DIR'])
os.environ['SSL_CERT_FILE'] = str(root / 'fullchain.pem')
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.set_alpn_protocols(['http/1.1'])
ctx.load_cert_chain(root / 'fullchain.pem', root / 'privkey.pem')
ctx.num_tickets = 0
names, sizes = [], []
ctx.set_servername_callback(lambda sock, name, server: names.append(name))
domain, relay = 'relay.example.test', '192.0.2.2'
check = runpy.run_path('helper/ocserv-panel-helper')['gateway_tls_check']

def fixture_ip(value, gateways):
    # TEST-NET-1 is deliberately rejected by production address validation.
    assert value == relay and not gateways
    return relay

check.__globals__['check_gateway_ip'] = fixture_ip

def serve(listener):
    for _ in range(2):
        raw, peer = listener.accept()
        with raw:
            assert peer[0] == '10.78.0.2', peer
            raw.settimeout(12)
            sizes.append(raw.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG))
            if sizes[-1] > 1200:
                # Simulate a return-path black hole after the TCP handshake.
                # Withhold the TLS flight until the caller closes on timeout.
                assert raw.recv(1) == b'\x16'
                while raw.recv(4096):
                    pass
                continue
            with ctx.wrap_socket(raw, server_side=True) as tls:
                assert tls.selected_alpn_protocol() == 'http/1.1'
                assert tls.recv(1) == b''  # Leave TIME_WAIT on the client.

with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(('10.78.0.1', 443))
    listener.settimeout(12)
    listener.listen()
    with ThreadPoolExecutor(max_workers=1) as pool:
        server = pool.submit(serve, listener)
        result = check(domain, 443, relay)
        server.result()
assert result['endpoint_tls'] and names == [domain], (result, names, sizes)
# Linux subtracts the timestamp option from the negotiated MSS when enabled.
assert sizes[0] > 1200 and 1148 <= sizes[1] <= 1160, sizes
print('Public TLS retry passed over the isolated WireGuard relay. Observed TCP MSS', sizes)

# An ordinary VPN client does not set TCP_MAXSEG. Check both the incoming
# SYN (MSS seen by the server) and outgoing SYN-ACK (MSS seen by the client).
recovery = runpy.run_path('scripts/gateway-recovery.py')
peer = '10.78.0.2'
client = ssl.create_default_context(cafile=str(root / 'fullchain.pem'))

def accept_client(listener, stall_large):
    raw, address = listener.accept()
    with raw:
        assert address[0] == peer, address
        raw.settimeout(8)
        size = raw.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG)
        if stall_large and size > 1200:
            assert raw.recv(1) == b'\x16'
            while raw.recv(4096):
                pass
            raise AssertionError(f'First TLS flight stalled at MSS {size}')
        with ctx.wrap_socket(raw, server_side=True) as tls:
            assert tls.recv(1) == b'?'
            tls.sendall(b'!')
            assert tls.recv(1) == b''
        return size

def plain_client(public_port=443, hub_port=443, *, stall_large=False):
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('10.78.0.1', hub_port))
        listener.settimeout(5)
        listener.listen()
        observed = pool.submit(accept_client, listener, stall_large)
        with socket.create_connection((relay, public_port), timeout=5) as raw:
            size = raw.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG)
            with client.wrap_socket(raw, server_hostname=domain) as tls:
                tls.sendall(b'?')
                assert tls.recv(1) == b'!'
        return observed.result(), size

baseline = plain_client()
assert min(baseline) > 1200, baseline
recovery['set_trial'](peer, 443, 15)
try:
    assert recovery['active_trial'](peer, 443)
    trial = plain_client(stall_large=True)
    assert all(1148 <= size <= 1160 for size in trial), trial
    # The relay also forwards TCP 80 to the hub's ACME listener.
    control = plain_client(80, 18080)
    assert min(control) > 1200, control
finally:
    recovery['remove_trial'](peer, 443)
recovery['remove_trial'](peer, 443)
assert not recovery['active_trial'](peer, 443)
restored = plain_client()
assert min(restored) > 1200, restored
print('Ordinary TLS client MSS (server, client) before, during, other port, undo',
      baseline, trial, control, restored)

# No userspace cleanup should be needed to restore new connections.
recovery['set_trial'](peer, 443, 2)
try:
    assert recovery['active_trial'](peer, 443)
    deadline = time.monotonic() + 6
    time.sleep(2)
    while recovery['active_trial'](peer, 443):
        assert time.monotonic() < deadline, 'The kernel did not expire the trial'
        time.sleep(0.2)
    expired = plain_client()
    assert min(expired) > 1200, expired
finally:
    recovery['remove_trial'](peer, 443)
PYTLS
hub python3 tests/check-dtls.py "$tmp_dir" 10.78.0.1:443 192.0.2.2:443
touch "$tmp_dir/ocpasswd"
hub python3 - <<'PY'
import os
import runpy
from pathlib import Path
module = runpy.run_path('scripts/tunnel-hub.py')
recovery = runpy.run_path('helper/panel-traffic')['recovery_config']
test = Path(os.environ['USERRTM_TEST_DIR'])
domain = 'relay.example.test'
config = f'''auth = "plain[passwd={test}/ocpasswd]"
tcp-port = 443
udp-port = 443
run-as-user = nobody
run-as-group = nogroup
socket-file = {test}/ocserv-socket
server-cert = {test}/fullchain.pem
server-key = {test}/privkey.pem
device = vpns
ipv4-network = 192.168.10.0/24
mtu = 1320
route = default
'''
renderer = module['vhost_config']
renderer.__globals__['LE'] = test
lineage = module['lineage'](domain)
lineage.mkdir()
for name in ('privkey.pem', 'fullchain.pem'):
    (lineage / name).symlink_to(test / name)
result = test / 'ocserv.conf'
config = recovery(config)
rendered = renderer(config, {domain}, copy_legacy_udp=module['legacy_vhost_udp']())
assert recovery(rendered) == rendered
assert rendered.count('session-timeout = 0') == 2
assert rendered.count('mobile-dpd = 300') == 2
result.write_text(rendered)
module['command']('ocserv', '-t', '-c', str(result))
migration = runpy.run_path('update_panel.py')['ocserv_configuration']
legacy = '# BEGIN UserrTM direct IPv4 routes\nno-route = 10.0.0.0/8\n# END UserrTM direct IPv4 routes\n'
managed = '# BEGIN UserrTM ingress vhosts\n'
global_config, vhosts = rendered.split(managed, 1)
legacy_config = global_config + legacy + managed + vhosts.replace('route = default\n', 'route = default\nno-route = 10.0.0.0/8\n')
assert legacy_config.count('no-route = ') == 2
result.write_text(migration(legacy_config))
assert 'no-route = ' not in result.read_text()
module['command']('ocserv', '-t', '-c', str(result))
PY

if command -v openconnect >/dev/null; then
  hub bash tests/check-openconnect.sh "$tmp_dir"

  # Route another public test address through a distinct WireGuard peer.
  # Both relay domains terminate on the same ocserv process and password file.
  ip netns add "$other_namespace"
  created_other=1
  ip link add hub-wan2 netns "$hub_namespace" type veth peer name relay-wan netns "$other_namespace"
  hub ip addr add 198.51.100.5/30 dev hub-wan2
  hub ip link set hub-wan2 up
  other ip addr add 198.51.100.6/30 dev relay-wan
  other ip link set relay-wan up
  other ip link set lo up
  other ip link add userrtm type wireguard
  (umask 077; wg genkey > "$tmp_dir/other.key")
  other_pub="$(wg pubkey < "$tmp_dir/other.key")"
  hub wg set userrtm-hub peer "$other_pub" allowed-ips 10.78.0.3/32
  other wg set userrtm private-key "$tmp_dir/other.key" peer "$hub_pub" \
    allowed-ips 10.78.0.1/32 endpoint 198.51.100.5:51821 persistent-keepalive 25
  other ip addr add 10.78.0.3/32 dev userrtm
  other ip link set userrtm mtu 1420 up
  other ip route add 10.78.0.1/32 dev userrtm
  other sysctl -qw net.ipv4.ip_forward=1
  other python3 - <<'PY'
import runpy
agent = runpy.run_path('scripts/tunnel-agent.py')
rules = agent['hub_rules']('relay-wan', {'address': '10.78.0.3', 'tcp_port': 443, 'udp_port': 443})
agent['command']('nft', '-f', '-', text=rules)
PY
  hub python3 - <<'PY'
import runpy
runpy.run_path('scripts/tunnel-hub.py')['reconcile_firewall'](443, 443, ['10.78.0.2', '10.78.0.3'])
PY
  other ping -n -W 2 -c 2 10.78.0.1
  hub bash tests/check-ingress.sh "$tmp_dir" "$relay_pub" "$other_pub"
else
  echo "OpenConnect executable unavailable, skipping client handshake."
fi

# Smart DNS redirects VPN port 53 to 5353 and blocks direct public access.
ip link add vpns99 netns "$hub_namespace" type veth peer name relay-vpn netns "$relay_namespace"
hub ip addr add 198.51.100.1/30 dev vpns99
relay ip addr add 198.51.100.2/30 dev relay-vpn
hub ip link set vpns99 up
relay ip link set relay-vpn up
# Point only the two configuration reads at fixtures in the disposable directory.
python3 - "$tmp_dir" <<'PYFIX'
from pathlib import Path
import sys
root = Path(sys.argv[1])
(root / 'dns-routing.json').write_text('{"enabled":true,"default_upstreams":["127.0.0.1"]}')
script = Path('scripts/ocserv-nat').read_text()
for path in ('/etc/ocserv/ocserv.conf', '/etc/ocserv-panel/dns-routing.json'):
    assert script.count(path) == 1
    script = script.replace(path, str(root / Path(path).name))
(root / 'nat').write_text(script)
PYFIX
hub ip route add default via 192.0.2.2
hub bash "$tmp_dir/nat" --apply
hub bash "$tmp_dir/nat" --apply
hub bash "$tmp_dir/nat" --check
for protocol in udp tcp; do
  hub iptables -t nat -S PREROUTING | awk -v p="$protocol" '/-i vpns\+/ && $0 ~ "-p "p" " && /--to-ports 5353/ {n++} END {exit n != 1}'
done
ip netns exec "$hub_namespace" python3 - "$tmp_dir/dns-ready" <<'PY' &
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import runpy
import socket
import sys
import threading

# Run the actual router with an isolated upstream. No public DNS is used.
ready = Path(sys.argv[1])
router = runpy.run_path('helper/dns-router.py')
router['load_config'].__globals__['CONFIG'] = ready.with_name('dns-routing.json')

def upstream():
    for _ in range(2):
        data, peer = local.recvfrom(1024)
        assert router['query_name'](data) == 'check.test'
        local.sendto(data[:2] + bytes.fromhex('818000010001') + data[8:]
                     + bytes.fromhex('c00c000100010000003c0004c0000201'), peer)

with socket.socket(type=socket.SOCK_DGRAM) as local, \
        router['TCPServer'](('0.0.0.0', 5353), router['TCPHandler']) as tcp, \
        router['UDPServer'](('0.0.0.0', 5353), router['UDPHandler']) as udp:
    local.bind(('127.0.0.1', 53))
    threading.Thread(target=upstream, daemon=True).start()
    def once(server):
        server.timeout = 15
        # Finish each reply in this worker before closing the UDP socket.
        server.process_request = server.process_request_thread
        server.handle_request()
    ready.touch()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(once, (tcp, udp)))
PY
transport=$!
for _ in {1..20}; do [[ -f "$tmp_dir/dns-ready" ]] && break; sleep .1; done
[[ -f "$tmp_dir/dns-ready" ]]

dns_probe() {
  relay python3 - "$1" "$2" "$3" <<'PY'
import socket
import sys

expected = sys.argv[1] == 'ok'
for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
    with socket.socket(type=kind) as client:
        client.settimeout(1)
        try:
            client.connect((sys.argv[2], int(sys.argv[3])))
            packet = bytes.fromhex('12340100000100000000000005636865636b04746573740000010001')
            if kind == socket.SOCK_STREAM:
                client.sendall(len(packet).to_bytes(2, 'big') + packet)
                size = int.from_bytes(client.recv(2, socket.MSG_WAITALL), 'big')
                reply = client.recv(size, socket.MSG_WAITALL)
            else:
                client.sendall(packet)
                reply = client.recv(1024)
            reached = (reply[:8] == bytes.fromhex('1234818000010001') and
                       reply.endswith(bytes.fromhex('0004c0000201')))
        except (TimeoutError, ConnectionRefusedError):
            reached = False
        assert reached == expected, (kind, reached, expected)
PY
}
dns_probe blocked 192.0.2.1 5353
dns_probe blocked 192.0.2.1 53
dns_probe ok 198.51.100.1 53
wait "$transport"
transport=
# A disabled or missing DNS file must also remove the previous redirect.
rm "$tmp_dir/dns-routing.json"
hub bash "$tmp_dir/nat" --apply
hub bash "$tmp_dir/nat" --check
for protocol in udp tcp; do
  hub iptables -t nat -S PREROUTING | awk -v p="$protocol" '/-i vpns\+/ && $0 ~ "-p "p" " && /--to-ports 5353/ {n++} END {exit n != 0}'
done
hub bash "$tmp_dir/nat" --remove
