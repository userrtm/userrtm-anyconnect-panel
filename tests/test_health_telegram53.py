"""Health alerts are opt-in, read only the existing bot, and never send a backup."""
import json
import ssl
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed


TOKEN = '123456:' + 'A' * 33
CHAT = '-100123456789'
EVENT = {'kind': 'gateway', 'domain': 'entry.example.test', 'state': 'open', 'at': 1796000300,
         'reason': 'public_timeout', 'local': 'tls_timeout'}


@pytest.fixture
def bot(installed):
    h = installed
    h.backup_master_key = Mock(return_value=b'x' * 32)
    h.save_telegram_settings({'token': TOKEN, 'chat_id': CHAT, 'interval_hours': 'off',
                              'encryption': h.new_telegram_key('test passphrase')})
    h.https = Mock()
    h.http = SimpleNamespace(client=SimpleNamespace(HTTPSConnection=h.https))
    h.client = h.https.return_value
    h.response = h.client.getresponse.return_value
    h.response.status = 200
    h.response.read.return_value = b'{"ok":true,"result":{"message_id":1}}'
    return h


def test_single_plaintext_batch_to_bound_chat_when_schedule_off(bot):
    h = bot
    original = h.TELEGRAM_BACKUP.read_bytes()
    fingerprint = h.health_destination()
    assert fingerprint == h.health_destination() and len(fingerprint) == 64
    assert TOKEN not in fingerprint and CHAT not in fingerprint
    assert h.send_health_alerts(fingerprint, [EVENT, {**EVENT, 'state': 'resolved'},
                                              {**EVENT, 'domain': None, 'kind': 'cpu',
                                               'reason': 'SECRET', 'local': 'PRIVATE', 'username': 'CUSTOMER'}])
    h.https.assert_called_once()
    assert h.https.call_args.args == ('api.telegram.org',)
    opts = h.https.call_args.kwargs
    assert 0 < opts['timeout'] <= 3
    assert opts['context'].verify_mode == ssl.CERT_REQUIRED and opts['context'].check_hostname
    h.client.request.assert_called_once()
    method, path, body, headers = h.client.request.call_args.args
    assert method == 'POST' and path == f'/bot{TOKEN}/sendMessage'
    assert headers == {'Content-Type': 'application/json'}
    msg = json.loads(body)
    assert set(msg) == {'chat_id', 'text', 'link_preview_options'}
    assert msg['chat_id'] == CHAT and msg['link_preview_options'] == {'is_disabled': True}
    for text in ['Uyarı', 'Düzeldi', EVENT['domain'], 'TLS zaman aşımı', 'Ana sunucuda da zaman aşımı', 'İşlemci']:
        assert text in msg['text']
    for secret in [TOKEN, CHAT, 'SECRET', 'PRIVATE', 'CUSTOMER', 'public_timeout', 'tls_timeout']:
        assert secret not in msg['text']
    h.response.read.assert_called_once_with(16385)
    h.client.close.assert_called_once()
    assert h.TELEGRAM_BACKUP.read_bytes() == original and not h.BACKUP_STATUS.exists()


@pytest.mark.parametrize('change', [{'token': '987654:' + 'B' * 33}, {'chat_id': '654321'}])
def test_opt_in_invalidated_when_bot_or_chat_changes(bot, change):
    h = bot
    old = h.health_destination()
    h.save_telegram_settings({**h.telegram_settings(), **change})
    assert h.health_destination() and h.health_destination() != old
    assert not h.send_health_alerts(old, [EVENT])
    assert not h.send_health_alerts(None, [EVENT])
    h.https.assert_not_called()


@pytest.mark.parametrize('change', [{'token': TOKEN + '/redirect'}, {'token': 'invalid'}, {'chat_id': '@other'},
                                     {'chat_id': '12\n'}, {'chat_id': '0'}, {'encryption': {}}, {'encryption': None}])
def test_invalid_backup_settings_are_not_eligible(bot, change):
    h = bot
    old = h.health_destination()
    h.save_telegram_settings({**h.telegram_settings(), **change})
    assert h.health_destination() is None
    assert not h.send_health_alerts(old, [EVENT])
    h.https.assert_not_called()


def test_legacy_config_must_be_private_regular_owned_and_stable(bot):
    h = bot
    fingerprint = h.health_destination()
    path = h.TELEGRAM_BACKUP
    path.write_text(json.dumps({'token': TOKEN, 'chat_id': CHAT}))
    assert h.health_destination() == fingerprint
    path.chmod(0o640)
    assert h.health_destination() is None
    path.chmod(0o600)
    getuid = h.os.getuid
    h.os.getuid = lambda: getuid() + 1
    assert h.health_destination() is None
    h.os.getuid = getuid
    backup = path.with_suffix('.copy')
    path.rename(backup)
    assert h.health_destination() is None
    path.symlink_to(backup)
    assert h.health_destination() is None
    path.unlink()
    path.write_bytes(backup.read_bytes())
    path.chmod(0o600)
    read = h.telegram_settings

    def replace_before_send():
        result = read()
        backup.replace(path)
        return result

    h.telegram_settings = replace_before_send
    assert not h.send_health_alerts(fingerprint, [EVENT])
    h.https.assert_not_called()


@pytest.mark.parametrize('status,body', [(302, b'{"ok":true}'), (429, b'{"ok":true}'),
                                         (200, b'{"ok":false}'), (200, b'{"ok":1}'), (200, b'bad'),
                                         (200, b'{"ok":true}' + 16384 * b' ')])
def test_failed_transport_never_redirects_or_leaks(bot, status, body, capsys):
    h = bot
    h.response.status, h.response.read.return_value = status, body
    assert not h.send_health_alerts(h.health_destination(), [EVENT])
    h.https.assert_called_once()
    h.client.request.assert_called_once()
    if status != 200:
        h.response.read.assert_not_called()
    h.client.close.assert_called_once()
    assert capsys.readouterr() == ('', '')


def test_token_bearing_exception_never_propagates_or_logs(bot, capsys):
    h = bot
    h.client.request.side_effect = TimeoutError(TOKEN)
    assert not h.send_health_alerts(h.health_destination(), [EVENT])
    h.client.close.assert_called_once()
    assert capsys.readouterr() == ('', '')


@pytest.mark.parametrize('events', [[], [EVENT] * 11, [{}], [{**EVENT, 'state': 'SECRET'}],
                                    [{**EVENT, 'kind': 'SECRET'}], [{**EVENT, 'domain': '192.0.2.1'}],
                                    [{**EVENT, 'domain': 'test.org\nsecret'}], [{**EVENT, 'at': False}]])
def test_untrusted_or_unbounded_events_stay_local(bot, events):
    assert not bot.send_health_alerts(bot.health_destination(), events)
    bot.https.assert_not_called()
