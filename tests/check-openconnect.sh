#!/usr/bin/env bash
# Called inside the disposable hub namespace, after relay TCP/UDP 443 validation.
set -Eeuo pipefail
tmp_dir="${1:?test directory required}"
test -d "$tmp_dir"
[[ "$(ip netns identify)" == userrtm-test-hub ]] || { echo "Disposable namespace required" >&2; exit 1; }
server=
client=
cleanup_vpn() {
    local rc=$?
    if [[ -n "$client" ]]; then kill "$client" 2>/dev/null || true; fi
    if [[ -n "$server" ]]; then kill "$server" 2>/dev/null || true; wait "$server" || true; fi
    if (( rc )); then
        # Do not log full connection credentials or cookies.
        grep -Eiv 'cookie|passwd|password|token|secret|session[- ]?id|authorization|set-cookie|key material' "$tmp_dir"/{server,client}.log 2>/dev/null | tail -55 || true
    fi
}
trap cleanup_vpn EXIT
password="$(openssl rand -hex 18)"
printf '%s\n%s\n' "$password" "$password" | ocpasswd -c "$tmp_dir/ocpasswd" -- fixture
mkdir -p "$tmp_dir/limits"
printf 'max-same-clients = 10\n' > "$tmp_dir/limits/fixture"
cat >> "$tmp_dir/session.conf" <<CONF
auth = "plain[passwd=$tmp_dir/ocpasswd]"
listen-host = 10.78.0.1
tcp-port = 443
udp-port = 443
run-as-user = nobody
run-as-group = nogroup
socket-file = $tmp_dir/ocserv-socket
server-cert = $tmp_dir/fullchain.pem
server-key = $tmp_dir/privkey.pem
device = vpns
max-same-clients = 1
config-per-user = $tmp_dir/limits/
ipv4-network = 10.20.30.0/24
mtu = 1320
route = default
dns = 10.20.30.1
CONF
python3 - "$tmp_dir/session.conf" <<'PY'
from pathlib import Path
import runpy, sys
config = Path(sys.argv[1])
config.write_text(runpy.run_path('helper/panel-traffic')['recovery_config'](config.read_text()))
PY
# The unprivileged worker has to reach sec-mod's Unix socket through mktemp's 0700 directory.
chmod 600 "$tmp_dir"/{ocpasswd,privkey.pem}
chmod 711 "$tmp_dir"
ocserv -t -c "$tmp_dir/session.conf"
ocserv -f -d 2 -c "$tmp_dir/session.conf" -p "$tmp_dir/session.pid" > "$tmp_dir/server.log" 2>&1 &
server=$!
for _ in {1..50}; do ss -H -ltn 'sport = :443' | grep -q . && break; sleep .1; done
kill -0 "$server"
for _ in {1..50}; do compgen -G "$tmp_dir/ocserv-socket*" >/dev/null && break; sleep .1; done
ss -H -ltn 'sport = :443' | grep -q '10.78.0.1:443'
pin="$(openssl x509 -in "$tmp_dir/fullchain.pem" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A)"
for attempt in 1 2; do
    # The test doesn't install client routes or change the runner's DNS.
    openconnect --protocol=anyconnect --user=fixture --non-inter --passwd-on-stdin \
        --servercert="pin-sha256:$pin" --script=/bin/true --interface=fixturetun \
        --resolve=relay.example.test:192.0.2.2 https://relay.example.test \
        <<< "$password" > "$tmp_dir/client.log" 2>&1 &
    client=$!
    for _ in {1..100}; do
        kill -0 "$client"
        if grep -qi 'Established DTLS connection' "$tmp_dir/client.log"; then break; fi
        sleep .2
    done
    grep -qi 'Established DTLS connection' "$tmp_dir/client.log"
    ip link show fixturetun >/dev/null
    kill -TERM "$client"
    wait "$client" || true
    client=
    echo "OpenConnect via gateway, DTLS connection $attempt verified."
done
