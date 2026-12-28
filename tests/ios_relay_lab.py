"""Destructive test fixture ONLY for a disposable offline QEMU initramfs.

Run one case per boot with tests/ios_lab_vpn.py, the project's tunnel scripts,
and two separate ocserv workers in the guest. No real accounts or public IPs.
"""

import itertools
import json
import os
import runpy
import select
import shutil
import socket
import struct
import subprocess
import time
from pathlib import Path

DIRECT, TUNNEL = '198.51.100.1', '192.0.2.1'


def verify(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def run(ns, args, data=None):
    cmd = (['ip', 'netns', 'exec', ns] if ns else []) + args.split()
    return subprocess.run(cmd, check=True, input=data, text=True, stdout=subprocess.PIPE, timeout=10).stdout


def guard():
    verify(
        os.geteuid() == 0
        and Path('/proc/1/exe').resolve().name in ('sh', 'dash')
        and Path.cwd() == Path('/work')
        and Path('_entrypoint').is_file()
        and Path('/sys/class/dmi/id/sys_vendor').read_text().strip() == 'QEMU'
        and Path('/proc/1/comm').read_text().strip() in {'init', 'sh'}
        and not run('', 'ip netns list').strip()
        and all(n.startswith(('ifb', 'dummy', 'lo')) for _, n in socket.if_nameindex()),
        'Use an empty offline QEMU initramfs',
    )


def network():
    guard()
    for ns in ('hub', 'relay', 'phone'):
        run('', f'ip netns add {ns}')
        run(ns, 'ip link set lo up')
    for ns1, dev1, ns2, dev2, prefix in (
        ('relay', 'wan', 'phone', 'mobile', '192.0.2'),
        ('hub', 'direct', 'phone', 'node', '198.51.100'),
        ('hub', 'backhaul', 'relay', 'backhaul', '203.0.113'),
    ):
        run('', f'ip link add {dev1} netns {ns1} type veth peer name {dev2} netns {ns2}')
        for ns, dev, end in [(ns1, dev1, 1), (ns2, dev2, 2)]:
            run(ns, f'ip addr add {prefix}.{end}/24 dev {dev}')
            run(ns, f'ip link set {dev} up')
    run('relay', 'sysctl -qw net.ipv4.ip_forward=1')
    os.umask(0o077)
    pub = {}
    for ns, dev, addr in [('hub', 'userrtm-hub', '10.78.0.1'), ('relay', 'userrtm', '10.78.0.2')]:
        secret = run(ns, 'wg genkey')
        pub[ns] = run(ns, 'wg pubkey', secret).strip()
        key = Path('/tmp') / (ns + '.key')
        key.write_text(secret)
        run(ns, f'ip link add {dev} type wireguard')
        run(ns, f'wg set {dev} private-key {key} listen-port 51821')
        key.unlink()
        run(ns, f'ip addr add {addr}/24 dev {dev}')
        run(ns, f'ip link set {dev} mtu 1420 up')
    run('hub', f'wg set userrtm-hub peer {pub["relay"]} allowed-ips 10.78.0.2/32')
    run('relay', f'wg set userrtm peer {pub["hub"]} allowed-ips 10.78.0.1/32 endpoint 203.0.113.1:51821')
    for ns in ('relay', 'hub'):
        run(ns, 'tc qdisc add dev backhaul root netem delay 3ms')
    agent, hub = runpy.run_path('tunnel-agent.py'), runpy.run_path('tunnel-hub.py')
    run(
        'relay',
        'nft -f -',
        agent['hub_rules']('wan', {'address': '10.78.0.2', 'tcp_port': 443, 'udp_port': 443}),
    )
    run(
        'hub',
        'nft -f -',
        hub['access_rules'](443, 443) + 'add element ip userrtm_hub registered_peers { 10.78.0.2 }\n',
    )
    print(run('relay', 'ping -4 -n -W 2 -i 0.1 -c 4 10.78.0.1').splitlines()[-1], flush=True)


def profile(direct, scenario):
    """Same access RTT on both paths. Delay only short uplink control datagrams.
    Model loss plus a long delayed response, not an observed DPD capture.
    """
    fault = scenario in ('late', 'tcp', 'slow', 'uplink', 'queue')
    phone = 'node' if direct else 'mobile'
    edge, public = ('hub', 'direct') if direct else ('relay', 'wan')
    if scenario == 'queue':
        # Stress the rollback transport separately. A slow outer TCP path
        # is a hypothesis, not a reconstruction of application packet traces.
        run(edge, f'tc qdisc add dev {public} root handle 1: prio bands 3 priomap ' + '0 ' * 16)
        run(edge, f'tc qdisc add dev {public} parent 1:1 handle 10: netem delay 75ms')
        run(edge, f'tc qdisc add dev {public} parent 1:3 handle 30: netem delay 1960ms')
        run(
            edge,
            f'tc filter add dev {public} parent 1: protocol ip prio 1 u32 '
            'match ip protocol 6 0xff match ip sport 443 0xffff flowid 1:3',
        )
    else:
        run(edge, f'tc qdisc add dev {public} root handle 1: netem delay 75ms')
    run('phone', f'tc qdisc add dev {phone} root handle 1: prio bands 3 priomap ' + '0 ' * 16)
    uplink = '2359ms' if scenario == 'uplink' else '75ms'
    run('phone', f'tc qdisc add dev {phone} parent 1:1 handle 10: netem delay {uplink}')
    short = '2359ms' if fault else '75ms'
    run('phone', f'tc qdisc add dev {phone} parent 1:3 handle 30: netem delay {short}')
    for priority, size in enumerate(['0x0038 0xfff8', '0x0040 0xfff0'], 1):
        run(
            'phone',
            f'tc filter add dev {phone} parent 1: protocol ip prio {priority} u32 '
            f'match ip protocol 17 0xff match ip dport 443 0xffff match u16 {size} at 2 flowid 1:3',
        )
    drop = 'limit rate 1/minute burst 1 packets counter name "lost" drop' if fault else ''
    if scenario == 'double':
        drop = 'limit rate 1/minute burst 2 packets counter name "lost" drop'
    run(
        'hub',
        'nft -f -',
        f"""table ip impair {{
 counter lost {{}}
 chain inbound {{
  type filter hook input priority -10; policy accept;
  udp dport 443 ip length 56-79 counter {drop}
 }}
}}
""",
    )
    run(
        'phone',
        'nft -f -',
        f'''table ip metrics {{
 counter short {{}}
 counter tls {{}}
 counter dtls {{}}
 counter reconnect {{}}
 chain out {{
  type filter hook output priority -5; policy accept;
  oifname "{phone}" udp dport 443 ip length 56-79 counter name "short"
  oifname "{phone}" tcp dport 443 tcp flags & syn == syn counter name "reconnect"
 }}
 chain in {{
  type filter hook input priority -5; policy accept;
  iifname "{phone}" tcp sport 443 ip length > 500 counter name "tls"
  iifname "{phone}" udp sport 443 ip length > 500 counter name "dtls"
 }}
}}
''',
    )


def metrics():
    return {
        row['counter']['name']: row['counter']['packets']
        for ns, table in [('phone', 'metrics'), ('hub', 'impair')]
        for row in json.loads(run(ns, f'nft -j list table ip {table}'))['nftables']
        if 'counter' in row
    }


def endpoint(ns, addr, kind=socket.SOCK_DGRAM):
    # A socket stays in the namespace in which it was opened.
    with open('/proc/self/ns/net') as previous, open('/run/netns/' + ns) as current:
        os.setns(current.fileno(), os.CLONE_NEWNET)
        try:
            sock = socket.socket(socket.AF_INET, kind)
            sock.bind((addr, 0))
            return sock
        finally:
            os.setns(previous.fileno(), os.CLONE_NEWNET)


def stream(local, peer, seconds):
    with endpoint('hub', local) as tx, endpoint('phone', peer) as rx:
        tx.connect(rx.getsockname())
        rx.connect(tx.getsockname())
        seq, got, next_send, stamps = 0, {}, 0, {}
        start = time.monotonic()
        rate = 40
        # Distinguish delayed outer TCP segments from application data loss.
        while time.monotonic() - start < seconds + 6 and len(got) < seconds * rate:
            now = time.monotonic() - start
            if seq < seconds * rate and now >= next_send:
                stamps[seq] = now
                tx.send(struct.pack('!I', seq) + bytes([seq % 251]) * 1196)
                if seq % 10 == 0:
                    rx.send(bytes(90))  # Keep upstream active, even in one-way failure.
                seq += 1
                next_send = seq / rate
            ready = select.select([rx, tx], [], [], 0.005)[0]
            if tx in ready:
                verify(tx.recv(2048) == bytes(90), 'upstream corruption')
            if rx in ready:
                msg = rx.recv(2048)
                (n,) = struct.unpack_from('!I', msg)
                verify(n in stamps and msg[4:] == bytes([n % 251]) * 1196 and n not in got, 'bad payload')
                got[n] = time.monotonic() - start
        verify(seq == seconds * rate, 'send schedule stalled')
        waits = sorted(got.values())
        print(
            'payloads:',
            len(got),
            '/',
            seq,
            'largest arrival gap ms:',
            round(max((b - a for a, b in itertools.pairwise(waits)), default=0) * 1000, 1),
            'received by 13 s:',
            sum(t <= seconds + 1 for t in got.values()),
            'late >200 ms:',
            sum(t - stamps[n] > 0.2 for n, t in got.items()),
            flush=True,
        )

        return got, stamps


def tcp_video(local, peer, seconds):
    """Short, in-order application chunks over a real TCP stream inside the VPN."""
    with (
        endpoint('hub', local, socket.SOCK_STREAM) as server,
        endpoint('phone', peer, socket.SOCK_STREAM) as client,
    ):
        server.listen(1)
        client.settimeout(4)
        server.settimeout(4)
        client.connect(server.getsockname())
        tx, _ = server.accept()
        with tx:
            tx.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            tx.settimeout(3)
            # Emit one application chunk every 200 ms, checking arrival in order.
            size, rate = 4400, 5
            seq, sent, got, pending = 0, {}, {}, bytearray()
            start = time.monotonic()
            while time.monotonic() - start < seconds + 6 and len(got) < seconds * rate:
                now = time.monotonic() - start
                if seq < seconds * rate and now >= seq / rate:
                    sent[seq] = now
                    tx.sendall(bytes([seq]) * size)
                    seq += 1
                if select.select([client], [], [], 0.01)[0]:
                    buf = client.recv(65536)
                    verify(buf, 'TCP closed')
                    pending.extend(buf)
                    while len(pending) >= size:
                        n = len(got)
                        verify(pending[:size] == bytes([n]) * size, 'corrupted TCP stream')
                        got[n] = time.monotonic() - start
                        del pending[:size]
            verify(len(got) == seconds * rate and not pending, 'incomplete application stream')
            gap = max(got[i] - got[i - 1] for i in range(1, len(got)))
            print(
                'TCP chunks',
                len(got),
                'max gap ms',
                round(gap * 1000, 1),
                'gaps >500ms',
                sum(got[i] - got[i - 1] > 0.5 for i in range(1, len(got))),
                'max age ms',
                round(max(got[i] - sent[i] for i in got) * 1000, 1),
                flush=True,
            )
            return got, sent


def main():
    mode, path, scenario = Path('case.txt').read_text().split()
    verify(
        mode in ('old', 'new')
        and path in ('direct', 'tunnel')
        and scenario in ('normal', 'late', 'outage', 'tcp', 'slow', 'uplink', 'queue', 'double'),
        'unknown case',
    )
    network()
    direct = path == 'direct'
    if mode == 'new':
        shutil.copyfile('/opt/ios-fixed-worker', '/usr/sbin/ocserv-worker')
    start_vpn = runpy.run_path('ios_lab_vpn.py')['start_vpn']
    with start_vpn(DIRECT if direct else TUNNEL) as (dev, local, peer):
        print('case', mode, path, scenario, dev, local, peer, flush=True)
        fault = scenario not in ('normal', 'outage')
        profile(direct, scenario)
        if scenario == 'slow':
            # Additional stress: lose the first large segment only if the
            # encrypted download actually takes the outer TCP path.
            run(
                'phone',
                'nft -f -',
                'add rule ip metrics in tcp sport 443 ip length > 500 '
                'limit rate 1/minute burst 1 packets counter drop\n',
            )
        if scenario == 'outage':
            run('phone', 'nft -f -', 'add rule ip metrics in udp sport 443 drop\n')
        send = tcp_video if scenario in ('tcp', 'slow', 'queue') else stream
        got, stamps = send(local, peer, 12)
        counts = metrics()
        print('counters', counts, flush=True)
        verify(counts['reconnect'] == 0, 'reconnect')
        if scenario == 'outage':
            verify(got and min(got.values()) < 8, 'late recovery')
            print('first restored data at seconds', round(min(got.values()), 3), flush=True)
            verify(
                counts['tls'] > 0 and all(n in got for n, t in stamps.items() if t >= 10),
                'real timeout did not recover',
            )
        else:
            verify(len(got) == len(stamps) and counts['dtls'] > 0, 'missing data')
            if fault:
                verify(
                    counts['lost'] == (2 if scenario == 'double' else 1) and counts['short'] >= 2,
                    'missing short response fault',
                )
            expected = fault and (direct or mode == 'old')
            verify(bool(counts['tls']) == expected, 'unexpected TLS use')
            if not direct and mode == 'new' and scenario in ('uplink', 'queue'):
                ordered = sorted(got.values())
                verify(max(b - a for a, b in itertools.pairwise(ordered)) < 0.5, 'extended delivery gap')


if __name__ == '__main__':
    main()
