"""Verify encrypted local copies in the disposable Telegram worker only."""
import fcntl
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_encrypted_backups import SECRET, TOKEN, host
from test_restore_integration import installed
from test_standby54 import HUB, local


@pytest.mark.parametrize('hours', [5, 10, 24])
def test_due_backup_checks_exact_copy_once_outside_admission_lock(local, hours):
    h = local
    h.time = SimpleNamespace(**vars(time))
    start = int(time.time())
    h.now = start
    h.time.time = lambda: h.now
    duration = hours * 3600
    h.save_telegram_settings(dict(h.telegram_settings(), interval_hours=str(hours), last_sent_at=start))
    unchanged = {path: path.read_bytes() for path in (h.PASSWD, h.CONFIG, h.HUB_CONFIG, h.META, h.PANEL_DATABASE)}
    original = h.open_backup_upload
    checks = []

    def checked(content, **kwargs):
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            checks.append(content)
        return original(content, **kwargs)

    h.open_backup_upload = checked
    h.sys.argv = ['helper', '--telegram-backup']
    h.now += duration - 1
    h.main()
    assert not h.documents and not checks and not h.status.exists()
    h.now += 1
    h.main()
    state = h.standby_status()
    assert state['verify'] == dict(at=h.now, created_at=h.now, ok=True, automatic=True)
    assert state['armed'] and state['last_backup_at'] == h.now
    assert h.telegram_due_at(h.telegram_settings()) == h.now + duration
    [(path, payload)] = h.documents
    assert checks == [payload] and path.read_bytes() == payload == h.stage.read_bytes()
    assert path.stat().st_ino != h.stage.stat().st_ino
    assert h.stage.stat().st_mode & 0o777 == h.status.stat().st_mode & 0o777 == 0o600
    h.main()
    assert len(h.documents) == len(checks) == 1
    h.now += duration
    h.main()
    assert len(h.documents) == len(checks) == 2
    assert payload != h.stage.read_bytes() == checks[1] == h.documents[1][1]
    assert h.standby_status()['verify']['created_at'] == h.now
    assert all(path.read_bytes() == contents for path, contents in unchanged.items())
    assert not h.jobs and not h.RESTORE_STATUS.exists()


def test_manual_worker_also_checks_but_local_rollback_and_idle_timer_do_not(local):
    h = local
    h.save_telegram_settings(dict(h.telegram_settings(), interval_hours='off'))
    h.create_backup()
    h.run_telegram_backup(force=False)
    assert not h.stage.exists() and not h.status.exists() and not h.documents
    h.run_telegram_backup(force=True)
    state = h.locked_action({'op': 'vpn_health'})['standby']
    assert state['armed'] and state['verify']['automatic'] and state['verify']['ok']
    assert h.telegram_job()['kind'] == 'manual' and h.telegram_due_at(h.telegram_settings()) is None
    assert len(h.documents) == 1
    h.create_backup()
    manual = h.locked_action({'op': 'vpn_health_verify', 'confirm': 'verify_backup'})['standby']
    assert manual['verify']['ok'] and manual['verify']['automatic'] is False
    assert len(h.documents) == 1


