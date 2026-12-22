"""The fixed capacity repair must never bypass the release lock or restart a VPN."""
import fcntl
import os
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed
from test_attribution37 import diagnose
from test_tunnel_policy import ONE, customer, hub


REQUEST = {'op': 'raise_capacity', 'confirm': '16-to-64'}
ACTIVE = ['systemctl', 'is-active', '--quiet', 'ocserv.service']
HUP = ['systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service']
SOURCE = (b'# max-clients = 16\r\n\tmax-clients \t=\t16  # keep 16\r\nmax-same-clients = 1\r\n'
          b'auth-timeout = 240\r\nrate-limit-ms = 100\r\n# BEGIN UserrTM ingress vhosts\r\n'
          b'[vhost:first.test]\r\nmax-same-clients = 3\r\n[vhost:second.test]\r\nmax-clients = 16')
TARGET = SOURCE.replace(b'=\t16', b'=\t64')
OK = SimpleNamespace(returncode=0)
FAIL = SimpleNamespace(returncode=1, stderr='private VPN configuration', stdout='')


@pytest.fixture
def host(installed):
    h = installed
    h.CONFIG.write_bytes(SOURCE)
    h.CONFIG.chmod(0o640)
    return h


def backups(h):
    return list(h.CONFIG.parent.glob('ocserv.conf.backup.*'))


@pytest.mark.parametrize('before,limit', [(16, 64), (16, 100), (64, 100)])
def test_change_preserves_bytes_and_checks_before_reloading_only_once(host, before, limit):
    h = host
    payload = dict(REQUEST, confirm=f'{before}-to-{limit}')
    source = SOURCE.replace(b'=\t16', f'=\t{before}'.encode())
    target = SOURCE.replace(b'=\t16', f'=\t{limit}'.encode())
    h.CONFIG.write_bytes(source)
    device = h.USER_CONFIG_DIR / 'alice'
    device.write_bytes(b'max-same-clients = 3\n')
    calls = []

    def run(args, timeout):
        calls.append(args[:2])
        if args[:3] == ['ocserv', '-t', '-c']:
            staged = h.Path(args[3])
            assert staged != h.CONFIG and staged.read_bytes() == target
            assert h.CONFIG.read_bytes() == source and not backups(h)
        elif args == HUP:
            backup, = backups(h)
            assert backup.read_bytes() == source and backup.stat().st_mode & 0o777 == 0o600
            assert h.CONFIG.read_bytes() == target
        else:
            assert args == ACTIVE
        return OK

    h.run = run
    assert h.locked_action(payload) == {'changed': True, 'ocserv_max_clients': limit}
    assert h.CONFIG.stat().st_mode & 0o777 == 0o640
    assert h.vpn_config_limits()['ocserv_max_clients'] == limit
    assert h.locked_action(payload) == {'changed': False, 'ocserv_max_clients': limit}
    assert len(backups(h)) == 1 and device.read_bytes() == b'max-same-clients = 3\n'
    assert calls == [ACTIVE[:2], ['ocserv', '-t'], HUP[:2], ACTIVE[:2]]


@pytest.mark.parametrize('before,confirm', [(64, '16-to-100'), (16, '64-to-100'), (100, '16-to-64')])
def test_stale_capacity_change_is_rejected(host, before, confirm):
    source = f'max-clients = {before}'
    host.CONFIG.write_text(source)
    host.run = Mock()
    with pytest.raises(ValueError, match='^capacity_changed$'):
        host.locked_action(dict(REQUEST, confirm=confirm))
    assert host.CONFIG.read_text() == source and not backups(host)
    host.run.assert_not_called()


@pytest.mark.parametrize('bad', [
    {'op': 'raise_capacity'}, dict(REQUEST, confirm=True), dict(REQUEST, confirm='16-to-101'),
    dict(REQUEST, confirm='100-to-64'), dict(REQUEST, confirm='16-to-064'),
    dict(REQUEST, confirm=['16-to-100']), dict(REQUEST, confirm={}),
    dict(REQUEST, gateway='first.test'), dict(REQUEST, path='/tmp/x'), dict(REQUEST, value=64),
])
def test_confirmation_is_exact(host, bad):
    with pytest.raises(ValueError, match='^capacity_invalid$'):
        host.locked_action(bad)
    assert host.CONFIG.read_bytes() == SOURCE and not backups(host)


@pytest.mark.parametrize('text', [
    'max-clients = 100', 'max-clients=0', 'max-clients=15', 'max-clients = 016',
    '# max-clients=16', 'max-clients=16 32', 'max-clients=16\nmax-clients=16',
    'max-clients=16\nMAX-CLIENTS=20', '[vhost:test]\nmax-clients=16',
    '# BEGIN UserrTM ingress vhosts\nmax-clients=16', 'max-clients=16\x00',
])
def test_non_default_ambiguous_or_vhost_only_settings_never_change(host, text):
    host.CONFIG.write_text(text)
    with pytest.raises(ValueError, match='^capacity_changed$'):
        host.locked_action(REQUEST)
    assert host.CONFIG.read_text() == text and not backups(host)


