"""Stop evidence is private, optional and never inferred from an idle VPN."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_disconnects55 import disconnect, line, observed
from test_restore_integration import installed, load_module


def journal(h, records, comm='ocserv-main'):
    return SimpleNamespace(stdout=b'\n'.join(json.dumps({
        '_COMM': comm, '__REALTIME_TIMESTAMP': str((h.now - age) * 1000000), 'MESSAGE': msg
    }).encode() for age, msg in records))


def evidence(h, records, comm='ocserv-main'):
    s = h.sensor
    s._MOVE_EVENTS = s.DB.parent / 'events'
    with patch.object(s.subprocess, 'run', return_value=journal(h, records, comm)) as cmd:
        result = s.move_stops(['alice', 'bob'], h.now)
    if cmd.called:
        cmd.assert_called_once()
        assert 'alice' not in str(cmd.call_args) and 'bob' not in str(cmd.call_args)
        assert cmd.call_args.kwargs['timeout'] <= 1
        assert '--boot' in cmd.call_args.args[0]
    return result


@pytest.mark.parametrize('reason', [
    'user disconnected', 'anyconnect client disconnected', 'DPD timeout', 'idle timeout',
    'session timeout', 'unspecified', 'server disconnected', 'TCP health probe', 'unknown (87)'
])
def test_stop_requires_explicit_client_request_and_matching_hook(observed, reason):
    h = observed
    disconnect(h, age=2)
    result = evidence(h, [(3, line(reason, name='vhost:vpn.example.test: alice', address='[2001:db8::1]:31415'))])
    assert result == {'alice': {'at': h.now - 2, 'reason': 'user' if reason == 'user disconnected' else 'other'}}
    assert h.sensor.move_connections(['alice']) == {'alice': h.now - 102}
    assert not h.sensor.move_connections(['notAlice'])


def test_log_mismatch_duplicate_hook_timeout_or_intervening_login_never_grants(observed):
    h = observed
    stop = line('user disconnected')
    assert evidence(h, [(0, stop)]) == {}
    disconnect(h, age=2)
    for records in (
        [(3, line('user disconnected', name='alice2'))],
        [(3, line('user disconnected', tx=60))], [(3, stop + '\n' + stop)],
        [(3, 'device ' + stop)], [(8, stop)], [(0, stop)], [],
        [(3, stop), (3, stop)], [(3, stop), (2, line('DPD timeout', rx=33))],
    ):
        assert evidence(h, records)['alice']['reason'] == 'other'
    assert evidence(h, [(3, stop)], comm='ocserv-worker')['alice']['reason'] == 'other'
    with patch.object(h.sensor.subprocess, 'run', side_effect=subprocess.TimeoutExpired('journalctl', 0.8)):
        assert h.sensor.move_stops(['alice'], h.now)['alice']['reason'] == 'other'
    disconnect(h, age=2, rx=8)
    assert evidence(h, [(3, stop)])['alice']['reason'] == 'other'
    with patch.object(h.sensor, 'time', SimpleNamespace(time=lambda: h.now)), patch.dict(
            os.environ, clear=True, USERNAME='alice', REASON='connect', ID='88'):
        h.sensor.save_session()
    assert h.sensor.move_connections(['alice']) == {'alice': h.now}
    assert evidence(h, [(3, stop)]) == {}


def test_expired_stop_or_reused_account_skips_journal(observed):
    h = observed
    disconnect(h, age=901)
    with patch.object(h.sensor.subprocess, 'run', side_effect=AssertionError('no eligible close')):
        assert h.sensor.move_stops(['alice'], h.now) == {}
        h.reset_local_customer_usage('alice')
        assert h.sensor.move_stops(['alice'], h.now) == {}
        assert h.sensor.move_connections(['alice']) == {}


def test_stock_124_fallback_matches_worker_and_rejects_reconnect(observed):
    h = observed
    disconnect(h, age=2)
    folder = h.sensor.DB.parent / 'events'
    folder.mkdir()
    f = folder / 'events'
    for delta, worker, reason, expected in [
        (2, '62', 'user', 'user'), (2, '62', 'other', 'other'),
        (2, '32', 'user', 'other'), (10, '62', 'user', 'other'),
    ]:
        f.write_text(json.dumps([[h.now - delta, 'alice', worker, reason]]))
        assert evidence(h, [])['alice']['reason'] == expected
    f.write_text(json.dumps([[h.now - 2, 'alice', '62', 'user']] * 2))
    assert evidence(h, [])['alice']['reason'] == 'other'
    raw = "default: disconnect user 'alice' (62) from 192.0.2.1 with IP 192.168.3.2 (reason: user disconnected, time:     6s)"
    assert h.sensor._MOVE_EVENT.fullmatch(raw).groups() == ('alice', '62', 'user disconnected')
    assert not h.sensor._MOVE_EVENT.fullmatch('client ' + raw)


def test_busy_event_stream_is_never_taken_over(observed):
    s = observed.sensor
    listener = 'aaaa: 00000002 00000000 00010000 0001 01  916 /var/run/occtl.socket\n'
    occupied = 'bbbb: 00000003 00000000 00000000 0001 03  921 /var/run/occtl.socket\n'
    with patch.object(Path, 'read_text', return_value=listener):
        assert s._move_reader_available()
    for state in ('', listener + occupied, listener + listener):
        with patch.object(Path, 'read_text', return_value=state):
            assert not s._move_reader_available()


def test_agent_reports_only_verified_stop_time_and_category(observed):
    h, s = observed, observed.sensor
    s.NODE_CONFIG.write_text('{}')
    s._MOVE_EVENTS = s.DB.parent / 'events'
    s.recording_enabled = lambda: True
    s.live_sessions = lambda: []
    s.memory_report = s.cpu_report = lambda: {}
    with patch.object(s.subprocess, 'run', side_effect=AssertionError('never query journal in hook')):
        disconnect(h, age=2)
        report = s.node_report(include_users=True)['usage']
    assert 'move_stop' not in report['users']['alice']
    agent = load_module('evidence_agent', 'scripts/node-agent.py')
    s.watch_move_stops = Mock()
    agent.runpy = SimpleNamespace(run_path=lambda _: vars(s))
    with patch.object(s.subprocess, 'run', return_value=journal(h, [(3, line('user disconnected'))])):
        agent.add_move_evidence(report)
    s.watch_move_stops.assert_called_once()
    expected = {'at': h.now - 2, 'reason': 'user'}
    row = report['users']['alice']
    assert row['move_stop'] == expected
    assert h.normalize_usage(report, h.now)['users']['alice']['move_stop'] == expected
    assert '192.0.2' not in json.dumps(row)
    for invalid in [dict(expected, reason='network'), dict(expected, at=h.now - 3),
                    dict(expected, at=False), dict(expected, ip='192.0.2.1'), None, 1]:
        row['move_stop'] = invalid
        assert 'move_stop' not in h.normalize_usage(report, h.now)['users']['alice']
    row['move_stop'] = expected
    row['sessions'] = 1
    assert h.normalize_usage(report, h.now)['users']['alice']['move_stop'] == expected
    row['connected_at'] = h.now
    assert 'move_stop' not in h.normalize_usage(report, h.now)['users']['alice']
    with sqlite3.connect(s.DB) as db:
        s.reset_customer_usage(db, 'alice')
    assert not s.move_stops(['alice'], h.now)
