"""Cross-package traffic recovery, portable snapshots and identity changes."""
import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace

import pytest

from test_ac30_g1_identity import panel, delete
from test_ac30_g2_traffic import sensor, event, enqueue, totals, NOW
from test_customer_integrity import customer, installed
from test_tunnel_policy import call, ref


def bind_ledger(h):
    ledger = sensor(h.META.parent)
    original = h.runpy.run_path
    h.runpy = SimpleNamespace(run_path=lambda path, **kw: vars(ledger) if path == h.TRAFFIC else original(path, **kw))
    return ledger


@pytest.mark.parametrize('kind', ['live', 'local', 'portable'])
def test_queued_counters_reach_snapshot_once_without_replaying_host_events(customer, kind, tmp_path):
    h = customer
    ledger = bind_ledger(h)
    event(ledger, NOW-90, 'connect')
    for n in range(34):
        enqueue(ledger, worker=str(n+51))
    folder = h.META.with_name('traffic-pending')
    (folder / '.interrupted').write_bytes(b'local temporary state')
    (folder / 'stale.invalid').write_bytes(b'old ledger')
    if kind == 'portable':
        data = h.migration_sources()
    else:
        _, data = h.create_backup(live=kind == 'live')
    bundle, manifest = h.validate_backup_archive(data, migration=kind == 'portable')
    with bundle:
        assert all('traffic-pending' not in name for name in bundle.namelist())
        db = tmp_path / 'snapshot.db'
        db.write_bytes(bundle.read('root/' + h.BACKUP_TRAFFIC_DB))
    with closing(sqlite3.connect(db)) as con:
        assert con.execute('SELECT up,down FROM usage').fetchall() == [(107*34,209*34)]
    assert totals(ledger) == (107*34,209*34)
    assert (folder / 'stale.invalid').exists()


def test_busy_queue_keeps_events_and_never_publishes_partial_backup(panel):
    h = panel
    ledger = bind_ledger(h)
    event(ledger, NOW-90, 'connect')
    enqueue(ledger)
    with closing(sqlite3.connect(ledger.DB)) as con:
        con.execute('BEGIN IMMEDIATE')
        with pytest.raises(RuntimeError, match='still being committed'):
            h.create_backup(live=True)
        assert not list(h.BACKUP_DIR.glob('*.zip'))
    assert totals(ledger) == (107,209)


def test_late_traffic_and_stale_delete_cannot_change_recreated_customer(panel):
    h = panel
    ledger = bind_ledger(h)
    now = int(time.time())
    event(ledger, now-150, 'connect')
    enqueue(ledger, stamp=now-60)
    old = ref(h, 'alice')
    delete(h, **old)
    call(h, 'add_user', username='alice', password='replacement-test')
    fresh = ref(h, 'alice')
    assert old != fresh
    with pytest.raises(ValueError, match='Customer changed'):
        delete(h, permanent=True, **old)
    event(ledger, now+5, 'connect', worker=51)
    assert totals(ledger) == (0,0)
    assert ref(h, 'alice') == fresh


def test_receipt_key_must_be_unique_in_restored_ledger(customer):
    h = customer
    ledger = bind_ledger(h)
    event(ledger, NOW-90, 'connect')
    with closing(sqlite3.connect(ledger.DB)) as con, con:
        con.execute('CREATE TABLE traffic_receipts (event TEXT)')
    with pytest.raises(ValueError, match='Invalid traffic receipt key'):
        h.validate_backup_database(ledger.DB, panel=False)