def test_update_in_progress_excludes_repair(host):
    with host.CONFIG_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(RuntimeError, match='^capacity_busy$'):
            host.locked_action(REQUEST)
    assert host.CONFIG.read_bytes() == SOURCE and not backups(host)


@pytest.mark.parametrize('kind', ['symlink', 'hardlink', 'writable', 'lock_link', 'invalid_encoding'])
def test_unsafe_input_is_rejected(host, kind, tmp_path):
    h = host
    path = tmp_path / 'other'
    if kind == 'symlink':
        h.CONFIG.rename(path)
        h.CONFIG.symlink_to(path)
    elif kind == 'hardlink':
        os.link(h.CONFIG, path)
    elif kind == 'writable':
        h.CONFIG.chmod(0o666)
    elif kind == 'lock_link':
        h.CONFIG_LOCK.symlink_to(h.CONFIG)
    else:
        h.CONFIG.write_bytes(SOURCE + b'\xff')
    original = h.CONFIG.read_bytes()
    with pytest.raises(RuntimeError, match='^capacity_failed$'):
        h.locked_action(REQUEST)
    assert h.CONFIG.read_bytes() == original and not backups(h)


@pytest.mark.parametrize('responses,restored,error', [
    ([FAIL], False, 'capacity_failed'),
    ([OK, FAIL], False, 'capacity_failed'),
    ([OK, subprocess.TimeoutExpired('ocserv', 7)], False, 'capacity_failed'),
    ([OK, OK, FAIL, OK, OK], True, 'capacity_failed'),
    ([OK, OK, OK, FAIL, OK, OK], True, 'capacity_failed'),
    ([OK, OK, FAIL, FAIL], True, 'capacity_rollback_failed'),
])
def test_validation_reload_and_recovery_errors_are_sanitized(host, responses, restored, error):
    host.run = Mock(side_effect=responses)
    with pytest.raises(RuntimeError, match=f'^{error}$'):
        host.locked_action(REQUEST)
    assert host.CONFIG.read_bytes() == SOURCE
    assert bool(backups(host)) == restored
    calls = [c.args[0] for c in host.run.call_args_list]
    assert calls.count(HUP) == (2 if restored else 0)
    assert all(c in (HUP, ACTIVE) or c[:3] == ['ocserv', '-t', '-c'] for c in calls)


def test_competing_file_change_during_validation_is_preserved(host):
    def validate(_):
        host.CONFIG.write_bytes(TARGET)
    host.run = Mock(return_value=OK)
    host.config_check = validate
    with pytest.raises(RuntimeError, match='^capacity_changed$'):
        host.locked_action(REQUEST)
    assert host.CONFIG.read_bytes() == TARGET and not backups(host)
    host.run.assert_called_once_with(ACTIVE, timeout=5)


def test_failed_backup_is_never_followed_by_a_write(host):
    host.run = Mock(return_value=OK)
    host.write_config_file = Mock(side_effect=OSError('private resource'))
    with pytest.raises(RuntimeError, match='^capacity_failed$'):
        host.locked_action(REQUEST)
    assert host.CONFIG.read_bytes() == SOURCE
    assert host.write_config_file.call_count == 1
    assert host.write_config_file.call_args.args[0] != host.CONFIG


@pytest.mark.parametrize('name', ['ocserv', 'ocserv-main', 'ocserv-worker'])
def test_only_main_ocserv_process_is_sampled(host, name, tmp_path):
    process = tmp_path / '55'
    process.mkdir()
    (process / 'comm').write_text(name + '\n')
    (process / 'limits').write_text('Max open files     256     2048     files\n')
    (process / 'fd').mkdir()
    (process / 'fd' / '12').touch()
    path = host.Path
    host.Path = lambda value: tmp_path if value == '/proc' else path(value)
    report = host.vpn_file_limits('55')
    assert report == ({} if name == 'ocserv-worker' else {'ocserv_open_files': 1, 'ocserv_open_files_max': 256})


def test_capacity_action_hint_only_for_genuine_local_exit(hub):
    assert hub.gateway_checks({'local_exit': True, 'ocserv_max_clients': 16}) == {}
    assert diagnose(hub, ONE, [])['local_exit'] is True
    registry = hub.load_tunnels()
    registry['gateways'][ONE]['applied']['target'] = 'f' * 24
    hub.load_tunnels = lambda: registry
    assert 'local_exit' not in diagnose(hub, ONE, [])
