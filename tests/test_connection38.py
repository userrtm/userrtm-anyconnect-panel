"""Reproduce login interruptions on a temporary WireGuard hub, without a running VPN."""
import fcntl
import io
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from test_tunnel_policy import IP, ONE, TWO, assign, call, connect, customer, hub, installed


@pytest.mark.parametrize('slow', ['maintenance_state', 'service_status'])
def test_slow_dashboard_checks_do_not_refuse_a_simultaneous_login(hub, slow):
    h = hub
    assign(h, ONE, 'alice')
    entered, release = threading.Event(), threading.Event()

    def check():
        entered.set()
        assert release.wait(5)
        return {'observed': True}

    h.service_logs = lambda: {'logs': ''}
    h.maintenance_state = h.service_status = lambda: {}
    setattr(h, slow, check)
    snapshot = h.snapshot

    def protected(meta, **kwargs):
        # Account provisioning and tunnel policy must still see a consistent snapshot.
        with h.CUSTOMER_LOCK.open('a') as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return snapshot(meta, **kwargs)

    h.snapshot = protected
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(call, h, 'state')
        try:
            assert entered.wait(3)
            assert connect(h, 'alice', ONE)
            assert not connect(h, 'alice', TWO)
        finally:
            release.set()
        result = future.result(timeout=3)
    assert result['service' if slow == 'service_status' else 'settings']['observed']
    assert result['users'][0]['tunnel'] == ONE


def test_periodic_sweep_preserves_port_qualified_peers_and_closes_wrong_ingress(hub):
    h = hub
    assign(h, ONE, 'alice')
    rows = [
        {'IP': IP[ONE] + ':54123'},
        {'Remote IP': '[::ffff:' + IP[ONE] + ']:49875'},
        {'IP': '::ffff:' + IP[ONE], 'vhost': TWO},
        {'vhost': ONE.upper() + '.'},
        {'IP': IP[TWO] + ':43210', 'vhost': ONE},
        {'Remote IP': '[::ffff:' + IP[TWO] + ']:41307', 'vhost': ONE},
        {'IP': 'malformed', 'vhost': ONE},
    ]
    closed = []

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps([
                dict(row, Username='alice', State='connected', ID=i) for i, row in enumerate(rows, 1)
            ]))
        assert args[:-1] == ['occtl', 'disconnect', 'id']
        closed.append(args[-1])
        return SimpleNamespace(returncode=0)

    h.run = control
    call(h, 'expire')
    assert closed == ['5', '6', '7']


def test_periodic_inventory_timeout_keeps_revocations_and_limits_lock_wait(hub):
    h = hub
    assign(h, ONE, 'alice')
    h.sys.stderr = io.StringIO()
    meta = h.load_meta()
    meta['pending_revocations'] = ['removed']
    h.save_meta(meta)
    deadlines = []

    def timeout_inventory(args, timeout):
        assert args == ['occtl', '--json', 'show', 'users']
        deadlines.append(timeout)
        raise subprocess.TimeoutExpired('occtl', timeout)

    h.run = timeout_inventory
    call(h, 'expire')
    assert len(deadlines) == 2 and sum(deadlines) < 2
    assert h.load_meta()['pending_revocations'] == ['removed']
    assert connect(h, 'alice', ONE)


def test_local_hostname_discovery_reads_leaf_sans_without_spawning_under_lock(installed, tmp_path):
    h = installed
    path = tmp_path / 'live' / TWO / 'fullchain.pem'
    path.parent.mkdir(parents=True)
    h.CONFIG.write_text(f'server-cert = "{path}"\n')
    h.VPN_DOMAIN.write_text('configured.example.test')

    def pem(*names):
        args = ['openssl', 'req', '-x509', '-nodes', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1',
                '-days', '1', '-subj', '/CN=unused.example.test', '-keyout', str(tmp_path / 'key.pem')]
        if names:
            args += ['-addext', 'subjectAltName=' + ','.join('DNS:' + name for name in names)]
        return subprocess.run(args, check=True, capture_output=True).stdout

    path.write_bytes(pem(ONE, '*.example.test') + pem(TWO))
    assert call(h, 'customers')['settings']['primary_host'] == ONE
    path.write_bytes(pem(ONE, 'configured.example.test'))
    assert h.get_settings()['domain'] == 'configured.example.test'
    path.write_bytes(pem(ONE, TWO, 'configured.example.test'))
    assert h.get_settings()['domain'] == TWO
    path.write_bytes(pem())
    assert h.get_settings()['domain'] == TWO
    path.write_bytes(b'bad pem')
    assert h.get_settings()['domain'] == TWO
