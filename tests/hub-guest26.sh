#!/usr/bin/env bash
# Run only inside the disposable offline Resolute image built by CI.
set -Eeuo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
[[ $EUID == 0 && -f /lab/tests/check-relay82.py && -s /root/relay-worker82 ]]
grep -qw 'userrtm.hub26=1' /proc/cmdline
[[ $(cat /sys/class/dmi/id/sys_vendor) == QEMU && -d /run/systemd/system ]]
[[ ! -e /etc/ocserv/ocserv.conf && ! -e /opt/ocserv-panel &&
   ! -e /usr/sbin/ocserv && ! -e /usr/sbin/ocserv-worker ]]
[[ $(systemctl show -p LoadState --value ocserv.service) == not-found ]]
cleanup() {
    local rc=$?
    if (( rc )); then
        echo "Test failed at line $1"
        journalctl -u ocserv.service -n 25 --no-pager || :
    fi
    systemctl --no-block poweroff
}
trap 'cleanup $LINENO' EXIT
cd /lab
. /etc/os-release
[[ $VERSION_ID == 26.04 && $(uname -m) == x86_64 ]]
root=/opt/userrtm-ocserv/1.6.1-mobile-recovery
agent=/usr/local/sbin/ocserv-panel-helper
hub=/usr/local/sbin/userrtm-tunnel-hub
unit=/etc/systemd/system/ocserv.service
state=/var/lib/userrtm-ocserv-transition/mobile-recovery
key=aaaaaaaaaaaaaaaaaaaaaaaa
(cd "$root"; sha256sum --strict -c SHA256SUMS)
install -d -m 755 /opt/ocserv-panel /etc/ocserv /usr/local/sbin "$unit.d"
install -d -m 700 "$state/$key"
install -m 755 "$root"/sbin/ocserv{,-worker} /usr/sbin/
install -m 644 VERSION /opt/ocserv-panel/
install -m 755 helper/ocserv-panel-helper "$agent"
install -m 755 scripts/tunnel-hub.py "$hub"
printf '\nLE = Path("/etc/ocserv")\n' >> "$hub"
printf %s "$key" > "$state/current"
printf confirmed > "$state/$key/status"
ip link set lo up
ip link add userrtm-hub type wireguard
cert=$(python3 -I -c "import runpy; print(runpy.run_path('$hub')['lineage']('entry5.example.test'))")
mkdir "$cert"
openssl req -newkey rsa:2048 -nodes -x509 -days 1 -subj /CN=entry5.example.test \
    -addext subjectAltName=DNS:entry5.example.test \
    -keyout "$cert/privkey.pem" -out "$cert/fullchain.pem" 2>/dev/null
touch /etc/ocserv/ocpasswd
cat > /etc/ocserv/ocserv.conf <<CONF
auth = "plain[passwd=/etc/ocserv/ocpasswd]"
listen-host = 127.0.0.1
tcp-port = 29443
udp-port = 29443
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/ocserv-socket
use-occtl = true
server-cert = $cert/fullchain.pem
server-key = $cert/privkey.pem
device = vpns
max-clients = 16
max-same-clients = 1
ipv4-network = 10.20.30.0/24
mtu = 1320
route = default
CONF
cat > "$unit" <<'UNIT'
[Service]
Type=exec
ExecStart=/usr/sbin/ocserv --foreground --pid-file /run/ocserv.pid --config /etc/ocserv/ocserv.conf
UNIT
python3 -I - <<'PY'
import runpy
from pathlib import Path
transition = runpy.run_path('/lab/scripts/ocserv-transition.py')
target = transition['DROP']
target.write_bytes(transition['dropin'](transition['RECOVERY_BINARY']))
PY
chmod 644 "$unit" "$unit.d/95-userrtm-161.conf"
systemctl daemon-reload
systemctl start ocserv.service
for _ in {1..100}; do
    "$root/bin/occtl" --json show users >/dev/null 2>&1 && break
    sleep .1
done
"$root/bin/occtl" --json show users
python3 -I /lab/tests/check-relay82.py "$agent"
echo USERRTM_HUB26_OK
