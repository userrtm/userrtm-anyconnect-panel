"""Regression cases for legacy backups, restore state and Telegram scheduling."""
import base64
import fcntl
import io
import json
import sqlite3
import subprocess
import zipfile
from contextlib import closing
from types import SimpleNamespace

import pytest

from admin_fixture import bind_admin_session
from test_restore_integration import PANEL, VPN, installed, load_module, seed


def stopped(args, **kw):
    if args[:2] == ['systemctl', 'is-active']:
        return SimpleNamespace(returncode=3, stdout='inactive')
    assert args[:2] == ['ocserv', '-t']
    return SimpleNamespace(returncode=0)


def test_missing_password_and_orphan_limit_are_quarantined_only_on_restore(installed):
    h = installed
    seed(h, 'alice')
    meta = h.load_meta()
    meta['users']['bob'] = {'status': 'active', 'setup_password': 'old', 'max_same_clients': 4}
    h.save_meta(meta)
    for name in ('bob', 'removed'):
        (h.USER_CONFIG_DIR / name).write_bytes(b'')
    original = h.META.read_bytes()
    path, content = h.create_backup()
    assert h.META.read_bytes() == original
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest.pop('missing_passwords') == ['bob']
        assert archive.read('root/' + h.BACKUP_META) == original
        with pytest.raises(ValueError, match='no VPN password'):
            h.validate_backup_payload(archive, manifest)
    h.run = stopped
    result = h.apply_backup_archive(content)
    assert result['restored'] and not result['quarantined']
    assert h.load_meta()['users'] == {
        'alice': {'status': 'active', 'max_same_clients': 10},
        'bob': {'status': 'disabled', 'max_same_clients': 4},
    }
    assert set(h.users_list()) == {'alice'}
    assert [file.name for file in h.USER_CONFIG_DIR.iterdir()] == ['alice']


def test_legacy_wal_is_verified_and_consolidated_before_restore(installed):
    h = installed
    seed(h, 'alice')
    db = h.META.with_name('traffic.db')
    traffic = load_module('traffic_restore', 'helper/panel-traffic')
    with closing(sqlite3.connect(db)) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA wal_autocheckpoint=0')
        traffic.ensure_tables(con)
        con.commit()
        con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        for user in ('alice', 'removed'):
            con.execute('INSERT INTO usage VALUES (?, 90, 12)', (user,))
            traffic.remember_device(con, user, {'model': 'Example'}, 100, 200)
        con.execute("INSERT INTO active_devices VALUES ('1','alice',100,'Old','','')")
        con.commit()
        files, links = h.backup_sources()
        files[h.BACKUP_TRAFFIC_DB] = (db.read_bytes(), 0o600, 0, 0)
        wal = db.with_name('traffic.db-wal').read_bytes()
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as con:
        con.execute('CREATE TABLE setup_device_reports (username TEXT PRIMARY KEY, model TEXT, platform TEXT, reported_at REAL)')
        con.execute("INSERT INTO setup_device_reports VALUES ('removed','Old','Android',123)")
        con.commit()
    files[h.BACKUP_PANEL_DB] = (h.PANEL_DATABASE.read_bytes(), 0o600, 0, 0)
    sources = h.backup_sources
    try:
        h.backup_sources = lambda: (files, links)
        for invalid in (wal[:-1], wal[:-1] + bytes([wal[-1] ^ 1])):
            files[h.BACKUP_TRAFFIC_DB + '-wal'] = (invalid, 0o600, 0, 0)
            with pytest.raises(ValueError, match='WAL'):
                h.create_backup()
        files[h.BACKUP_TRAFFIC_DB + '-wal'] = (wal, 0o600, 0, 0)
        files[h.BACKUP_TRAFFIC_DB + '-shm'] = (b'stale memory index', 0o600, 0, 0)
        _, payload = h.create_backup()
    finally:
        h.backup_sources = sources
    db.unlink()
    h.run = stopped
    assert h.apply_backup_archive(payload)['restored']
    assert not db.with_name('traffic.db-shm').exists()
    assert not db.with_name('traffic.db-wal').exists()
    with closing(sqlite3.connect(db)) as con:
        assert con.execute('SELECT * FROM usage').fetchall() == [('alice', 90, 12)]
        assert con.execute('SELECT username FROM device_history').fetchall() == [('alice',)]
        assert con.execute('SELECT * FROM active_devices').fetchall() == []
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as con:
        assert con.execute('SELECT * FROM setup_device_reports').fetchall() == []


