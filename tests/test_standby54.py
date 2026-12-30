"""Verify encrypted recovery copies only inside the disposable installed host."""
import io
import json
import os
import zipfile

import pytest

from test_encrypted_backups import SECRET, TOKEN, host, upload
from test_restore_integration import installed


HUB = 'A' * 43 + '='


@pytest.fixture
def local(host):
    h = host
    h.HUB_CONFIG.write_text(json.dumps({'public_key': HUB}))
    # The worker already has a derived key. Keep the full passphrase derivation
    # for the cross-host restore test below.
    h.backup_master_key = lambda *args: os.urandom(32)
    h.save_telegram_settings(dict(token=TOKEN, chat_id='-77', interval_hours='10', last_sent_at=123456,
                                  encryption=h.new_telegram_key(SECRET)))
    h.key = h.telegram_key(h.telegram_settings())
    h.stage = h.BACKUP_DIR / h.STANDBY_FILE
    h.status = h.TELEGRAM_BACKUP.with_name('standby-status.json')
    return h


def test_staging_uses_latest_local_encrypted_archive_and_survives_rotation(local):
    h = local
    assert h.standby_status() == dict(last_backup_at=123456, encrypted=True, hub=True,
                                      interval_hours=10, armed=False, verify=None)
    old, _ = h.create_backup(telegram_encryption=h.key)
    os.utime(old, (10, 10))
    newest, ciphertext = h.create_backup(telegram_encryption=h.key)
    plain, original = h.create_backup()  # A newer plain rollback ZIP must never win.
    live = {p: p.read_bytes() for p in (h.PANEL_DATABASE, h.CONFIG, h.PASSWD, h.TELEGRAM_BACKUP, h.HUB_CONFIG)}
    request = {'op': 'vpn_health_verify', 'confirm': 'verify_backup'}
    response = h.locked_action(request)['standby']['verify']
    with pytest.raises(ValueError, match='health_cooldown'):
        h.locked_action(request)
    assert response['ok'] and 0 < response['created_at'] <= response['at']
    assert h.standby_status()['verify'] == response and h.standby_status()['armed']
    assert h.stage.read_bytes() == ciphertext and h.stage.stat().st_ino != newest.stat().st_ino
    assert h.status.stat().st_mode & 0o777 == h.stage.stat().st_mode & 0o777 == 0o600
    assert all(path.read_bytes() == original for path, original in live.items())
    assert not h.jobs and not h.documents and not h.RESTORE_STATUS.exists()
    for private in (SECRET, TOKEN, HUB, 'alice', h.key[1].hex(), h.key[0].hex(), '-77'):
        assert private not in h.status.read_text() + json.dumps(h.standby_status())
    for i in range(31):
        path = h.BACKUP_DIR / f'userrtm-panel-20261015-112233-{i:08x}.ugbackup'
        path.write_bytes(ciphertext)
        path.chmod(0o600)
        os.utime(path, (2000000000, 2000000000))
    # Rotate encrypted history independently. The older ZIP and the verified
    # standby copy must both survive eviction of the original source.
    _, sealed = h.create_backup(telegram_encryption=h.key)
    raw = h.open_backup_upload(sealed, encrypted=True)
    assert not newest.exists() and h.stage.read_bytes() == ciphertext
    assert plain.read_bytes() == original
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert all('standby' not in name and '/backups/' not in name for name in archive.namelist())
    assert h.standby_status()['armed']


