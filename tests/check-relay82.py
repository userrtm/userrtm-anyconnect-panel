"""Isolated Ubuntu VM check for an existing connection and new worker selection."""
from pathlib import Path
import json, os, runpy, socket, ssl, subprocess, sys, tempfile, time
from contextlib import closing, contextmanager

assert os.geteuid() == 0
assert (os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted' and os.environ.get('GITHUB_ACTIONS') == 'true'
        or 'userrtm.hub26=1' in Path('/proc/cmdline').read_text().split())
assert sys.argv[1] == '/usr/local/sbin/ocserv-panel-helper'
h = runpy.run_path(sys.argv[1])['ios_relay'].__globals__
identity = h['_engine_service']()
pid = identity[0]
base, new = h['_RELAY_BASE'], h['_RELAY_NEW']
original = h['_RELAY_DROP'].read_bytes()
print('Worker selector', Path('/proc', pid, 'exe').readlink(), flush=True)
assert h['_relay_check']() == (identity, False)

# Match the mount namespace inherited by the sudo helper in ocserv-panel.service.
# The offline guest has no panel data directories, so those two paths are optional.
PANEL = [
    '/usr/bin/systemd-run', '--quiet', '--wait', '--collect', '--pipe',
    '-p', 'ProtectSystem=strict', '-p', 'ProtectHome=yes', '-p', 'PrivateTmp=yes',
    '-p', 'ReadWritePaths=-/var/lib/ocserv-panel /etc/ocserv -/etc/ocserv-panel /run',
    '/usr/bin/python3', '-I',
]

@contextmanager
def offline_release():
    # Only the disposable VM's copy is patched. Both the CLI and the isolated
    # service must read the real test worker without a network or /root access.
    helper = Path(sys.argv[1])
    assert not helper.is_symlink() and helper.stat().st_uid == 0
    source = helper.read_bytes()
    marker = b"if __name__ == '__main__':\n"
    assert source.count(marker) == 1
    with tempfile.TemporaryDirectory(prefix='relay-test-', dir='/run') as temp:
        worker = Path(temp) / 'worker'
        write = h['write_config_file']
        write(worker, Path('/root/relay-worker82').read_bytes(), 0o600)
        override = f"def _relay_download():\n    return Path({str(worker)!r}).read_bytes()\n\n"
        try:
            write(helper, source.replace(marker, override.encode() + marker), 0o755)
            yield
        finally:
            write(helper, source, 0o755)
            assert helper.read_bytes() == source

def request(action):
    result = subprocess.run(PANEL + [sys.argv[1]], text=True, capture_output=True,
                            input=json.dumps(dict(op='ios_relay', action=action)), timeout=90)
    assert result.returncode == 0, (action, result.stdout, result.stderr)
    response = json.loads(result.stdout)
    assert response['ok'] is True
    return response['data']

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

# A regression to doing the writes directly in the panel must actually fail.
subprocess.run(PANEL + ['-c', 'import os, sys; assert all(os.statvfs(p).f_flag & os.ST_RDONLY for p in sys.argv[1:])',
                        str(new.parent.parent), str(h['_RELAY_HISTORY']), str(h['_RELAY_DROP'].parent)],
               check=True, timeout=30)
with offline_release():
    assert request('status')['eligible']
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
