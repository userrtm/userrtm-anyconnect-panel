"""Isolated Ubuntu VM check for an existing connection and new worker selection."""
from pathlib import Path
import os, runpy, socket, ssl, sys, time
from contextlib import closing

assert os.geteuid() == 0
assert (os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted' and os.environ.get('GITHUB_ACTIONS') == 'true'
        or 'userrtm.hub26=1' in Path('/proc/cmdline').read_text().split())
assert sys.argv[1] == '/usr/local/sbin/ocserv-panel-helper'
h = runpy.run_path(sys.argv[1])['ios_relay'].__globals__
identity = h['_engine_service']()
pid = identity[0]
base, new = h['_RELAY_BASE'], h['_RELAY_NEW']
original = h['_RELAY_DROP'].read_bytes()
payload = Path('/root/relay-worker82').read_bytes()
h['_relay_download'] = lambda: payload
print('Worker selector', Path('/proc', pid, 'exe').readlink(), flush=True)
assert h['_relay_check']() == (identity, False)

def request(action):
    return h['ios_relay'](dict(op='ios_relay', action=action))

def children():
    return set(Path('/proc', pid, 'task', pid, 'children').read_text().split())

def connect(expected):
    before = children()
    cert = runpy.run_path('/usr/local/sbin/userrtm-tunnel-hub')['lineage']('entry5.example.test')
    ctx = ssl.create_default_context(cafile=str(cert / 'fullchain.pem'))
    sock = ctx.wrap_socket(socket.create_connection(('127.0.0.1', 29443), timeout=5),
                           server_hostname='entry5.example.test')
    for _ in range(50):
        for child in children()-before:
            item = Path('/proc', child, 'exe')
            if item.exists() and item.samefile(expected):
                return sock, item
        time.sleep(.02)
    raise AssertionError('No new worker at ' + str(expected))

def read(sock):
    sock.sendall(b'GET / HTTP/1.1\r\nHost: entry5.example.test\r\nConnection: close\r\n\r\n')
    assert sock.recv(256).startswith(b'HTTP/')

old, old_exe = connect(base)
with closing(old):
    result = request('install')
    assert result['active'] and request('status')['backup'] == result['backup']
    assert (h['_RELAY_HISTORY'] / 'ios-relay' / result['backup'] / 'ocserv-worker').read_bytes() == base.read_bytes()
    assert h['_relay_check']() == (identity, True)
    assert old_exe.samefile(base)
    read(old)
fresh, fresh_exe = connect(new)
with closing(fresh):
    assert not request('rollback')['active']
    assert h['_relay_check']() == (identity, False)
    assert fresh_exe.samefile(new)
    read(fresh)
with closing(connect(base)[0]) as restored:
    read(restored)
assert original == h['_RELAY_DROP'].read_bytes()
print('New sessions picked up both workers. Previous TLS sessions continued without a daemon restart.')
