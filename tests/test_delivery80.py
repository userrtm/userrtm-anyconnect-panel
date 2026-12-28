"""No Telegram traffic. Verify routing changes across queued/running deliveries."""
import json
from unittest.mock import Mock

import pytest

from test_restore_integration import installed
from test_telegram_status43 import EMPTY, SECRET, SENT, START, TOKEN, summary, worker


@pytest.mark.parametrize('other,chat', [('', '-2134567890'), ('654321:' + 'b'*35, '-77')])
def test_new_destination_does_not_inherit_results_and_switch_back_is_scoped(worker, other, chat):
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', '5', SECRET)
    h.run_telegram_backup(force=True)
    h.now += 3
    h.send_panel_backup.side_effect = RuntimeError('unavailable')
    with pytest.raises(SystemExit):
        h.run_telegram_backup(force=True)
    previous = summary(h)
    h.now += 10
    saved = h.configure_telegram_backup(other, chat, '5')
    assert summary(h) == saved['summary'] == dict(EMPTY, next_run_at=h.now + 18000)
    assert h.maintenance_state()['backup_status'] == {'phase': 'idle'}
    assert h.standby_status()['last_backup_at'] is None
    h.send_panel_backup.side_effect = None
    h.run_telegram_backup(force=True)
    assert summary(h) == dict(EMPTY, last_success_at=h.now, last_success_kind='manual', next_run_at=h.now+18000)
    h.configure_telegram_backup(TOKEN, '-77', 'off')
    assert summary(h) == dict(previous, next_run_at=None)
    assert not any(s in h.BACKUP_STATUS.read_text() for s in (TOKEN, SECRET, '-2134567890'))


def test_unattributed_legacy_success_not_shown_for_another_chat(worker):
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', 'off', SECRET)
    h.BACKUP_STATUS.write_text(json.dumps({'phase': 'sent', 'updated_at': START, 'history': {'last_success_at': START}}))
    h.configure_telegram_backup('', '-78', 'off')
    assert summary(h) == EMPTY
    assert h.maintenance_state()['backup_status'] == {'phase': 'idle'}


def test_delayed_worker_cannot_send_to_another_destination(worker):
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', 'off', SECRET)
    job = h.queue_panel_backup()
    h.configure_telegram_backup('', '-78', 'off')
    h.run_telegram_backup(force=True, job_id=job['backup_id'])
    h.send_panel_backup.assert_not_called()
    assert summary(h) == EMPTY


def test_in_flight_delivery_preserves_new_queue_and_only_credits_old_target(worker):
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', 'off', SECRET)
    pending = {}
    def move(settings):
        assert settings['chat_id'] == '-77'
        h.configure_telegram_backup('', '-78', 'off')
        pending.update(h.queue_panel_backup())
        return SENT
    h.send_panel_backup = Mock(side_effect=move)
    h.run_telegram_backup(force=True)
    assert summary(h) == EMPTY
    assert h.telegram_job()['id'] == pending['backup_id']
    h.now += 15
    h.send_panel_backup = Mock(return_value=SENT)
    h.run_telegram_backup(force=True, job_id=pending['backup_id'])
    assert h.send_panel_backup.call_args.args[0]['chat_id'] == '-78'
    assert summary(h)['last_success_at'] == h.now
    h.configure_telegram_backup('', '-77', 'off')
    assert summary(h)['last_success_at'] == START


@pytest.mark.parametrize('reply', [
    {'ok': True}, {'ok': True, 'result': {'message_id': 4, 'chat': {'id': -78}}},
    {'ok': True, 'result': {'message_id': 0, 'chat': {'id': -77}}},
    {'ok': True, 'result': {'message_id': True, 'chat': {'id': -77}}},
])
def test_unconfirmed_delivery_never_records_success(worker, monkeypatch, reply):
    import io
    h = worker
    h.configure_telegram_backup(TOKEN, '-77', 'off', SECRET)
    monkeypatch.setattr(h.urllib.request, 'urlopen', lambda *args, **kw: io.BytesIO(json.dumps(reply).encode()))
    h.send_panel_backup = h.original_send
    h.create_backup = Mock(return_value=(h.BACKUP_DIR / SENT['name'], h.TELEGRAM_MAGIC + b'opaque'))
    h.verify_standby_backup = Mock()
    with pytest.raises(SystemExit):
        h.run_telegram_backup(force=True)
    assert summary(h)['last_success_at'] is None
    assert summary(h)['error_code'] == 'delivery_failed'
    assert 'last_sent_at' not in h.telegram_settings()
