#!/usr/bin/env bash
# Disposable GitHub-hosted Ubuntu only. No live credentials or external listeners.
set -Eeuo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
cd "$(dirname "$0")/.."
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]]
[[ -d /run/systemd/system && -d /home/runner/work/_temp && -c /dev/net/tun ]]
old=/opt/ocserv-lab-1.3.0
new=/opt/userrtm-ocserv/1.6.1
app=/opt/ocserv-panel
state=/var/lib/userrtm-ocserv-transition
config=/etc/ocserv/ocserv.conf
unit=/etc/systemd/system/ocserv.service
agent=/usr/local/sbin/ocserv-panel-helper
hub=/usr/local/sbin/userrtm-tunnel-hub
traffic=/usr/local/sbin/ocserv-panel-traffic
wgfile=/etc/wireguard/userrtm-hub.conf
[[ -x $old/sbin/ocserv && -x $new/sbin/ocserv && $(cat VERSION) == 1.8.82 ]]
[[ -x $new-mobile/sbin/ocserv && -x $new-mobile-recovery/sbin/ocserv ]]
[[ -x $new-oneconnect/sbin/ocserv && -x $new-sleep/sbin/ocserv ]]
[[ $(systemctl show -p LoadState --value ocserv.service) == not-found ]]
for item in "$app" "$state" /etc/ocserv /etc/ocserv-panel "$unit" "$unit.d" "$agent" "$hub" "$traffic" "$wgfile" \
            /usr/{,local/}sbin/ocserv{,-worker} /usr/{,local/}bin/{ocpasswd,occtl}; do
    [[ ! -e $item && ! -L $item ]] || { echo "Existing installation, refusing CI fixture" >&2; exit 1; }
done
if ip link show userrtm-hub &>/dev/null; then exit 1; fi
cleanup() {
    local rc=$? key
    set +e
    if (( rc )); then
        echo "Test service state at failure:"
        systemctl show -p ActiveState -p SubState -p Result ocserv.service
        if [[ -f $state/current ]]; then
            key=$(cat "$state/current")
            cat "$state/$key/status"
            journalctl -u "userrtm-ocserv-revert-$key.service" --no-pager -n 8 | grep 'VPN maintenance stopped' || :
        fi
    fi
    for key in "$state"/{,oneconnect/,sleep/,mobile/,mobile-recovery/,mobile-adaptive/}????????????????????????; do
        [[ -d $key ]] && systemctl stop "userrtm-ocserv-revert-${key##*/}."{timer,service} 2>/dev/null
    done
    systemctl stop ocserv.service 2>/dev/null
    ip link del userrtm-hub 2>/dev/null
    exit "$rc"
}
trap cleanup EXIT
# This is the last step on a single-use VM. Model a distro install using the
# exact CI build. Keep the upstream prefix intact for compiled helper paths.
install -d -m 755 "$app" /etc/ocserv /etc/ocserv-panel "$old/var/run"
[[ -d /etc/wireguard ]] || install -d -m 700 /etc/wireguard
install -m 755 "$old"/sbin/ocserv{,-worker} /usr/sbin/
install -m 755 "$old"/bin/{occtl,ocpasswd} /usr/bin/
install -m 644 VERSION update_panel.py scripts/{ocserv-transition.py,prepare-ocserv-161.sh} "$app/"
install -m 755 helper/ocserv-panel-helper "$agent"
install -m 755 helper/panel-traffic "$traffic"
install -m 755 scripts/tunnel-hub.py "$hub"
# Keep the real panel registry, device policy, service checks and CLI. Supply
# only a dummy customer archive, since this VM has no customer database.
cat >> "$agent" <<'PY'

def backup_sources():
    return (), {}

def pack_backup(*args):
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w') as archive:
        archive.writestr('fixture.txt', b'CI')
    return result.getvalue()

def get_settings():
    return {'port': 29443}
