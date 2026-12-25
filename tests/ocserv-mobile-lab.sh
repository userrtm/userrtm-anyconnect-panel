# The client is native Linux OpenConnect in all cases. OS labels exercise
# server policy only. These are not measurements on iOS or Android hardware.
[[ "$(ip netns identify)" == userrtm-test-hub ]]
[[ "$mobile" == userrtm-test-client && -n "$LAB_VERSION" ]]
[[ "$(readlink -f "/proc/$server/exe")" == "/opt/ocserv-lab-$LAB_VERSION/sbin/ocserv" ]]
echo "LAB verified running server $LAB_VERSION and native Linux OpenConnect"

python3 - "$tmp_dir" <<'PY'
from pathlib import Path
import runpy, subprocess, sys
tmp = Path(sys.argv[1])
hub = runpy.run_path('scripts/tunnel-hub.py')
render = hub['vhost_config']
render.__globals__['LE'] = tmp
current = (tmp / 'ocserv.conf').read_text()
names = {'relay.example.test'}
legacy = render(current, names, copy_legacy_udp=True)
compatible = render(legacy, names, copy_legacy_udp=hub['legacy_vhost_udp']())
assert legacy.count('udp-port = 443') == 2
assert compatible.count('udp-port = 443') == (2 if hub['legacy_vhost_udp']() else 1)
for tag, text in [('unchanged-legacy', legacy), ('rendered', compatible)]:
    sample = tmp / ('probe-' + tag + '.conf')
    sample.write_text(text)
    result = subprocess.run(['ocserv', '-t', '-c', str(sample)],capture_output=True, timeout=7)
    print('LAB',tag,'config_exit',result.returncode)
    if tag == 'rendered':
        assert result.returncode == 0
PY

lab_payload() {
    mobile_run ip route get 198.18.1.1 | grep -q 'dev soaktun'
    mobile_run python3 -u - "$1" "$2" <<'PY'
import os, socket, sys, time
label, count = sys.argv[1], int(sys.argv[2])
data = os.urandom(65536)
start = time.monotonic()
samples = []
with socket.create_connection(('198.18.1.1',9300),timeout=10) as stream:
    with stream.makefile('rb') as reply:
        for i in range(count):
            begin = time.monotonic()
            stream.sendall(data)
            assert reply.read(len(data)) == data
            samples.append(1000 * (time.monotonic()-begin))
            if i == 0:
                first = 1000 * (time.monotonic()-start)
            if i + 1 < count:
                time.sleep(.075)
samples.sort()
print(f'LAB {label} transfers={count} each_way_bytes={count*len(data)} first_ms={first:.2f} p95_ms={samples[(95*count-1)//100]:.2f} peak_ms={max(samples):.2f} stalls_ge_1s={sum(t>=1000 for t in samples)}')
PY
}

for os_tag in apple-ios android; do
    for channel in dtls tls; do
        options=()
        if [[ "$channel" == tls ]]; then options+=(--no-dtls); fi
        log="$tmp_dir/client-$os_tag-$channel.log"
        ip netns exec "$mobile" openconnect --protocol=anyconnect --os="$os_tag" "${options[@]}" \
            --user=fixture --non-inter --passwd-on-stdin --servercert="pin-sha256:$pin" \
            --script="$tmp_dir/connect.sh" --interface=soaktun \
            --resolve=relay.example.test:192.0.2.2 https://relay.example.test \
            <<< "$password" >"$log" 2>&1 &
        client=$!
        if [[ "$channel" == dtls ]]; then
            wait_for_dtls soaktun "$log" "$mobile"
        else
            for _ in {1..120}; do
                kill -0 "$client"
                if mobile_run ip route get 198.18.1.1 2>/dev/null | grep -q 'dev soaktun'; then break; fi
                sleep .1
            done
            if grep -qi 'Established DTLS connection' "$log"; then exit 1; fi
        fi
        lab_payload "$os_tag-$channel" 64
        if [[ "$channel" == dtls ]]; then
            mobile_run ping -n -W 2 -i .1 -c 10 -s 1180 -M do 198.18.1.1
            # A stopped client approximates a period without processing packets.
            # Resume the same pid and validate application data, not just status.
            kill -STOP "$client"
            sleep 90
            kill -CONT "$client"
            lab_payload "$os_tag-resumed-90s" 8
            for round in 1 2 3 4 5; do
                before=$(grep -ci 'Established DTLS connection' "$log")
                kill -USR2 "$client"
                for _ in {1..150}; do
                    kill -0 "$client"
                    if (( $(grep -ci 'Established DTLS connection' "$log") > before )); then break; fi
                    sleep .1
                done
                (( $(grep -ci 'Established DTLS connection' "$log") > before ))
                lab_payload "$os_tag-reconnected-$round" 8
            done
            mobile_run python3 -u tests/ocserv-udp-pause.py "$os_tag"
            kill -0 "$client"
            lab_payload "$os_tag-after-udp-restored" 8
        fi
        kill -TERM "$client"
        wait "$client" || true
        client=
    done
done
echo "LAB passed both advertised policies over native Linux OpenConnect"
