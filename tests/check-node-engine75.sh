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
[[ $(cat VERSION) == 1.8.100 && -x /usr/sbin/ocserv && -x /opt/userrtm-ocserv/1.6.1-$target/sbin/ocserv ]]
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
# Only traffic from the two local endpoints of this disposable test can enter
# this chain. Admit the first ClientHello and isolate the worker from retries.
# Drop only on INPUT so the sender sees packet loss instead of a send error.
chain="node76-$$"
scope=(-i lo -s 127.0.0.1 -d 127.0.0.1 -p udp -m multiport --ports 29483 -j "$chain")
created=0
attached=0
restore_udp() {
    if (( attached )); then
        iptables -w 3 -D INPUT "${scope[@]}"
        attached=0
    fi
    if (( created )); then
        iptables -w 3 -F "$chain"
        iptables -w 3 -X "$chain"
        created=0
    fi
}
timer_count() {
    grep -acF 'DTLS timer fired' "$testdir/server.log" || [[ $? == 1 ]]
}
cleanup() {
    local rc=$?
    set +e
    restore_udp
    if (( rc )); then
        systemctl show -p ActiveState -p SubState -p Result ocserv.service
        if [[ -f $testdir/server.log ]]; then echo "Worker timers observed: $(timer_count)"; fi
    fi
    if [[ -n $client ]]; then kill "$client" 2>/dev/null; wait "$client" 2>/dev/null; fi
    systemctl stop ocserv.service
    rm -f "$testdir"/{client,server}.log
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
install -m 600 /dev/null "$testdir/server.log"
cat > "$unit" <<'UNIT'
[Unit]
# Force a start-limit failure exactly while restoring the previous mobile
# service after the second simulated failure. Only this disposable unit.
StartLimitIntervalSec=180
StartLimitBurst=5
[Service]
Type=exec
ExecStartPre=/usr/local/sbin/any-node prepare
StandardOutput=append:/etc/ocserv-node/server.log
StandardError=inherit
ExecStart=/usr/sbin/ocserv --foreground -d 7 --pid-file /run/ocserv.pid --config /etc/ocserv/ocserv.conf
UNIT
chmod 644 "$unit"
systemctl daemon-reload
systemctl start ocserv.service
for _ in {1..50}; do occtl --json show users >/dev/null 2>&1 && break; sleep .1; done
occtl --json show users >/dev/null
check() {
    python3 -I - "$1" "$2" "$target" <<'PY'
import runpy, sys, time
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
    if build == 'mobile-recovery':
        # Some systemd releases reset the count on daemon-reload. Saturate
        # the disposable unit *after* restoring its prior drop-in. The real
        # start-limit error must reach restore(), regardless of the initial
        # count. No active client exists in this private loopback fixture.
        original_run = mod['run']
        def exhaust_test_unit(*args, **kwargs):
            if (args != ('systemctl', 'restart', 'ocserv.service')
                    or mod['current_drop']() != mod['override'](build)):
                return original_run(*args, **kwargs)
            for attempt in range(6):
                original_run(*args, **kwargs)
                end = time.monotonic() + 6
                while True:
                    try:
                        mod['idle']()
                        break
                    except mod['Busy']:
                        if time.monotonic() >= end:
                            raise
                        time.sleep(.1)
            raise AssertionError('The real service did not reach its test start limit')
        mod['run'] = exhaust_test_unit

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
start_client() {
    : > "$testdir/client.log"
    openconnect --protocol=anyconnect --user=fixture --non-inter --passwd-on-stdin \
        --servercert="pin-sha256:$pin" --script=/bin/true --interface=labclient \
        --resolve=node.example.test:127.0.0.1 https://node.example.test:29483 \
        <<< "$password" > "$testdir/client.log" 2>&1 &
    client=$!
}
wait_for_dtls() {
    for _ in {1..150}; do
        kill -0 "$client"
        if grep -q 'Established DTLS connection' "$testdir/client.log"; then return; fi
        sleep .1
    done
    return 1
}
disconnect_client() {
    kill -INT "$client"
    for _ in {1..100}; do if ! kill -0 "$client" 2>/dev/null; then break; fi; sleep .1; done
    if kill -0 "$client" 2>/dev/null; then exit 1; fi
    wait "$client" || :
    client=
    for _ in {1..80}; do
        if occtl --json show users | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin) != [])'; then break; fi
        sleep .1
    done
    occtl --json show users | python3 -c 'import json,sys; assert json.load(sys.stdin) == []'
}
start_client
wait_for_dtls
pid=$(systemctl show -p MainPID --value ocserv.service)
check busy system
kill -0 "$client"
[[ $(systemctl show -p MainPID --value ocserv.service) == "$pid" ]]
disconnect_client
target=mobile-recovery
check rolled_back system
check installed mobile-recovery
check unchanged mobile-recovery
target=mobile-adaptive
start_client
wait_for_dtls
pid=$(systemctl show -p MainPID --value ocserv.service)
check busy mobile-recovery
kill -0 "$client"
[[ $(systemctl show -p MainPID --value ocserv.service) == "$pid" ]]
disconnect_client
check rolled_back mobile-recovery
[[ $(find /var/lib/userrtm-node-engine -mindepth 2 -name limit-recovery -type f | wc -l) == 1 ]]
echo 'Recovered prior mobile service from start-limit-hit without changing rate limits'
check installed mobile-adaptive
check unchanged mobile-adaptive
target=mobile-recovery
check installed mobile-recovery
target=mobile-adaptive
check installed mobile-adaptive
echo 'Verified mobile video upgrade, preservation on busy, recovery and return to previous binaries'
start_client
wait_for_dtls
kill -0 "$client"
occtl --json show users | python3 -c 'import json,sys; rows=json.load(sys.stdin); assert any(r["Username"] == "fixture" and r["State"] == "connected" for r in rows)'
python3 -I - <<'PY'
import runpy, time
node = runpy.run_path('/usr/local/sbin/any-node')
checks = {'engine': {'build':'mobile-adaptive'}}
node['video_report'](checks, {'sessions':1})
for _ in range(35):
    time.sleep(.25)
    if (node['RUNTIME'] / 'video/window').is_file():
        node['video_report'](checks, {'sessions':1})
    if checks.get('video'):
        break
