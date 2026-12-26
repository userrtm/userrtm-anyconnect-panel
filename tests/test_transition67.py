"""Model #808 overlay failures and rollback without touching host services."""
import json

import pytest

from test_overlay66 import overlay  # noqa: F401
from test_transition65 import stopped, txn  # noqa: F401


def sleep_mode(t, confirmed=False):
    base = t['STATE'].parent
    t['ALTERNATE'] = base / 'compat-bin' / 'ocserv'
    if confirmed:
        t['ALTERNATE'].parent.mkdir()
        t['ALTERNATE'].write_bytes(b'compat')
        t['ALTERNATE'].with_name('ocserv-worker').write_bytes(b'compat-worker')
        t['dispatch']('trial')
        t['dispatch']('confirm')
    original = t['save_backup']

    def backup(directory, *args):
        data = original(directory, *args)
        if confirmed:
            for file in (t['ALTERNATE'], t['ALTERNATE'].with_name('ocserv-worker')):
                data['files'][str(file)] = ['compat', t['digest'](file.read_bytes())]
            t['write'](directory/'manifest.json', json.dumps(data).encode())
        return data

    t.update(SLEEP=True, STATE=base / 'sleep', SLEEP_BINARY=base / 'sleep-bin',
             save_backup=backup)
    t['SLEEP_BINARY'].write_bytes(b'compat+808')


@pytest.mark.parametrize('confirmed', [False, True])
@pytest.mark.parametrize('action', ['rollback', 'expire', 'failed-health'])
def test_sleep_restores_exact_parent(overlay, confirmed, action):
    t = overlay
    sleep_mode(t, confirmed)
    before = t['DROP'].read_bytes()
    if action == 'failed-health':
        t['health'].side_effect = [RuntimeError('candidate'), None]
        with pytest.raises(RuntimeError, match='candidate'):
            t['dispatch']('trial')
    else:
        t['dispatch']('trial')
        current = t['current']()
        assert t['DROP'].read_bytes() == t['dropin'](t['SLEEP_BINARY']) != before
        timer = [c for c in t['calls'] if c[0] == 'systemd-run'][-1]
        assert timer[-3:] == ('--sleep', 'expire', current.name)
        if action == 'rollback':
            t['dispatch']('confirm')
            t['dispatch']('expire', current.name)
            assert (current / 'status').read_text() == 'confirmed'
            t['dispatch']('rollback')
        else:
            t['dispatch']('expire', current.name)
    assert (t['current']() / 'status').read_text() == 'restored'
    assert (t['primary'] / 'status').read_text() == 'confirmed'
    if confirmed:
        prior = t['current'](t['STATE'].parent/'oneconnect')
        assert (prior / 'status').read_text() == 'confirmed'
    assert t['alias'].readlink() == t['NEW']
    assert t['config'].read_bytes() == b'normalized'
    assert t['DROP'].read_bytes() == before
    assert t['health'].call_args.args[0] == (t['ALTERNATE'] if confirmed else t['NEW'])


@pytest.mark.parametrize('fault', ['status', 'worker', 'override'])
def test_sleep_refuses_parent_drift(overlay, fault):
    t = overlay
    sleep_mode(t, True)
    t['dispatch']('trial')
    if fault == 'status':
        prior = t['current'](t['STATE'].parent/'oneconnect')
        (prior / 'status').write_text('restored')
    elif fault == 'worker':
        t['ALTERNATE'].with_name('ocserv-worker').write_bytes(b'drift')
    else:
        t['DROP'].write_bytes(t['dropin'](t['NEW']))
    count = stopped(t)
    with pytest.raises(RuntimeError):
        t['dispatch']('rollback')
    assert stopped(t) == count


@pytest.mark.parametrize('compat', [False, True])
def test_parent_cannot_clobber_sleep(overlay, compat):
    t = overlay
    sleep_mode(t, True)
    t['dispatch']('trial')
    t['dispatch']('confirm')
    count = stopped(t)
    base = t['STATE'].parent
    t.update(STATE=base/'oneconnect' if compat else base, SLEEP=False, COMPAT=compat)
    for action in ['check', 'trial', 'rollback']:
        with pytest.raises(RuntimeError, match='sleep'):
            t['dispatch'](action)
    t['dispatch']('expire', t['current']().name)
    assert stopped(t) == count


def test_reject_unconfirmed_oneconnect_parent(overlay):
    t = overlay
    t['dispatch']('trial')
    count = stopped(t)
    t.update(SLEEP=True, STATE=t['STATE'].parent / 'sleep')
    with pytest.raises(RuntimeError, match='OneConnect'):
        t['dispatch']('trial')
    assert stopped(t) == count
