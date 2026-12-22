"""Service journal regression tests using synthetic journalctl JSON records."""

import fcntl
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed


WARN = 'warning: udp-port is ignored on {} virtual host'
FIRST = WARN.format('one.example.org')
SECOND = WARN.format('two.example.org')


def journal(messages, offset=0):
    rows = (json.dumps({'__REALTIME_TIMESTAMP': str((1700000000 + i) * 1000000),
                        'MESSAGE': msg}) for i, msg in enumerate(messages, offset))
    return SimpleNamespace(returncode=0, stdout='\n'.join(rows))


def test_flood_preserves_errors_and_last_warning_per_host(installed):
    h = installed
    error = 'DTLS handshake failed'
    messages = [error, error, FIRST + ' - port unavailable'] + [FIRST, SECOND] * 20
    h.run = Mock(return_value=journal(messages))
    data = h.service_logs()
    assert data['log_summary'] == dict(available=True, window=43, udp_warnings=40, truncated=False)
    assert data['logs'].splitlines() == [
        '2023-11-14T22:13:20Z ' + error,
        '2023-11-14T22:13:21Z ' + error,
        '2023-11-14T22:13:22Z ' + FIRST + ' - port unavailable',
        '2023-11-14T22:14:01Z ' + FIRST + ' ×20',
        '2023-11-14T22:14:02Z ' + SECOND + ' ×20',
    ]
    h.run.assert_called_once()
    args = h.run.call_args.args[0]
    assert args[:5] == ['journalctl', '-u', 'ocserv', '-n', '512']
    assert {'--no-pager', 'json', '--output-fields=MESSAGE'} <= set(args)
    assert h.run.call_args.kwargs['timeout'] == 1


def test_saturated_journal_requests_recent_context_once(installed):
    h = installed
    tail = journal(['DTLS loss'] + [FIRST] * 511, offset=2)
    # The second window overlaps the first, and may contain a newer record.
    h.run = Mock(side_effect=[tail, journal(['VPN restart', SECOND, 'DTLS loss', 'newer'])])
    data = h.service_logs()
    assert data['log_summary'] == dict(available=True, window=512, udp_warnings=511, truncated=True)
    assert data['logs'].splitlines() == [
        '2023-11-14T22:13:20Z VPN restart',
        '2023-11-14T22:13:22Z DTLS loss',
        '2023-11-14T22:21:53Z ' + FIRST + ' ×511',
    ]
    assert h.run.call_count == 2
    assert '--since=-1h' in h.run.call_args.args[0]
    assert h.run.call_args.kwargs['timeout'] == 1


def test_context_timeout_keeps_main_window(installed):
    h = installed
    h.run = Mock(side_effect=[journal([FIRST] * 512), subprocess.TimeoutExpired('journalctl', 1)])
    data = h.service_logs()
    assert data['log_summary']['available']
    assert '×512' in data['logs']


def test_redaction_and_record_boundaries(installed):
    h = installed
    sample = journal(['bad password=hidden words', 'Authorization: Bearer hidden',
                      '{"bot_token": "hidden"}', 'private_key=hidden',
                      'cookie: hidden', 'https://vpn.example.org/setup/hidden',
                      '/customer-profile/hidden', 'A' * 64, None, [1, 2],
                      'error\n' + FIRST + '\r\x1b', 'UDP failed',
                      'password authentication failed', 'private key: hidden'])
    sample.stdout = 'malformed hidden\n{}\n' + sample.stdout
    h.run = Mock(return_value=sample)
    data = h.service_logs()
    assert data['log_summary']['udp_warnings'] == 0
    assert len(data['logs'].splitlines()) == 14
    assert 'UDP failed' in data['logs']
    assert 'password authentication failed' in data['logs']
    for secret in ('hidden', 'A' * 64, '\r', '\x1b'):
        assert secret not in data['logs']


def test_recent_events_and_utf8_size_limit(installed):
    h = installed
    h.run = Mock(return_value=journal([f'UDP event #{i}' for i in range(60)]))
    data = h.service_logs()
    assert data['log_summary']['truncated']
    assert len(data['logs'].splitlines()) == 40
    assert data['logs'].splitlines()[0].endswith('event #20')
    h.run = Mock(return_value=journal([f'event #{i} ' + '👋' * 1000 for i in range(40)]))
    data = h.service_logs()
    assert data['log_summary']['truncated']
    assert 'event #39' in data['logs']
    assert len(data['logs'].encode()) <= 32768


@pytest.mark.parametrize('response', [FileNotFoundError(), subprocess.TimeoutExpired('journalctl', 1),
                                      SimpleNamespace(returncode=0, stdout='not JSON'),
                                      SimpleNamespace(returncode=1, stdout='secret error')])
def test_unavailable_is_distinct_from_empty(installed, response):
    h = installed
    h.run = Mock(side_effect=[response, journal([])])
    failed, empty = h.service_logs(), h.service_logs()
    assert failed['logs'] == empty['logs'] == ''
    assert not failed['log_summary']['available']
    assert empty['log_summary']['available']


def test_state_reads_journal_outside_account_lock(installed):
    h = installed
    h.expire_users = lambda meta: None
    h.snapshot = lambda meta, **kwargs: []
    h.get_settings = h.maintenance_state = lambda: {}
    h.network_settings = lambda **kwargs: {}
    h.profile_endpoints = lambda **kwargs: []
    h.service_status = lambda: 'active'

    def checked_read(args, **kw):
        assert args[0] == 'journalctl'
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return journal([FIRST])

    h.run = Mock(side_effect=checked_read)
    request = {'op': 'state'}
    data = h.locked_action(request)
    assert data['service'] == 'active'
    assert data['log_summary']['udp_warnings'] == 1
    assert data == h.action(request)
    assert h.run.call_count == 2
