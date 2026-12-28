"""True scrypt/HKDF/AES-GCM round trips. No production chat, credentials or service manager."""
import base64
import hashlib
import io
import json
import os
import sqlite3
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from test_restore_integration import installed, seed

TOKEN = '123456:' + 'T' * 33
SECRET = 'Sınama üçin gizlin söz 12'
REPLACEMENT = 'second unrelated test secret'


@pytest.fixture
def host(installed):
    h = installed
    h.sys.exit = sys.exit
    seed(h, 'alice')
    for path in (h.TELEGRAM_BACKUP_TIMER, h.TELEGRAM_BACKUP_UNIT):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    h.jobs = []

    def run(args, **kw):
        if args[0] == 'systemd-run':
            h.jobs.append(args)
        elif args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        else:
            assert args[0] in ('ocserv', 'ss', h.NAT)
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    h.run = run
    h.ufw_udp_status = lambda *a: None
    h.documents = []
    h.telegram_send_document = lambda token, chat, path, content: h.documents.append((path, content))
    return h


@pytest.fixture
def ready(host):
    h = host
    response = h.action(dict(op='configure_telegram_backup', token=TOKEN, chat_id='-77',
                             interval='off', passphrase=SECRET))
    assert response.pop('summary')['next_run_at'] is None
    assert response == {'configured': True, 'encryption_ready': True, 'interval_hours': 'off'}
    return h


def upload(h, content, passphrase='', encrypted=True):
    return h.action(dict(op='restore_panel_backup', archive_b64=base64.b64encode(content).decode(),
                         passphrase=passphrase, encrypted=encrypted))


def test_external_recovery_and_authenticated_backups(ready, capsys):
    h = ready
    manual = h.action(dict(op='send_panel_backup'))
    h.sys.argv = h.jobs[-1][-4:]
    h.main()
    status = json.loads(h.BACKUP_STATUS.read_text())
    assert status['id'] == manual['backup_id'] and status['phase'] == 'sent' and status['encrypted']
    [(path, payload)] = h.documents
    assert path.suffix == '.ugbackup' and path.read_bytes() == payload
    assert path.stat().st_mode & 0o777 == 0o600
    assert not list(h.BACKUP_DIR.glob('*.zip'))
    assert not zipfile.is_zipfile(io.BytesIO(payload))
    # Derive the archive key independently of the helper, with only password + envelope.
    assert payload[:10] == b'UGBACKUP\x01\x01'
    master = hashlib.scrypt(SECRET.encode(), salt=payload[10:26], n=131072, r=8, p=1,
                            maxmem=256 * 1024**2, dklen=32)
    per_file = HKDF(algorithm=hashes.SHA256(), length=32, salt=payload[26:42],
                    info=b'UserrTM AnyConnect Telegram backup v1').derive(master)
    raw = AESGCM(per_file).decrypt(payload[42:54], payload[54:], payload[:54])
    assert raw == h.open_backup_upload(payload)
    assert h.TELEGRAM_BACKUP.stat().st_mode & 0o777 == 0o600
    assert SECRET not in h.TELEGRAM_BACKUP.read_text()
    assert 'token' not in json.loads(h.TELEGRAM_BACKUP.read_text())  # A rolled back helper cannot send raw ZIPs.
    exposed = json.dumps([h.jobs, h.maintenance_state(), status], ensure_ascii=False) + capsys.readouterr().out
    for private in (SECRET, TOKEN, master.hex()):
        assert private not in exposed
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.testzip() is None
        assert z.read('root/' + h.BACKUP_PASSWORDS) == b'alice:*:test-alice\n'
        for file in z.namelist():
            assert 'telegram-backup' not in file
            assert all(value not in z.read(file) for value in (TOKEN.encode(), SECRET.encode(), master.hex().encode()))


@pytest.mark.parametrize('phrase', [SECRET, '82740136'], ids=['long', 'eight-digits'])
def test_new_host_restore_with_password_uses_encrypted_stage_and_preserves_settings(host, phrase):
    h = host
    h.configure_telegram_backup(TOKEN, '-77', 'off', phrase)
    h.send_panel_backup()
    _, payload = h.documents[0]
    h.TELEGRAM_BACKUP.unlink()
    h.SECRET_KEY.write_text('replacement-host-key')
    h.META.write_text('{"users":{}}')
    h.PASSWD.write_text('')
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        db.execute("UPDATE admins SET username = 'replacement'")
        db.commit()
    with pytest.raises(ValueError, match='original passphrase'):
        upload(h, payload)
    with pytest.raises(ValueError, match='incorrect'):
        upload(h, payload, REPLACEMENT)
    assert not h.RESTORE_STATUS.exists() and not list(h.BACKUP_DIR.glob('restore-upload-*'))
    result = upload(h, payload, phrase)
    h.sys.argv = h.jobs[-1][-3:]
    assert phrase not in repr(h.jobs) and TOKEN not in repr(h.jobs)
    stage = Path(h.sys.argv[-1])
    assert stage.suffix == '.stage' and not zipfile.is_zipfile(stage)
    assert stage.stat().st_mode & 0o777 == 0o600
    h.main()
    assert not stage.exists() and not h.TELEGRAM_BACKUP.exists()
    assert h.users_list() == {'alice': 'alice:*:test-alice'}
    assert h.SECRET_KEY.read_text() == 'integration-secret'
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        assert db.execute('SELECT username FROM admins').fetchall() == [('alice',)]
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['phase'] == 'restored' and status['id'] == result['restore_id']


