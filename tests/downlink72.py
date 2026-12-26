"""One-way DTLS loss in the disposable five-relay lab, with a working uplink."""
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
SIZE = 1200
WINDOW = 14
LIMIT = 10
FILTER = '''table ip downlink72 {
    counter lost {}
    counter via_tcp {}
    counter uplink {}
    counter reconnect {}
    chain down {
        type filter hook input priority -5; policy accept;
        iifname "mobile" udp sport 443 counter name "lost" drop
        iifname "mobile" tcp sport 443 counter name "via_tcp"
    }
    chain up {
        type filter hook output priority -5; policy accept;
        oifname "mobile" udp dport 443 counter name "uplink"
        oifname "mobile" tcp dport 443 tcp flags & syn == syn counter name "reconnect"
    }
}
'''


def packet(relay, seq):
    return bytes([relay, seq]) + random.Random(relay * 256 + seq).randbytes(SIZE - 2)


def receive(relay, port):
    # Keep sending even when the echo stops. This keeps the server's UDP
    # receive timestamp fresh throughout the downstream failure.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((HUB, port))
        seen = {}
        seq = 0
        send_at = time.monotonic()
        deadline = send_at + 22
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= send_at:
                sock.send(packet(relay, seq))
                seq += 1
                send_at = now + .1
            sock.settimeout(max(.001, send_at - time.monotonic()))
            try:
                data = sock.recv(2048)
            except TimeoutError:
                continue
            if data == b'done':
                return sorted(seen.items())
            assert len(data) == SIZE and data == packet(relay, data[1]), 'Invalid downlink'
            seen.setdefault(data[1], time.monotonic())
        raise AssertionError('No end of TLS stream')


def report(sent, received, started, counts):
    seen = dict(received)
    assert counts['lost']['packets'] > 0, 'No DTLS dropped'
    assert not counts['reconnect']['packets'], 'New TLS connection'
    assert len(sent) >= 100 and counts['uplink']['bytes'] >= (len(sent) - 2) * SIZE, 'Missing DTLS uplink'
    times = [0, *sorted(sent.values()), WINDOW]
    assert max(b - a for a, b in zip(times, times[1:])) < 1, 'Upstream stalled'
    assert seen and seen.keys() <= sent.keys(), 'Unexpected echo sequence'
    first = min(seen.values()) - started
    assert 0 < first < LIMIT, 'No timely TLS fallback'
    steady = {seq for seq, elapsed in sent.items() if elapsed >= LIMIT}
    assert len(steady) >= 25 and steady <= seen.keys(), 'Incomplete TLS stream'
    assert counts['via_tcp']['bytes'] >= len(seen) * SIZE, 'Missing outer TLS traffic'
    return first, counts['lost']['packets'], len(sent), len(seen)


def exercise(prefix, before):
    if (os.environ.get('LAB_RECOVERY') != '1' or not re.fullmatch('five-[0-9]+', prefix)
            or set(before) != set(range(1, 6))
            or subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip() != prefix + '-h'):
        raise RuntimeError('Not inside the five-relay recovery lab')

    def command(i, *args, data=None, timeout=5):
        return subprocess.check_output(['ip', 'netns', 'exec', f'{prefix}-c{i}', *args],
                                       input=data, timeout=timeout, text=True)

    def client(i, port):
        return json.loads(command(i, sys.executable, '-I', __file__, str(i), str(port), timeout=25))

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server, \
            ThreadPoolExecutor(max_workers=5) as pool, ExitStack() as filters:
        server.bind((HUB, 0))
        jobs = {i: pool.submit(client, i, server.getsockname()[1]) for i in before}
        peers = {}

        def uplink(wait):
            server.settimeout(wait)
            data, peer = server.recvfrom(2048)
            assert len(data) == SIZE and data == packet(data[0], data[1]), 'Invalid uplink'
            i = data[0]
            assert i in before and peer[0] == before[i]['IPv4'], 'Wrong tunnel address'
            assert peers.setdefault(i, peer) == peer, 'Client socket changed'
            return i, data

        deadline = time.monotonic() + 4
        while len(peers) < len(jobs):
            remaining = deadline - time.monotonic()
            assert remaining > 0, 'Missing clients'
            uplink(remaining)
        for i in peers:
            command(i, 'nft', '-f', '-', data=FILTER)
            filters.callback(command, i, 'nft', 'delete', 'table', 'ip', 'downlink72')
        # Ignore registrations queued before all five filters took effect.
        while True:
            try:
                uplink(0)
            except BlockingIOError:
                break

        sent = {i: {} for i in peers}
        started = time.monotonic()
        while (remaining := started + WINDOW - time.monotonic()) > 0:
            try:
                i, data = uplink(remaining)
            except TimeoutError:
                break
            sent[i][data[1]] = time.monotonic() - started
            server.sendto(data, peers[i])
        for peer in peers.values():
            server.sendto(b'done', peer)
        results = {}
        for i, job in jobs.items():
            received = job.result()
            rules = json.loads(command(i, 'nft', '-j', 'list', 'table', 'ip', 'downlink72'))
            counts = {c['name']: c for row in rules['nftables'] if (c := row.get('counter'))}
            results[i] = report(sent[i], received, started, counts)
        return results


if __name__ == '__main__':
    relay, port = map(int, sys.argv[1:])
    ns = subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip()
    if (os.environ.get('LAB_RECOVERY') != '1' or relay not in range(1, 6)
            or not re.fullmatch(f'five-[0-9]+-c{relay}', ns)):
        raise SystemExit('Not inside a recovery lab client')
    print(json.dumps(receive(relay, port)))
