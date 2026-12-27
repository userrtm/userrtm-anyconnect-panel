"""Model opt-in mobile-adaptive maintenance without a real service or timer."""
import json
from unittest.mock import Mock

import pytest

from test_overlay66 import overlay  # noqa: F401
from test_transition65 import stopped, txn  # noqa: F401
from test_transition72 import setup_recovery


def select_adaptive(t, via_oneconnect=True, fault=None):
    setup_recovery(t, via_oneconnect)
    if fault != 'missing':
        t['dispatch']('trial')
        if fault != 'pending':
            t['dispatch']('confirm')
    parent = t['current']()
    old_backup = t['save_backup']
    base = t['STATE'].parent
    target = base / 'adaptive-build' / 'ocserv'
    target.parent.mkdir()
    target.write_bytes(b'adaptive')
    worker = target.with_name('ocserv-worker')
    worker.write_bytes(b'adaptive-worker')

    def backup(directory, *args):
        data = old_backup(directory, *args)
        data['parent'] = parent.name
        for path in (target, worker):
            data['files'][str(path)] = ['adaptive', t['digest'](path.read_bytes())]
        t['write'](directory / 'manifest.json', json.dumps(data).encode())
        return data

    t.update(MOBILE_RECOVERY=False, MOBILE_ADAPTIVE=True,
             STATE=base / 'mobile-adaptive', ADAPTIVE_BINARY=target, save_backup=backup)
    return parent


@pytest.mark.parametrize('via_oneconnect', [False, True])
@pytest.mark.parametrize('action', ['rollback', 'expire', 'failed-health'])
def test_return_to_exact_confirmed_recovery(overlay, via_oneconnect, action):
    t = overlay
    parent = select_adaptive(t, via_oneconnect)
    manifest = (parent / 'manifest.json').read_bytes()
    original = t['DROP'].read_bytes()
    if action == 'failed-health':
        t['health'].side_effect = [RuntimeError('candidate'), None]
        with pytest.raises(RuntimeError, match='candidate'):
            t['dispatch']('trial')
    else:
        t['dispatch']('trial')
        current = t['current']()
        timer = [c for c in t['calls'] if c[0] == 'systemd-run'][-1]
        assert timer[-4:] == (current / 'guard.py', '--mobile-adaptive', 'expire', current.name)
        assert '--on-active=600s' in timer
        assert t['DROP'].read_bytes() == t['dropin'](t['ADAPTIVE_BINARY']) != original
        t['dispatch']('expire', parent.name)
        assert (current / 'status').read_text() == 'pending'
        if action == 'rollback':
            t['dispatch']('confirm')
            t['dispatch']('expire', current.name)
            assert (current / 'status').read_text() == 'confirmed'
            t['dispatch']('rollback')
        else:
            t['dispatch']('expire', current.name)
    assert (t['current']() / 'status').read_text() == 'restored'
    assert (parent / 'status').read_text() == 'confirmed'
    assert (parent / 'manifest.json').read_bytes() == manifest
    assert t['DROP'].read_bytes() == original
    assert t['config'].read_bytes() == b'normalized'
    assert t['alias'].readlink() == t['NEW']
    assert t['health'].call_args.args[0] == t['RECOVERY_BINARY']
    t['health'].side_effect = None
    t.update(MOBILE_ADAPTIVE=False, MOBILE_RECOVERY=True, STATE=parent.parent)
    t['dispatch']('rollback')
    assert t['health'].call_args.args[0] == t['MOBILE_BINARY']


@pytest.mark.parametrize('layer', ['stock', 'oneconnect', 'sleep', 'mobile', 'mobile-recovery'])
@pytest.mark.parametrize('confirmed', [False, True])
def test_parent_changes_blocked(overlay, layer, confirmed):
    t = overlay
    select_adaptive(t)
    t['dispatch']('trial')
    if confirmed:
        t['dispatch']('confirm')
    count, base = stopped(t), t['STATE'].parent
    t.update(MOBILE_ADAPTIVE=False, MOBILE_RECOVERY=layer == 'mobile-recovery',
             MOBILE=layer == 'mobile', SLEEP=layer == 'sleep', COMPAT=layer != 'stock',
             STATE=base if layer == 'stock' else base / layer)
    for action in ['check', 'trial', 'confirm', 'rollback']:
        with pytest.raises(RuntimeError, match='mobile-adaptive'):
            t['dispatch'](action)
    t['dispatch']('expire', t['current']().name)
    assert stopped(t) == count


@pytest.mark.parametrize('fault', ['missing', 'pending', 'override', 'parent', 'ocserv', 'ocserv-worker'])
def test_preflight_requires_confirmed_intact_recovery(overlay, fault):
    t = overlay
    parent = select_adaptive(t, fault=fault)
    if fault in ('override', 'parent'):
        manifest = parent / 'manifest.json'
        data = json.loads(manifest.read_text())
        data[fault] = 'incorrect'
        manifest.write_text(json.dumps(data))
    elif fault.startswith('ocserv'):
        t['RECOVERY_BINARY'].with_name(fault).write_bytes(b'drift')
    count = stopped(t)
    t['validate_original'] = t['baseline_binary']
    with pytest.raises(RuntimeError, match='(?i)mobile'):
        t['dispatch']('trial')
    assert stopped(t) == count


@pytest.mark.parametrize('when', ['before-backup', 'before-stop', 'pending', 'confirmed'])
def test_busy_session_blocks_manual_maintenance(overlay, when):
    t = overlay
    parent = select_adaptive(t)
    action = 'trial'
    if when in ('pending', 'confirmed'):
        t['dispatch']('trial')
        if when == 'confirmed':
            t['dispatch']('confirm')
        action = 'rollback'
    count, original = stopped(t), t['DROP'].read_bytes()
    checks = [None] if when == 'before-stop' else []
    t['require_idle'] = Mock(side_effect=checks + [RuntimeError('busy')])
    with pytest.raises(RuntimeError, match='busy'):
        t['dispatch'](action)
    assert stopped(t) == count
    assert (parent / 'status').read_text() == 'confirmed'
    assert t['DROP'].read_bytes() == original
    if when == 'before-backup':
        assert not t['STATE'].exists()
    else:
        expected = 'aborted' if when == 'before-stop' else when
        assert (t['current']() / 'status').read_text() == expected


@pytest.mark.parametrize('which', ['ocserv', 'ocserv-worker'])
@pytest.mark.parametrize('changed', ['RECOVERY_BINARY', 'ADAPTIVE_BINARY'])
def test_drift_blocks_confirmation_but_intact_parent_can_be_restored(overlay, which, changed):
    t = overlay
    parent = select_adaptive(t)
    t['dispatch']('trial')
    count = stopped(t)
    t[changed].with_name(which).write_bytes(b'drift')
    with pytest.raises(RuntimeError, match='changed'):
        t['dispatch']('confirm')
    current = t['current']()
    if changed == 'ADAPTIVE_BINARY':
        t['dispatch']('expire', current.name)
        assert (current / 'status').read_text() == 'restored'
        assert t['DROP'].read_bytes() == t['dropin'](t['RECOVERY_BINARY'])
    else:
        with pytest.raises(RuntimeError, match='changed'):
            t['dispatch']('rollback')
        assert stopped(t) == count
        assert (current / 'status').read_text() == 'pending'
    assert (parent / 'status').read_text() == 'confirmed'