node['video_report'](checks, {'sessions':0})
assert checks.get('video', {}).get('links') == 1, 'No TUN sampler on adaptive worker'
assert checks['video']['events'] == 0
print('Verified bounded read-only TUN sampling during a live DTLS session')
PY
kill -0 "$client"
disconnect_client

# Withhold the first server flight and any subsequent datagrams until the
# worker timer runs without new client input. Release immediately on evidence
# of both a dropped reply and a fresh timer. Never restart this client.
baseline=$(timer_count)
iptables -w 3 -N "$chain"
created=1
iptables -w 3 -A "$chain" -p udp --dport 29483 -m limit --limit 1/min --limit-burst 1 -j RETURN
iptables -w 3 -A "$chain" -p udp --sport 29483 -j DROP
iptables -w 3 -A "$chain" -j DROP
iptables -w 3 -I INPUT 1 "${scope[@]}"
attached=1
start_client
for _ in {1..100}; do
    kill -0 "$client"
    if (( $(timer_count) > baseline )); then break; fi
    sleep .05
done
timers=$(( $(timer_count) - baseline ))
dropped=$(iptables -w 3 -nvxL "$chain" --line-numbers | awk '$1 == 2 {print $2}')
restore_udp
echo "Isolated handshake timers=$timers omitted_replies=$dropped"
(( timers > 0 && dropped > 0 ))
wait_for_dtls
kill -0 "$client"
[[ $(sha256sum "$config" /run/ocserv-node/ocpasswd "$testdir/node.json") == "$before" ]]
echo 'Verified idle-only node activation, backup rollback, DTLS clients and retained node state'
