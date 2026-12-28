"""Private, synthetic regression check. Reuse the repository's existing netns
fixture while placing a single test account on a separately built listener.
Runtime key material and identities are ephemeral. No production control path.
"""
from pathlib import Path
import os
import subprocess
import sys

BASE = Path('tests/clip-path-lab.sh')
SIDE = '/opt/oc-retcheck/build/1.6.1-mobile-recovery'

def once(s, old, new):
    if s.count(old) != 1:
        raise RuntimeError('Unexpected fixture layout')
    return s.replace(old, new)

def fixture():
    src = BASE.read_text()
    src = once(src, 'if (( n % 2 == 0 )); then port[n]=4444; fi', '')
    # Client 2 uses a second test-only veth through the synthetic origin router.
    # All other clients remain on their respective original WireGuard paths.
    main = once(src, 'for listen in 443 4444; do', 'for listen in 443; do')
    main = once(main, 'kill -0 "${server[443]}" "${server[4444]}"', 'kill -0 "${server[443]}"')
    main, clients = main.split("phase='four independent clients'\n")
    clients = clients.split("phase='video transfer timings'")[0]
    if clients.count('for n in {1..4}; do') != 2:
        raise RuntimeError('Unexpected client fixture')
    clients = clients.replace('for n in {1..4}; do', 'for n in 1 3 4; do')
    return main + "phase='main sessions'\n" + clients + TRIAL.replace('@SIDE@', SIDE)

