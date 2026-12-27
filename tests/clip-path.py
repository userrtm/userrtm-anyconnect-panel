"""Private lab only. Synthetic TLS transfers and second-by-second interruption signatures.
A requested 6s fault is an experimental input. It is not a measurement of user traffic.
"""
import asyncio as aio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import socket
import ssl
import statistics
import subprocess as sp
import sys
import time

CLOCK = time.monotonic
DEST = '198.18.9.2'
DATA = bytes(range(256))*512
LANES = (1, 2, 3, 4)
def run(*args, data=None, timeout=8):
    return sp.check_output(args, text=True, timeout=timeout, input=data)

async def origin(root):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(root/'cert', root/'key')
    async def clip(r, w):
        try:
            while await r.read(1):
                w.write(DATA)
                await w.drain()
        except (OSError, EOFError):
            pass
        finally:
            w.close()
    async def pulse(r, w):
        try:
            while await r.read(1):
                w.write(DATA[:1024])
                await w.drain()
        except (OSError, EOFError):
            pass
        finally:
            w.close()
    c = await aio.start_server(clip, DEST, 443, ssl=tls)
    p = await aio.start_server(pulse, DEST, 9001)
    await aio.gather(c.serve_forever(),p.serve_forever())

def outer_flow():
    values = json.loads(run('nft','-j','list','chain','ip','outer_clip','received'))
    counters=[e['counter']['bytes'] for v in values['nftables'] if 'rule' in v
              for e in v['rule']['expr'] if 'counter' in e]
    assert len(counters)==2
    return counters

async def clips(root,tag):
    # Outer data in the isolated client namespace, before VPN decapsulation.
    # This establishes when larger TCP packets are present alongside DTLS.
    if tag=='start':
        run('nft','-f','-', data='''table ip outer_clip {
 chain received {
  type filter hook prerouting priority -210; policy accept;
  iifname "mobile" tcp sport { 443, 4444 } ip length > 400 counter
  iifname "mobile" udp sport { 443, 4444 } ip length > 400 counter
 }
}
''')
    runs=[]
    previous=outer_flow()
    tls = ssl.create_default_context(cafile=str(root/'cert'))
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    cold, warm, first, mss = [], [], [], []
    for _ in range(3 if tag=='idle' else 10):
        if tag=='idle':
            await aio.sleep(8.5)
            previous=outer_flow()
        start = CLOCK()
        r,w = await aio.open_connection(DEST,443,ssl=tls,server_hostname='relay.example.test')
        mss.append(w.get_extra_info('socket').getsockopt(socket.IPPROTO_TCP,socket.TCP_MAXSEG))
        for series in (cold,warm):
            w.write(b'X')
            await w.drain()
            head = await r.readexactly(1)
            if series is cold:
                first.append(round((CLOCK()-start)*1000))
            assert head + await r.readexactly(len(DATA)-1) == DATA
            series.append(round((CLOCK()-start)*1000))
            start = CLOCK()
        w.close()
        await w.wait_closed()
        current=outer_flow()
        sizes=[b-a for b,a in zip(current,previous)]
        assert sum(sizes)>=len(DATA)
        runs.append([cold[-1],warm[-1],*sizes])
        previous=current
    return dict(pairs_cold_warm_tcpBytes_udpBytes=runs,cold_ms=statistics.median(cold),first_ms=statistics.median(first),
                warm_ms=statistics.median(warm),peak_ms=max(cold+warm),
                over2s=sum(v>=2000 for v in cold+warm),tcp_maxseg=sorted(set(mss)))

async def burst(start, mode):
    # Independent connections on an evenly spaced schedule. No retries by this script.
    arrived, elapsed, failed = [], [], []
    async def fetch():
        r,w = await aio.open_connection(DEST,9001)
        try:
            w.write(b'X')
            await w.drain()
            assert await r.readexactly(1024)==DATA[:1024]
        finally:
            w.close()
    async def sample(i):
        when=i*.2
        if mode=='client_queue' and 3<=when<9:
            when=9
        await aio.sleep(max(0,start+when-CLOCK()))
        begin=CLOCK()
        try:
            await aio.wait_for(fetch(),timeout=13)
            arrived.append(CLOCK()-start)
            elapsed.append(round((CLOCK()-begin)*1000))
        except (TimeoutError,OSError):
            failed.append(i)
    await aio.gather(*(sample(i) for i in range(60)))
    arrived.sort()
    gaps=[round(1000*(b-a)) for a,b in zip(arrived,arrived[1:])]
    assert arrived and arrived[0]<2.5 and arrived[-1]>10
    return dict(max_gap_ms=max(gaps),slow_ge_2s=sum(v>=2000 for v in elapsed),
                failed=len(failed),peak_ms=max(elapsed),peak_completions_1s=max(
                    sum(t<=x<t+1 for x in arrived) for t in arrived))

