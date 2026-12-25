"""Simulate loss of a service, a session arriving late, and guard races without root."""
from pathlib import Path
import os
import runpy
import subprocess
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def txn(tmp_path):
    module = runpy.run_path(str(ROOT / 'scripts/ocserv-transition.py'))['trial'].__globals__
    system = tmp_path / 'system'
    system.mkdir()
    target = tmp_path / 'new'
    target.write_bytes(b'new')
    old = system / 'ocserv'
    old.write_bytes(b'old')
    config = tmp_path / 'vpn'
    config.write_bytes(b'original')
    alias = tmp_path / 'local'
    drop = tmp_path / 'units' / '95-service.conf'
    state = tmp_path / 'backups'
    wg = tmp_path / 'wg'
    wg.write_bytes(b'private')
    lock = tmp_path / 'lock'
    helper = {'CUSTOMER_LOCK': lock, 'pack_backup': lambda: b'payload', 'backup_sources': lambda: ()}
    calls = []

    def store(path, data, mode, owner):
        path.write_bytes(data)
        path.chmod(mode)

    def fake_run(*args, **kwargs):
        calls.append(args)
        if args[0] == 'occtl':
            return '[]'
        return ''

    module.update(OLD=old, NEW=target, TOOLS={alias: target}, DROP=drop, STATE=state,
                  config=config, helper=helper, hub={'WG_FILE': wg},
                  updater={'FILES': {}, 'replace_file': store}, trusted=lambda *a, **k: None,
                  health=Mock(), run=fake_run, calls=calls, alias=alias, no_socket_activation=Mock(),
                  validate_original=lambda: (b'original', b'normalized', {'names': ['a.example.test']}),
                  service_property=lambda name: {'MainPID': '0', 'FragmentPath': str(old),
                                                 'DropInPaths': '', 'ActiveState': 'active'}[name])
    # Limit the backup to the sandbox. Never read a developer's real VPN configuration.

    def backup(directory, original, candidate, layout):
        module['write'](directory/'config', original)
        module['write'](directory/'guard.py', b'fixture')
        data = {'files': {str(old): ['binary', module['digest'](old.read_bytes())],
                          str(config): ['config', module['digest'](original), 0o600, 0, 0]},
                'layout': layout, 'candidate': module['digest'](candidate), 'override': module['dropin']().decode()}
        import json
        module['write'](directory/'manifest.json', json.dumps(data).encode())
        return data

    module['save_backup'] = backup
    return module


def stopped(t):
    return sum(c[:2] == ('systemctl', 'stop') for c in t['calls'])


@pytest.mark.parametrize('bad', ['connection', 'backup', 'new-user', 'timer', 'malformed', 'changed'])
def test_guard_armed_only_after_backup_before_stop(txn, bad):
    t = txn
    if bad == 'connection':
        t['require_idle'] = Mock(side_effect=RuntimeError())
    elif bad == 'backup':
        t['save_backup'] = Mock(side_effect=OSError())
    elif bad == 'new-user':
        t['require_idle'] = Mock(side_effect=[None, RuntimeError()])
    elif bad == 'timer':
        t['run'] = Mock(side_effect=['[]', subprocess.TimeoutExpired('systemd-run', 2)])
    elif bad == 'malformed':
        t['run'] = Mock(return_value='{}')
    elif bad == 'changed':
        t['config'].write_bytes(b'drift')
    with pytest.raises((RuntimeError, OSError, subprocess.TimeoutExpired)):
        t['trial']()
    assert not stopped(t) and not os.path.lexists(t['alias']) and not t['DROP'].exists()
    assert t['config'].read_bytes() == (b'drift' if bad == 'changed' else b'original')


def test_failed_health_recovers_without_customer_restore(txn):
    t = txn
    t['health'].side_effect = [RuntimeError('candidate'), None]
    with pytest.raises(RuntimeError, match='candidate'):
        t['trial']()
    assert (t['current']() / 'status').read_text() == 'restored'
    assert not t['alias'].is_symlink() and not t['DROP'].exists()
    assert t['config'].read_bytes() == b'original'
    assert not t['helper']['CUSTOMER_LOCK'].exists()


def test_timer_cannot_disturb_later_trial_or_confirmed_service(txn):
    t = txn
    t['trial']()
    first = t['current']().name
    t['dispatch']('confirm')
    t['dispatch']('expire', first)
    assert stopped(t) == 1
    t['dispatch']('rollback')
    t['trial']()
    t['dispatch']('expire', first)
    assert t['alias'].is_symlink() and t['config'].read_bytes() == b'normalized'
    t['dispatch']('expire', t['current']().name)
    assert not t['alias'].is_symlink() and t['config'].read_bytes() == b'original'


@pytest.mark.parametrize('fault', ['backup', 'old', 'config', 'override', 'alias'])
def test_restore_refuses_unrelated_edits_before_service_stop(txn, fault):
    t = txn
    t['trial']()
    if fault == 'alias':
        t['alias'].unlink()
        t['alias'].write_bytes(b'custom')
    else:
        {'backup': t['current']()/'config', 'old': t['OLD'], 'config': t['config'],
         'override': t['DROP']}[fault].write_bytes(b'custom')
    with pytest.raises(RuntimeError):
        t['dispatch']('rollback')
    assert stopped(t) == 1


def test_recheck_restored_service_without_restart_loop(txn):
    t = txn
    t['trial']()
    t['health'].side_effect = [RuntimeError('peer'), None]
    with pytest.raises(RuntimeError, match='peer'):
        t['dispatch']('expire', t['current']().name)
    t['dispatch']('expire', t['current']().name)
    t['dispatch']('check')
    assert stopped(t) == 2 and (t['current']()/'status').read_text() == 'restored'


def test_unconfirmed_dead_daemon_cannot_be_confirmed(txn):
    t = txn
    t['trial']()
    t['health'].side_effect = RuntimeError('dead')
    with pytest.raises(RuntimeError):
        t['dispatch']('confirm')
    assert (t['current']()/'status').read_text() == 'pending'
