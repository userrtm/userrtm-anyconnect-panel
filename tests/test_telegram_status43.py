"""Authenticated backup summary, timer eligibility and durable job history."""
import json
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed, load_module
from test_telegram_api import BASE, HEADERS, SECRET, TOKEN, admin

START = 1796000300
SENT = {'sent': True, 'encrypted': True, 'bytes': 150, 'name': 'userrtm-panel-20261001-163000-abcdef12.ugbackup'}
EMPTY = dict(last_success_at=None, last_success_kind=None, last_failure_at=None, last_failure_kind=None,
             error_code=None, next_run_at=None)


@pytest.fixture
def worker(installed):
    h = installed
    h.sys.exit = sys.exit
    h.time = SimpleNamespace(**vars(time))
    h.now = START
    h.time.time = lambda: h.now
    h.backup_master_key = Mock(return_value=b'm' * 32)
    h.ufw_udp_status = lambda *a: None
    h.run = Mock(return_value=SimpleNamespace(stdout='', stderr='', returncode=0))
    h.original_send = h.send_panel_backup
    h.send_panel_backup = Mock(return_value=SENT)
    for path in (h.TELEGRAM_BACKUP_TIMER, h.TELEGRAM_BACKUP_UNIT):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return h


def summary(h):
    return h.maintenance_state()['telegram_backup']['summary']


@pytest.mark.parametrize('hours', ('5', '10', '24'))
def test_due_matches_worker_and_manual_restarts_interval(worker, hours):
    h = worker
    assert summary(h) == EMPTY
    interval = int(hours) * 3600
    response = h.configure_telegram_backup(TOKEN, '-77', hours, SECRET)
    assert response['summary'] == summary(h) == dict(EMPTY, next_run_at=START + interval)
    h.now += interval - 1
    h.run_telegram_backup(force=False)
    assert not h.BACKUP_STATUS.exists()
    h.now += 1
    h.run_telegram_backup(force=False)
    assert summary(h) == dict(EMPTY, last_success_at=h.now, last_success_kind='automatic', next_run_at=h.now + interval)
    h.now += 300
    h.run_telegram_backup(force=True)
    assert summary(h) == dict(EMPTY, last_success_at=h.now, last_success_kind='manual', next_run_at=h.now + interval)
    h.now += interval - 1
    h.run_telegram_backup(force=False)
    assert h.send_panel_backup.call_count == 2
    disabled = h.configure_telegram_backup('', '', 'off')
    assert summary(h) == disabled['summary'] == dict(EMPTY, last_success_at=h.now - interval + 1,
                                                   last_success_kind='manual')
    h.now += interval * 2
    h.run_telegram_backup(force=False)
    assert h.send_panel_backup.call_count == 2
    h.run_telegram_backup(force=True)
    assert summary(h) == dict(EMPTY, last_success_at=h.now, last_success_kind='manual')


def test_failed_auto_retry_queue_restart_and_manual_worker_error(worker, capsys):
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', '5', SECRET)
    h.run_telegram_backup(force=True)
    h.now += 5 * 3600
    h.send_panel_backup.side_effect = RuntimeError(TOKEN + SECRET)
    with pytest.raises(SystemExit):
        h.run_telegram_backup(force=False)
    failure = dict(EMPTY, last_success_at=START, last_success_kind='manual', next_run_at=h.now,
                   last_failure_at=h.now, last_failure_kind='automatic', error_code='delivery_failed')
    assert summary(h) == failure
    h.now += 20
    h.queue_panel_backup()
    assert h.telegram_job()['phase'] == 'queued' and summary(h) == failure
    def delivery(destination):
        assert destination == h.telegram_settings()
        assert h.telegram_job()['phase'] == 'running' and summary(h) == failure
        return SENT
    h.send_panel_backup.side_effect = delivery
    h.run_telegram_backup(force=True)
    succeeded = dict(failure, last_success_at=h.now, next_run_at=h.now+18000)
    assert summary(h) == succeeded
    assert h.maintenance_state()['backup_status']['name'] == SENT['name']
    assert h.BACKUP_STATUS.stat().st_mode & 0o777 == 0o600
    restarted = load_module('reloaded_backup', 'helper/ocserv-panel-helper')
    restarted.BACKUP_STATUS, restarted.TELEGRAM_BACKUP = h.BACKUP_STATUS, h.TELEGRAM_BACKUP
    assert restarted.telegram_summary(restarted.telegram_settings(), restarted.telegram_job()) == succeeded
    h.now += 30
    h.run.return_value = SimpleNamespace(returncode=1, stderr=TOKEN + SECRET)
    with pytest.raises(RuntimeError):
        h.queue_panel_backup()
    assert summary(h) == dict(succeeded, last_failure_kind='manual', last_failure_at=h.now,
                              error_code='worker_start_failed')
    output = capsys.readouterr().out + h.BACKUP_STATUS.read_text() + json.dumps(h.maintenance_state())
    assert TOKEN not in output and SECRET not in output


