"""iOS selects a confirmed healthy authorized standby without changing the saved route."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed

NOW = 1_800_000_000
FIRST, SECOND, THIRD, OTHER = (f'{key}.example.test' for key in ('one', 'two', 'three', 'other'))


@pytest.fixture
def routes(installed):
    h = installed
    h.time = SimpleNamespace(time=lambda: NOW)
    h.PASSWD.write_text('alice:*:fixture\n')
    names = [FIRST, SECOND, THIRD]
    h.save_meta({'users': {'alice': dict(profile_token='P' * 43, setup_token='S' * 43,
                                         tunnel=FIRST, tunnels=names)}, 'tunnel_policy': {'managed': names}})
    gateways = {}
    for i, name in enumerate([*names, OTHER], 2):
        state = dict(domain=name, target='local')
        gateways[name] = dict(hub_address=f'10.78.0.{i}', hub_key=str(i), registered_at=NOW - 900,
                              last_seen=NOW, diagnostic_at=NOW, diagnostic_checks={'wg_handshake': True},
                              desired=state, applied=state)
    h.save_tunnels({'gateways': gateways})
    with h.health_database() as (db, _):
        for domain in gateways:
            for i in range(5):
                db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?)',
                           (NOW - 50*i, domain, 70, 1, None, None, None))
        db.execute('UPDATE samples SET error="public_timeout" WHERE domain=? AND at>=?', (FIRST, NOW - 50))
    return h


def fetch(h, *, setup=True, ios=True):
    return h.action(dict(op='customer_setup' if setup else 'customer_profile',
                         token=('S' if setup else 'P') * 43, prefer_stable_ios=ios))


def check(h, order):
    for setup in (True, False):
        data = fetch(h, setup=setup)
        assert [e['host'] for e in data['endpoints']] == data['tunnel_domains'] == order
        assert data['tunnel_domain'] == order[0] and data['tunnel'] == FIRST
        assert data.get('ios_reordered') is (True if setup and order[0] != FIRST else None)


def test_fresh_repeated_failures_only_on_explicit_ios_and_never_mutate(routes):
    h = routes
    before = {p: p.read_bytes() for p in (h.META, h.TUNNEL, h.HEALTH_DB)}
    for value in (False, None, 1, 'true'):
        assert fetch(h, ios=value)['tunnel_domains'] == [FIRST, SECOND, THIRD]
    check(h, [SECOND, FIRST, THIRD])
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize('bad,ms,reorder', [(1, 4791, False), (2, 2200, True), (3, 510, False), (4, 510, True)])
def test_latency_requires_confirmation(routes, bad, ms, reorder):
    h = routes
    with h.health_database() as (db, _):
        db.execute('UPDATE samples SET error=NULL')
        db.execute('UPDATE samples SET ms=? WHERE domain=? AND at>?', (ms, FIRST, NOW - 50*bad))
    check(h, [SECOND, FIRST, THIRD] if reorder else [FIRST, SECOND, THIRD])


@pytest.mark.parametrize('defect', ['missing', 'invalid', 'old', 'future', 'duplicate', 'stale',
                                     'new_gateway', 'unconfirmed_wg', 'ambiguous', 'no_safe_alternative'])
def test_ambiguous_evidence_preserves_the_order(routes, defect):
    h = routes
    if defect in ('missing', 'invalid'):
        h.HEALTH_DB.unlink()
        if defect == 'invalid':
            h.HEALTH_DB.write_bytes(b'not a database')
    elif defect in ('new_gateway', 'ambiguous', 'unconfirmed_wg'):
        registry = h.load_tunnels()
        gates = registry['gateways']
        if defect == 'new_gateway':
            gates[FIRST]['registered_at'] = NOW - 10
        elif defect == 'unconfirmed_wg':
            for key in (SECOND, THIRD):
                gates[key].pop('diagnostic_at')
        else:
            gates[OTHER]['desired']['domain'] = FIRST
        h.save_tunnels(registry)
    else:
        with h.health_database() as (db, _):
            if defect in ('old', 'future'):
                db.execute('UPDATE samples SET at=at+?', (-100 if defect == 'old' else 1,))
            elif defect == 'duplicate':
                db.execute('INSERT INTO samples SELECT * FROM samples WHERE domain=? AND at=?', (FIRST, NOW))
            elif defect == 'stale':
                db.execute('UPDATE samples SET error="stale" WHERE domain=? AND at=?', (FIRST, NOW))
            else:
                db.execute('UPDATE samples SET attempts=2 WHERE domain IN (?,?)', (SECOND, THIRD))
    check(h, [FIRST, SECOND, THIRD])
    if defect == 'missing':
        assert not h.HEALTH_DB.exists()


@pytest.mark.parametrize('ages,eligible,reorder', [([0, 40, 80], 3, True), ([0, 40], 3, False),
                                                    ([0, 40, 110], 3, False), ([0, 40, 80], 2, False)])
def test_only_consecutive_slowdown_votes_with_quorum(routes, ages, eligible, reorder):
    h = routes
    identity = h.health_link_identity(h.load_tunnels()['gateways'], FIRST, FIRST)
    with h.health_database() as (db, _):
        db.execute('UPDATE samples SET error=NULL')
        for age in ages:
            db.execute('INSERT INTO slowdown_windows VALUES(?,?,?,?,?,?,?,?,?)',
                       (h.slowdown_history_path(FIRST, identity), NOW-age, 3, eligible, eligible, 0.1, 3, 3, 1))
    check(h, [SECOND, FIRST, THIRD] if reorder else [FIRST, SECOND, THIRD])


def test_skip_poor_alternative_and_never_reuse_login_from_primary(routes):
    h = routes
    with h.health_database() as (db, _):
        db.execute('UPDATE samples SET ms=900 WHERE domain=?', (SECOND,))
    h.has_setup_password = lambda *args: True
    h.setup_cipher = lambda: SimpleNamespace(decrypt=lambda _: b'fixture')
    meta = h.load_meta()
    meta['users']['alice']['setup_password'] = 'fixture'
    h.save_meta(meta)
    h.web_login_available = Mock(side_effect=lambda ep: ep['host'] == FIRST)
    h.issue_web_login_code = Mock(return_value='do not forward')
    result = fetch(h)
    assert result['tunnel_domains'] == [THIRD, FIRST, SECOND]
    assert result['web_login_code'] is None
    h.web_login_available.assert_called_once_with(result['endpoints'][0])
    h.issue_web_login_code.assert_not_called()


def test_single_tunnel_never_uses_another_customer_entry(routes):
    h = routes
    meta = h.load_meta()
    meta['users']['alice'].pop('tunnels')
    h.save_meta(meta)
    h.ios_stable_index = Mock(side_effect=AssertionError)
    result = fetch(h)
    assert [item['host'] for item in result['endpoints']] == [FIRST]
    assert 'ios_reordered' not in result
