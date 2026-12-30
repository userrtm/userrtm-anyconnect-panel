#!/usr/bin/env bash
# Only run by lab.service inside its offline, disposable QEMU guest.
set -Eeuo pipefail
[[ -f /lab/isolated-test-image && "$0" == /lab/new/tests/reboot-guest.sh ]]
grep -qw 'userrtm.lab=1' /proc/cmdline
[[ "$(systemd-detect-virt --vm)" =~ ^(kvm|qemu)$ ]]
[[ $(findmnt -no SOURCE /) == /dev/vda ]]
failure() {
    echo "Ubuntu guest check failed at line $1"
    journalctl -b --no-pager -u ocserv -u ocserv-panel -u userrtm-panel-resume -u wg-quick@userrtm-hub -n 40
    systemctl poweroff --no-block
    exit 1
}
trap 'failure "$LINENO"' ERR
boot=$(cat /proc/sys/kernel/random/boot_id)
candidate=$(cat /lab/new/VERSION)
echo "Ubuntu test guest boot $boot"
check() {
    systemctl is-active ocserv ocserv-panel wg-quick@userrtm-hub
    ss -H -ltn 'sport = :443' | grep -q ':443'
    ss -H -lun 'sport = :443' | grep -q ':443'
    wg show userrtm-hub public-key | cmp - /lab/public
    sha256sum --check --quiet /lab/checksums
    python3 - "$1" <<'PY'
import runpy, sys
try:
    runpy.run_path('/lab/new/update_panel.py')['wait_for_panel'](sys.argv[1])
except Exception:
    import http.client, ssl
    probe = http.client.HTTPSConnection('127.0.0.1', 8443, timeout=5, context=ssl._create_unverified_context())
    probe.request('GET', '/_local_health')
    print('Local HTTPS health code:', probe.getresponse().status)
    raise
PY
    echo "HTTPS 8443, VPN TCP/UDP 443, account, WireGuard identity, MTU, DNS and TLS OK on $1"
}
connect() {
    local pin vpn
    pin=$(openssl x509 -in /etc/ocserv-panel/tls/fullchain.pem -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)
    openconnect --user=fixture --non-inter --passwd-on-stdin --servercert="pin-sha256:$pin" \
        --script=/bin/true --interface=labtun --resolve=relay.example.test:127.0.0.1 https://relay.example.test \
        < /lab/test-login > /run/lab-client.log 2>&1 &
    vpn=$!
    for _ in {1..100}; do
        kill -0 "$vpn"
        if grep -qi 'Established DTLS connection' /run/lab-client.log; then break; fi
        sleep .2
    done
    grep -qi 'Established DTLS connection' /run/lab-client.log
    ip link show labtun >/dev/null
    kill -TERM "$vpn"
    wait "$vpn" || true
    echo 'OpenConnect negotiated DTLS using the retained test credentials.'
}
if [[ ! -s /lab/boot-one ]]; then
    umask 077
    mkdir -p /etc/ocserv-panel/tls /var/lib/ocserv-panel /etc/wireguard /etc/ocserv/config-per-user
    openssl req -x509 -nodes -newkey rsa:2048 -subj /CN=relay.example.test -days 1 \
        -keyout /etc/ocserv-panel/tls/privkey.pem -out /etc/ocserv-panel/tls/fullchain.pem 2>/dev/null
    openssl rand -hex 48 > /etc/ocserv-panel/secret_key
    openssl rand -hex 18 > /lab/test-login
    cat /lab/test-login /lab/test-login | ocpasswd -c /etc/ocserv/ocpasswd -- fixture
    echo '{"users":{"fixture":{"status":"active","max_same_clients":10}}}' > /etc/ocserv-panel/users.json
    echo 'max-same-clients = 10' > /etc/ocserv/config-per-user/fixture
    printf '[Interface]\nPrivateKey = %s\nAddress = 10.78.0.1/24\nListenPort = 51821\n' "$(wg genkey)" > /etc/wireguard/userrtm-hub.conf
    cat > /etc/ocserv/ocserv.conf <<'CONF'
