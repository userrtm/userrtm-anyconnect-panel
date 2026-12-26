"""Simulate a stalled outer DTLS path on the five isolated Linux clients.

The inner stream uses short, paced UDP datagrams so no client-side TCP
retransmission timer masks the server's fallback delay. This tests the tunnel,
not a public video service.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import random
import re
import socket
import subprocess
import sys
import time


HUB = '198.18.1.1'
PROBES = 70
BURSTS = 3
PER_BURST = 32
TOTAL = PROBES + BURSTS * PER_BURST
SIZE = 1200
FILTER = '''table ip video68 {
    counter lost {}
    counter via_tcp {}
    chain down {
        type filter hook input priority -5; policy accept;
        iifname "mobile" udp sport 443 counter name "lost" drop
        iifname "mobile" tcp sport 443 counter name "via_tcp"
    }
    chain up {
        type filter hook output priority -5; policy accept;
        oifname "mobile" udp dport 443 drop
    }
}
'''


def packet(relay, seq):
    return bytes([seq]) + random.Random(relay * 256 + seq).randbytes(SIZE - 1)


def receive(relay, port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((HUB, port))
        sock.send(bytes([relay]))
        seen = {}
        deadline = time.monotonic() + 16
        while TOTAL - 1 not in seen:
            sock.settimeout(max(.01, deadline - time.monotonic()))
            data = sock.recv(2048)
            arrived = time.monotonic()
            assert arrived < deadline, 'Downlink timed out'
            assert len(data) == SIZE and data[0] < TOTAL and data == packet(relay, data[0]), 'Bad frame'
            seen.setdefault(data[0], arrived)
        return min(seen.values()), sorted(seen)


def report(result, start, counters):
    first, seen = result
    assert 0 < first - start < 8, 'No timely TCP fallback'
    assert set(range(PROBES, TOTAL)) <= set(seen), 'Incomplete video burst'
    assert counters['lost']['packets'] > 0, 'No outer DTLS drops'
    size = SIZE * (TOTAL - PROBES)
    assert counters['via_tcp']['bytes'] >= size, 'Missing outer TLS traffic'
    return first - start, counters['lost']['packets'], size


def exercise(prefix, before):
    if (not re.fullmatch('five-[0-9]+', prefix) or set(before) != set(range(1, 6)) or
            subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip() != prefix + '-h'):
        raise RuntimeError('Not inside the five-relay lab')

    def command(i, *args, data=None, timeout=5):
        return subprocess.check_output(['ip', 'netns', 'exec', f'{prefix}-c{i}', *args],
                                       input=data, timeout=timeout, text=True)

    def receiver(i, port):
        return json.loads(command(i, sys.executable, '-I', __file__, str(i), str(port), timeout=19))

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server, \
            ThreadPoolExecutor(max_workers=5) as pool, ExitStack() as filters:
        server.bind((HUB, 0))
        server.settimeout(4)
        jobs = {i: pool.submit(receiver, i, server.getsockname()[1]) for i in before}
        peers = {}
        for _ in jobs:
            data, peer = server.recvfrom(2048)
            assert len(data) == 1 and data[0] in jobs and data[0] not in peers
            assert peer[0] == before[data[0]]['IPv4'], 'Wrong video registration source'
            peers[data[0]] = peer

        started = {}
        for i in peers:
            started[i] = time.monotonic()
            command(i, 'nft', '-f', '-', data=FILTER)
            filters.callback(command, i, 'nft', 'delete', 'table', 'ip', 'video68')
        # All filtering stays in place through the last burst and the counter reads.
        for seq in range(TOTAL):
            for i, peer in peers.items():
                server.sendto(packet(i, seq), peer)
            time.sleep(.1 if seq < PROBES or (seq - PROBES + 1) % PER_BURST == 0 else .012)

        results = {}
        for i, job in jobs.items():
            received = job.result()
            rules = json.loads(command(i, 'nft', '-j', 'list', 'table', 'ip', 'video68'))
            counts = {c['name']: c for row in rules['nftables'] if (c := row.get('counter'))}
            results[i] = report(received, started[i], counts)
        return results


if __name__ == '__main__':
    relay, port = map(int, sys.argv[1:])
    ns = subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip()
    if relay not in range(1, 6) or not re.fullmatch(f'five-[0-9]+-c{relay}', ns):
        raise SystemExit('Not inside a lab client')
    print(json.dumps(receive(relay, port)))