PY
printf '\nHUB = "127.0.0.1"\nLE = Path("/etc/ocserv")\n' >> "$hub"
# An administratively down link allows an actual wg inventory query without
# exposing a WireGuard listener. The other jobs exercise real peer traffic.
ip link add userrtm-hub type wireguard
python3 -I - <<'PY'
import json, runpy, subprocess
from pathlib import Path
hub = runpy.run_path('/usr/local/sbin/userrtm-tunnel-hub')
root = Path('/etc/ocserv')
gates = {}
for i in range(1, 6):
    name = f'entry{i}.example.test'
    path = hub['lineage'](name)
    path.mkdir()
    subprocess.run(['openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-x509', '-days', '1',
                    '-subj', f'/CN={name}', '-addext', f'subjectAltName=DNS:{name}',
                    '-keyout', path / 'privkey.pem', '-out', path / 'fullchain.pem'],
                   check=True, stderr=subprocess.DEVNULL)
    pub = subprocess.check_output(['wg', 'pubkey'], input=subprocess.check_output(['wg', 'genkey'])).decode().strip()
    addr = f'10.78.0.{i+1}'
    subprocess.run(['wg', 'set', 'userrtm-hub', 'peer', pub, 'allowed-ips', addr+'/32'], check=True)
    gates[name] = dict(hub_key=pub, hub_address=addr, applied=dict(target='local', domain=name))