@pytest.mark.parametrize('bad', [
    b'{"users":{"alice":{},"alice":{}}}',
    b'{"users":{"alice":{"created_at":NaN}}}',
])
def test_ambiguous_json_does_not_replace_a_good_backup(installed, bad):
    h = installed
    seed(h, 'alice')
    path, content = h.create_backup()
    h.META.write_bytes(bad)
    with pytest.raises(ValueError):
        h.create_backup(path)
    assert path.read_bytes() == content


def test_repeated_backup_and_manifest_mismatch(installed):
    h = installed
    seed(h, 'alice')
    h.time = SimpleNamespace(**vars(h.time))
    h.time.strftime = lambda *a: 'same-second'
    h.META.with_name('.telegram-backup.json-temp').write_bytes(b'confidential')
    first, content = h.create_backup()
    second, _ = h.create_backup()
    assert first != second and first.exists() and second.exists()
    with zipfile.ZipFile(first) as z:
        assert not any('telegram-backup' in name for name in z.namelist())
    extra = io.BytesIO(content)
    with zipfile.ZipFile(extra, 'a') as z:
        z.writestr('root/etc/ocserv-panel/extra.json', b'{}')
    with pytest.raises(ValueError, match='manifest'):
        h.apply_backup_archive(extra.getvalue())
    h.NETWORK.write_bytes(b'[]')
    with pytest.raises(ValueError, match='settings'):
        h.create_backup()


def test_restore_busy_updater_and_uncertain_service_state_do_not_write(installed):
    h = installed
    seed(h, 'alice')
    _, content = h.create_backup()
    with h.CONFIG_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            h.apply_backup_archive(content)
    calls = []

    def transitioning(args, **kw):
        if args[0] == 'ocserv':
            return SimpleNamespace(returncode=0)
        calls.append(args)
        return SimpleNamespace(returncode=3, stdout='activating')

    h.run = transitioning
    with pytest.raises(RuntimeError, match='confirm the state'):
        h.apply_backup_archive(content)
    assert calls == [['systemctl', 'is-active', VPN]]


def test_rollback_removes_traffic_created_during_failed_startup(installed):
    h = installed
    seed(h, 'alice')
    _, content = h.create_backup()
    db = h.META.with_name('traffic.db')
    active = {PANEL}
    restarting = set()

    def run(args, **kw):
        if args[0] == 'ocserv':
            return SimpleNamespace(returncode=0)
        _, action, service = args
        if action == 'is-active':
            if service in restarting:
                return SimpleNamespace(returncode=3, stdout='activating')
            return SimpleNamespace(returncode=0 if service in active else 3)
        assert service == PANEL
        if action == 'stop':
            active.remove(PANEL)
            restarting.discard(PANEL)
        elif action == 'start':
            active.add(PANEL)
        return SimpleNamespace(returncode=0)

    calls = []

    def health():
        if not calls:
            calls.append('reject')
            restarting.add(PANEL)
            for suffix in ('', *h.DATABASE_SIDECARS):
                db.with_name(db.name + suffix).write_bytes(b'stale')
            raise RuntimeError('HTTPS failed')
        calls.append('accept')

    h.run = run
    h.verify_restored_panel = health
    with pytest.raises(RuntimeError, match='previous files and service states restored'):
        h.apply_backup_archive(content)
    assert calls == ['reject', 'accept']
    assert active == {PANEL}
    assert list(db.parent.glob('traffic.db*')) == []


def test_safety_snapshot_readback_mismatch_aborts_before_replacement(installed):
    h = installed
    seed(h, 'alice')
    _, raw = h.create_backup()
    h.SECRET_KEY.write_text('current-secret')
    h.run = stopped

    def short_write(path, content, mode):
        assert path.parent == h.BACKUP_DIR
        path.write_bytes(content[:50])

    h.write_config_file = short_write
    with pytest.raises(RuntimeError, match='read-back verification'):
        h.apply_backup_archive(raw)
    assert h.SECRET_KEY.read_text() == 'current-secret'


