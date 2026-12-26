"""Model the mobile recovery layer without touching a system VPN or timer."""
import json
from unittest.mock import Mock

import pytest

from test_overlay66 import overlay  # noqa: F401
from test_transition65 import stopped, txn  # noqa: F401
from test_transition68 import setup_mobile


def select_recovery(t):
    base = t['STATE'].parent
    target = base / 'recovery-build' / 'ocserv'
    target.parent.mkdir()
    target.write_bytes(b'recovery')
    target.with_name('ocserv-worker').write_bytes(b'recovery-worker')
    t.update(MOBILE=False, MOBILE_RECOVERY=True, STATE=base / 'mobile-recovery',
             RECOVERY_BINARY=target)


def setup_recovery(t, via_oneconnect=True):
    setup_mobile(t, via_oneconnect)
    mobile = t['STATE'].parent / 'mobile-build' / 'ocserv'
    mobile.parent.mkdir()
    mobile.write_bytes(b'mobile')
    worker = mobile.with_name('ocserv-worker')
    worker.write_bytes(b'mobile-worker')
    t['MOBILE_BINARY'] = mobile
    t['dispatch']('trial')
    t['dispatch']('confirm')
    parent = t['current']()
    old_backup = t['save_backup']

    def backup(directory, *args):
        data = old_backup(directory, *args)
        data['parent'] = parent.name
        recovery = t['RECOVERY_BINARY']
        for path in (mobile, worker, recovery, recovery.with_name('ocserv-worker')):
            data['files'][str(path)] = ['mobile', t['digest'](path.read_bytes())]
        t['write'](directory / 'manifest.json', json.dumps(data).encode())
        return data

    t['save_backup'] = backup
    select_recovery(t)
    return parent


@pytest.mark.parametrize('via_oneconnect', [False, True])
@pytest.mark.parametrize('action', ['rollback', 'expire', 'failed-health'])
def test_exact_mobile_return(overlay, via_oneconnect, action):
    t = overlay
    parent = setup_recovery(t, via_oneconnect)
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
        assert timer[-4:] == (current / 'guard.py', '--mobile-recovery', 'expire', current.name)
        assert '--on-active=600s' in timer
        assert t['DROP'].read_bytes() == t['dropin'](t['RECOVERY_BINARY']) != original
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
    assert (t['primary'] / 'status').read_text() == 'confirmed'
    assert t['DROP'].read_bytes() == original
    assert t['config'].read_bytes() == b'normalized'
    assert t['alias'].readlink() == t['NEW']
    assert t['health'].call_args.args[0] == t['MOBILE_BINARY']
    # The next rollback must still be able to find the sleep layer.
    t['health'].side_effect = None
    t.update(MOBILE_RECOVERY=False, MOBILE=True, STATE=parent.parent)
    t['dispatch']('rollback')
    assert t['health'].call_args.args[0] == t['SLEEP_BINARY']


@pytest.mark.parametrize('parent', ['stock', 'oneconnect', 'sleep', 'mobile'])
@pytest.mark.parametrize('confirmed', [False, True])
def test_prevent_parent_changes(overlay, parent, confirmed):
    t = overlay
    setup_recovery(t)
    t['dispatch']('trial')
    if confirmed:
        t['dispatch']('confirm')
    count, base = stopped(t), t['STATE'].parent
    t.update(MOBILE_RECOVERY=False, MOBILE=parent == 'mobile', SLEEP=parent == 'sleep',
             COMPAT=parent != 'stock', STATE=base if parent == 'stock' else base / parent)
    for action in ['check', 'trial', 'confirm', 'rollback']:
        with pytest.raises(RuntimeError, match='mobile-recovery'):
            t['dispatch'](action)
    t['dispatch']('expire', t['current']().name)
    assert stopped(t) == count


@pytest.mark.parametrize('fault', ['missing', 'pending', 'override'])
def test_refuse_wrong_parent(overlay, fault):
    t = overlay
    setup_mobile(t)
    if fault != 'missing':
        t['dispatch']('trial')
        if fault == 'override':
            t['dispatch']('confirm')
            (t['current']() / 'manifest.json').write_text(json.dumps({'override': 'incorrect'}))
    select_recovery(t)
    count = stopped(t)
    # Exercise the parent check in place of the fixture's stubbed preflight.
    t['validate_original'] = t['baseline_binary']
    with pytest.raises(RuntimeError, match='mobile'):
        t['dispatch']('trial')
    assert stopped(t) == count


@pytest.mark.parametrize('action', ['confirm', 'rollback'])
@pytest.mark.parametrize('fault', ['worker', 'daemon', 'state', 'parent-id', 'override'])
def test_refuse_drift(overlay, fault, action):
    t = overlay
    parent = setup_recovery(t)
    t['dispatch']('trial')
    count = stopped(t)
    if fault == 'state':
        (parent / 'status').write_text('restored')
    elif fault == 'parent-id':
        replacement = parent.with_name('a' * 24)
        parent.rename(replacement)
        (parent.parent / 'current').write_text(replacement.name)
    elif fault == 'override':
        t['DROP'].write_bytes(t['dropin'](t['SLEEP_BINARY']))
    else:
        binary = t['MOBILE_BINARY']
        (binary if fault == 'daemon' else binary.with_name('ocserv-worker')).write_bytes(b'drift')
    with pytest.raises(RuntimeError):
        t['dispatch'](action)
    assert stopped(t) == count
    assert (t['current']() / 'status').read_text() == 'pending'


def test_late_client_blocks_switch(overlay):
    t = overlay
    parent = setup_recovery(t)
    count = stopped(t)
    t['require_idle'] = Mock(side_effect=[None, RuntimeError('busy')])
    with pytest.raises(RuntimeError, match='busy'):
        t['dispatch']('trial')
    assert (t['current']() / 'status').read_text() == 'aborted'
    assert stopped(t) == count
    assert (parent / 'status').read_text() == 'confirmed'
    assert t['DROP'].read_bytes() == t['dropin'](t['MOBILE_BINARY'])


@pytest.mark.parametrize('which', ['ocserv', 'ocserv-worker'])
def test_candidate_drift_blocks_confirmation_but_allows_return(overlay, which):
    t = overlay
    parent = setup_recovery(t)
    t['dispatch']('trial')
    t['RECOVERY_BINARY'].with_name(which).write_bytes(b'drift')
    with pytest.raises(RuntimeError, match='changed'):
        t['dispatch']('confirm')
    t['dispatch']('expire', t['current']().name)
    assert (t['current']() / 'status').read_text() == 'restored'
    assert (parent / 'status').read_text() == 'confirmed'
    assert t['DROP'].read_bytes() == t['dropin'](t['MOBILE_BINARY'])
