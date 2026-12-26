"""Simulate the mobile overlay and its exact parent without running any services."""
import json
from unittest.mock import Mock

import pytest

from test_overlay66 import overlay  # noqa: F401
from test_transition65 import stopped, txn  # noqa: F401
from test_transition67 import sleep_mode


def select_mobile(t):
    base = t['STATE'].parent
    t.update(MOBILE=True, SLEEP=False, STATE=base / 'mobile', MOBILE_BINARY=base / 'mobile-bin')
    t['MOBILE_BINARY'].write_bytes(b'mobile')


def setup_mobile(t, via_oneconnect=True):
    sleep_mode(t, via_oneconnect)
    t['SLEEP_BINARY'].with_name('ocserv-worker').write_bytes(b'sleep-worker')
    t['dispatch']('trial')
    t['dispatch']('confirm')
    original = t['save_backup']

    def backup(directory, *args):
        data = original(directory, *args)
        for file in (t['SLEEP_BINARY'], t['SLEEP_BINARY'].with_name('ocserv-worker')):
            data['files'][str(file)] = ['sleep', t['digest'](file.read_bytes())]
        t['write'](directory / 'manifest.json', json.dumps(data).encode())
        return data

    t['save_backup'] = backup
    select_mobile(t)


@pytest.mark.parametrize('via_oneconnect', [False, True])
@pytest.mark.parametrize('action', ['rollback', 'expire', 'failed-health'])
def test_exact_sleep_return(overlay, via_oneconnect, action):
    t = overlay
    setup_mobile(t, via_oneconnect)
    parent = t['current'](t['STATE'].parent / 'sleep')
    original = t['DROP'].read_bytes()
    if action == 'failed-health':
        t['health'].side_effect = [RuntimeError('candidate'), None]
        with pytest.raises(RuntimeError, match='candidate'):
            t['dispatch']('trial')
    else:
        t['dispatch']('trial')
        current = t['current']()
        timer = [c for c in t['calls'] if c[0] == 'systemd-run'][-1]
        assert timer[-3:] == ('--mobile', 'expire', current.name)
        assert t['DROP'].read_bytes() == t['dropin'](t['MOBILE_BINARY']) != original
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
    assert (t['primary'] / 'status').read_text() == 'confirmed'
    assert t['DROP'].read_bytes() == original
    assert t['config'].read_bytes() == b'normalized'
    assert t['alias'].readlink() == t['NEW']
    assert t['health'].call_args.args[0] == t['SLEEP_BINARY']


@pytest.mark.parametrize('action', ['check', 'trial', 'rollback'])
@pytest.mark.parametrize('parent', ['stock', 'oneconnect', 'sleep'])
def test_protect_pending_or_confirmed_mobile(overlay, parent, action):
    t = overlay
    setup_mobile(t)
    t['dispatch']('trial')
    if action == 'rollback':
        t['dispatch']('confirm')
    count, base = stopped(t), t['STATE'].parent
    t.update(MOBILE=False, SLEEP=parent == 'sleep', COMPAT=parent != 'stock',
             STATE=base if parent == 'stock' else base / parent)
    with pytest.raises(RuntimeError, match='mobile'):
        t['dispatch'](action)
    t['dispatch']('expire', t['current']().name)
    assert stopped(t) == count


@pytest.mark.parametrize('fault', ['missing', 'pending', 'override'])
def test_refuse_wrong_parent(overlay, fault):
    t = overlay
    if fault != 'missing':
        sleep_mode(t)
        t['dispatch']('trial')
        if fault == 'override':
            t['dispatch']('confirm')
            record = t['current']() / 'manifest.json'
            record.write_text(json.dumps({'override': 'incorrect'}))
    select_mobile(t)
    count = stopped(t)
    # The common fixture supplies a stub preflight. Exercise the real baseline
    # check before staging any candidate.
    t['validate_original'] = t['baseline_binary']
    with pytest.raises(RuntimeError, match='sleep'):
        t['dispatch']('trial')
    assert stopped(t) == count


@pytest.mark.parametrize('fault', ['sleep-worker', 'sleep-state', 'late-client'])
def test_refuse_drift_or_late_client(overlay, fault):
    t = overlay
    setup_mobile(t)
    count = stopped(t)
    if fault == 'late-client':
        t['require_idle'] = Mock(side_effect=[None, RuntimeError('busy')])
        with pytest.raises(RuntimeError, match='busy'):
            t['dispatch']('trial')
        assert (t['current']() / 'status').read_text() == 'aborted'
    else:
        t['dispatch']('trial')
        count += 1
        if fault == 'sleep-state':
            (t['current'](t['STATE'].parent / 'sleep') / 'status').write_text('restored')
        else:
            t['SLEEP_BINARY'].with_name('ocserv-worker').write_bytes(b'changed')
        with pytest.raises(RuntimeError):
            t['dispatch']('rollback')
    assert stopped(t) == count
