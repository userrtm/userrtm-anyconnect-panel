"""Simulate the ocserv upgrade boundary separately from the panel upgrade."""
import json
from pathlib import Path
from subprocess import CompletedProcess, CalledProcessError

import pytest

import update_panel as update
from test_update_safety import installation


def legacy():
    return ('tcp-port = 443\nudp-port = 444\nmtu = 1290\n# udp-port = 443\n' +
            ''.join(f'[vhost:gw{n}.example.test]\n  udp-port = "444" # copy\n'
                    f'server-cert = /custom/cert{n}.pem\ndns = 192.0.2.{n}\nmtu = 1280\n'
                    for n in range(1, 6))).encode()


@pytest.fixture
def runner(installation, monkeypatch):
    state = dict(version='OpenConnect VPN Server 1.6.1', pid='0', fail=None, calls=[])
    update.CONFIG.write_bytes(legacy())

    def command(*args, **kwargs):
        if args[1] == '--version':
            return CompletedProcess(args, 0, stdout='', stderr=state['version'])
        if args[0] == 'systemctl':
            assert args[1:] == ('show', '-p', 'MainPID', '--value', 'ocserv.service')
            return CompletedProcess(args, 0, stdout=state['pid'])
        assert args[1:3] == ('-t', '-c')
        path = Path(args[3])
        if path != update.CONFIG:
            assert path.stat().st_mode & 0o777 == 0o600
        state['calls'].append((args[0], path, path.read_bytes()))
        if state['fail'] == len(state['calls']):
            raise CalledProcessError(1, args)
        return CompletedProcess(args, 0)
    monkeypatch.setattr(update, 'command', command)
    return state


@pytest.mark.parametrize('version,removed', [('1.3.0', 0), ('1.6.1', 5)])
def test_check_does_not_change_config_or_publish_secrets(installation, runner, capsys, version, removed):
    runner['version'] = '  ocserv v' + version
    installation.cli('--check-ocserv', '/opt/test/sbin/ocserv')
    assert json.loads(capsys.readouterr().out) == dict(version=version, udp_copies_removed=removed, vhosts=5)
    (binary, temp, content), = runner['calls']
    assert binary == '/opt/test/sbin/ocserv' and not temp.exists()
    assert content.count(b'udp-port = "444"') == 5 - removed
    assert update.CONFIG.read_bytes() == legacy()
    assert not list(update.CONFIG.parent.glob('*.mtu-backup.*'))


def test_prestart_preserves_network_overrides_and_backs_up_original_once(runner):
    update.mtu_guard()
    expected = legacy().replace(b'  udp-port = "444" # copy\n', b'')
    assert update.CONFIG.read_bytes() == expected
    assert [row[2] for row in runner['calls']] == [expected, expected]
    update.mtu_guard()
    assert len(runner['calls']) == 2
    backup, = update.CONFIG.parent.glob('*.mtu-backup.*')
    assert backup.read_bytes() == legacy() and backup.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize('fail', [1, 2])
def test_bad_candidate_or_failed_recheck_preserves_original(runner, fail):
    runner['fail'] = fail
    with pytest.raises(CalledProcessError):
        update.mtu_guard()
    assert update.CONFIG.read_bytes() == legacy()


def test_no_migration_with_old_unknown_or_running_daemon(runner):
    runner['version'] = 'ocserv 1.3.0'
    update.mtu_guard()
    runner['version'] = 'GnuTLS 3.8.6'
    update.mtu_guard()
    with pytest.raises(ValueError, match='identify'):
        update.check_ocserv('ocserv')
    runner.update(version='ocserv 1.6.1', pid='4321')
    with pytest.raises(RuntimeError, match='running'):
        update.mtu_guard()
    assert not runner['calls'] and update.CONFIG.read_bytes() == legacy()


def test_ambiguous_listener_rejected_before_staging(runner):
    conflicting = legacy().replace(b'udp-port = "444"', b'udp-port = 555', 1)
    update.CONFIG.write_bytes(conflicting)
    with pytest.raises(ValueError, match='udp-port'):
        update.mtu_guard()
    with pytest.raises(ValueError, match='udp-port'):
        update.check_ocserv('ocserv')
    assert not runner['calls'] and update.CONFIG.read_bytes() == conflicting