def test_scheduler_preserves_previous_configuration_after_timeout(installed):
    h = installed
    for path in (h.TELEGRAM_BACKUP_TIMER, h.TELEGRAM_BACKUP_UNIT):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    token = '123456:' + 'T' * 32
    h.TELEGRAM_BACKUP.write_text(json.dumps({'token': token, 'chat_id': '5', 'interval_hours': '5', 'last_sent_at': 7}))
    original = h.TELEGRAM_BACKUP.read_bytes()

    def timeout(args, **kw):
        assert '--now' in args and 'enable' in args
        raise subprocess.TimeoutExpired('systemd-run', 30)

    h.run = timeout
    with pytest.raises(subprocess.TimeoutExpired):
        h.configure_telegram_backup('', '6', '10', 'example-telegram-passphrase')
    assert h.TELEGRAM_BACKUP.read_bytes() == original
    commands = []
    h.run = lambda args, **kw: commands.append(args) or SimpleNamespace(returncode=0)
    h.configure_telegram_backup('', '6', 'off')
    assert 'disable' in commands[-1]
    assert 'last_sent_at' not in h.telegram_settings()


def test_failed_job_is_not_left_queued_or_uploaded(installed):
    h = installed
    seed(h, 'alice')
    h.save_telegram_settings({'token': 'test', 'chat_id': '5', 'interval_hours': 'off',
                              'encryption': h.new_telegram_key('example-telegram-passphrase')})
    h.run = lambda args, **kw: SimpleNamespace(returncode=1, stderr='unit unavailable')
    with pytest.raises(RuntimeError, match='unit unavailable'):
        h.queue_panel_backup()
    assert json.loads(h.BACKUP_STATUS.read_text())['phase'] == 'failed'
    _, content = h.create_backup()
    with pytest.raises(RuntimeError, match='unit unavailable'):
        h.action({'op': 'restore_panel_backup', 'archive_b64': base64.b64encode(content).decode()})
    assert json.loads(h.RESTORE_STATUS.read_text())['phase'] == 'failed'
    assert list(h.BACKUP_DIR.glob('restore-upload-*.zip')) == []


def test_stale_gateway_credentials_removed_and_failure_rolls_them_back(installed):
    h = installed
    seed(h, 'alice')
    h.NETWORK.write_text(json.dumps({'primary_host': 'restored.example.test'}))
    h.META.with_name('update-status.json').write_text('{"phase":"running"}')
    path, content = h.create_backup()
    with zipfile.ZipFile(path) as z:
        assert not any(name.endswith('update-status.json') for name in z.namelist())
    h.SECRET_KEY.write_text('other-secret')
    h.NETWORK.write_text(json.dumps({'primary_host': 'previous.example.test'}))
    old = 'old.example.test'
    key = h.tunnel_action({'op': 'tunnel_enroll', 'domain': old})['key']
    registry = h.load_tunnels()
    registry['gateways'][old]['applied'] = {'target': 'local', 'domain': old}
    h.save_tunnels(registry)
    assert h.profile_endpoints()[0]['host'] == old

    def reject_live_config(args, **kw):
        if args[0] == 'ocserv' and args[-1] == str(h.CONFIG):
            assert not h.TUNNEL.exists()
            return SimpleNamespace(returncode=1)
        return stopped(args, **kw)

    h.run = reject_live_config
    with pytest.raises(RuntimeError, match='previous files and service states restored'):
        h.apply_backup_archive(content)
    assert h.authenticate_gateway(h.load_tunnels()['gateways'], key) == old
    assert h.profile_endpoints()[0]['host'] == old
    assert h.SECRET_KEY.read_text() == 'other-secret'
    h.run = stopped
    assert h.apply_backup_archive(content)['restored']
    assert h.authenticate_gateway(h.load_tunnels()['gateways'], key) is None
    assert [row['host'] for row in h.profile_endpoints()] == ['restored.example.test']


def test_foreign_wireguard_hub_fails_before_service_stop(installed):
    h = installed
    seed(h, 'alice')
    h.HUB_CONFIG.write_text(json.dumps({'public_key': 'A' * 43 + '='}))
    _, content = h.create_backup()
    h.HUB_CONFIG.write_text(json.dumps({'public_key': 'B' * 43 + '='}))
    with pytest.raises(ValueError, match='WireGuard hub identity'):
        h.apply_backup_archive(content)
    assert h.read_tunnel_hub()['public_key'] == 'B' * 43 + '='


