#!/bin/bash
# Runs only on a throwaway guest attached to the offline lab disk.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C DEBIAN_FRONTEND=noninteractive HOME=/root TERM=dumb
[[ "$0" == /lab/data/run.sh && -s /lab/ready && -b /dev/vda && -b /dev/vdb ]]
grep -qw 'userrtm.lab=1' /proc/cmdline
[[ $(systemd-detect-virt --vm) =~ ^(kvm|qemu)$ ]]
failure() {
    trap - ERR
    set +e
    echo "LAB_FAIL at $1"
    tail -18 /lab/install.log | cut -c1-180
    tail -10 /run/lab-client.log | cut -c1-160
    journalctl -b -u ocserv -u ocserv-panel -u ocserv-nat --no-pager -n 15 | cut -c1-160
    systemctl poweroff --no-block
    exit 1
}
trap 'failure "$LINENO"' ERR
boot=$(cat /proc/sys/kernel/random/boot_id)
mode=fresh
if grep -qw 'anylab.mode=upgrade' /proc/cmdline; then mode=upgrade; fi
echo "LAB_START $mode $(head -1 /etc/os-release) $(dpkg --print-architecture) $(uname -r) $(python3 --version)"
old=$(cat /lab/data/old/VERSION)
new=$(cat /lab/data/new/VERSION)
install_panel() (
    # Offline substitute only for the tag download, leaving install.sh
    # extraction, version check, package setup and the updater intact.
    set -Eeuo pipefail
    local src=$1
    export LAB_SOURCE="$src" LAB_TAG="v$(cat "/lab/data/$src/VERSION")"
    curl() {
        [[ "${!#}" == "https://codeload.github.com/userrtm/userrtm-anyconnect-panel/tar.gz/refs/tags/$LAB_TAG" ]] || return 22
        cat "/lab/data/$LAB_SOURCE.tar.gz"
    }
    export -f curl
    bash "/lab/data/$src/install.sh" --panel
)
wireguard_ping() {
    # Keep both UDP sockets in the original network namespace. The plain
    # interface alone moves, so an ICMP reply must traverse WireGuard.
    local peer
    ip netns add labclient
    ip link add testpeer type wireguard
    (umask 077; wg genkey > /run/lab-wg.key)
    peer=$(wg pubkey < /run/lab-wg.key)
    wg set userrtm-hub peer "$peer" allowed-ips 10.78.0.2/32
    wg set testpeer private-key /run/lab-wg.key peer "$(cat /lab/public)" \
        endpoint 127.0.0.1:51821 allowed-ips 10.78.0.1/32
    rm /run/lab-wg.key
    ip link set testpeer netns labclient
    ip -n labclient addr add 10.78.0.2/24 dev testpeer
    ip -n labclient link set testpeer up
    ip netns exec labclient ping -W 4 -c 2 10.78.0.1 > /run/lab-wg.log
    grep -Eq '2 (packets )?received' /run/lab-wg.log
    ip -n labclient link del testpeer
    ip netns del labclient
    wg set userrtm-hub peer "$peer" remove
    echo LAB_WG_PING_OK
}
check() {
    python3 - "$1" "$new" <<'PY'
import platform, runpy, sys
runpy.run_path('/lab/data/new/update_panel.py')['wait_for_panel'](sys.argv[1])
if sys.argv[1] == sys.argv[2]:
    release = platform.freedesktop_os_release()['VERSION_ID']
    for path in ['/usr/local/sbin/ocserv-panel-helper', '/lab/data/new/scripts/node-agent.py',
                 '/lab/data/new/scripts/tunnel-agent.py']:
        data = runpy.run_path(path)
        assert data['host_platform']() == dict(os='ubuntu', release=release, arch='amd64')
    print('LAB_DETECTION_OK panel node gateway', release)
PY
    systemctl is-active --quiet ocserv-nat
    systemctl is-active --quiet ocserv
    systemctl is-active --quiet ocserv-panel
    systemctl is-active --quiet wg-quick@userrtm-hub
    if [[ "$(. /etc/os-release; echo "$VERSION_ID")" == 22.04 ]]; then
        [[ /proc/$(systemctl show -p MainPID --value ocserv)/exe -ef /opt/userrtm-ocserv/1.6.1/sbin/ocserv ]]
        grep -Eq '^isolate-workers = true' /etc/ocserv/ocserv.conf
        echo LAB_JAMMY_ISOLATED_ENGINE_OK
    fi
    ss -H -ltn 'sport = :443' | grep -q ':443'
    ss -H -lun 'sport = :443' | grep -q ':443'
    wg show userrtm-hub public-key | cmp - /lab/public
    sha256sum --check --quiet /lab/checksums
    wireguard_ping
    echo "LAB_HEALTH_OK $1 HTTPS TCP UDP config customer WG TLS"
}
connect() {
    local pin
    pin=$(openssl x509 -in /etc/ocserv-panel/tls/fullchain.pem -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)
    openconnect --user=fixture --non-inter --passwd-on-stdin --servercert="pin-sha256:$pin" \
        --script=/bin/true --interface=labtun --resolve=vpn.example.test:127.0.0.1 https://vpn.example.test \
        < /lab/test-login > /run/lab-client.log 2>&1 &
    vpn=$!
    for _ in {1..120}; do
        kill -0 "$vpn"
        if grep -qi 'Established DTLS connection' /run/lab-client.log; then break; fi
        sleep .5
    done
    grep -qi 'Established DTLS connection' /run/lab-client.log
    ip link show labtun >/dev/null
    echo 'LAB_OPENCONNECT_TLS_DTLS_OK'
}
disconnect() {
    kill -TERM "$vpn"
    wait "$vpn" || true
}
if [[ ! -s /lab/boot-one ]]; then
    src=new
    [[ "$mode" != upgrade ]] || src=old
    line=/etc/letsencrypt/live/vpn.example.test
    mkdir -p "$line"
    openssl req -x509 -nodes -newkey rsa:2048 -subj /CN=vpn.example.test -days 2 \
        -addext subjectAltName=DNS:vpn.example.test,DNS:sub.example.test \
        -keyout "$line/privkey.pem" -out "$line/fullchain.pem" 2>/dev/null
    echo "LAB_INSTALL_BEGIN $(cat /lab/data/$src/VERSION)"
    printf 'vpn.example.test\nsub.example.test\nlabadmin\n%s\n' "$(openssl rand -hex 18)" |
        install_panel "$src" >/lab/install.log 2>&1
    grep 'Installation complete.' /lab/install.log
    echo "LAB_INSTALL_OK $(cat /opt/ocserv-panel/VERSION) ocserv=$(dpkg-query -W -f='${Version}' ocserv)"
    if [[ "$mode" == upgrade && "$(. /etc/os-release; echo "$VERSION_ID")" == 22.04 ]]; then
        # The old installer ships Jammy's unusable worker. Give the
        # synthetic prior installation the working native engine before
        # creating any account or opening a test session.
        systemctl stop ocserv
        python3 -I - <<'PRIOR'
