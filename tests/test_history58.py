"""Replay isolated per-ingress aggregate speed observations, with no live traffic."""
import json
import sqlite3
from contextlib import closing

import pytest

from test_restore_integration import installed

NOW = 1_798_377_719
DOMAIN = 'one.example.test'
SECOND = 'two.example.test'
PATH = 'private-path-reference'


@pytest.fixture
def history(installed):
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA trusted_schema = OFF')
        installed.slowdown_history_schema(db)
        yield installed, db


def window(at, mbps=.25, **extra):
    return dict(dict(at=at, serial=at, active=5, eligible=3, slow=3,
                     mbps=mbps, baseline=1.5, status='suspect'), **extra)


def test_24_hour_boundaries_and_partial_coverage_do_not_create_zero_speeds(history):
    h, db = history
    start = NOW - 86400
    for at in (start - 30, start, start + 1, start + 3600, start + 3630, NOW, NOW + 100):
        h.slowdown_history_add(db, DOMAIN, PATH, window(at), 3)
    for offset, rate in [(120, 10), (90, 2), (60, 3)]:
        h.slowdown_history_add(db, DOMAIN, PATH,
                               window(NOW-offset, rate, eligible=1, slow=0, status='insufficient'), 3)
    result = h.slowdown_history(db, NOW, DOMAIN, PATH)
    hours = result['hours']
    assert result['now'] == NOW and result['domain'] == DOMAIN
    assert [r['at'] for r in hours] == list(range(start, NOW, 3600))
    assert hours[0] == dict(at=start, count=2, eligible_count=2, mbps=.25, suspects=2)
    assert hours[1] == dict(at=start + 3600, count=1, eligible_count=1, mbps=.25, suspects=1)
    assert all(r['mbps'] is None and r['count'] == r['eligible_count'] == r['suspects'] == 0
               for r in hours[2:-1])
    assert hours[-1] == dict(at=NOW-3600, count=4, eligible_count=1, mbps=2.5, suspects=1)
    assert result['total'] == 4 and result['next_before'] is None
    h.slowdown_history_prune(db, NOW, {DOMAIN: PATH})
    assert db.execute('SELECT count(*) FROM slowdown_windows').fetchone()[0] == 7
    assert h.slowdown_history(db, NOW, DOMAIN, PATH) == result


@pytest.mark.parametrize('bad', [
    dict(status='unknown'), dict(status='idle'), dict(serial=None), dict(serial=NOW-1),
    dict(active=0, eligible=0, slow=0, status='insufficient'), dict(active=4, slow=5),
    dict(slow=-1), dict(active='customer'), dict(eligible=True), dict(mbps=0), dict(mbps=None),
    dict(mbps='customer'), dict(mbps=float('nan')), dict(mbps=float('inf')), dict(baseline=None),
    dict(baseline='cookie'), dict(slow=2, eligible=2)
])
def test_invalid_or_incomplete_windows_are_gaps(history, bad):
    h, db = history
    h.slowdown_history_add(db, DOMAIN, PATH, window(NOW, **bad), 3)
    assert db.execute('SELECT count(*) FROM slowdown_windows').fetchone()[0] == 0


def test_replayed_timestamp_is_idempotent_and_never_stores_raw_data(history):
    h, db = history
    sample = window(NOW, Username='customer-name', ip='203.0.113.1', Cookie='secret-cookie', workers=['pid'])
    h.slowdown_history_add(db, DOMAIN, PATH, sample, 3)
    h.slowdown_history_add(db, DOMAIN, PATH, window(NOW, 2, slow=0, status='normal'), 3)
    result = h.slowdown_history(db, NOW, DOMAIN, PATH)
    assert result['hours'][-1]['count'] == 1
    assert result['suspects'] == [dict(at=NOW, active=5, eligible=3, slow=3, mbps=.25, baseline=1.5, minimum=3)]
    saved = '\n'.join(db.iterdump())
    assert DOMAIN not in saved
    for text in ('customer-name', '203.0.113.1', 'secret-cookie', 'pid', PATH):
        assert text not in saved and text not in json.dumps(result)


def test_identity_replacement_removal_and_rename_never_inherit_windows(history):
    h, db = history
    h.slowdown_history_add(db, DOMAIN, None, window(NOW), 3)
    h.slowdown_history_add(db, DOMAIN, PATH, window(NOW), 3)
    assert h.slowdown_history(db, NOW, SECOND, PATH)['total'] == 0
    assert h.slowdown_history(db, NOW, DOMAIN, None)['total'] == 0
    assert h.slowdown_history(db, NOW, DOMAIN, 'replacement')['total'] == 0
    h.slowdown_history_add(db, SECOND, PATH, window(NOW), 3)
    h.slowdown_history_add(db, DOMAIN, 'replacement', window(NOW, eligible=2, slow=2), 2)
    assert db.execute('SELECT count(*) FROM slowdown_windows').fetchone()[0] == 3
    h.slowdown_history_prune(db, NOW, {DOMAIN: 'replacement', SECOND: None})
    assert h.slowdown_history(db, NOW, DOMAIN, PATH)['total'] == 0
    assert h.slowdown_history(db, NOW, SECOND, PATH)['total'] == 0
    assert h.slowdown_history(db, NOW, DOMAIN, 'replacement')['suspects'][0]['minimum'] == 2
    h.slowdown_history_prune(db, NOW, {})
    assert db.execute('SELECT count(*) FROM slowdown_windows').fetchone()[0] == 0


@pytest.mark.parametrize('amount', [0, 30, 31, 60, 61, 2880])
def test_exact_cursor_and_bounded_summary_independent_of_incident_count(history, amount):
    h, db = history
    for i in range(amount):
        h.slowdown_history_add(db, DOMAIN, PATH, window(NOW - i * 30), 3)
    queries = []
    db.set_trace_callback(queries.append)
    page = h.slowdown_history(db, NOW, DOMAIN, PATH)
    assert len(queries) == 1
    assert page['total'] == sum(r['count'] for r in page['hours']) == amount
    assert len(page['suspects']) == min(30, amount)
    assert (page['next_before'] is None) == (amount <= 30)
    assert len(json.dumps(page)) < 7000
    if amount > 30:
        second = h.slowdown_history(db, NOW, DOMAIN, PATH, before=page['next_before'])
        assert second['total'] == amount and second['hours'] == page['hours']
        assert [r['at'] for r in second['suspects']] == [NOW - i * 30 for i in range(30, min(amount, 60))]
        assert (second['next_before'] is None) == (amount <= 60)
        if amount > 60:
            assert second['next_before'] == NOW - 59 * 30
