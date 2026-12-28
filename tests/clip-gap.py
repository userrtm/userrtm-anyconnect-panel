"""Private 443/4444 transport fixture. There are no actual mobile devices here.
Only the OpenConnect advertised platform varies. No measurements or log files
from an external service. No off-host path from the test namespaces.
"""
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess as sp
import sys
import time

def fixture(mode):
    # Reuse the pinned test setup and teardown. Refuse changed anchors.
    assert mode in ('mobile', 'mobile-recovery', 'mobile-adaptive')
    path = Path('tests/clip-path-lab.sh')
    shell = path.read_text()

    def change(a,b):
        nonlocal shell
        assert shell.count(a)==1, a
        shell = shell.replace(a,b)

    change('mobile-recovery|sleep)', 'mobile-recovery|mobile-adaptive|sleep)')
    change('ocserv -f -d 2 ', 'ocserv -f -d 5 ')
    change('    ip netns exec "$prefix-c$n" openconnect --protocol=anyconnect --os=apple-ios',
           '''    os_id=apple-ios
    if ((n>=3)); then os_id=android; fi
    ip netns exec "$prefix-c$n" openconnect --protocol=anyconnect --os="$os_id"''')
    change('if ((n>=3)); then\n        inside "$hub" tc', 'if ((n>=1)); then\n        inside "$hub" tc')
    shell = shell.replace('delay 35ms','delay 3ms').replace('delay 50ms','delay 90ms')
    assert shell.count('delay 3ms')==2 and shell.count('delay 90ms')==2
    shell = shell[:shell.index("phase='video transfer timings'")] + """
phase='stream pause comparison'
for extra in 0 1000 -1; do
    # Extra TCP-only latency is a sensitivity test, not a measured network value.
    if ((extra<0)); then
        # Both iOS-labelled paths lose only UDP to the client after the pause.
        for n in {1..4}; do
            inside "$prefix-r$n" tc qdisc replace dev public root handle 8: netem delay 90ms
        done
        sleep 2
    elif ((extra>0)); then
        for n in {1..4}; do
            relay="$prefix-r$n"
            inside "$relay" tc qdisc replace dev public root handle 1: prio bands 3 priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1
            inside "$relay" tc qdisc add dev public parent 1:1 handle 10: netem delay 1090ms
            inside "$relay" tc qdisc add dev public parent 1:2 handle 20: netem delay 90ms
            inside "$relay" tc filter add dev public parent 1: protocol ip pref 1 u32 match ip protocol 6 0xff flowid 1:1
        done
    fi
    for n in {1..4}; do
        if ((extra<0 && n>2)); then continue; fi
        inside "$prefix-c$n" python3 -I -u tests/clip-gap.py lane "$work" "$n" "$extra" > "$work/row$n" &
        worker[n]=$!
    done
    for n in {1..4}; do
        if ((extra<0 && n>2)); then kill -0 "${client[n]}"; continue; fi
        wait "${worker[n]}"
        cat "$work/row$n"
        kill -0 "${client[n]}"
    done
done
# Only a count leaves the runner. No logs, credentials or packet captures.
echo "GAP_PATH_MARKERS $(grep -hF 'iOS DTLS downlink checks active' "$work"/server-*.log | wc -l)"
echo "GAP_DONE $CLIP_MODE four connected"
"""
    assert shell.count('inside "$hub" python3 -I -u tests/clip-path.py probe')==0
    sp.run(['bash','-n'],input=shell,text=True,check=True)
    if os.getenv('CHECK_TEMPLATE')=='1':
        return
    assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
    sp.run(['bash','-c',shell,str(path),mode],check=True)

def counters():
    raw=sp.check_output(['nft','-j','list','chain','ip','pause_test','inbound'],text=True)
    data=json.loads(raw)['nftables']
    out=[e['counter']['bytes'] for row in data if 'rule' in row for e in row['rule']['expr'] if 'counter' in e]
    assert len(out)==2
    return out

def lane(root,n,extra):
    name=sp.check_output(['ip','netns','identify'],text=True).strip()
    assert n in (1,2,3,4) and re.fullmatch('clips-[0-9]+-c'+str(n),name)
    assert extra in (-1,0,1000)
    if extra==0:
        sp.run(['nft','-f','-'],check=True,text=True,input='''table ip pause_test {
 chain inbound {
  type filter hook prerouting priority -210; policy accept;
  iifname "mobile" tcp sport { 443, 4444 } ip length > 400 counter
  iifname "mobile" udp sport { 443, 4444 } ip length > 400 counter
 }
}
''')
    body=bytes(range(256))*512
    rows=[]
    tls=ssl.create_default_context(cafile=str(root/'cert'))
    with socket.create_connection(('198.18.9.2',443),timeout=15) as tcp:
        with tls.wrap_socket(tcp,server_hostname='relay.example.test') as stream:
            phases=[('warmup',0),('flow',.25),('pause',8.5),('flow',.25),('pause',8.5),('flow',.25)]
            if extra<0:
                phases=[('warmup',0),('loss',8.5)]
            for tag,gap in phases:
                time.sleep(gap)
                if tag=='loss':
                    sp.run(['nft','-f','-'],check=True,text=True,input='''table ip synthetic_loss {
 chain no_udp {
  type filter hook prerouting priority -250; policy accept;
  iifname "mobile" udp sport { 443, 4444 } counter drop
 }
}
''')
                before=counters()
                start=time.monotonic()
                stream.sendall(b'X')
                data=bytearray(stream.recv(len(body)))
                first=round((time.monotonic()-start)*1000)
                while len(data)<len(body):
                    part=stream.recv(len(body)-len(data))
                    if not part:
                        raise EOFError
                    data.extend(part)
                total=round((time.monotonic()-start)*1000)
                assert data==body
                bt,bu=[z-x for x,z in zip(before,counters())]
                assert bt+bu>=len(body)
                if tag=='loss':
                    counts=sp.check_output(['nft','list','table','ip','synthetic_loss'],text=True)
                    assert re.search(r'counter packets [1-9]',counts) and bu==0 and bt>=len(body)
                    sp.run(['nft','delete','table','ip','synthetic_loss'],check=True)
                if tag!='warmup':
                    rows.append([tag,first,total,bt,bu])
    print("GAP_RESULT",json.dumps(dict(version=os.environ['CLIP_MODE'],platform='ios' if n<3 else 'android',
          port=443 if n%2 else 4444,extra_tcp_ms=extra,rows=rows)))
    # rows = [phase, first byte ms, whole 128 KiB ms, outer TCP bytes, outer UDP bytes].
    # Counts >400 B exclude most control traffic but may include retransmissions or probes.

if __name__=='__main__':
    if len(sys.argv)==2:
        fixture(sys.argv[1])
    else:
        assert len(sys.argv)==5 and sys.argv[1]=='lane'
        lane(Path(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]))
