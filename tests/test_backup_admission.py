"""K6. Exercise real file locks, SQLite, admission hooks and backup encryption."""
import fcntl
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

from test_customer_integrity import customer
from test_encrypted_backups import host, ready
from test_session_admission import fleet, gated, hook, installed


def test_snapshot_allows_new_sessions_and_preserves_wal_generation(gated, tmp_path):
    h, local, (node, _), _ = gated
    copy = h.backup_database_bytes
    with closing(sqlite3.connect(h.PANEL_DATABASE, timeout=0.1)) as writer:
        assert writer.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)

        def during_copy(path, **kwargs):
            if path == h.PANEL_DATABASE:
                assert hook(node.traffic, 101)
                assert not hook(local, 102)  # One shared device slot.
                writer.execute("UPDATE admins SET password_hash='later'")
                writer.commit()
            return copy(path, **kwargs)

        h.backup_database_bytes = during_copy
        files, _ = h.live_backup_sources()
        assert writer.execute('SELECT password_hash FROM admins').fetchone() == ('later',)
    restored = tmp_path / 'copy.db'
    restored.write_bytes(files[h.PANEL_DATABASE.relative_to('/').as_posix()][0])
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute('SELECT password_hash FROM admins').fetchone() == ('hash',)


def test_encrypted_delivery_releases_customer_lock_before_archive_work(ready):
    h = ready
    checked = []

    def check(method):
        def unlocked(*args, **kwargs):
            with h.CUSTOMER_LOCK.open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            checked.append(method.__name__)
            return method(*args, **kwargs)
        return unlocked

    h.pack_backup = check(h.pack_backup)
    h.encrypt_telegram_archive = check(h.encrypt_telegram_archive)
    assert h.send_panel_backup()['sent']
    assert checked == ['pack_backup', 'encrypt_telegram_archive']


@pytest.mark.parametrize('fast', [False, True])
def test_bulk_expiry_keeps_unrelated_rows_and_locks_duplicates_once(customer, fast):
    h = customer
    meta = h.load_meta()
    due = {f'exp{i}': {'expires_at': 1, 'web_login_codes': [1]} for i in range(500)}
    meta['users'].update(due)
    h.save_meta(meta)
    before = h.PASSWD.read_bytes()
    rows = b''.join(name.encode() + b':group:hash\r\n' for name in due)
    tail = b'exp0::!old\nexp1::*\nexp0::duplicate'
    h.PASSWD.write_bytes(before + rows + tail)
    h.lock_password = Mock(side_effect=AssertionError('per-user subprocess'))
    h.revoke_local_sessions = Mock(return_value=set())
    h.write_config_file = Mock(wraps=h.write_config_file)
    assert set(h.expire_users(fast=fast)) == set(due)
    h.write_config_file.assert_called_once()
    assert h.PASSWD.read_bytes() == before + rows.replace(b':hash', b':!hash') + tail.replace(b':duplicate', b':!duplicate')
    saved = h.load_meta()['users']
    assert all(saved[name]['status'] == 'expired' and 'web_login_codes' not in saved[name] for name in due)
    assert saved['alice']['status'] == 'active'


def test_failed_expiry_commit_restores_password_file(customer):
    h = customer
    meta = h.load_meta()
    meta['users']['alice']['expires_at'] = 1
    h.save_meta(meta)
    before = h.PASSWD.read_bytes(), h.META.read_bytes()
    h.save_meta = Mock(side_effect=OSError('disk full'))
    h.revoke_local_sessions = Mock(return_value=set())
    with pytest.raises(OSError, match='disk full'):
        h.expire_users()
    assert h.revoke_local_sessions.call_args.args[0] == {'alice'}
    assert (h.PASSWD.read_bytes(), h.META.read_bytes()) == before
