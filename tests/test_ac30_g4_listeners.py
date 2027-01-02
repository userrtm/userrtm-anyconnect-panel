"""One private socket sample per protocol, with no calls to the host or a real node."""
import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from test_node_isolation import fleet, installed
from test_restore_integration import load_module


CONFIG = {'host': 'synthetic.example.test', 'port': 8443}
SERVICE = 'ActiveState=active\nMainPID=223\n'
UDP = 'UNCONN 0 0 *:8443 *:* users:(("ocserv",pid=223,fd=8))\n'
TCP = UDP.replace('UNCONN', 'LISTEN').replace('ocserv', 'ocserv-main')


@pytest.fixture
def probe(tmp_path):
    agent = load_module('listener_node', 'scripts/node-agent.py')
    agent.OCSERV = tmp_path / 'ocserv.conf'
    agent.OCSERV.write_text('route = default\n')
    # Both forwarding and the daemon's process start time must come from
    # the fixture. Never use a matching process from the test host.
    proc = tmp_path / 'proc'
    forwarding = proc / 'sys/net/ipv4/ip_forward'
    forwarding.parent.mkdir(parents=True)
    forwarding.write_text('1')
    stat = proc / '223/stat'
    stat.parent.mkdir()
    stat.write_text('223 (ocserv) S ' + '0 ' * 18 + '7425 0\n')
    agent.Path = lambda name: {'/proc': proc, '/proc/sys/net/ipv4/ip_forward': forwarding}[name]
    agent.connectivity_tools = lambda: {'mtu_diagnostics': lambda _: {}}
    agent.runpy = SimpleNamespace(run_path=lambda _: {'recovery_checks': lambda _: {}})
    agent.socket = MagicMock()
    agent.ssl = MagicMock()
    context = agent.ssl.create_default_context.return_value
    tls = context.wrap_socket.return_value.__enter__.return_value
    tls.getpeercert.side_effect = lambda binary_form=False: b'leaf' if binary_form else {'notAfter': 'expiry'}
    agent.ssl.cert_time_to_seconds.return_value = 4102444800

    def observe(*, udp=UDP, tcp=TCP, service=SERVICE, connect_error=None):
        agent.socket.create_connection.side_effect = connect_error
        calls = []
        def command(*args, **kwargs):
            if args[0] == 'ss':
                assert args[-1] == 'sport = :8443'
                calls.append(args[1])
                output = tcp if 't' in args[1] else udp
                if isinstance(output, Exception):
                    raise output
                return SimpleNamespace(returncode=int(output is None), stdout=output or '')
            if args[0] == 'systemctl':
                assert args[-1] == 'ocserv.service'
                return SimpleNamespace(returncode=0, stdout=service)
            assert args == ('/usr/local/sbin/ocserv-nat', '--check')
            return SimpleNamespace(returncode=0)
        agent.command = command
        health = agent.local_health(CONFIG)
        checks = agent.report_checks(CONFIG, health)
        return health, checks, calls
    return observe


@pytest.mark.parametrize('socket, expected', [
    (UDP, True),
    (UDP.replace('ocserv', 'ocserv-main'), True),
    (UDP.replace('("ocserv"', '("ocserv-worker",pid=341,fd=8),("ocserv"'), True),
    (UDP + UDP.replace('*:8443', '[::]:8443'), True),
    ('', False),
    (UDP.replace('ocserv', 'other-ocserv'), False),
    (UDP.replace('pid=223', 'pid=1223'), False),
    (UDP + UDP.replace('ocserv', 'unrelated'), False),
    (UDP.replace(':8443', ':8444'), None),
    (UDP.replace('UNCONN', 'ESTAB'), None),
    (UDP.split(' users:')[0], None),
    (UDP + UDP.split(' users:')[0], None),
    (None, None),
    (subprocess.TimeoutExpired('ss', 1), None),
    (FileNotFoundError('ss'), None),
])
def test_one_udp_reading_for_details_and_readiness(probe, socket, expected):
    health, checks, calls = probe(udp=socket)
    assert health['vpn_ready'] is (expected is True)
    assert health['checks'].get('udp') is expected
    assert checks.get('udp') is expected
    assert checks['tcp'] is True and checks['listener_probe'] is True
    assert ('udp' in checks) == (expected is not None)
    assert len(calls) == 2 and all('p' in flags for flags in calls)
    assert 'pid=' not in str(health)
    assert health['_device_process'] == '223:7425'
    assert '_device_process' not in checks


@pytest.mark.parametrize('socket, expected', [
    ('', False), (TCP.replace('ocserv-main', 'nginx'), False),
    (TCP.replace('pid=223', 'pid=224'), False),
    (TCP.split(' users:')[0], None), (None, None),
])
def test_valid_leaf_alone_does_not_confirm_tcp_owner(probe, socket, expected):
    health, checks, _ = probe(tcp=socket)
    assert health['vpn_ready'] is False
    assert health['certificate_expires'] > 0
    assert checks['udp'] is True and checks.get('tcp') is expected


def test_refused_connection_keeps_udp_result(probe):
    health, checks, _ = probe(connect_error=ConnectionRefusedError())
    assert health['vpn_ready'] is False
    assert checks['tcp'] is False and checks['udp'] is True


@pytest.mark.parametrize('service', ['', 'ActiveState=inactive\nMainPID=223\n', SERVICE + 'MainPID=223\n',
                                     'ActiveState=active\nMainPID=0\n', 'MainPID=223\n'])
def test_unconfirmed_or_stopped_service_is_not_ready(probe, service):
    health, checks, _ = probe(service=service)
    assert health['vpn_ready'] is False
    assert checks['listener_probe'] is True


@pytest.mark.parametrize('snapshot, udp', [
    ({'udp': True}, False),
    ({'listener_probe': True, 'tcp': True}, None),
    ({'listener_probe': True, 'udp': True}, True),
])
def test_inconsistent_health_cannot_confirm_readiness_on_the_wire(fleet, snapshot, udp):
    _, (node, _) = fleet
    agent = node.agent
    health = dict(agent.local_health({}), checks={'nat': True, **snapshot})
    agent.local_health = lambda _: health
    agent.connectivity_tools = lambda: {}
    agent.command = lambda *a, **k: SimpleNamespace(stdout=UDP.replace('ocserv', 'foreign').replace(':8443', ':443'),
                                                   returncode=0)
    reports = []
    fetch = agent.fetch
    def capture(config, report, *, action='sync'):
        if action == 'sync':
            reports.append(report)
        return fetch(config, report, action=action)
    agent.fetch = capture
    agent.synchronize()
    assert reports[0]['checks'].get('udp') is udp
    assert reports[0]['vpn_ready'] is False
