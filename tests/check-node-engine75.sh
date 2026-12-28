#!/usr/bin/env bash
# Throwaway GitHub VM only. All clients and both VPN sockets stay on loopback.
set -Eeuo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
cd "$(dirname "$0")/.."
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]]
[[ -d /run/systemd/system && -d /home/runner/work/_temp && -c /dev/net/tun ]]
target=${1:-mobile-adaptive}
[[ $target == mobile-adaptive || $target == mobile-recovery ]]
[[ $(cat VERSION) == 1.8.76 && -x /usr/sbin/ocserv && -x /opt/userrtm-ocserv/1.6.1-$target/sbin/ocserv ]]
/usr/sbin/ocserv --version
openconnect --version
release=/usr/local/lib/userrtm-node/current
unit=/etc/systemd/system/ocserv.service
config=/etc/ocserv/ocserv.conf
testdir=/etc/ocserv-node
for path in /opt/ocserv-panel /run/ocserv-node "$testdir" "${release%/*}" "$unit" "$unit.d" \
            /usr/local/sbin/{any-node,ocserv-node-connectivity,ocserv-panel-traffic,ocserv-nat}; do
    [[ ! -e $path && ! -L $path ]]
done
for name in ocserv.service ocserv.socket; do
    [[ $(systemctl show -p ActiveState --value "$name") == inactive ]]
done
forward=$(cat /proc/sys/net/ipv4/ip_forward)
client=
cleanup() {
    local rc=$?
    set +e
    if (( rc )); then
        systemctl show -p ActiveState -p SubState -p Result ocserv.service
        journalctl -u ocserv.service --no-pager -n 25
        if [[ -f $testdir/client.log ]]; then tail -20 "$testdir/client.log"; fi
    fi
    if [[ -n $client ]]; then kill "$client" 2>/dev/null; wait "$client" 2>/dev/null; fi
    systemctl stop ocserv.service
    sysctl -qw "net.ipv4.ip_forward=$forward"
    exit "$rc"
}
trap cleanup EXIT
sysctl -qw net.ipv4.ip_forward=1
install -d -m 700 "$testdir" /run/ocserv-node
install -d -m 755 "${release%/*}" "${release%/*}/test"
ln -s test "$release"
install -m 644 VERSION "$release/"
install -m 755 scripts/node-agent.py "$release/any-node"
install -m 755 helper/ocserv-panel-helper "$release/ocserv-node-connectivity"
install -m 755 helper/panel-traffic "$release/ocserv-panel-traffic"
# Only stub the remote panel response and the public routing health check.
# Authentication, hooks, service, sockets, worker, cert and control CLI are real.
cat >> "$release/any-node" <<'PY'

def fetch(config, report, *, action='sync'):
    return {'allowed': action == 'admission' and report['username'] == 'fixture'}
PY
printf '#!/bin/sh\n[ "$1" = --check ]\n' > "$release/ocserv-nat"
chmod 755 "$release/ocserv-nat"
for tool in any-node ocserv-node-connectivity ocserv-panel-traffic ocserv-nat; do
    ln -s "$release/$tool" "/usr/local/sbin/$tool"
done
export SSL_CERT_FILE="$testdir/cert.pem"
openssl req -newkey rsa:2048 -nodes -x509 -days 1 -subj '/CN=node.example.test' \
        -addext 'subjectAltName=DNS:node.example.test' -keyout "$testdir/key.pem" -out "$SSL_CERT_FILE" 2>/dev/null
python3 -I - <<'PY'
import os, runpy
node = runpy.run_path('/usr/local/sbin/any-node')
node['prepare_runtime']()
node['write_json'](node['CONFIG'], {'host': 'node.example.test', 'port': 29483, 'admission': True})
node['write_json'](node['SNAPSHOT'], {'accounts': {'fixture': ['test', 0]},
                                      'deadline': node['boot_seconds']() + 600})
text = node['initial_certificate_config'](os.environ['SSL_CERT_FILE'], '/etc/ocserv-node/key.pem', 29483)
node['OCSERV'].write_text('listen-host = 127.0.0.1\n' + text)
PY
password=$(openssl rand -hex 18)
printf '%s\n%s\n' "$password" "$password" | ocpasswd -c /run/ocserv-node/ocpasswd -- fixture
before=$(sha256sum "$config" /run/ocserv-node/ocpasswd "$testdir/node.json")
# Use the actual distro executables with no socket activation or public binding.
cat > "$unit" <<'UNIT'
[Service]
Type=exec
ExecStartPre=/usr/local/sbin/any-node prepare
ExecStart=/usr/sbin/ocserv --foreground --pid-file /run/ocserv.pid --config /etc/ocserv/ocserv.conf
UNIT
chmod 644 "$unit"
systemctl daemon-reload
systemctl start ocserv.service
for _ in {1..50}; do occtl --json show users >/dev/null 2>&1 && break; sleep .1; done
occtl --json show users
check() {
    python3 -I - "$1" "$2" "$target" <<'PY'
import runpy, sys
mod = runpy.run_path('scripts/node-engine.py')['activate'].__globals__
expected, build, candidate = sys.argv[1:]
if expected == 'rolled_back':
    real = mod['check_service']
    def unhealthy(node, agent, helper, target):
        result = real(node, agent, helper, target)
        if target['build'] == candidate:
            raise RuntimeError('simulated post-start failure')
        return result
    mod['check_service'] = unhealthy

def diagnostic(frame, event, args):
    if event == 'exception' and frame.f_code.co_filename.endswith('node-engine.py'):
        kind, _, _ = args
        if kind not in (StopIteration, GeneratorExit):
            print(frame.f_code.co_name, frame.f_lineno, kind.__name__)
    return diagnostic

sys.settrace(diagnostic)
result = mod['activate'](candidate)
sys.settrace(None)
assert result == expected, (result, expected)
engine = runpy.run_path('/usr/local/sbin/ocserv-node-connectivity')['running_ocserv_engine']()
assert engine['build'] == build, engine['build']
print('Verified', result, build)
PY
}
pin=$(openssl x509 -in "$SSL_CERT_FILE" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)
connect() {
    openconnect --protocol=anyconnect --user=fixture --non-inter --passwd-on-stdin \
        --servercert="pin-sha256:$pin" --script=/bin/true --interface=labclient \
        --resolve=node.example.test:127.0.0.1 https://node.example.test:29483 \
        <<< "$password" > "$testdir/client.log" 2>&1 &
    client=$!
    for _ in {1..150}; do
        kill -0 "$client"
        if grep -q 'Established DTLS connection' "$testdir/client.log"; then return; fi
        sleep .1
    done
    return 1
}
connect
pid=$(systemctl show -p MainPID --value ocserv.service)
check busy system
kill -0 "$client"
[[ $(systemctl show -p MainPID --value ocserv.service) == "$pid" ]]
kill -INT "$client"
for _ in {1..100}; do if ! kill -0 "$client" 2>/dev/null; then break; fi; sleep .1; done
if kill -0 "$client" 2>/dev/null; then exit 1; fi
wait "$client" || :
client=
for _ in {1..80}; do
    if occtl --json show users | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin) != [])'; then break; fi
    sleep .1
done
check rolled_back system
check installed "$target"
check unchanged "$target"
connect
kill -0 "$client"
occtl --json show users | python3 -c 'import json,sys; rows=json.load(sys.stdin); assert any(r["Username"] == "fixture" and r["State"] == "connected" for r in rows)'
[[ $(sha256sum "$config" /run/ocserv-node/ocpasswd "$testdir/node.json") == "$before" ]]
echo 'Verified idle-only node activation, backup rollback, DTLS clients and retained node state'
