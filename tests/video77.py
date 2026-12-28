"""Size-selective loss, recovery and UDP rebinding in disposable iOS-labelled clients."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
import random
import re
import socket
import subprocess
import sys
import time


HUB = '198.18.1.1'
SMALL, LARGE = 384, 1200
AFFECTED = {1, 2}
SAMPLES = 30
FILTER = '''table ip video77 {
    counter lost {}
    counter small {}
    counter large {}
    counter tcp_data {}
    counter reconnect {}
    chain loss {
        counter name "lost" drop
    }
    chain down {
        type filter hook input priority -5; policy accept;
        iifname "mobile" udp sport 443 ip length > 1284 jump loss
        iifname "mobile" udp sport 443 ip length > 1284 counter name "large"
        iifname "mobile" udp sport 443 ip length 350-800 counter name "small"
        iifname "mobile" tcp sport 443 counter name "tcp_data"
    }
    chain up {
        type filter hook output priority -5; policy accept;
        oifname "mobile" tcp dport 443 tcp flags & syn == syn counter name "reconnect"
    }
}
'''
# A change of mobile NAT port, without closing the existing control socket.
REBIND = '''table ip handoff77 {
    counter moved_out {}
    counter moved_in {}
    counter reconnect {}
    chain out {
        type filter hook output priority -310; policy accept;
        oifname "mobile" tcp dport 443 tcp flags & syn == syn counter name "reconnect"
        oifname "mobile" udp sport ORIGINAL udp dport 443 counter name "moved_out" udp sport set MAPPED
    }
    chain down {
        type filter hook prerouting priority -310; policy accept;
        iifname "mobile" udp sport 443 udp dport MAPPED counter name "moved_in" udp dport set ORIGINAL
    }
}
'''


def packet(relay, seq, size):
    body = random.Random((relay << 16) | seq).randbytes(size - 3)
    return bytes([relay]) + seq.to_bytes(2, 'big') + body


def receive(relay, port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((HUB, port))
        sock.send(bytes([relay]))
        received = {SMALL: set(), LARGE: set()}
        deadline = time.monotonic() + 57
        while time.monotonic() < deadline:
            sock.settimeout(4)
            data = sock.recv(2048)
            if data == b'done':
                return {str(k): sorted(v) for k, v in received.items()}
            seq = int.from_bytes(data[1:3], 'big')
            assert len(data) in received and data == packet(relay, seq, len(data)), 'Wrong video payload'
            received[len(data)].add(seq)
        raise AssertionError('No end of paired video stream')


def check_window(masked, seqs, received, counts):
    assert not counts['reconnect']['packets'], 'New control connection'
    assert counts['small']['packets'] >= SAMPLES, 'Small DTLS frames did not continue'
    assert len(seqs) == SAMPLES
    for size in (SMALL, LARGE):
        assert seqs <= set(received[str(size)]), f'Incomplete {size}-byte stream'
    if masked:
        assert counts['lost']['packets'] and not counts['large']['bytes'], 'No selective DTLS loss'
        assert counts['tcp_data']['bytes'] >= SAMPLES * LARGE, 'No TLS diversion of larger frames'
    else:
        assert not counts['lost']['packets'], 'Unexpected loss'
        assert counts['large']['bytes'] >= SAMPLES * LARGE, 'Large frames did not use DTLS'


def exercise(prefix, before):
    if (os.environ.get('LAB_ADAPTIVE') != '1' or not re.fullmatch('five-[0-9]+', prefix)
            or set(before) != set(range(1, 6))
            or subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip() != prefix + '-h'):
        raise RuntimeError('Not inside the five-relay adaptive lab')

    def command(i, *args, data=None, timeout=5):
        return subprocess.check_output(['ip', 'netns', 'exec', f'{prefix}-c{i}', *args],
                                       input=data, timeout=timeout, text=True)

    def counters(i, table):
        rows = json.loads(command(i, 'nft', '-j', 'list', 'table', 'ip', table))
        return {r['name']: r for obj in rows['nftables'] if (r := obj.get('counter'))}

    def client(i, port):
        return json.loads(command(i, sys.executable, '-I', __file__, str(i), str(port), timeout=60))

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server, \
            ThreadPoolExecutor(max_workers=5) as pool, ExitStack() as filters:
        server.bind((HUB, 0))
        server.setsockopt(socket.IPPROTO_IP, getattr(socket, 'IP_MTU_DISCOVER', 10), 2)
        server.settimeout(4)
        jobs = {i: pool.submit(client, i, server.getsockname()[1]) for i in before}
        peers = {}
        for _ in jobs:
            data, peer = server.recvfrom(1024)
            assert len(data) == 1 and data[0] in jobs and data[0] not in peers
            assert peer[0] == before[data[0]]['IPv4'], 'Wrong tunnel address'
            peers[data[0]] = peer
        for i in peers:
            rules = FILTER if i in AFFECTED else FILTER.replace('counter name "lost" drop', 'return')
            command(i, 'nft', '-f', '-', data=rules)
            filters.callback(command, i, 'nft', 'delete', 'table', 'ip', 'video77')

        seq = 0

        def stream(rounds):
            nonlocal seq
            first = seq
            for _ in range(rounds):
                for i, peer in peers.items():
                    for size in (SMALL, LARGE):
                        server.sendto(packet(i, seq, size), peer)
                seq += 1
                time.sleep(.1)
            return set(range(first, seq))

        # Permit a previously healthy session its 12 s backoff and the new
        # comparison/control/reverse rounds, then verify every paired frame.
        stream(220)
        start = {i: counters(i, 'video77') for i in peers}
        during = stream(SAMPLES)
        middle = {i: counters(i, 'video77') for i in peers}
        for i in AFFECTED:
            command(i, 'nft', 'flush', 'chain', 'ip', 'video77', 'loss')

        # Give even the slow (full-echo) peer time for a midpoint round and
        # two successful full-size recovery samples. Do not reconnect it.
        stream(110)
        restored = {i: counters(i, 'video77') for i in peers}
        after = stream(SAMPLES)
        end = {i: counters(i, 'video77') for i in peers}
        for peer in peers.values():
            server.sendto(b'done', peer)

        for i, job in jobs.items():
            received = job.result()
            assert not end[i]['reconnect']['packets']
            assert bool(end[i]['lost']['packets']) == (i in AFFECTED)
            for masked, seqs, old, new in ((i in AFFECTED, during, start, middle),
                                            (False, after, restored, end)):
                delta = {k: {field: new[i][k][field] - old[i][k][field] for field in ('packets', 'bytes')}
                         for k in old[i]}
                # Selective loss is observed before the stable window. During
                # diversion even the probes may fit, so use the total drops.
                if masked:
                    delta['lost'] = new[i]['lost']
                print(f'relay{i} masked={masked}, paired frames {min(seqs)}-{max(seqs)}, '
                      f'outer packet counts { {k: v["packets"] for k, v in delta.items()} }', flush=True)
                check_window(masked, seqs, received, delta)

    # Move only one client's UDP mapping. Keep its process, TLS socket and
    # VPN address, and check bidirectional DTLS on the new mapping.
    i = 5
    lines = command(i, 'ss', '-Huan', 'dport = :443').splitlines()
    line, = [s for s in lines if s.split()[4].endswith(':443')]
    old_port = int(line.split()[3].rsplit(':', 1)[1])
    assert 1024 <= old_port <= 65535
    new_port = 21221 if old_port != 21221 else 21222
    rules = REBIND.replace('ORIGINAL', str(old_port)).replace('MAPPED', str(new_port))
    command(i, 'nft', '-f', '-', data=rules)
    try:
        command(i, 'ping', '-n', '-q', '-c', '24', '-i', '.2', '-W', '1', HUB, timeout=9)
        moved = counters(i, 'handoff77')
        assert not moved['reconnect']['packets'], 'New TLS socket during NAT change'
        assert min(moved[k]['packets'] for k in ('moved_out', 'moved_in')) >= 15, 'No restored DTLS mapping'
        print('New UDP port delivered bidirectional DTLS on the same connection', flush=True)
    finally:
        command(i, 'nft', 'delete', 'table', 'ip', 'handoff77')


if __name__ == '__main__':
    relay, port = map(int, sys.argv[1:])
    ns = subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip()
    if (os.environ.get('LAB_ADAPTIVE') != '1' or relay not in range(1, 6)
            or not re.fullmatch(f'five-[0-9]+-c{relay}', ns)):
        raise SystemExit('Not inside an adaptive test client')
    print(json.dumps(receive(relay, port)))
