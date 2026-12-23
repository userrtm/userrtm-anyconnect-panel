"""Loopback-only panel diagnostics. No real service or process may be signalled."""
import fcntl
import os
import signal
import socket
import ssl
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, certificate, load


@pytest.fixture
def panel_watch(tmp_path):
    h = load('helper/ocserv-panel-helper', 'config_check')
    hub = load('scripts/tunnel-hub.py', 'monitor_panel')
    for key in ('HEALTH_DB', 'PANEL_CERTIFICATE', 'VPN_DOMAIN', 'BACKUP_STATUS', 'RESTORE_STATUS',
                'CONFIG_LOCK', 'CUSTOMER_LOCK', 'TELEGRAM_BACKUP'):
        h[key] = tmp_path / key
    root = tmp_path / 'panel'
    root.mkdir()
    (root / 'VERSION').write_text('1.8.57')
    h['VPN_DOMAIN'].write_text(NAME)
    h['PANEL_CERTIFICATE'].write_text('mock')
    unit = tmp_path / 'ocserv-panel.service'
    argv = (f'{root}/.venv/bin/gunicorn --workers 2 --bind 0.0.0.0:8443 '
            '--certfile /etc/ocserv-panel/tls/fullchain.pem --keyfile /etc/ocserv-panel/tls/privkey.pem app:app')
    unit.write_text('[Service]\nUser=ocserv-panel\nExecStart=' + argv + '\n')
    proc = tmp_path / 'proc' / '24'
    proc.mkdir(parents=True)
    (proc / 'cwd').symlink_to(root)
    (root / '.venv/bin').mkdir(parents=True)
    (root / '.venv/bin/python3').symlink_to(sys.executable)
    (proc / 'exe').symlink_to(sys.executable)
    (proc / 'cmdline').write_bytes(('\0'.join([f'{root}/.venv/bin/python3', *argv.split()]) + '\0').encode())
    service = (f'MainPID=24\nActiveState=active\nSubState=running\nFragmentPath={unit}\n'
               'User=ocserv-panel\nExecMainStartTimestampMonotonic=1000000\n')
    state = SimpleNamespace(now=10000, h=h, hub=hub, jobs='', service=service, signal=Mock(),
                            raw_probe=hub['panel_probe'], proc=proc, unit=unit)

    def command(cmd, op, *args, **kwargs):
        assert cmd == 'systemctl' and op in ('list-units', 'show')
        if op == 'show':
            assert args[0] == 'ocserv-panel.service'
        return SimpleNamespace(stdout=state.jobs if op == 'list-units' else state.service)

    def tick(status='timeout', dt=16, confirmation=None):
        state.now += dt
        hub['panel_probe'] = Mock(side_effect=[status, confirmation or status])
        hub['monitor_panel'](h)
        with h['health_database']() as (_, data):
            return data['panel_watch']

    def enable(value=True):
        with h['health_database']() as (_, data):
            data.update(panel_watch_enabled=value, panel_watch_epoch=data.get('panel_watch_epoch', 0) + 1)

    state.tick, state.enable = tick, enable
    proc_os = Mock(wraps=os)
    proc_os.pidfd_open = Mock(side_effect=lambda pid: os.open(os.devnull, os.O_RDONLY))
    for attr in ('O_CREAT', 'O_WRONLY', 'O_NONBLOCK', 'O_NOFOLLOW'):
        setattr(proc_os, attr, getattr(os, attr))
    hub.update(PANEL_ROOT=root, PANEL_UNIT=unit, PANEL_PROC=proc.parent, PANEL_UPDATE_STATUS=tmp_path / 'update',
               time=SimpleNamespace(time=lambda: state.now, monotonic=lambda: state.now),
               signal=SimpleNamespace(pidfd_send_signal=state.signal, SIGHUP=signal.SIGHUP),
               os=proc_os, command=Mock(side_effect=command))
    return state


def test_repeated_local_timeouts_require_explicit_bool_and_good_baseline(panel_watch):
    p = panel_watch
    for value in (None, False, 1, 'true', True):
        p.enable(value)
        if value is not True:
            p.tick('ok')
        for _ in range(5):
            result = p.tick()
            assert result['status'] == 'timeout' and result['action'] is None
    p.signal.assert_not_called()
    p.hub['command'].assert_not_called()


def test_only_confirmed_failed_web_workers_once_per_incident_and_hour(panel_watch):
    p = panel_watch
    p.enable()
    p.tick('ok')
    assert p.tick()['count'] == 1
    assert p.tick(dt=3)['count'] == 1
    assert p.tick(dt=100)['count'] == 1
    assert p.tick()['count'] == 2
    p.signal.assert_not_called()
    result = p.tick()
    assert result['action'] == 'reloaded' and result['latched'] and result['attempt'] == p.now
    assert p.hub['panel_probe'].call_count == 2
    assert p.signal.call_count == 1 and p.signal.call_args.args[1] == signal.SIGHUP
    p.hub['os'].pidfd_open.assert_called_once_with(24)
    p.enable(False)
    p.enable()
    p.tick('ok')
    for _ in range(4):
        assert p.tick()['latched']
    p.tick('ok')
    assert not p.tick('ok')['latched']
    for _ in range(4):
        p.tick()
    assert p.signal.call_count == 1
    p.tick('ok', dt=3601)
    p.tick()
    p.tick()
    p.signal.side_effect = ProcessLookupError()
    assert p.tick()['action'] == 'failed'
    assert p.tick(dt=3601)['latched']
    assert p.signal.call_count == 2


