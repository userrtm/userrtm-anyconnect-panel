"""Non-disruptive service diagnostics. All data is local and synthetic."""
import json
import subprocess
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock


from test_attribution37 import DTLS, diagnose, session
from test_tunnel_policy import IP, MAIN, ONE, TWO, customer, hub, installed


def test_reports_whole_listener_separately_from_selected_gateway(hub):
    rows = [session('alice', IP[ONE], **DTLS), session('bob', IP[TWO], **DTLS),
            session('c', IP[MAIN], **DTLS), session('d', IP[ONE], State='auth'),
            session('e', IP[ONE], State='disconnected')]
    report = diagnose(hub, ONE, rows)
    assert report['ocserv_connected'] == 3 and report['ocserv_other_states'] == 2
    assert report['sessions_dtls'] == 1
    assert 'alice' not in json.dumps(report)
    empty = diagnose(hub, ONE, [])
    assert empty['ocserv_connected'] == empty['ocserv_other_states'] == 0
    for invalid in [None, [{}], [{'State': ' '}], [None]]:
        missing = diagnose(hub, ONE, invalid)
        assert not {'ocserv_connected', 'ocserv_other_states'}.intersection(missing)


def test_control_timeout_preserves_tls_and_samples_queue_after_tls(hub):
    h = hub
    order = []
    barrier = threading.Barrier(2, timeout=3)

    def handshake(*args):
        barrier.wait()
        order.append('tls')
        return {'endpoint_tls': False, 'endpoint_error': 'public_timeout'}

    def media(*args):
        barrier.wait()
        return {'whatsapp_dns': True}

    def queue():
        order.append('queue')
        return {'ocserv_queue': 18}

    sessions = Mock(side_effect=subprocess.TimeoutExpired('occtl', 1))
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': sessions})
    h.diagnostic_targets = lambda: h.published_tunnels(h.load_tunnels())
    h.run = lambda *a, **k: SimpleNamespace(returncode=1)
    h.vpn_service_checks = queue
    h.gateway_endpoint_checks = handshake
    h.check_whatsapp_media = media
    report = h.diagnose_target('tunnel:' + ONE)
    assert order == ['tls', 'queue']
    sessions.assert_called_once_with(timeout=1)
    assert report['whatsapp_dns'] and report['ocserv_queue'] == 18
    assert report['endpoint_error'] == 'public_timeout'
    assert 'ocserv_connected' not in report and 'sessions_dtls' not in report


def test_capacity_events_only_return_recent_timestamps(installed):
    h = installed
    now = int(time.time())
    h._ocserv_events = Mock(return_value=[
        ((now - 8)*10**6, 'main: reached maximum client limit (active: 16)'),
        ((now - 10)*10**6, 'reached maximum client limit (active: 20)'),
        ((now - 5)*10**6, 'error in accept(): Too many open files 192.0.2.1'),
        ((now - 3601)*10**6, 'Cannot allocate memory'),
        ((now + 90)*10**6, 'failed to fork'),
        ((now - 2)*10**6, 'User auth failed alice secret'),
    ])
    assert h.recent_capacity_events() == {'ocserv_client_event_at': now - 8, 'ocserv_file_event_at': now - 5}
    assert h._ocserv_events.call_args.args[:2] == (128, '--since=-1h')
    assert h._ocserv_events.call_args.args[2].startswith('--grep=')
    h._ocserv_events.return_value = [((now - 12)*10**6, 'cannot fork')]
    assert h.recent_capacity_events() == {'ocserv_fork_event_at': now - 12}
    h._ocserv_events.side_effect = subprocess.TimeoutExpired('journalctl', 1)
    assert h.recent_capacity_events() == {}
