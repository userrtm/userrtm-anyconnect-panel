"""One-way, paced inner UDP downlink from the isolated hub to all five lab clients."""
from concurrent.futures import ThreadPoolExecutor
import json
import random
import re
import socket
import subprocess
import sys
import time


HUB = '198.18.1.1'
SIZES = (64, 1200)
PASSES = 3
PER_SIZE = 4
ROUND = SIZES * PER_SIZE
STREAM = ROUND * PASSES


def packet(client, seq):
    # Reproducible, varied test bytes. A crossed relay or corrupt packet fails.
    return bytes([seq]) + random.Random((client << 8) | seq).randbytes(STREAM[seq] - 1)


def receive(client, port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((HUB, port))
        sock.send(bytes([client]))  # One registration, no further polls or acknowledgments.
        deadline = time.monotonic() + 3
        seen = set()
        while len(seen) < len(STREAM):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                data = sock.recv(2048)
            except TimeoutError:
                break
            assert data and data[0] < len(STREAM) and data == packet(client, data[0]), 'Invalid downlink'
            seen.add(data[0])
        return sorted(seen)


def report(seen):
    seqs = set(seen)
    assert seqs <= set(range(len(STREAM))), 'Invalid downlink index'
    rounds = []
    for r in range(PASSES):
        received = [STREAM[s] for s in seqs if s // len(ROUND) == r]
        counts = [received.count(size) for size in SIZES]
        assert min(counts) >= PER_SIZE - 1, f'UDP pass {r+1}: packets by size {counts}'
        rounds.append(counts)
    return rounds, sum(STREAM[s] for s in seqs)


def stream(prefix, before):
    assert re.fullmatch('five-[0-9]+', prefix)
    assert subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip() == prefix + '-h'
    assert set(before) == set(range(1, 6))

    def client(i, port):
        output = subprocess.check_output(['ip', 'netns', 'exec', f'{prefix}-c{i}', sys.executable,
                                          '-I', __file__, str(i), str(port)], timeout=6)
        return json.loads(output)

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, ThreadPoolExecutor(max_workers=5) as pool:
        sock.bind((HUB, 0))
        sock.setsockopt(socket.IPPROTO_IP, getattr(socket, 'IP_MTU_DISCOVER', 10), 2)
        sock.settimeout(4)
        jobs = {i: pool.submit(client, i, sock.getsockname()[1]) for i in before}
        addresses = {}
        for _ in jobs:
            data, peer = sock.recvfrom(2048)
            assert len(data) == 1 and data[0] in jobs and data[0] not in addresses
            assert peer[0] == before[data[0]]['IPv4'], 'Wrong UDP registration source'
            addresses[data[0]] = peer
        for seq in range(len(STREAM)):
            for i, peer in addresses.items():
                sock.sendto(packet(i, seq), peer)
            time.sleep(.02)
        return {i: report(job.result()) for i, job in jobs.items()}


if __name__ == '__main__':
    relay, port = map(int, sys.argv[1:])
    ns = subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip()
    if relay not in range(1, 6) or not re.fullmatch(f'five-[0-9]+-c{relay}', ns):
        raise SystemExit('Not inside a lab client')
    print(json.dumps(receive(relay, port)))
