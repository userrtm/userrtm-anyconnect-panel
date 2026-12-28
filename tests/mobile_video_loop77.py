"""Simulate paced video segments over an inner TCP connection in five private labs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import random
import re
import socket
import subprocess
import sys
import time

HUB = '198.18.1.1'
SEGMENTS = 180
SIZE = 256 * 1024


def segment(peer, seq):
    return random.Random(peer * 65536 + seq).randbytes(SIZE)


def client(index, port):
    with socket.create_connection((HUB, port), timeout=10) as sock:
        sock.sendall(bytes([index]))
        with sock.makefile('rb') as data:
            for seq in range(SEGMENTS):
                assert data.read(SIZE) == segment(index, seq), 'Missing or corrupt test segment'
                sock.sendall(bytes([seq]))


def sustained(prefix, before):
    assert re.fullmatch('five-[0-9]+', prefix)
    assert subprocess.check_output(['ip','netns','identify'],text=True).strip() == prefix + '-h'
    assert set(before) == set(range(1, 6))

    def consumer(index, port):
        subprocess.run(['ip','netns','exec',f'{prefix}-c{index}',sys.executable,'-I',__file__,
                        str(index), str(port)], timeout=SEGMENTS+45, check=True)

    with ThreadPoolExecutor(max_workers=5) as pool, ExitStack() as stack:
        listener = stack.enter_context(socket.socket())
        listener.bind((HUB, 0))
        listener.settimeout(8)
        listener.listen()
        jobs = [pool.submit(consumer,i,listener.getsockname()[1]) for i in before]
        peers = {}
        for _ in jobs:
            s, addr = listener.accept()
            stack.enter_context(s)
            s.settimeout(6)
            i, = s.recv(1)
            assert i in before and i not in peers and addr[0] == before[i]['IPv4']
            peers[i] = s
        start = time.monotonic()
        worst = 0.
        for seq in range(SEGMENTS):
            time.sleep(max(0, start + seq - time.monotonic()))
            tick = time.monotonic()
            for i, s in peers.items():
                s.sendall(segment(i, seq))
            for s in peers.values():
                assert s.recv(1) == bytes([seq])
            worst = max(worst, time.monotonic()-tick)
        for job in jobs:
            job.result()
        assert time.monotonic()-start >= SEGMENTS-1
        print(f'{len(peers)} streams, {SEGMENTS} verified segments of {SIZE} bytes each, slowest group {worst:.3f}s')


if __name__ == '__main__':
    i, port = map(int, sys.argv[1:])
    ns = subprocess.check_output(['ip','netns','identify'],text=True).strip()
    assert 1 <= i <= 5 and re.fullmatch(f'five-[0-9]+-c{i}', ns)
    client(i, port)