from pathlib import Path
import runpy
tools = runpy.run_path('/lab/data/new/scripts/jammy-engine.py')
bundle = runpy.run_path('/lab/data/new/scripts/node-bundle.py')
path = Path('/run/prior-22.tar.gz')
tools['fetch'](path, bundle)
prefix = bundle['stage']('stock', path)
drop = tools['DROP']
drop.parent.mkdir(exist_ok=True, parents=True)
mounts = f'{prefix}/sbin/ocserv:/usr/sbin/ocserv'
if Path('/usr/sbin/ocserv-worker').exists():
    mounts += f' {prefix}/sbin/ocserv-worker:/usr/sbin/ocserv-worker'
drop.write_text(f'[Service]\nBindReadOnlyPaths={mounts}\n')
PRIOR
        systemctl daemon-reload
        systemctl start ocserv
        echo LAB_PRIOR_JAMMY_ENGINE_PREPARED
    fi
    umask 077
    openssl rand -hex 18 >/lab/test-login
    cat /lab/test-login /lab/test-login | ocpasswd -c /etc/ocserv/ocpasswd -- fixture
    echo '{"users":{"fixture":{"status":"active","max_same_clients":10}}}' > /etc/ocserv-panel/users.json
    mkdir -p /etc/ocserv/config-per-user /etc/wireguard
    echo 'max-same-clients = 10' > /etc/ocserv/config-per-user/fixture
    printf '[Interface]\nPrivateKey = %s\nAddress = 10.78.0.1/24\nListenPort = 51821\n' "$(wg genkey)" > /etc/wireguard/userrtm-hub.conf
    umask 022
    systemctl enable --now wg-quick@userrtm-hub
    wg show userrtm-hub public-key > /lab/public
    sha256sum /etc/ocserv/{ocserv.conf,ocpasswd,config-per-user/fixture} /etc/ocserv-panel/{tls/*.pem,users.json,secret_key,api-token} \
        /var/lib/ocserv-panel/network.json /etc/wireguard/userrtm-hub.conf > /lab/checksums
    check "$(cat /lab/data/$src/VERSION)"
    connect
    if [[ "$mode" == upgrade ]]; then
        before=$(systemctl show -p MainPID --value ocserv)
        echo "LAB_UPGRADE_BEGIN $old $new"
        install_panel new >> /lab/install.log 2>&1
        grep 'Existing panel updated.' /lab/install.log
        check "$new"
        [[ "$before" == "$(systemctl show -p MainPID --value ocserv)" ]]
        kill -0 "$vpn"
        ip link show labtun >/dev/null
        ! grep -qi 'reconnect' /run/lab-client.log || false
        test -s /var/lib/ocserv-panel/backups/userrtm-panel-pre-update-*.zip
        echo 'LAB_UPDATE_OK ocserv-pid-stable openconnect-up backup-present'
    fi
    disconnect
    echo "$boot" >/lab/boot-one
    sync
    echo LAB_REBOOTING
    systemctl reboot --no-block
else
    [[ "$boot" != "$(cat /lab/boot-one)" ]]
    check "$new"
    connect
    disconnect
    echo LAB_REBOOT_OK
    if [[ "$mode" == upgrade ]]; then
        systemctl stop ocserv-panel
        /usr/local/sbin/userrtm-panel-recover --recover >>/lab/install.log 2>&1
        check "$old"
        connect
        disconnect
        echo "LAB_ROLLBACK_OK $old"
    fi
    echo "LAB_PASS $mode"
    systemctl poweroff --no-block
fi