def probe(root, prefix):
    def ns(suffix,*args,**kw):
        return run('ip','netns','exec',prefix+suffix,*args,**kw)
    def launch(i,phase,*args):
        return json.loads(ns('-c'+str(i),sys.executable,'-I',__file__,phase,str(root),*args,timeout=82))
    def inventory():
        users=[]
        for port in (443,4444):
            users.extend(json.loads(run('occtl','-s',root/f'control-{port}','--json','show','users')))
        ids={u['Username']:(u['ID'],u['IPv4'],u.get('raw_connected_at')) for u in users if u['State']=='connected'}
        assert set(ids)=={'fixture'+str(i) for i in LANES}
        return ids
    def output(label,results):
        for i in LANES:
            print('CLIP',os.environ['CLIP_MODE'],label,'port',443 if i%2 else 4444,
                  'extra_wg_rtt_ms',0 if i<=2 else 70,json.dumps(results[i].result(),sort_keys=True),flush=True)
        assert before==inventory(), 'VPN session changed'
    before=inventory()
    # Only count synthetic TCP SYNs received at the hub. No payload capture.
    config = 'table ip seen_syn {\n chain inbound {\n  type filter hook prerouting priority -215; policy accept;\n'
    for i in LANES:
        config += '  ip saddr '+before['fixture'+str(i)][1]+' tcp dport 9001 tcp flags & syn == syn counter\n'
    run('nft','-f','-', data=config+' }\n}\n')
    def syn_counts():
        values = json.loads(run('nft','-j','list','chain','ip','seen_syn','inbound'))
        counters=[e['counter']['packets'] for v in values['nftables'] if 'rule' in v
                  for e in v['rule']['expr'] if 'counter' in e]
        assert len(counters)==4
        return dict(zip(LANES,counters))
    def wgbytes():
        return {i:tuple(map(int,ns('-r'+str(i),'wg','show','userrtm','transfer').split()[1:])) for i in LANES}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for extra in (0,70):
            if extra:
                run('tc','qdisc','add','dev','backend','root','netem','delay','35ms')
                ns('-o','tc','qdisc','add','dev','content','root','netem','delay','35ms')
            base=wgbytes()
            output('origin_rtt_'+str(extra),{i:pool.submit(launch,i,'clips','continue' if extra else 'start') for i in LANES})
            after=wgbytes()
            for i in LANES:
                assert after[i][0]-base[i][0]>=20*len(DATA) and after[i][1]>base[i][1]
            if extra:
                output('idle_8500',{i:pool.submit(launch,i,'clips','idle') for i in LANES})
                run('tc','qdisc','del','dev','backend','root')
                ns('-o','tc','qdisc','del','dev','content','root')
        # One condition at a time on the same four paths. All addresses are synthetic.
        for mode in ('clean','client_queue','dtls_down','dtls_up','wg_down','wg_up','origin_down'):
            start=CLOCK()+1
            futures={i:pool.submit(launch,i,'burst',str(start),mode) for i in LANES}
            time.sleep(max(0,start+3-CLOCK()))
            at3=syn_counts()
            if mode not in ('clean','client_queue'):
                with ExitStack() as cleanup:
                    for i in LANES:
                        port=443 if i%2 else 4444
                        suffix,rule={
                            'dtls_down':('-c'+str(i),'iifname "mobile" udp sport '+str(port)),
                            'dtls_up':('-r'+str(i),'iifname "public" udp dport '+str(port)),
                            'wg_down':('-r'+str(i),'iifname "uplink" udp sport 51821'),
                            'wg_up':('-h','iifname "wan'+str(i)+'" udp dport 51821'),
                            'origin_down':('-h','iifname "backend" ip daddr '+before['fixture'+str(i)][1]+' tcp sport 9001')
                        }[mode]
                        name='clip'+str(i)
                        rules='table ip '+name+' {\n chain cut {\n  type filter hook prerouting priority -200; policy accept;\n  '+rule+' counter drop\n }\n}\n'
                        ns(suffix,'nft','-f','-',data=rules)
                        cleanup.callback(ns,suffix,'nft','delete','table','ip',name)
                    time.sleep(max(0,start+9-CLOCK()))
                    for i in LANES:
                        suffix={'dtls_down':'-c'+str(i),'dtls_up':'-r'+str(i),
                                'wg_down':'-r'+str(i),'origin_down':'-h','wg_up':'-h'}[mode]
                        counters=ns(suffix,'nft','list','table','ip','clip'+str(i))
                        assert re.search(r'counter packets [1-9]',counters), 'No simulated loss on '+mode
            time.sleep(max(0,start+9-CLOCK()))
            at9=syn_counts()
            time.sleep(max(0,start+10-CLOCK()))
            at10=syn_counts()
            print('CLIP_SYN',os.environ['CLIP_MODE'],mode,'lanes (443,4444,443+70,4444+70)',
                  'before6s',[at9[i]-at3[i] for i in LANES],'next1s',[at10[i]-at9[i] for i in LANES])
            output(mode,futures)

if __name__=='__main__':
    role=sys.argv[1]
    root=Path(sys.argv[2])
    ns=run('ip','netns','identify').strip()
    assert re.fullmatch(r'clips-[0-9]+-(h|o|c[1-4])',ns)
    if role=='origin' and ns.endswith('-o'):
        aio.run(origin(root))
    elif role=='probe' and ns==sys.argv[3]+'-h':
        probe(root,sys.argv[3])
    elif role=='clips' and '-c' in ns:
        print(json.dumps(aio.run(clips(root,sys.argv[3]))))
    elif role=='burst' and '-c' in ns:
        print(json.dumps(aio.run(burst(float(sys.argv[3]),sys.argv[4]))))
    else:
        raise SystemExit('wrong lab namespace')
