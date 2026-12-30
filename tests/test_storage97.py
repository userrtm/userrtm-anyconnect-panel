"""Safety archives and retention on isolated hosts, including the previous updater."""
import fcntl
import io
import json
import os
import runpy
import tarfile
import zipfile
from types import SimpleNamespace

import pytest

import update_panel as u
from test_ac30_g7_storage import history, storage
from test_encrypted_backups import SECRET, TOKEN, REPLACEMENT, host, ready
from test_restore_integration import installed
from test_storage80 import copies
from test_update_safety import installation
from test_yt_upgrade import prior_updater


def updater_for(h, monkeypatch):
    monkeypatch.setattr(u, 'runpy', SimpleNamespace(run_path=lambda _: vars(h)))


def test_update_safety_is_recoverable_by_previous_version(installation, ready, monkeypatch, capsys):
    h = ready
    old, _ = prior_updater('1.8.96', 'v1.8.96')
    reader = runpy.run_path(str(u.FILES['helper/ocserv-panel-helper']))
    updater_for(h, monkeypatch)
    old['runpy'] = u.runpy
    # The installed previous updater insists on an exact ZIP pathname.
    old['data_backup']('candidate')
    legacy, = h.BACKUP_DIR.iterdir()
    assert legacy.suffix == '.zip' and zipfile.is_zipfile(legacy)
    previous = legacy.read_bytes()
    u.data_backup('candidate')
    encrypted, = h.BACKUP_DIR.glob('userrtm-panel-pre-update-*.ugbackup')
    assert encrypted.stat().st_mode & 0o777 == 0o600 and not zipfile.is_zipfile(encrypted)
    assert legacy.read_bytes() == previous and not h.documents
    payload = encrypted.read_bytes()
    raw = reader['open_backup_upload'](payload, SECRET, encrypted=True)
    assert raw == h.open_backup_upload(payload, encrypted=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.read('root/' + h.BACKUP_PASSWORDS) == h.PASSWD.read_bytes()
        assert not any('telegram-backup' in name for name in archive.namelist())
    summary = storage(h)
    assert summary['local_zip_count'] == summary['local_encrypted_count'] == 1
    assert summary['local_count'] == 2 and summary['local_protection'] == 'encrypted'
    public = json.dumps(summary) + ''.join(capsys.readouterr())
    assert all(value not in public for value in (TOKEN, SECRET, h.telegram_settings()['encryption']['key']))


@pytest.mark.parametrize('failed', [False, True])
def test_pre_restore_backup_survives_rollback_and_key_rotation(ready, tmp_path, failed):
    h = ready
    _, incoming = h.create_backup(tmp_path / 'incoming.zip')
    previous = b'alice:*:new-value\n'
    h.PASSWD.write_bytes(previous)
    if failed:
        validate = h.validate_live_backup_data

        def fail_after_writes(root, *, preflight=False):
            validate(root, preflight=preflight)
            if not preflight:
                assert h.PASSWD.read_bytes() != previous
                raise RuntimeError('simulated outage')

        h.validate_live_backup_data = fail_after_writes
        with pytest.raises(RuntimeError, match='previous files and service states restored.*simulated outage'):
            h.apply_backup_archive(incoming)
        assert h.PASSWD.read_bytes() == previous
    else:
        status = h.apply_backup_archive(incoming)
        assert status['safety_backup'].endswith('.ugbackup') and not status['quarantined']
        assert h.PASSWD.read_bytes() == b'alice:*:test-alice\n'
    path, = h.BACKUP_DIR.iterdir()
    assert path.name.startswith('userrtm-panel-pre-restore-') and path.suffix == '.ugbackup'
    assert path.stat().st_mode & 0o777 == 0o600 and not zipfile.is_zipfile(path)
    sealed = path.read_bytes()
    h.configure_telegram_backup('', '', 'off', REPLACEMENT)
    with pytest.raises(ValueError, match='original passphrase'):
        h.open_backup_upload(sealed, encrypted=True)
    raw = h.open_backup_upload(sealed, SECRET, encrypted=True)
    bundle, manifest = h.validate_backup_archive(raw)
    with bundle:
        h.validate_backup_payload(bundle, manifest)
        assert bundle.read('root/' + h.BACKUP_PASSWORDS) == previous
    if not failed:
        assert h.apply_backup_archive(raw)['restored']
        assert h.PASSWD.read_bytes() == previous
    assert path.read_bytes() == sealed and not list(h.BACKUP_DIR.glob('*.zip'))


def test_key_in_use_never_retries_with_plaintext(ready, tmp_path, monkeypatch):
    h = ready
    updater_for(h, monkeypatch)
    _, incoming = h.create_backup(tmp_path / 'incoming.zip')
    before = b'alice:*:recent\n'
    h.PASSWD.write_bytes(before)
    h.backup_cipher = lambda *_: (_ for _ in ()).throw(RuntimeError('encryption unavailable'))
    with pytest.raises(RuntimeError, match='encryption unavailable'):
        u.data_backup('candidate')
    with pytest.raises(RuntimeError, match='encryption unavailable'):
        h.apply_backup_archive(incoming)
    assert h.PASSWD.read_bytes() == before and not list(h.BACKUP_DIR.glob('*'))


@pytest.mark.parametrize('held', [True, False])
def test_unavailable_or_held_settings_do_not_lock_out_recovery(ready, held, capfd):
    h = ready
    if held:
        h.TELEGRAM_BACKUP.unlink()
        h.TELEGRAM_BACKUP.mkdir(mode=0o700)
    else:
        settings = h.telegram_settings()
        settings['encryption']['check'] = '00' * 32
        h.save_telegram_settings(settings)
    assert h.local_safety_policy() == ('unavailable', None)
    path, data = h.restore_safety_snapshot(h.local_safety_key())
    assert path.suffix == '.zip' and zipfile.is_zipfile(path)
    assert path.read_bytes() == data and path.stat().st_mode & 0o777 == 0o600
    notice = capfd.readouterr().err
    assert 'unencrypted' in notice and TOKEN not in notice and SECRET not in notice


def test_encrypted_rotation_preserves_zip_history_and_standby(ready, monkeypatch):
    h = ready
    updater_for(h, monkeypatch)
    previous = history(h)
    standby, ciphertext = h.create_backup(telegram_encryption=h.local_safety_key())
    os.utime(standby, (1, 1))
    for n in range(31):
        path = h.BACKUP_DIR / f'userrtm-panel-pre-restore-{10**18+n}.ugbackup'
        h._store_local_backup(path, ciphertext, rotate=True)
    u.data_backup('candidate')
    assert len(list(h.BACKUP_DIR.glob('userrtm-panel-pre-*.ugbackup'))) == 30
    assert all(z.read_bytes() == b'fixture' for z in previous)
    assert standby.read_bytes() == ciphertext
    with h._standby_directory() as directory:
        assert h._latest_encrypted_backup(directory)[1] == standby.name


def test_storage_distinguishes_staging_and_primary(host, monkeypatch):
    h = host
    h.create_backup()

    def usage(path):
        free = 1 if path == h.tempfile.gettempdir() else 9 * 10**9
        return SimpleNamespace(total=10**10, free=free, used=10**10-free)

    monkeypatch.setattr(h.shutil, 'disk_usage', usage)
    stats = storage(h)
    assert stats['local_protection'] == 'private' and stats['local_zip_count'] == 1
    assert stats['warning'] and stats['free_bytes'] == 1 and stats['staging_warning']
    for label in ('main', 'data', 'backup'):
        assert stats[label+'_free_bytes'] == 9 * 10**9 and not stats[label+'_warning']


def test_legacy_complete_unmanifested_snapshot_remains_selectable(installation):
    current = copies(installation, 6)[0]
    legacy = current.with_name('userrtm-panel-update-backup-1000000000.tar.gz')
    with tarfile.open(legacy, 'w:gz') as archive:
        for path in u.FILES.values():
            archive.add(path, arcname=str(path.relative_to('/')))
    legacy.chmod(0o600)
    expected = u.read_snapshot(legacy)
    assert all(expected.get(item) for item in u.FILES.values())
    installation.cli('--snapshot-keep', '3')
    u.prune_software_archives()
    assert u.read_snapshot(legacy) == expected
    assert current.exists() and u.snapshot_storage()['snapshot_count'] == 5


def test_pending_key_save_stops_before_capture_or_downtime(ready, tmp_path, monkeypatch):
    h = ready
    updater_for(h, monkeypatch)
    _, incoming = h.create_backup(tmp_path / 'incoming.zip')
    with h.TELEGRAM_BACKUP.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(RuntimeError, match='settings are changing'):
            u.data_backup('candidate')
        with pytest.raises(RuntimeError, match='settings are changing'):
            h.apply_backup_archive(incoming)
        assert not list(h.BACKUP_DIR.glob('*'))
    u.data_backup('candidate')
    assert len(list(h.BACKUP_DIR.glob('*.ugbackup'))) == 1


def test_private_damaged_recovery_material_is_counted_separately(ready, tmp_path):
    h = ready
    _, incoming = h.create_backup(tmp_path / 'incoming.zip')
    h.META.write_bytes(b'damaged')
    result = h.apply_backup_archive(incoming)
    path = h.BACKUP_DIR / result['safety_backup']
    assert path.suffix == '.quarantine' and path.stat().st_mode & 0o777 == 0o600
    stats = storage(h)
    assert stats['local_quarantine_count'] == 1
    assert stats['local_count'] == stats['local_zip_count'] == stats['local_encrypted_count'] == 0
    assert not h.documents


def test_legacy_zip_count_does_not_authorize_rotation(host):
    h = host
    modern = history(h)
    legacy = h.BACKUP_DIR / 'userrtm-panel-20240101-120000.zip'
    legacy.write_bytes(b'legacy archive')
    legacy.chmod(0o600)
    os.utime(legacy, (1, 1))
    h.create_backup()
    assert legacy.read_bytes() == b'legacy archive'
    assert not modern[0].exists() and all(path.exists() for path in modern[1:])
    assert storage(h)['local_zip_count'] == 31