def test_key_rotation_and_fresh_per_archive_keys(ready):
    h = ready
    h.configure_telegram_backup('', '', '10')
    before = h.telegram_settings()
    raw = b'PK\x03\x04' + os.urandom(99)
    first, second = [h.encrypt_telegram_archive(raw, h.telegram_key(before)) for _ in range(2)]
    assert first[26:42] != second[26:42] and first[42:54] != second[42:54]
    assert first[54:] != second[54:]
    h.action(dict(op='configure_telegram_backup', passphrase=REPLACEMENT))
    after = h.telegram_settings()
    assert after['token'] == TOKEN and after['chat_id'] == '-77' and after['interval_hours'] == '10'
    assert after['encryption'] != before['encryption']
    with pytest.raises(ValueError, match='original passphrase'):
        h.open_backup_upload(first)
    assert h.open_backup_upload(first, SECRET) == raw
    new = h.encrypt_telegram_archive(raw, h.telegram_key(after))
    assert h.open_backup_upload(new, REPLACEMENT) == raw


def test_malformed_headers_tampering_and_unencrypted_downgrade_are_rejected(ready):
    h = ready
    h.send_panel_backup()
    _, payload = h.documents[0]
    plain = h.open_backup_upload(payload)
    assert h.open_backup_upload(plain) == plain
    previous = list(h.jobs)
    for position in (0, 8, 9, 15, 29, 42, 54, -1):
        changed = bytearray(payload)
        changed[position] ^= 0x80
        with pytest.raises(ValueError):
            upload(h, changed)
    for raw in (plain, payload[:54], payload[:-1], payload + b'junk'):
        with pytest.raises(ValueError):
            upload(h, raw)
    # A non-supported algorithm is rejected before incurring any user-controlled KDF cost.
    h.backup_master_key = lambda *a: pytest.fail('must not derive a key')
    with pytest.raises(ValueError):
        upload(h, payload[:9] + b'\xFF' + payload[10:], SECRET)
    assert h.jobs == previous and not h.RESTORE_STATUS.exists()
    assert not list(h.BACKUP_DIR.glob('restore-upload-*'))
    assert upload(h, plain, encrypted=False)['started']


def test_upgrade_pauses_insecure_schedule_until_key_is_created(host):
    h = host
    h.TELEGRAM_BACKUP.write_text(json.dumps({'token': TOKEN, 'chat_id': '5', 'interval_hours': '5', 'configured_at': 1}))
    state = h.maintenance_state()['telegram_backup']
    assert state['configured'] and not state['encryption_ready'] and state['interval_hours'] == '5'
    with pytest.raises(RuntimeError, match='passphrase'):
        h.queue_panel_backup()
    with pytest.raises(ValueError, match='passphrase'):
        h.configure_telegram_backup('', '', '5')
    for force in (False, True):
        with pytest.raises(SystemExit):
            h.run_telegram_backup(force=force)
        assert json.loads(h.BACKUP_STATUS.read_text())['error_code'] == 'encryption_required'
    assert not h.documents and not h.BACKUP_DIR.exists()
    assert h.action(dict(op='configure_telegram_backup', passphrase=SECRET))['interval_hours'] == '5'
    assert h.maintenance_state()['telegram_backup']['encryption_ready']
    assert h.send_panel_backup()['encrypted']


@pytest.mark.parametrize('bad', ['x' * 7, 'x' * 257, ' ' + SECRET, SECRET + '\n', SECRET + '\x00', [], False, None])
def test_invalid_passphrase_never_changes_settings(host, bad):
    with pytest.raises(ValueError):
        host.configure_telegram_backup(TOKEN, '1', 'off', bad)
    assert not host.TELEGRAM_BACKUP.exists() and not host.jobs


def test_damaged_local_key_and_telegram_error_are_fail_closed(ready, capsys):
    h = ready

    def fail(*args):
        raise RuntimeError(f'unexpected transport error: {TOKEN} {SECRET}')

    h.telegram_send_document = fail
    manual = h.queue_panel_backup()
    with pytest.raises(SystemExit):
        h.run_telegram_backup(force=True, job_id=manual['backup_id'])
    error = h.BACKUP_STATUS.read_text() + capsys.readouterr().out
    assert TOKEN not in error and SECRET not in error
    assert 'last_sent_at' not in h.telegram_settings()
    original = h.telegram_settings()
    for field in ('version', 'salt', 'key', 'check'):
        data = {**original, 'encryption': {**original['encryption'], field: 'a' * 64}}
        h.save_telegram_settings(data)
        assert not h.maintenance_state()['telegram_backup']['encryption_ready']
        with pytest.raises(RuntimeError, match='passphrase'):
            h.send_panel_backup()


def test_key_file_requires_private_mode_and_cannot_be_a_link(ready):
    h = ready
    h.TELEGRAM_BACKUP.chmod(0o644)
    assert h.telegram_settings() == {}
    with pytest.raises(RuntimeError):
        h.send_panel_backup()
    h.TELEGRAM_BACKUP.chmod(0o600)
    destination = h.TELEGRAM_BACKUP.with_name('outside')
    h.TELEGRAM_BACKUP.rename(destination)
    h.TELEGRAM_BACKUP.symlink_to(destination)
    with pytest.raises(RuntimeError):
        h.send_panel_backup()
    assert not h.documents


def test_tampered_staging_fails_before_service_stop(ready):
    h = ready
    h.send_panel_backup()
    job = upload(h, h.documents[0][1])
    h.sys.argv = h.jobs[-1][-3:]
    path = Path(h.sys.argv[-1])
    path.write_bytes(path.read_bytes()[:-20])
    h.run = lambda *a, **k: pytest.fail('must not operate on services')
    with pytest.raises(RuntimeError, match='failed before installation'):
        h.main()
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['id'] == job['restore_id'] and status['phase'] == 'failed'
    assert status['error_code'] == 'restore_failed' and not path.exists()