def test_probe_storage_stays_local_during_busy_backup_and_restore(installed):
    h = installed
    seed(h, 'alice')
    base = 'var/lib/ocserv-panel/network-observations.sqlite3'
    runtime = [base + suffix for suffix in ('', '-journal', '-wal', '-shm')]
    db = h.PANEL_DATABASE.with_name('network-observations.sqlite3')
    with closing(sqlite3.connect(db)) as writer:
        writer.execute('CREATE TABLE observations(hour INTEGER)')
        writer.execute('INSERT INTO observations VALUES(123)')
        assert db.with_name(db.name + '-journal').exists()
        files, links = h.backup_sources()
        assert h.BACKUP_PANEL_DB in files
        assert set(runtime).isdisjoint(files)
        writer.commit()
        assert writer.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
        writer.execute('INSERT INTO observations VALUES(456)')
        writer.commit()
        path, _ = h.create_backup()
        with zipfile.ZipFile(path) as archive:
            assert all('network-observations.sqlite3' not in key for key in archive.namelist())
    # Archives from an earlier build may contain these files. Never overwrite this host's counters.
    real_sources = h.backup_sources
    try:
        for name in runtime:
            files[name] = (b'unrelated transient data', 0o600, 0, 0)
        h.backup_sources = lambda: (files, links)
        _, content = h.create_backup()
    finally:
        h.backup_sources = real_sources
    h.run = stopped
    assert h.apply_backup_archive(content)['restored']
    assert all(not db.with_name(db.name + suffix).exists() for suffix in h.DATABASE_SIDECARS)
    with closing(sqlite3.connect(db)) as reader:
        assert reader.execute('SELECT * FROM observations ORDER BY hour').fetchall() == [(123,), (456,)]


@pytest.mark.parametrize('which', ['metadata', 'traffic', 'panel', 'limit'])
def test_valid_upload_recovers_over_damaged_data_with_private_quarantine(installed, which):
    h = installed
    seed(h, 'alice')
    good, payload = h.create_backup()
    name = {'metadata': h.BACKUP_META, 'traffic': h.BACKUP_TRAFFIC_DB,
            'panel': h.BACKUP_PANEL_DB, 'limit': h.BACKUP_LIMIT_PREFIX + 'alice'}[which]
    damaged = b'' if which == 'limit' else b'corrupt bytes'
    target = h.Path('/' + name)
    target.write_bytes(damaged)
    h.run = stopped
    # Regular backup policy is unchanged. Corruption may not travel as a normal upload.
    with pytest.raises((ValueError, RuntimeError)):
        h.create_backup()
    result = h.apply_backup_archive(payload)
    assert result['restored'] and result['quarantined']
    assert good.read_bytes() == payload
    assert h.load_meta()['users']['alice']['max_same_clients'] == 10
    assert (h.USER_CONFIG_DIR / 'alice').read_bytes() == b'max-same-clients = 10\n'
    assert not h.META.with_name('traffic.db').exists()
    h.validate_backup_database(h.PANEL_DATABASE, panel=True)
    copy = h.BACKUP_DIR / result['safety_backup']
    assert copy.suffix == '.quarantine' and copy.stat().st_mode & 0o777 == 0o600
    with zipfile.ZipFile(copy) as bundle:
        assert bundle.read('root/' + name) == damaged
    with pytest.raises(ValueError, match='invalid backup format'):
        h.apply_backup_archive(copy.read_bytes())


def test_quarantine_rollback_replays_journals_and_last_pre_shutdown_changes(installed):
    h = installed
    seed(h, 'alice')
    _, payload = h.create_backup()
    h.META.write_bytes(b'bad metadata')
    state = {PANEL, VPN}
    old_files = {h.META: b'bad metadata', h.PASSWD: b'alice:*:latest\n'}
    for suffix in ('', *h.DATABASE_SIDECARS):
        path = h.META.with_name('traffic.db' + suffix)
        old_files[path] = b'damaged' + suffix.encode()
        path.write_bytes(old_files[path])

    def host(args, **kw):
        if args[0] == 'ocserv':
            # Fail only after the incoming data is installed, not at staging.
            return SimpleNamespace(returncode=int(args[-1] == str(h.CONFIG)))
        _, op, service = args
        if op == 'is-active':
            return SimpleNamespace(returncode=0 if service in state else 3)
        if op == 'stop':
            state.remove(service)
            if service == VPN:
                h.PASSWD.write_bytes(old_files[h.PASSWD])
        else:
            assert op == 'start'
            state.add(service)
        return SimpleNamespace(returncode=0)

    h.run = host
    h.verify_restored_panel = lambda: None
    with pytest.raises(RuntimeError, match='previous files and service states restored'):
        h.apply_backup_archive(payload)
    assert state == {PANEL, VPN}
    [copy] = h.BACKUP_DIR.glob('*.quarantine')
    with zipfile.ZipFile(copy) as bundle:
        for path, previous in old_files.items():
            assert path.read_bytes() == previous
            assert bundle.read('root/' + path.relative_to('/').as_posix()) == previous


