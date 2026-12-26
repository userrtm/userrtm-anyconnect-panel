"""A second maintenance operation must never overwrite the first rollback path."""
import json

import pytest

from test_transition65 import txn, stopped


@pytest.fixture
def overlay(txn):
    t = txn
    t['trial']()
    t['dispatch']('confirm')
    primary = t['current']()
    t['NEW'].with_name('ocserv-worker').write_bytes(b'stock-worker')
    original = t['save_backup']

    def backup(directory, *args):
        data = original(directory, *args)
        for file in (t['DROP'], t['NEW'], t['NEW'].with_name('ocserv-worker')):
            data['files'][str(file)] = ['stock', t['digest'](file.read_bytes())]
        t['write'](directory/'manifest.json', json.dumps(data).encode())
        return data

    t.update(COMPAT=True, ALTERNATE=t['NEW'].with_name('alt'), primary=primary,
             STATE=t['STATE'] / 'oneconnect', save_backup=backup,
             validate_original=lambda: (b'normalized', b'normalized', {'names': []}),
             service_property=lambda name: {'MainPID': '0', 'RootDirectory': '', 'ActiveState': 'active',
                                            'ExecStart': 'path=' + str(t['OLD']) + ' '}[name])
    t['ALTERNATE'].write_bytes(b'compat')
    return t


@pytest.mark.parametrize('confirm', [False, True])
def test_oneconnect_guard_goes_back_to_confirmed_stock(overlay, confirm):
    t = overlay
    before = t['DROP'].read_bytes()
    t['trial']()
    current = t['current']()
    assert t['DROP'].read_bytes() == t['dropin']() != before
    assert t['alias'].readlink() == t['NEW']
    assert [c for c in t['calls'] if c[0] == 'systemd-run'][-1][-3:] == ('--oneconnect', 'expire', current.name)
    if confirm:
        t['dispatch']('confirm')
        t['dispatch']('expire', current.name)
        assert (current / 'status').read_text() == 'confirmed'
        t['dispatch']('rollback')
    else:
        t['dispatch']('expire', current.name)
    assert (current / 'status').read_text() == 'restored'
    assert (t['primary'] / 'status').read_text() == 'confirmed'
    assert t['DROP'].read_bytes() == before and t['config'].read_bytes() == b'normalized'
    assert t['health'].call_args.args[0] == t['NEW']


def test_stop_on_ambiguous_prior_layout(overlay):
    t = overlay
    t['DROP'].write_bytes(b'custom')
    with pytest.raises(RuntimeError, match='Unexpected'):
        t['trial']()
    assert stopped(t) == 1


def test_primary_refuses_downgrade_until_overlay_removed(overlay):
    t = overlay
    t['trial']()
    t.update(COMPAT=False, STATE=t['STATE'].parent)
    with pytest.raises(RuntimeError, match='OneConnect'):
        t['dispatch']('rollback')
    assert stopped(t) == 2