@pytest.mark.parametrize('bad', ['tamper', 'plain', 'wrong_hub', 'bad_payload', 'renaming', 'wrong_key'])
def test_bad_latest_cannot_replace_the_previous_verified_copy(local, bad):
    h = local
    earlier, valid = h.create_backup(telegram_encryption=h.key)
    assert h.verify_standby_backup()['ok']
    os.utime(earlier, (10, 10))
    latest, encrypted = h.create_backup(telegram_encryption=h.key)
    if bad == 'tamper':
        latest.write_bytes(encrypted[:-1] + bytes([encrypted[-1] ^ 1]))
    if bad == 'plain':
        latest.write_bytes(h.open_backup_upload(encrypted))
    if bad == 'wrong_hub':
        h.HUB_CONFIG.write_text(json.dumps({'public_key': 'B' * 43 + '='}))
    if bad == 'bad_payload':
        # Valid authenticated envelope, ZIP, paths and hashes. The SQLite
        # content itself is corrupt and must fail full payload validation.
        files, links = h.backup_sources()
        files[h.BACKUP_PANEL_DB] = (b'bad database', 0o600, 0, 0)
        validate = h.validate_backup_payload
        h.validate_backup_payload = lambda *args: None
        invalid = h.pack_backup(files, links)
        h.validate_backup_payload = validate
        latest.write_bytes(h.encrypt_telegram_archive(invalid, h.key))
    if bad == 'renaming':
        def replace(src, dst, **kwargs):
            if dst == h.STANDBY_FILE:
                raise OSError('simulated publish failure')
            os.replace(src, dst, **kwargs)
        h.os.replace = replace
    if bad == 'wrong_key':
        h.save_telegram_settings(dict(h.telegram_settings(), encryption=h.new_telegram_key(SECRET)))
    failed = h.verify_standby_backup()
    assert not failed['ok'] and h.standby_status()['verify'] == failed
    assert h.standby_status()['armed'] is (bad not in ('wrong_hub', 'wrong_key'))
    assert h.stage.read_bytes() == valid and not list(h.BACKUP_DIR.glob('.standby-*'))
    assert not h.jobs and not h.documents


@pytest.mark.parametrize('unsafe', ['directory', 'source', 'hardlink', 'mode', 'fifo', 'oversize', 'hub', 'stage'])
def test_unsafe_staging_paths_and_oversized_input(local, unsafe):
    h = local
    path, _ = h.create_backup(telegram_encryption=h.key)
    if unsafe in ('directory', 'source', 'hub', 'stage'):
        name = {'directory': h.BACKUP_DIR, 'source': path, 'hub': h.HUB_CONFIG, 'stage': h.stage}[unsafe]
        renamed = name.with_name('original')
        if unsafe == 'stage':
            renamed.write_bytes(b'unchanged')
        else:
            name.rename(renamed)
        name.symlink_to(renamed)
    elif unsafe == 'mode':
        path.chmod(0o644)
    elif unsafe == 'oversize':
        with path.open('wb') as handle:
            handle.truncate(h.MAX_TELEGRAM_BYTES + 1)
    elif unsafe == 'hardlink':
        os.link(path, path.with_name('alias'))
    else:
        path.unlink()
        os.mkfifo(path, 0o600)
    assert not h.verify_standby_backup()['ok']
    assert not h.standby_status()['armed']
    if unsafe == 'stage':
        assert h.stage.is_symlink() and renamed.read_bytes() == b'unchanged'
    else:
        assert not h.stage.exists()


def test_missing_backup_and_changed_stage_fail_closed(local):
    h = local
    h.HUB_CONFIG.unlink()
    assert not h.standby_status()['hub'] and not h.verify_standby_backup()['ok']
    h.create_backup(telegram_encryption=h.key)
    assert h.verify_standby_backup()['ok'] and h.standby_status()['armed']
    h.stage.write_bytes(b'tampered')
    assert not h.standby_status()['armed']
    h.status.write_text('{"at":true,"ok":true,"created_at":"invalid"}')
    assert h.standby_status()['verify'] is None


def test_staged_copy_restores_only_through_the_existing_authenticated_flow(host):
    h = host
    h.configure_telegram_backup(TOKEN, '-77', 'off', SECRET)
    h.jobs.clear()
    h.HUB_CONFIG.write_text(json.dumps({'public_key': HUB}))
    h.create_backup(telegram_encryption=h.telegram_key(h.telegram_settings()))
    assert h.verify_standby_backup()['ok'] and not h.jobs
    content = (h.BACKUP_DIR / h.STANDBY_FILE).read_bytes()
    h.TELEGRAM_BACKUP.unlink()
    h.META.write_text('{"users":{}}')
    h.PASSWD.write_text('')
    assert upload(h, content, SECRET)['started']
    h.sys.argv = h.jobs[-1][-3:]
    h.main()
    assert json.loads(h.RESTORE_STATUS.read_text())['phase'] == 'restored'
    assert h.users_list() == {'alice': 'alice:*:test-alice'}
