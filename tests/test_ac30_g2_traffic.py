"""Real, isolated traffic ledgers. No network, journal or customer credentials."""
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_restore_integration import installed, load_module

NOW = 1_800_000_000


def sensor(tmp_path):
    t = load_module('g2_traffic', 'helper/panel-traffic')
    t.DB = tmp_path / 'traffic.db'
    t.live_sessions = lambda: []
    t.recording_enabled = lambda: True
    t.memory_report = t.cpu_report = lambda: {}
    t._move_stream_events = lambda: []
    t._move_journal = lambda now: {'alice': [(NOW, 'user disconnected', '107', '209')]}
    return t


def event(t, at, reason='disconnect', worker=51, duration=90, up=107, down=209):
    env = dict(USERNAME='alice', REASON=reason, ID=str(worker),
               DEVICE_TYPE='Pixel 8' if reason == 'connect' else '',
               STATS_BYTES_IN=str(up), STATS_BYTES_OUT=str(down), STATS_DURATION=str(duration))
    with patch.dict(os.environ, env, clear=True), patch.object(t, 'time', SimpleNamespace(time=lambda: at)):
        t.save_session()


def report(t):
    return t.node_report(include_users=True)['usage']['users']['alice']


def totals(t):
    row = report(t)
    return row['upload'], row['download']


@pytest.mark.parametrize('mode', ['IMMEDIATE', 'EXCLUSIVE'])
def test_locked_disconnect_survives_restart_and_pid_reuse(tmp_path, mode):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    with closing(sqlite3.connect(t.DB)) as blocker:
        blocker.execute('BEGIN ' + mode)
        try:
            event(t, NOW)
        except sqlite3.OperationalError as exc:
            # The deployed hook catches this and exits successfully.
            assert 'locked' in str(exc)
        blocker.rollback()
    t = sensor(tmp_path)
    event(t, NOW+10, 'connect')
    t.live_sessions = lambda: [dict(ID=51, Username='alice', State='connected', RX='13', TX='11')]
    assert totals(t) == (120, 220)
    assert totals(t) == (120, 220)
    assert report(t)['connected_at'] == NOW+10
    assert not t.move_stops(['alice'], NOW+10)
    with closing(sqlite3.connect(t.DB)) as db:
        assert db.execute('SELECT session_id,connected_at FROM active_devices').fetchall() == [('51', NOW+10)]
    event(t, NOW+100, up=15, down=12)
    assert totals(sensor(tmp_path)) == (122, 221)