auth = "plain[passwd=/etc/ocserv/ocpasswd]"
tcp-port = 443
udp-port = 443
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/ocserv-socket
server-cert = /etc/ocserv-panel/tls/fullchain.pem
server-key = /etc/ocserv-panel/tls/privkey.pem
device = vpns
max-same-clients = 1
config-per-user = /etc/ocserv/config-per-user/
ipv4-network = 10.20.30.0/24
mtu = 1290
route = default
dns = 9.9.9.9
CONF
    python3 - <<'PY'
import pathlib, runpy, shutil, sqlite3
old = pathlib.Path('/lab/old')
for name, path in runpy.run_path(str(old/'update_panel.py'))['FILES'].items():
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(old/name, path)
    path.chmod(0o755 if name.startswith(('helper/', 'scripts/')) else 0o644)
shutil.copyfile(old/'requirements.txt', '/opt/ocserv-panel/requirements.txt')
with sqlite3.connect('/var/lib/ocserv-panel/panel.db') as db:
    db.execute('CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL)')
    db.execute("INSERT INTO admins VALUES ('fixture', 'non-login-test-hash')")
PY
    umask 022
    cat > /etc/systemd/system/ocserv-panel.service <<'UNIT'
[Unit]
After=ocserv.service
[Service]
WorkingDirectory=/opt/ocserv-panel
Environment=PYTHONPATH=/lab/site
ExecStart=/usr/bin/python3 -m gunicorn --access-logfile - --capture-output --workers 2 --bind 0.0.0.0:8443 --certfile /etc/ocserv-panel/tls/fullchain.pem --keyfile /etc/ocserv-panel/tls/privkey.pem app:app
[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable --now ocserv ocserv-panel wg-quick@userrtm-hub
    wg show userrtm-hub public-key > /lab/public
    sha256sum /etc/ocserv/{ocserv.conf,ocpasswd,config-per-user/fixture} /etc/ocserv-panel/{tls/*.pem,users.json,secret_key} /etc/wireguard/userrtm-hub.conf > /lab/checksums
    check 1.8.30
    connect
    # The disposable guest must be able to boot with the previous complete
    # release even when there was no Python exception handler or cleanup.
    code=0
    python3 -I - <<'PY' || code=$?
import os, runpy, sys
u = runpy.run_path('/lab/new/update_panel.py')
write = u['apply_file']
def interrupt(target, state):
    write(target, state)
    if target == u['FILES']['app.py']:
        os._exit(95)
u['apply_release'].__globals__['apply_file'] = interrupt
sys.argv = ['update_panel.py', '--local', '/lab/new']
u['main']()
PY
    test "$code" = 95
    cmp /lab/new/app.py /opt/ocserv-panel/app.py
    cmp /lab/old/VERSION /opt/ocserv-panel/VERSION
    echo "$boot" > /lab/boot-one
    sync
    systemctl reboot --no-block
elif [[ ! -s /lab/boot-two ]]; then
    test "$boot" != "$(cat /lab/boot-one)"
    python3 -I - <<'PY'
import json, pathlib, runpy
old = pathlib.Path('/lab/old')
for name, path in runpy.run_path(str(old/'update_panel.py'))['FILES'].items():
    assert path.read_bytes() == (old/name).read_bytes(), name
status = json.loads(pathlib.Path('/etc/ocserv-panel/update-status.json').read_text())
assert status['phase'] == 'rolled_back', status['phase']
PY
    check 1.8.30
    connect
    echo 'USERRTM_INTERRUPTED_UPDATE_RECOVERED'
    before=$(systemctl show -p MainPID --value ocserv)
    bash /lab/new/scripts/install-core.sh --panel
    check "$candidate"
    test "$before" = "$(systemctl show -p MainPID --value ocserv)"
    backups=(/var/lib/ocserv-panel/backups/userrtm-panel-pre-update-*.zip)
    [[ ${#backups[@]} -ge 2 ]]
    for archive in "${backups[@]}"; do test -s "$archive"; done
    echo "$boot" > /lab/boot-two
    sync
    systemctl reboot --no-block
else
    test "$boot" != "$(cat /lab/boot-two)"
    check "$candidate"
    connect
    # Deliberately break only the disposable panel to exercise offline recovery.
    systemctl stop ocserv-panel
    mv /opt/ocserv-panel/update_panel.py /lab/broken-updater
    /usr/local/sbin/userrtm-panel-recover --recover
    check 1.8.30
    connect
    echo USERRTM_REBOOT_AND_RECOVERY_OK
    systemctl poweroff --no-block
fi