rows = subprocess.check_output(['wg', 'show', hub['WG'], 'allowed-ips'], text=True).splitlines()
assert dict(line.split() for line in rows) == {g['hub_key']: g['hub_address'] + '/32' for g in gates.values()}
Path('/etc/ocserv-panel/tunnel.json').write_text(json.dumps({'gateways': gates}))
hub['WG_FILE'].write_text('[Interface]\n')
(root/'ocpasswd').touch()
config = f"""auth = "plain[passwd=/etc/ocserv/ocpasswd]"
listen-host = 127.0.0.1
tcp-port = 29443
udp-port = 29443
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/ocserv-socket
use-occtl = true
server-cert = {path}/fullchain.pem
server-key = {path}/privkey.pem
device = vpns
max-clients = 16
max-same-clients = 1
ipv4-network = 10.20.30.0/24
mtu = 1320
route = default
connect-script = /usr/local/sbin/ocserv-panel-traffic
disconnect-script = /usr/local/sbin/ocserv-panel-traffic
"""
rendered = hub['vhost_config'](config, set(gates), copy_legacy_udp=True)
assert rendered.count('udp-port = 29443') == 6
assert hub['managed_names'](rendered) == (set(gates), set())
modern = hub['remove_vhost_udp_ports'](rendered)
assert hub['vhost_config'](modern, set(gates)) == modern
(root/'ocserv.conf').write_text(rendered)
PY
cat > "$unit" <<'UNIT'
[Service]
Type=exec
ExecStart=/usr/sbin/ocserv --foreground --pid-file /run/ocserv.pid --config /etc/ocserv/ocserv.conf
UNIT
chmod 644 "$unit"
systemctl daemon-reload
systemctl start ocserv.service
for _ in {1..50}; do occtl --json show users >/dev/null 2>&1 && break; sleep .1; done
before=$(sha256sum "$config")
vpn() { python3 -I "$app/ocserv-transition.py" "$@"; }
# Check the detector inside a real systemd mount namespace. The CLI still
# points to the stock build while the service can use a patched worker.
assert_running_engine() {
    python3 -I - "$agent" "$1" <<'PYENGINE'
import hashlib, runpy, sys
from pathlib import Path
label = sys.argv[2]
engine = runpy.run_path(sys.argv[1])['running_ocserv_engine']()
root = Path('/usr/sbin') if label == 'system' else Path('/opt/userrtm-ocserv') / (
    '1.6.1' if label == 'stock' else '1.6.1-' + label) / 'sbin'
digest = hashlib.sha256(b''.join(hashlib.sha256((root / name).read_bytes()).digest()
                                 for name in ('ocserv', 'ocserv-worker'))).hexdigest()
assert engine and engine['build'] == label and engine['digest'] == digest, label
assert engine['version'] == ('1.3.0' if label == 'system' else '1.6.1'), label
PYENGINE
}
assert_running_engine system
restored() {
    [[ $(cat "$dir/status") == restored && $(sha256sum "$config") == "$before" ]]
    [[ ! -e "$unit.d/95-userrtm-161.conf" && ! -L /usr/local/sbin/ocserv ]]
    vpn check
}
vpn check
vpn trial
key=$(cat "$state/current")
dir=$state/$key
[[ $(cat "$dir/status") == pending && $(grep -c '^udp-port' "$config") == 1 ]]
[[ -s $dir/panel.zip && -s $dir/manifest.json && $(stat -c %a "$dir/panel.zip") == 600 ]]
vpn confirm
vpn expire "$key"
[[ $(cat "$dir/status") == confirmed && /usr/local/sbin/ocserv -ef "$new/sbin/ocserv" ]]
# Independently exercise a compatibility overlay, then restore stock 1.6.1.
stock=$(sha256sum "$config" "$unit.d/95-userrtm-161.conf")
alt=$state/oneconnect
vpn --oneconnect check
vpn --oneconnect trial
chosen=$(cat "$alt/current")
[[ $(cat "$alt/$chosen/status") == pending ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-oneconnect/sbin/ocserv" ]]
assert_running_engine oneconnect
vpn --oneconnect confirm
vpn --oneconnect expire "$chosen"
if vpn rollback; then echo 'Unexpected primary rollback'; exit 1; fi
[[ $(cat "$alt/$chosen/status") == confirmed ]]
# Upgrade a confirmed OneConnect installation. A stale parent rollback must
# not discard the new build or the existing OneConnect rollback path.
fixed=$state/sleep
compat=$(sha256sum "$config" "$unit.d/95-userrtm-161.conf")
vpn --sleep check
vpn --sleep trial
sleep_key=$(cat "$fixed/current")
[[ $(cat "$fixed/$sleep_key/status") == pending && -s $fixed/$sleep_key/panel.zip ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-sleep/sbin/ocserv" ]]
assert_running_engine sleep
if vpn --oneconnect rollback; then echo 'Unexpected parent rollback'; exit 1; fi
if vpn --mobile check; then echo 'Unexpected use of an unconfirmed parent'; exit 1; fi
vpn --sleep confirm
vpn --sleep expire "$sleep_key"
if vpn rollback; then echo 'Unexpected primary rollback'; exit 1; fi
[[ $(cat "$fixed/$sleep_key/status") == confirmed && $(cat "$alt/$chosen/status") == confirmed ]]
# Preserve the exact sleep build and its rollback to OneConnect.
mobile=$state/mobile
sleep_layout=$(sha256sum "$config" "$unit.d/95-userrtm-161.conf")
vpn --mobile check
vpn --mobile trial
mobile_key=$(cat "$mobile/current")
[[ $(cat "$mobile/$mobile_key/status") == pending && -s $mobile/$mobile_key/panel.zip ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-mobile/sbin/ocserv" ]]
assert_running_engine mobile
if vpn --sleep rollback; then echo 'Unexpected sleep rollback'; exit 1; fi
if vpn --mobile-recovery check; then echo 'Unexpected use of an unconfirmed mobile build'; exit 1; fi
vpn --mobile confirm
vpn --mobile expire "$mobile_key"
[[ $(cat "$mobile/$mobile_key/status") == confirmed ]]
if vpn --oneconnect rollback; then echo 'Unexpected OneConnect rollback'; exit 1; fi
# The recovery trial has its own guard and cannot overwrite its confirmed parent.
recovery=$state/mobile-recovery
mobile_layout=$(sha256sum "$config" "$unit.d/95-userrtm-161.conf" "$mobile/$mobile_key/manifest.json")
vpn --mobile-recovery check
vpn --mobile-recovery trial
recovery_key=$(cat "$recovery/current")
[[ $(cat "$recovery/$recovery_key/status") == pending && -s $recovery/$recovery_key/panel.zip ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-mobile-recovery/sbin/ocserv" ]]
assert_running_engine mobile-recovery
if vpn --mobile rollback; then echo 'Unexpected mobile rollback'; exit 1; fi
vpn --mobile-recovery confirm
vpn --mobile-recovery expire "$recovery_key"
if vpn --sleep rollback; then echo 'Unexpected sleep rollback'; exit 1; fi
[[ $(cat "$recovery/$recovery_key/status") == confirmed && $(cat "$mobile/$mobile_key/status") == confirmed ]]
vpn --mobile-recovery rollback
[[ $(cat "$recovery/$recovery_key/status") == restored ]]
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf" "$mobile/$mobile_key/manifest.json") == "$mobile_layout" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-mobile/sbin/ocserv" ]]
echo 'Mobile recovery build confirmed and restored the exact mobile build on five names.'
sed -i 's/^WINDOW = 600$/WINDOW = 25/' "$app/ocserv-transition.py"
vpn --mobile-recovery trial
trial=$recovery/$(cat "$recovery/current")
vpn --mobile-recovery expire "$recovery_key"
[[ $(cat "$trial/status") == pending ]]
for _ in {1..80}; do [[ $(cat "$trial/status") == restored ]] && break; sleep 1; done
[[ $(cat "$trial/status") == restored && $(cat "$mobile/$mobile_key/status") == confirmed ]]
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf" "$mobile/$mobile_key/manifest.json") == "$mobile_layout" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-mobile/sbin/ocserv" ]]
echo 'Mobile recovery automatic return to mobile passed.'
vpn --mobile rollback
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf") == "$sleep_layout" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-sleep/sbin/ocserv" ]]
echo 'Mobile build confirmed and restored the sleep build on five names.'
sed -i 's/^WINDOW = 600$/WINDOW = 25/' "$app/ocserv-transition.py"
vpn --mobile trial
trial=$mobile/$(cat "$mobile/current")
vpn --mobile expire "$mobile_key"
[[ $(cat "$trial/status") == pending ]]
for _ in {1..80}; do [[ $(cat "$trial/status") == restored ]] && break; sleep 1; done
[[ $(cat "$trial/status") == restored && $(cat "$fixed/$sleep_key/status") == confirmed ]]
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf") == "$sleep_layout" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-sleep/sbin/ocserv" ]]
echo 'Mobile build automatic return to sleep passed.'
vpn --sleep rollback
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf") == "$compat" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-oneconnect/sbin/ocserv" ]]
echo 'Sleep build confirmed and restored OneConnect on five names.'
vpn --oneconnect rollback
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf") == "$stock" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new/sbin/ocserv" ]]
assert_running_engine stock
[[ $(cat "$dir/status") == confirmed && $(cat "$alt/$chosen/status") == restored ]]
echo 'OneConnect confirmed and restored stock 1.6.1 on five names.'
# The saved guard must restore the correct parent build without a terminal.
sed -i 's/^WINDOW = 600$/WINDOW = 25/' "$app/ocserv-transition.py"
vpn --oneconnect trial
trial=$alt/$(cat "$alt/current")
vpn --oneconnect expire "$chosen"
[[ $(cat "$trial/status") == pending ]]
for _ in {1..80}; do [[ $(cat "$trial/status") == restored ]] && break; sleep 1; done
[[ $(cat "$trial/status") == restored && $(cat "$dir/status") == confirmed ]]
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf") == "$stock" ]]
echo 'OneConnect automatic return to stock 1.6.1 passed.'
# Exercise the direct path from stock without requiring a OneConnect trial.
vpn --sleep check
vpn --sleep trial
trial=$fixed/$(cat "$fixed/current")
vpn --sleep expire "$sleep_key"
[[ $(cat "$trial/status") == pending ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-sleep/sbin/ocserv" ]]
for _ in {1..80}; do [[ $(cat "$trial/status") == restored ]] && break; sleep 1; done
[[ $(cat "$trial/status") == restored && $(cat "$dir/status") == confirmed ]]
[[ $(sha256sum "$config" "$unit.d/95-userrtm-161.conf") == "$stock" ]]
[[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new/sbin/ocserv" ]]
echo 'Sleep build automatic return to stock 1.6.1 passed.'
vpn rollback
restored
echo 'Confirmed 1.6.1 and restored 1.3.0, including all five SNI names.'
# Use a short deadline for recovery in this VM. Let the actual systemd timer
# execute the saved guard after the foreground process has gone away.
sed -i 's/^WINDOW = 600$/WINDOW = 25/' "$app/ocserv-transition.py"
grep -qx 'WINDOW = 25' "$app/ocserv-transition.py"
vpn trial
dir=$state/$(cat "$state/current")
vpn expire "$key"
[[ $(cat "$dir/status") == pending ]]
for _ in {1..80}; do [[ $(cat "$dir/status") == restored ]] && break; sleep 1; done
restored
echo 'Unconfirmed 1.6.1 trial was restored automatically by systemd.'

# Recreate a confirmed stock -> sleep installation, then retire one of the
# original five entries without restarting the disposable VM's test daemon.
sed -i 's/^WINDOW = 25$/WINDOW = 600/' "$app/ocserv-transition.py"
vpn trial
vpn confirm
vpn --sleep trial
vpn --sleep confirm
sleep_dir=$fixed/$(cat "$fixed/current")
sleep_pid=$(systemctl show -p MainPID --value ocserv.service)
python3 -I - "$state" <<'PY'
import json, runpy, subprocess, sys
from pathlib import Path
state = Path(sys.argv[1])
hub = runpy.run_path('/usr/local/sbin/userrtm-tunnel-hub')
updater = runpy.run_path('/opt/ocserv-panel/update_panel.py')
updater['MTU_UNIT'].write_text(updater['MTU_UNIT_TEXT'])
registry = Path('/etc/ocserv-panel/tunnel.json')
data = json.loads(registry.read_bytes())
gates = data['gateways']
retired = 'entry2.example.test'
peer = gates.pop(retired)
subprocess.run(['wg', 'set', hub['WG'], 'peer', peer['hub_key'], 'remove'], check=True)
rows = subprocess.check_output(['wg', 'show', hub['WG'], 'allowed-ips'], text=True).splitlines()
assert dict(line.split() for line in rows) == {g['hub_key']: g['hub_address'] + '/32' for g in gates.values()}
registry.write_text(json.dumps(data))
config = updater['CONFIG']
updated = hub['vhost_config'](config.read_text(), set(gates), retired={retired})
assert len(gates) == 4 and hub['managed_names'](updated) == (set(gates), {retired})
config.write_text(updated)
(state / 'fixture-before').write_text(updated)
# Remove the exact retired block and the blank separator inserted by vhost_config.
start = updated.index(hub['RETIRED_BEGIN'] + '\n')
end = updated.index(hub['RETIRED_END'] + '\n') + len(hub['RETIRED_END']) + 1
assert updated[:start].endswith('\n\n')
cleaned = updated[:start - 1] + updated[end:]
assert hub['vhost_config'](cleaned, set(gates)) == cleaned
(state / 'fixture-after').write_text(cleaned)
PY
systemctl daemon-reload
vpn --mobile check
[[ $(systemctl show -p MainPID --value ocserv.service) == "$sleep_pid" ]]
[[ /proc/$sleep_pid/exe -ef "$new-sleep/sbin/ocserv" ]]
cmp "$state/fixture-before" "$config"

four_active() {
    cmp "$state/fixture-after" "$config"
    [[ /proc/$(systemctl show -p MainPID --value ocserv.service)/exe -ef "$new-$1/sbin/ocserv" ]]
    assert_running_engine "$1"
}
vpn --mobile trial
four_active mobile
mobile_dir=$mobile/$(cat "$mobile/current")
python3 -I - "$mobile_dir" "$state/fixture-before" <<'PY'
import json, sys
from pathlib import Path
directory, original = map(Path, sys.argv[1:])
record = json.loads((directory / 'manifest.json').read_bytes())
assert record['layout']['names'] == [f'entry{i}.example.test' for i in (1, 3, 4, 5)]
saved = directory / record['files']['/etc/ocserv/ocserv.conf'][0]
assert saved.read_bytes() == original.read_bytes()
PY
vpn --mobile confirm
mobile_pid=$(systemctl show -p MainPID --value ocserv.service)
vpn --mobile-recovery check
[[ $(systemctl show -p MainPID --value ocserv.service) == "$mobile_pid" ]]
four_active mobile
vpn --mobile-recovery trial
four_active mobile-recovery
if vpn --mobile-adaptive check; then echo 'Unexpected use of an unconfirmed recovery build'; exit 1; fi
vpn --mobile-recovery confirm
recovery_pid=$(systemctl show -p MainPID --value ocserv.service)
vpn --mobile-adaptive check
[[ $(systemctl show -p MainPID --value ocserv.service) == "$recovery_pid" ]]
vpn --mobile-adaptive trial
four_active mobile-adaptive
adaptive=$state/mobile-adaptive
adaptive_dir=$adaptive/$(cat "$adaptive/current")
[[ $(cat "$adaptive_dir/status") == pending && -s $adaptive_dir/panel.zip ]]
if vpn --mobile-recovery rollback; then echo 'Unexpected rollback through an active child'; exit 1; fi
vpn --mobile-adaptive confirm
[[ $(cat "$adaptive_dir/status") == confirmed ]]
vpn --mobile-adaptive rollback
four_active mobile-recovery
[[ $(cat "$adaptive_dir/status") == restored ]]
echo 'Four active names passed the adaptive iOS trial and return to mobile recovery.'
# Keep a live HTTPS client and its worker across BOTH service-local binds.
# The same PID must keep serving it. New clients must use the selected binary.
python3 -I - "$agent" <<'PYRELAY'
from pathlib import Path
import runpy, socket, ssl, sys, time
from contextlib import closing

h = runpy.run_path(sys.argv[1])['ios_relay'].__globals__
identity = h['_engine_service']()
pid = identity[0]
base, new = h['_RELAY_BASE'], h['_RELAY_NEW']
original = h['_RELAY_DROP'].read_bytes()
payload = Path('/root/relay-worker82').read_bytes()
h['_relay_download'] = lambda: payload
print('Worker selector', Path('/proc', pid, 'exe').readlink(), flush=True)
assert h['_relay_check']() == (identity, False)

def request(action):
    return h['ios_relay'](dict(op='ios_relay', action=action))

def children():
    return set(Path('/proc', pid, 'task', pid, 'children').read_text().split())

def connect(expected):
    before = children()
    cert = runpy.run_path('/usr/local/sbin/userrtm-tunnel-hub')['lineage']('entry5.example.test')
    ctx = ssl.create_default_context(cafile=cert / 'fullchain.pem')
    sock = ctx.wrap_socket(socket.create_connection(('127.0.0.1', 29443), timeout=5),
                           server_hostname='entry5.example.test')
    for _ in range(50):
        for child in children()-before:
            item = Path('/proc', child, 'exe')
            if item.exists() and item.samefile(expected):
                return sock, item
        time.sleep(.02)
    raise AssertionError('No new worker at ' + str(expected))

def read(sock):
    sock.sendall(b'GET / HTTP/1.1\r\nHost: entry5.example.test\r\nConnection: close\r\n\r\n')
    assert sock.recv(256).startswith(b'HTTP/')

old, old_exe = connect(base)
with closing(old):
    result = request('install')
    assert result['active'] and request('status')['backup'] == result['backup']
    assert (h['_RELAY_HISTORY'] / 'ios-relay' / result['backup'] / 'ocserv-worker').read_bytes() == base.read_bytes()
    assert h['_relay_check']() == (identity, True)
    assert old_exe.samefile(base)
    read(old)
fresh, fresh_exe = connect(new)
with closing(fresh):
    assert not request('rollback')['active']
    assert h['_relay_check']() == (identity, False)
    assert fresh_exe.samefile(new)
    read(fresh)
with closing(connect(base)[0]) as restored:
    read(restored)
assert original == h['_RELAY_DROP'].read_bytes()
print('New sessions picked up both workers. Previous TLS sessions continued without a daemon restart.')
PYRELAY

vpn --mobile-recovery rollback
four_active mobile
[[ $(cat "$mobile_dir/status") == confirmed ]]
vpn --mobile rollback
four_active sleep
[[ $(cat "$mobile_dir/status") == restored && $(cat "$sleep_dir/status") == confirmed ]]
echo 'Four active names passed preflight, cold-start retirement, both mobile trials and rollback to sleep.'