TRIAL = r"""
side=@SIDE@
[[ -x $side/sbin/ocserv && -x $side/bin/occtl && -x $side/sbin/ocserv-worker ]]
[[ ! $side/sbin/ocserv-worker -ef /opt/userrtm-ocserv/1.6.1-mobile-recovery/sbin/ocserv-worker ]]
! cmp -s "$side/sbin/ocserv-worker" /opt/userrtm-ocserv/1.6.1-mobile-recovery/sbin/ocserv-worker || exit 1
# Compare actual occtl worker identities across phases, not client process liveness.
snapshot() {
    inside "$hub" python3 -I - "$work" "$1" "$side" <<'INVENTORY'
import json, pathlib, runpy, subprocess, sys, time
directory, port, side = sys.argv[1:]
control = str(pathlib.Path(directory, 'control-'+port))
ctl = side+'/bin/occtl' if port=='4444' else 'occtl'
names={'fixture2'} if port=='4444' else {'fixture1','fixture3','fixture4'}
dtls=runpy.run_path('helper/panel-traffic')['dtls_session']
for _ in range(40):
    raw=subprocess.check_output([ctl,'-s',control,'--json','show','users'],timeout=5)
    live=[row for row in json.loads(raw) if row.get('State')=='connected']
    if (len(live)==len(names) and {r['Username'] for r in live}==names
            and all(dtls(r) for r in live)):
        assert len({r['ID'] for r in live})==len(names)
        for r in live:
            assert r['Device'].startswith('ocpr' if port=='4444' else 'vpns')
            assert str(r['ID']).isdecimal()
            if port=='4444':
                reported=' '.join(str(r.get(k) or '') for k in ('User-Agent','User Agent','Device Platform','Device Type')).lower()
                print('SOLO_IOS',('apple-ios' in reported or 'iphone' in reported),file=sys.stderr)
        print(json.dumps(sorted((r['Username'],str(r['ID']),r['Device'],r['IPv4']) for r in live)))
        break
    time.sleep(.15)
else:
    raise SystemExit('DTLS inventory mismatch')
INVENTORY
}
check_main() {
    local after i
    after=$(snapshot 443)
    [[ -n $saved && "$saved" == "$after" ]]
    for i in 1 3 4; do
        kill -0 "${client[i]}"
        inside "$prefix-c$i" ping -n -q -I phonevpn -c 2 -i .15 -W 2 198.18.9.2 | grep -q '2 received'
    done
}
phase='baseline identities'
saved=$(snapshot 443)
check_main
echo "SOLO_BASELINE three DTLS sessions on 443 over independent WireGuard paths"
declare -a probes
for i in 1 3 4; do
    ip netns exec "$prefix-c$i" ping -q -I phonevpn -c 100 -i .25 -W 2 198.18.9.2 > "$work/stream-$i.log" 2>&1 &
    probes[i]=$!
done
phase='private test listener'
# No physical uplink. Both the TCP/UDP front end and the egress use
# backend, as on a one-NIC host. This router has no external route.
ip link add solohub netns "$origin" type veth peer name solo netns "$prefix-c2"
address "$origin" solohub 198.18.25.1/30
address "$prefix-c2" solo 198.18.25.2/30
ip -n "$prefix-c2" route add 198.18.9.1/32 via 198.18.25.1
ip -n "$hub" route add 198.18.25.0/30 via 198.18.9.2
ip -n "$origin" addr add 10.77.66.5/32 dev lo
ip -n "$hub" route add 10.77.66.5/32 via 198.18.9.2
inside "$origin" sysctl -qw net.ipv4.ip_forward=1
for ns in "$hub" "$origin" "$prefix-c2"; do
    [[ -z $(ip -n "$ns" route show default) ]]
done
# This negative control ensures a successful tunneled echo requires
# translation of the source. Never block the other half of the /24.
inside "$origin" iptables -A INPUT -i content -s 10.20.30.128/25 -d 198.18.9.2 -j DROP
inside "$hub" ping -n -q -c 1 -W 2 10.77.66.5 | grep -q '1 received'
inside "$prefix-c2" ping -n -q -c 1 -W 2 198.18.9.1 | grep -q '1 received'
# This credential file is generated independently and contains one entry.
printf '%s\n%s\n' "${secret[2]}" "${secret[2]}" | "$side/bin/ocpasswd" -c "$work/solo.db" -- fixture2
chmod 600 "$work/solo.db"
awk -F: '$1!="fixture2"{exit 1} END{if(NR!=1)exit 1}' "$work/solo.db"
phase='generate scoped synthetic policy'
inside "$hub" python3 -I - "$work" <<'SOLO_SCOPE'
from pathlib import Path
import runpy, subprocess, sys
scope = runpy.run_path('tests/clip-scope.py')
base = sys.argv[1]
network = '10.20.30.128/25'
addr = '198.18.9.1'
conf = scope['conf'](base,'relay.example.test',addr,base+'/solo.db',base+'/cert',base+'/key',network,['198.18.9.2'])
Path(base, 'vpn-4444.conf').write_text(conf)
policy = scope['rules']('oclab4444','backend',addr,network)
# Treat only the low benchmark half as synthetic public space. No
# globally routed address, public DNS or default route is used here.
policy = policy.replace('198.18.0.0/15','198.18.128.0/17')
for args in (['-c'], []):
    subprocess.run(['nft',*args,'-f','-'],input=policy,text=True,check=True)
SOLO_SCOPE
inside "$hub" nft list table inet oclab4444 > /dev/null
phase='validate trial listener'
inside "$hub" "$side/sbin/ocserv" -t -c "$work/vpn-4444.conf" > "$work/validation.log" 2>&1
ip netns exec "$hub" "$side/sbin/ocserv" -f -d 5 -c "$work/vpn-4444.conf" -p "$work/vpn-4444.pid" > "$work/server-4444.log" 2>&1 &
solo_pid=$!
for _ in {1..100}; do
    kill -0 "$solo_pid"
    [[ -S $work/control-4444 ]] && break
    sleep .1
done
[[ -S $work/control-4444 && /proc/$solo_pid/exe -ef "$side/sbin/ocserv" ]]
phase='listener readiness and TLS identity'
inside "$hub" python3 -I - "$solo_pid" "$work" <<'SOLO_SSL'
import subprocess,socket,ssl,sys,time,json
pid,d=sys.argv[1:]
for i in range(60):
    lines=subprocess.check_output(['ss','-H','-l','-n','-p','-t','-u','sport = :4444'],text=True)
    found={x.split()[0] for x in lines.splitlines() if ('pid='+pid+',') in x and '198.18.9.1:4444' in x}
    if found=={'tcp','udp'}:break
    time.sleep(.1)
else:raise RuntimeError('Wrong TCP/UDP socket ownership')
ctx=ssl.create_default_context(cafile=d+'/cert')
with socket.create_connection(('198.18.9.1',4444),timeout=4) as raw:
    with ctx.wrap_socket(raw,server_hostname='relay.example.test') as client:
        assert client.getpeercert()
print('SOLO_TLS both port owners and certificate verified')
SOLO_SSL
options=(--protocol=anyconnect --os=apple-ios --non-inter --passwd-on-stdin
         --servercert="pin-sha256:$pin" --interface=phonevpn --script="$work/connect.sh"
         --resolve=relay.example.test:198.18.9.1 https://relay.example.test:4444)
phase='negative control'
# Refuse an otherwise valid MAIN account before occupying the single slot.
if inside "$prefix-c2" timeout -k 2 16 openconnect --user=fixture1 "${options[@]}" <<< "${secret[1]}" > "$work/rejected.log" 2>&1; then
    exit 1
else
    rc=$?
    [[ $rc == 1 || $rc == 2 ]]
fi
grep -Eiq 'login failed|authentication failed|failed to obtain webvpn cookie|HTTP/[0-9.]+ (401|403)|server rejected' "$work/rejected.log"
if grep -qi 'Established DTLS connection' "$work/rejected.log"; then exit 1; fi
echo 'SOLO_DENIED account valid on baseline not accepted by second service'
phase='admit sole synthetic account'
ip netns exec "$prefix-c2" openconnect --user=fixture2 "${options[@]}" <<< "${secret[2]}" > "$work/client2.log" 2>&1 &
client[2]=$!
for _ in {1..250}; do
    kill -0 "${client[2]}"
    if grep -qi 'Established DTLS connection' "$work/client2.log" && ip -n "$prefix-c2" route get 198.18.9.2 | grep -q 'dev phonevpn'; then break; fi
    sleep .1
done
grep -qi 'Established DTLS connection' "$work/client2.log"
grep -qF 'iOS DTLS downlink checks active' "$work/server-4444.log"
one=$(snapshot 4444)
phase='check scoped forwarding'
for blocked in 198.18.1.1 10.77.66.5; do
    ip -n "$prefix-c2" route add "$blocked/32" dev phonevpn
    ip -n "$prefix-c2" route get "$blocked" | grep -q 'dev phonevpn'
    if inside "$prefix-c2" ping -n -q -I phonevpn -c 1 -W 1 "$blocked" > /dev/null; then
        exit 1
    else
        [[ $? == 1 ]]
    fi
done
echo 'SOLO_BLOCKED trial cannot ping local hub or private forwarded target'
phase='translated trial traffic'
inside "$prefix-c2" ping -n -q -I phonevpn -M do -s 1226 -W 2 -c 2 -i .15 198.18.9.2 | grep -q '2 received'
check_main
sleep 8.5
inside "$prefix-c2" ping -n -q -I phonevpn -M do -s 1226 -W 2 -c 2 -i .15 198.18.9.2 | grep -q '2 received'
after_idle=$(snapshot 4444)
[[ -n $one && $one == "$after_idle" ]]
echo "SOLO_ALLOWED sole account on 4444 over DTLS with source NAT before and after idle"
check_main
phase='stop only the trial daemon'
[[ /proc/$solo_pid/exe -ef "$side/sbin/ocserv" ]]
kill -TERM "$solo_pid"
for _ in {1..200}; do
    if ! kill -0 "$solo_pid" 2>/dev/null; then break; fi
    sleep .1
done
if kill -0 "$solo_pid" 2>/dev/null; then exit 1; fi
wait "$solo_pid" || true
inside "$hub" nft delete table inet oclab4444
check_main
for i in 1 3 4; do
    wait "${probes[i]}"
    grep -q '^100 packets transmitted, 100 received, 0% packet loss' "$work/stream-$i.log"
done
check_main
echo "SOLO_PINGS 300/300 completed during baseline/trial observation"
echo 'SOLO_OK original three DTLS worker IDs, interfaces and IPs preserved, all pings passed after stopping trial'
"""

if __name__ == '__main__':
    shell = fixture()
    subprocess.run(['bash','-n'], check=True, input=shell, text=True)
    if sys.argv[1:]==['--check']:
        sys.exit(0)
    if (sys.argv[1:] or os.geteuid()!=0 or os.getenv('GITHUB_ACTIONS')!='true'
            or os.getenv('RUNNER_ENVIRONMENT')!='github-hosted'):
        raise SystemExit('GitHub-hosted sandbox required')
    subprocess.run(['bash','-c',shell,str(BASE),'mobile-recovery'], check=True)