def test_quarantine_short_write_prevents_replacement(installed):
    h = installed
    seed(h, 'alice')
    _, payload = h.create_backup()
    h.META.write_bytes(b'corrupt data')
    h.run = stopped

    def short_write(path, data, mode):
        assert path.suffix == '.quarantine'
        path.write_bytes(data[:30])

    h.write_config_file = short_write
    with pytest.raises(RuntimeError, match='read-back verification'):
        h.apply_backup_archive(payload)
    assert h.META.read_bytes() == b'corrupt data'


def test_recovery_rejects_journal_link_before_stopping_services(installed):
    h = installed
    seed(h, 'alice')
    _, payload = h.create_backup()
    h.META.write_bytes(b'corrupt data')
    h.META.with_name('traffic.db-wal').symlink_to(h.SECRET_KEY)

    def staged_only(args, **kw):
        assert args[0] == 'ocserv'
        return SimpleNamespace(returncode=0)

    h.run = staged_only
    with pytest.raises(RuntimeError, match='journal link'):
        h.apply_backup_archive(payload)
    assert h.META.read_bytes() == b'corrupt data'
    assert h.SECRET_KEY.read_text() == 'integration-secret'


def test_restore_preflight_includes_current_wal_and_rechecks_after_shutdown(installed):
    h = installed
    seed(h, 'alice')
    _, payload = h.create_backup()
    state = {PANEL}
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA wal_autocheckpoint=0')
        con.execute('DELETE FROM admins')
        con.commit()
        con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        con.execute("INSERT INTO admins VALUES ('wal-only', 'hash')")
        con.commit()
        assert not h.restore_requires_quarantine(h.Path('/'), preview=True)
    original = h.META.read_bytes()
    h.META.write_bytes(b'transient preflight issue')

    def host(args, **kw):
        if args[0] == 'ocserv':
            return SimpleNamespace(returncode=0)
        _, op, service = args
        if op == 'is-active':
            return SimpleNamespace(returncode=0 if service in state else 3)
        if op == 'stop':
            state.remove(service)
            h.META.write_bytes(original)
        else:
            assert op == 'start'
            state.add(service)
        return SimpleNamespace(returncode=0)

    h.run = host
    h.verify_restored_panel = lambda: None
    result = h.apply_backup_archive(payload)
    assert result['restored'] and not result['quarantined']
    assert result['safety_backup'].endswith('.zip')
    assert not list(h.BACKUP_DIR.glob('*.quarantine'))


def test_authenticated_restore_worker_still_reachable_with_unreadable_customers(installed, monkeypatch):
    h = installed
    seed(h, 'alice')
    _, payload = h.create_backup()
    h.META.write_bytes(b'{broken')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    monkeypatch.setenv('PANEL_SECRET_KEY', 'integration-secret')
    panel = load_module('corrupt_restore_panel', 'app.py')
    panel.helper = h.locked_action
    jobs = []

    def host(args, **kw):
        if args[0] == 'systemd-run':
            jobs.append(args[-3:])
            return SimpleNamespace(returncode=0)
        return stopped(args, **kw)

    h.run = host
    client = panel.app.test_client()
    origin = 'https://panel.example.test'
    with client.session_transaction(base_url=origin) as session:
        bind_admin_session(panel, session, 'alice', 'test')
    response = client.post('/api/backups/restore', base_url=origin, headers={'X-CSRF-Token': 'test'},
                           data={'backup': (io.BytesIO(payload), 'valid.zip')})
    assert response.status_code == 200 and response.get_json()['started']
    [h.sys.argv] = jobs
    h.main()
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['phase'] == 'restored' and status['quarantined']
    assert 'alice' in h.load_meta()['users']