@pytest.mark.parametrize('problem', ['missing', 'changed', 'replaced', 'bad-hub', 'bad-sqlite', 'stage-error'])
def test_bad_local_copy_cannot_replace_good_or_break_telegram_delivery(local, problem, capsys):
    h = local
    h.run_telegram_backup(force=True)
    prior = h.stage.read_bytes()
    previous = h.standby_status()['verify']['created_at']
    os.utime(h.documents[0][0], (1, 1))
    create = h.create_backup
    verify = h.validate_backup_payload

    def create_with_error(**kwargs):
        path, value = create(**kwargs)
        if problem == 'missing':
            path.unlink()  # The previous archive still exists.
        if problem == 'changed':
            path.write_bytes(prior)  # Valid archive, wrong message.
        if problem == 'replaced':
            path.rename(path.with_name('userrtm-panel-20390101-000000-01234567.ugbackup'))
        if problem == 'bad-hub':
            h.HUB_CONFIG.write_text(json.dumps({'public_key': 'B' * 43 + '='}))
        if problem == 'bad-sqlite':
            h.validate_backup_payload = Mock(side_effect=ValueError(SECRET))
        if problem == 'stage-error':
            def no_rename(src, dst, **kw):
                if dst == h.STANDBY_FILE:
                    raise OSError(TOKEN)
                return os.replace(src, dst, **kw)
            h.os.replace = no_rename
        return path, value

    h.create_backup = create_with_error
    h.run_telegram_backup(force=True)
    if problem == 'bad-sqlite':
        h.validate_backup_payload.assert_called_once()
        h.validate_backup_payload = verify
    state = h.standby_status()
    assert not state['verify']['ok'] and state['verify']['automatic']
    assert state['verify']['created_at'] == previous
    assert not list(h.BACKUP_DIR.glob('.standby-*')) and h.stage.read_bytes() == prior
    assert state['armed'] is (problem != 'bad-hub')
    assert h.telegram_job()['phase'] == 'sent' and len(h.documents) == 2
    assert h.documents[1][1] != prior and h.open_backup_upload(h.documents[1][1], encrypted=True)
    assert h.telegram_due_at(h.telegram_settings()) == state['last_backup_at'] + 10 * 3600
    output = capsys.readouterr()
    public = h.status.read_text() + json.dumps(state) + output.out + output.err
    assert not any(word in public for word in (TOKEN, SECRET, HUB, 'alice', h.key[1].hex(), str(h.BACKUP_DIR)))


def test_telegram_failure_preserves_fresh_local_copy_and_delivery_failure(local):
    h = local
    h.telegram_send_document = Mock(side_effect=RuntimeError(TOKEN))
    with pytest.raises(SystemExit):
        h.run_telegram_backup(force=False)
    h.telegram_send_document.assert_called_once()
    assert h.telegram_job()['phase'] == 'failed' and h.standby_status()['last_backup_at'] == 123456
    assert h.standby_status()['armed'] and h.standby_status()['verify']['ok']
    assert h.stage.read_bytes() == h.telegram_send_document.call_args.args[-1]
    assert not h.RESTORE_STATUS.exists()


def test_verification_metadata_write_failure_does_not_duplicate_or_suppress_delivery(local, capfd):
    h = local
    h.run_telegram_backup(force=True)
    before = h.stage.read_bytes(), h.status.read_bytes()
    save = h.write_config_file

    def fail_status(path, *args, **kwargs):
        if path == h.status:
            raise OSError(SECRET)
        return save(path, *args, **kwargs)

    h.write_config_file = fail_status
    h.run_telegram_backup(force=True)
    assert (h.stage.read_bytes(), h.status.read_bytes()) == before
    assert h.telegram_job()['phase'] == 'sent' and len(h.documents) == 2
    output = capfd.readouterr()
    assert 'status unavailable' in output.err and SECRET not in output.out + output.err


def test_manual_verification_cannot_clobber_inflight_worker_status(local):
    h = local
    h.run_telegram_backup(force=True)
    before = h.status.read_bytes()
    with h._standby_directory() as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert not h.verify_standby_backup()['ok']
    assert h.status.read_bytes() == before and h.standby_status()['armed']


def test_concurrent_verification_never_stalls_the_telegram_worker(local):
    h = local
    h.time = SimpleNamespace(**vars(time))
    h.time.sleep = Mock()
    h.run_telegram_backup(force=True)
    before = h.status.read_bytes(), h.stage.read_bytes()
    with h._standby_directory() as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        h.run_telegram_backup(force=True)
        assert 0 < sum(c.args[0] for c in h.time.sleep.call_args_list) <= 2.01
    assert len(h.documents) == 2 and h.telegram_job()['phase'] == 'sent'
    assert (h.status.read_bytes(), h.stage.read_bytes()) == before
