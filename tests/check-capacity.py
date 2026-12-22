"""Verify the reloaded ocserv at its full 100-session limit in the isolated lab."""
import json
import os
import runpy
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path


MOBILE = 'userrtm-test-capacity'
TARGETS = {f'198.18.54.{i}': f'load{i}' for i in range(1, 101)}
SIZE = 4096


def inventory():
    """Wait for occtl to report DTLS on every worker, including the last login."""
    dtls = runpy.run_path('helper/panel-traffic')['dtls_session']
    control = Path(os.environ['USERRTM_TEST_DIR']) / 'control'
    for _ in range(30):
        raw = subprocess.check_output(['occtl', '-s', str(control), '--json', 'show', 'users'], timeout=5)
        connected = [row for row in json.loads(raw) if row.get('State') == 'connected']
        workers = {row['Username']: (row['ID'], row['IPv4']) for row in connected if dtls(row)}
        if len(connected) == 100 and set(workers) == set(TARGETS.values()):
            assert len({address for _, address in workers.values()}) == 100
            assert len({worker for worker, _ in workers.values()}) == 100
            return workers
        time.sleep(.15)
    raise AssertionError(f'Expected 100 workers, got {len(connected)} connected, {len(workers)} DTLS')


def exchange(port):
    with ExitStack() as stack:
        pending = []
        for address in TARGETS:
            sock = stack.enter_context(socket.create_connection((address, port), timeout=10))
            payload = os.urandom(SIZE)
            sock.sendall(payload)
            pending.append((sock, payload))
        for sock, payload in pending:
            assert stack.enter_context(sock.makefile('rb')).read(SIZE) == payload


def serve(listener, workers):
    # No response until all 100 application connections are open together.
    # Check each client's source against its actual VPN address on the server.
    with ExitStack() as stack:
        streams = {}
        for _ in TARGETS:
            stream, (peer, _) = listener.accept()
            stack.enter_context(stream)
            stream.settimeout(10)
            name = TARGETS[stream.getsockname()[0]]
            assert name not in streams and workers[name][1] == peer
            streams[name] = stream
        for stream in streams.values():
            data = stack.enter_context(stream.makefile('rb')).read(SIZE)
            assert len(data) == SIZE
            stream.sendall(data)


def test_capacity():
    before = inventory()
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind(('0.0.0.0', 0))
        listener.settimeout(15)
        listener.listen()
        server = pool.submit(serve, listener, before)
        subprocess.run(['ip', 'netns', 'exec', MOBILE, sys.executable, __file__,
                        str(listener.getsockname()[1])], check=True, timeout=60)
        server.result()
    assert inventory() == before, 'A VPN session changed during the payload test'
    print(f'100 concurrent OpenConnect DTLS sessions verified, {SIZE} bytes each way per client via WireGuard.')


if __name__ == '__main__':
    namespace = subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip()
    if len(sys.argv) == 1:
        assert namespace == 'userrtm-test-hub'
        test_capacity()
    else:
        assert namespace == MOBILE
        exchange(int(sys.argv[1]))
