"""Read-only node diagnostics against local, synthetic observations."""
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_node_isolation import fleet, installed
from test_restore_integration import load_module


PORT = 8443
ENGINE = {'version': '1.6.1', 'build': 'mobile-adaptive', 'digest': 'd' * 64}
LISTENER = 'UNCONN 0 0 *:8443 *:* users:(("ocserv",pid=1234,fd=8))\n'
CHECK_ENGINE = load_module('engine_validator', 'helper/ocserv-panel-helper').checked_engine


@pytest.fixture
def agent():
    return load_module('read_only_node', 'scripts/node-agent.py')


def observe(agent, *, output=LISTENER, status=0, nat=True, firewall=True, engine=ENGINE):
    ssl_ready = {'vpn_ready': True, 'checks': {'nat': nat, 'udp': True, 'keepalive': True}}
    socket = Mock(return_value=SimpleNamespace(stdout=output, returncode=status))
    ufw = Mock(return_value=firewall)
    binary = Mock(return_value=engine)
    tools = {'ufw_udp_status': ufw, 'running_ocserv_engine': binary, 'checked_engine': CHECK_ENGINE}
    with patch.object(agent, 'command', socket), patch.object(agent, 'connectivity_tools', return_value=tools):
        result = agent.report_checks({'port': PORT}, ssl_ready)
    socket.assert_called_once_with('ss', '-Hlnup', 'sport = :8443', check=False, timeout=1)
    ufw.assert_called_once_with(PORT, timeout=1)
    binary.assert_called_once_with()
    assert ssl_ready == {'vpn_ready': True, 'checks': {'nat': nat, 'udp': True, 'keepalive': True}}
    return result


def test_only_allowlisted_engine_fields_and_confirmed_forwarding(agent):
    checks = observe(agent)
    assert checks == {'keepalive': True, 'udp': True, 'nat': True, 'udp_forwarding': True,
                      'udp_firewall': True, 'engine': ENGINE}
    checks = observe(agent, nat=False, firewall=False, engine=dict(ENGINE, digest=None))
    assert checks['udp_firewall'] is False
    assert 'udp_forwarding' not in checks
    assert checks['engine'] == dict(ENGINE, digest=None)


@pytest.mark.parametrize('engine', [None, {}, dict(ENGINE, version='1.6.1 extra'),
                                    dict(ENGINE, build='other'), 'stdout', dict(ENGINE, digest='bad'),
                                    dict(ENGINE, private_path='/never/send', command_line='never')])
def test_unknown_version_or_inactive_firewall_is_not_a_positive_result(agent, engine):
    checks = observe(agent, engine=engine, firewall=None)
    assert 'engine' not in checks and 'udp_firewall' not in checks


@pytest.mark.parametrize('output, status, expected', [
    (LISTENER, 0, True), (LISTENER.replace('ocserv', 'ocserv-main'), 0, True),
    (LISTENER.replace('ocserv', 'unrelated-ocserv'), 0, False),
    ('', 0, False), (LISTENER, 1, None), ('UNCONN 0 0 *:8443 *:*\n', 0, None),
    (LISTENER.replace('ocserv', 'other') + 'UNCONN 0 0 [::]:8443 [::]:*\n', 0, None),
])
def test_listener_must_belong_to_ocserv(agent, output, status, expected):
    result = observe(agent, output=output, status=status)
    if expected is None:
        assert 'udp' not in result
    else:
        assert result['udp'] is expected


def test_optional_diagnostics_never_block_a_sync_or_change_readiness(fleet):
    _, (node, _) = fleet
    agent = node.agent
    health = dict(agent.local_health({}), checks={'nat': True, 'udp': True})
    agent.local_health = lambda _: health
    timeout = subprocess.TimeoutExpired('fixture', 1)
    tools = {'ufw_udp_status': Mock(side_effect=timeout), 'running_ocserv_engine': Mock(side_effect=timeout),
             'checked_engine': CHECK_ENGINE}
    original = agent.fetch
    reports = []

    def send(config, report, *, action='sync'):
        if action == 'sync':
            reports.append(report)
        return original(config, report, action=action)

    agent.fetch = send
    agent.command = Mock(side_effect=timeout)
    with patch.object(agent, 'connectivity_tools', return_value=tools):
        agent.synchronize()
        tools.clear()  # A mixed-version installation may lack both helpers.
        agent.synchronize()
        tools.update(checked_engine=CHECK_ENGINE, running_ocserv_engine=lambda: ENGINE,
                     ufw_udp_status=lambda port, *, timeout: True)
        agent.command = Mock(return_value=SimpleNamespace(stdout=LISTENER, returncode=0))
        agent.synchronize()
    assert len(reports) == 3 and agent.SNAPSHOT.is_file()
    for report in reports[:2]:
        assert report['vpn_ready'] is True
        assert report['checks']['nat'] is True
        assert not {'udp', 'engine', 'udp_firewall'}.intersection(report['checks'])
    assert reports[2]['checks']['engine'] == ENGINE
    assert reports[2]['checks']['udp'] is True
    assert reports[2]['checks']['udp_firewall'] is True