def test_legacy_job_upgrade_and_schedule_changes(worker):
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', '10', SECRET)
    settings = h.telegram_settings()
    settings['last_sent_at'] = START - 10
    h.save_telegram_settings(settings)
    old = {'phase': 'failed', 'updated_at': START, 'error': SECRET, 'error_code': TOKEN}
    h.BACKUP_STATUS.write_text(json.dumps(old))
    before = h.BACKUP_STATUS.read_bytes()
    assert summary(h) == dict(EMPTY, last_success_at=START-10, last_failure_at=START, error_code='delivery_failed',
                              next_run_at=START-10 + 36000)
    assert h.BACKUP_STATUS.read_bytes() == before  # reads never edit the previous release's status
    assert h.maintenance_state()['backup_status'] == {'phase':'failed', 'updated_at':START}
    h.now += 100
    h.configure_telegram_backup('', '-78', '5')
    assert summary(h)['next_run_at'] == h.now + 18000  # a new chat uses its own schedule
    h.run_telegram_backup(force=True)
    assert summary(h) == dict(EMPTY, last_success_at=h.now, last_success_kind='manual', next_run_at=h.now+18000)
    assert TOKEN not in h.BACKUP_STATUS.read_text() and SECRET not in h.BACKUP_STATUS.read_text()
    assert h.runtime_backup_path('etc/ocserv-panel/backup-status.json')
    assert h.runtime_backup_path('etc/ocserv-panel/.backup-status.json-staging')


def test_encryption_required_no_false_future_run(worker):
    h = worker
    h.TELEGRAM_BACKUP.write_text(json.dumps(dict(token=TOKEN, chat_id='1', interval_hours='5', configured_at=10)))
    # A missing key must be rejected before creating an archive or making a request.
    h.send_panel_backup = h.original_send
    with pytest.raises(SystemExit):
        h.run_telegram_backup(force=False)
    assert summary(h) == dict(EMPTY, last_failure_at=h.now, last_failure_kind='automatic',
                              error_code='encryption_required')


@pytest.mark.parametrize('raw', ['{', '[]', '{"phase": []}', '{"phase":"sent","updated_at":true}',
                                 '{"phase":"failed","history":{"last_failure_at":1e300}}',
                                 '{"phase":"queued","history":[1]}'])
def test_invalid_legacy_status_is_never_an_attempt(worker, raw):
    worker.BACKUP_STATUS.write_text(raw)
    assert summary(worker) == EMPTY


@pytest.mark.parametrize('endpoint', ['maintenance', 'state', 'customers', 'backups/configure'])
def test_nested_summary_filters_all_secrets(admin, monkeypatch, endpoint):
    panel, client = admin
    probe = dict(last_success_at=START, next_run_at=True, last_failure_at=TOKEN, error_code=SECRET,
                 last_success_kind='automatic', last_failure_kind={'error':SECRET}, raw_error=SECRET)
    data = {'configured':True, 'summary':probe, 'token':TOKEN}
    result = {'telegram_backup':data, 'backup_status':{'phase':'failed', 'error_code':TOKEN}}
    if endpoint == 'backups/configure':
        result = data
    elif endpoint != 'maintenance':
        result = {'users':[], 'settings':result}
    monkeypatch.setattr(panel, 'helper', Mock(return_value=result))
    if endpoint == 'backups/configure':
        response = client.post('/api/'+endpoint, base_url=BASE, headers=HEADERS, json={})
    else:
        response = client.get('/api/'+endpoint, base_url=BASE)
    assert response.status_code == 200 and response.cache_control.no_store
    payload = response.get_json()
    record = payload.get('settings', payload)
    assert record.get('telegram_backup', record)['summary'] == dict(EMPTY, last_success_at=START,
                                                                  last_success_kind='automatic')
    assert TOKEN not in response.text and SECRET not in response.text