@pytest.mark.parametrize('status', ['tls', 'refused', 'http', 'unknown', 'ok'])
def test_non_timeout_or_recovered_during_confirmation_never_reloads(panel_watch, status):
    p = panel_watch
    p.enable()
    p.tick('ok')
    p.tick()
    p.tick()
    result = p.tick(confirmation=status)
    assert result['status'] == status and result['action'] == 'deferred'
    for _ in range(4):
        p.tick(status)
    p.signal.assert_not_called()


@pytest.mark.parametrize('block', ['update', 'backup', 'restore', 'job', 'inactive', 'changed', 'process',
                                   'queued', 'young', 'race', 'busy', 'other_cert', 'wrong_exe'])
def test_maintenance_and_unknown_process_or_changed_setting_fail_closed(panel_watch, block):
    p = panel_watch
    p.enable()
    p.tick('ok')
    p.tick()
    p.tick()
    with p.h['CONFIG_LOCK'].open('a') as lock:
        if block == 'update':
            p.hub['PANEL_UPDATE_STATUS'].write_text('{"phase":"running"}')
        if block == 'backup':
            p.h['BACKUP_STATUS'].write_text('{"phase":"running"}')
        if block == 'restore':
            p.h['RESTORE_STATUS'].write_text('{"phase":"queued"}')
        if block == 'job':
            p.jobs = 'userrtm-panel-backup.service loaded active running'
        if block == 'inactive':
            p.service = p.service.replace('State=active', 'State=inactive')
        if block == 'changed':
            p.service = p.service.replace('ocserv-panel.service', 'ocserv.service')
        if block == 'process':
            (p.proc / 'cmdline').write_bytes(b'/usr/sbin/ocserv\0')
        if block == 'wrong_exe':
            (p.proc / 'exe').unlink()
            (p.proc / 'exe').symlink_to(p.unit)
        if block == 'queued':
            p.service += 'Job=340\n'
        if block == 'young':
            p.service = p.service.replace('Monotonic=1000000', f'Monotonic={p.now * 1000000}')
        if block == 'race':
            p.hub['os'].pidfd_open.side_effect = lambda pid: (p.enable(False), os.open(os.devnull, os.O_RDONLY))[1]
        if block == 'busy':
            fcntl.flock(lock, fcntl.LOCK_EX)
        if block == 'other_cert':
            p.h['PANEL_CERTIFICATE'].write_text('changed')
        assert not p.tick().get('attempt')
    p.signal.assert_not_called()


def test_unit_cannot_redirect_probe(panel_watch):
    p = panel_watch
    old = p.unit.read_text()
    for replacement in ('8.8.8.8:8443', '0.0.0.0:443', '127.0.0.1:65536', '127.0.0.1:8443 app:other'):
        p.unit.write_text(old.replace('0.0.0.0:8443', replacement))
        assert p.tick()['status'] == 'unknown'
        p.hub['panel_probe'].assert_not_called()


@pytest.mark.parametrize(('reply', 'expected'), [(b'200 OK\r\n\r\n{"version":"1.8.57"}', 'ok'),
                                                 (b'503 Unavailable\r\n\r\n{}', 'http'),
                                                 (b'200 OK\r\n\r\n{"version":"old"}', 'http'),
                                                 (None, 'tls')])
def test_local_https_requires_correct_leaf_and_version(panel_watch, reply, expected, tmp_path):
    p = panel_watch
    import time
    p.hub['time'] = time
    leaf, key = certificate(tmp_path / 'server', NAME)
    p.h['PANEL_CERTIFICATE'] = certificate(tmp_path / 'other', NAME)[0] if not reply else leaf
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(leaf, key)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(4)
        p.unit.write_text(p.unit.read_text().replace(':8443', f':{listener.getsockname()[1]}'))
        requests = []

        def serve():
            conn, _ = listener.accept()
            with conn:
                try:
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        requests.append(tls.recv(4096))
                        tls.sendall(b'HTTP/1.1 ' + reply)
                except ssl.SSLError:
                    assert not reply

        worker = threading.Thread(target=serve)
        worker.start()
        assert p.raw_probe(p.hub['panel_target'](p.h)) == expected
        worker.join(timeout=4)
        assert not worker.is_alive()
        if reply:
            assert requests == [b'GET /_local_health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n']
        else:
            assert not requests


def test_hub_sync_and_vpn_monitor_still_run_if_panel_diagnostics_fail(panel_watch):
    p = panel_watch
    record = Mock(return_value=False)
    p.h.update(read_tunnel_hub=Mock(return_value=True), fast_expiry_sweep=Mock(), record_vpn_health=record)
    p.hub.update(synchronize_hub=Mock(), timer_samples=Mock(return_value=[]),
                 monitor_panel=Mock(side_effect=OSError()), automatic_recovery=Mock())
    p.hub['timer_sync'](p.h)
    p.hub['monitor_panel'].assert_called_once()
    record.assert_called_once_with([])
    p.hub['automatic_recovery'].assert_not_called()


def test_stale_gateway_reports_are_never_panel_timeout_evidence(panel_watch):
    p = panel_watch
    p.enable()
    p.h.update(read_tunnel_hub=Mock(return_value=True), fast_expiry_sweep=Mock(), record_vpn_health=Mock(return_value=False))
    p.hub.update(synchronize_hub=Mock(), timer_samples=Mock(return_value=[{'error': 'stale'}]),
                 panel_probe=Mock(return_value='ok'), automatic_recovery=Mock())
    for _ in range(5):
        p.now += 16
        p.hub['timer_sync'](p.h)
    with p.h['health_database']() as (_, data):
        assert data['panel_watch']['status'] == 'ok' and data['panel_watch']['count'] == 0
    assert p.h['record_vpn_health'].call_count == 5
    p.hub['command'].assert_not_called()
    p.signal.assert_not_called()