def test_same_second_reconnect_cannot_reuse_logout(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    event(t, NOW)
    assert t.move_stops(['alice'], NOW)['alice']['reason'] == 'user'
    event(t, NOW, 'connect', worker=52)
    assert t.move_stops(['alice'], NOW+10).get('alice', {}).get('reason') != 'user'


def test_delayed_callback_does_not_close_reused_worker(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    event(t, NOW+10, 'connect')
    event(t, NOW+20, duration=90)
    with closing(sqlite3.connect(t.DB)) as db:
        assert db.execute('SELECT connected_at FROM active_devices').fetchall() == [(NOW+10,)]
        assert db.execute('SELECT disconnected_at FROM client_history').fetchone() == (None,)
    assert totals(t) == (107, 209)


def enqueue(t, worker='51', *, stamp=NOW, span=90):
    t._queue_disconnect('alice', worker, stamp, span, [107, 209])


def test_queue_commit_crash_replay_and_original_stop_time(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    enqueue(t)
    folder = tmp_path / 'traffic-pending'
    entry, = folder.iterdir()
    assert folder.stat().st_mode & 0o777 == 0o700
    assert entry.stat().st_mode & 0o777 == 0o600
    assert b'Pixel' not in entry.read_bytes()
    # Simulate a process killed after SQL commit but before the file is unlinked.
    with patch.object(t.Path, 'unlink', side_effect=InterruptedError):
        assert not t._retry_disconnects()
    assert entry.exists()
    with closing(sqlite3.connect(t.DB)) as db:
        assert db.execute('SELECT up,down FROM usage').fetchall() == [(107, 209)]
    fresh = sensor(tmp_path)
    assert totals(fresh) == totals(sensor(tmp_path)) == (107, 209)
    assert not entry.exists()
    assert fresh.move_stops(['alice'], NOW+20) == {'alice': {'at': NOW, 'reason': 'user'}}
    with closing(sqlite3.connect(t.DB)) as db:
        assert db.execute('SELECT at,duration FROM recent_closes').fetchall() == [(NOW, 90)]
        assert db.execute('SELECT COUNT(*) FROM traffic_receipts').fetchone() == (0,)


@pytest.mark.parametrize('journal', ['wal', 'delete'])
def test_queue_rollback_and_competing_reporters(tmp_path, journal):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    with closing(sqlite3.connect(t.DB)) as db:
        assert db.execute('PRAGMA journal_mode=' + journal).fetchone()[0] == journal
    for worker in range(51, 91):
        enqueue(t, str(worker))
    # Abort after changing the ledger but before COMMIT.
    record = t._record_disconnect
    def abort(*args):
        record(*args)
        raise sqlite3.OperationalError('database is locked')
    with patch.object(t, '_record_disconnect', abort):
        assert not t._retry_disconnects()
    with closing(sqlite3.connect(t.DB)) as db:
        assert db.execute('SELECT * FROM usage').fetchall() == []
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: t._retry_disconnects(), range(8)))
    assert totals(t) == totals(sensor(tmp_path)) == (107 * 40, 209 * 40)
    assert not list((tmp_path / 'traffic-pending').iterdir())


def test_retry_respects_account_reset_and_never_uses_new_worker_as_old_proof(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    enqueue(t)
    enqueue(t, span=None)
    with closing(sqlite3.connect(t.DB)) as db, db, patch.object(t.time, 'time', return_value=NOW):
        t.reset_customer_usage(db, 'alice')
    event(t, NOW+10, 'connect')
    assert totals(t) == (0, 0)
    assert report(t)['connected_at'] == NOW+10
    assert not t.move_stops(['alice'], NOW+20)


def test_one_stop_does_not_prove_exit_with_another_active_worker(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    event(t, NOW-10, 'connect', worker=52)
    event(t, NOW)
    assert t.move_stops(['alice'], NOW+2).get('alice', {}).get('reason') != 'user'
    assert report(t)['connected_at'] == NOW-10


def test_bad_entry_does_not_starve_valid_retry(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    enqueue(t)
    folder = tmp_path / 'traffic-pending'
    (folder / ('f' * 32)).write_text('broken')
    assert totals(t) == (107, 209)


def test_regular_sweep_retries_even_without_dashboard_or_pending_move(installed):
    h = installed
    t = sensor(h.META.parent)
    event(t, NOW-90, 'connect')
    enqueue(t)
    h.runpy = SimpleNamespace(run_path=lambda _: vars(t))
    with closing(sqlite3.connect(t.DB)) as db:
        db.execute('BEGIN IMMEDIATE')
        assert h.sweep_server_moves() == 0
        db.rollback()
        assert h.sweep_server_moves() == h.sweep_server_moves() == 0
        assert db.execute('SELECT up,down FROM usage').fetchall() == [(107, 209)]


def test_reader_blocks_commit_then_real_process_exits_before_ack(tmp_path):
    import subprocess
    import sys

    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    with closing(sqlite3.connect(t.DB)) as reader:
        reader.execute('BEGIN')
        assert reader.execute('SELECT * FROM usage').fetchall() == []
        event(t, NOW)
        reader.rollback()
        assert reader.execute('SELECT * FROM usage').fetchall() == []
    # The writer has already committed the receipt when the queued file is unlinked.
    program = """
import os, runpy, sys
from pathlib import Path
retry = runpy.run_path(sys.argv[1])['_retry_disconnects']
retry.__globals__['DB'] = Path(sys.argv[2])
Path.unlink = lambda *a, **k: os._exit(47)
retry()
"""
    child = subprocess.run([sys.executable, '-I', '-c', program, t.__file__, str(t.DB)], timeout=15)
    assert child.returncode == 47
    assert totals(sensor(tmp_path)) == totals(t) == (107, 209)


def test_replaced_ledger_is_not_charged_for_pending_old_bytes(tmp_path):
    t = sensor(tmp_path)
    event(t, NOW-90, 'connect')
    enqueue(t)
    t.DB.rename(tmp_path / 'old-ledger')
    event(t, NOW+10, 'connect')
    assert totals(t) == totals(sensor(tmp_path)) == (0, 0)
    assert len(list((tmp_path / 'traffic-pending').glob('*.invalid'))) == 1
