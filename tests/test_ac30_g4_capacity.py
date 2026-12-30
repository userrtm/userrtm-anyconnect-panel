"""Offline agent, fleet and old-report checks with a real temporary node registry."""
import json
import time
from unittest.mock import Mock, patch

import pytest

from test_engine_comparison75 import OTHER, BASE, diagnostic, report
from test_engine_identity75 import host, sums
from test_node_access74 import enroll
from test_restore_integration import load_module
from test_tunnel_policy import call, hub, customer, installed


POOL = 'max-clients = 1024\nipv4-network = 10.20.30.0/24\n'
BOTH = dict(listener_probe=True, tcp=True, udp=True)


def capacity_report(h, config):
    agent = load_module('g4_capacity', 'scripts/node-agent.py')
    agent.OCSERV = h.CONFIG
    agent.command = Mock(side_effect=FileNotFoundError)
    h.CONFIG.write_text(config)
    agent.connectivity_tools = lambda: {'vpn_config_limits': h.vpn_config_limits}
    return agent.report_checks({'port': 443}, {'checks': {'routing': True, **BOTH}})


@pytest.mark.parametrize('config,limit,slots', [
    (POOL, 253, 253),
    (POOL.replace('1024', '90'), 90, 253),
    (POOL.replace('/24', '\nipv4-netmask = 255.255.255.0 ; mask'), 253, 253),
    (POOL.replace('/24', '/30'), 1, 1),
    (POOL.replace('/24', '/29'), 5, 5),
    (POOL.replace('/24', '/23'), 509, 509),
    (POOL + 'config-per-user = /run/ocserv-node/limits/\n', 253, 253),
    (POOL + '# ipv4-network = invalid\n[vhost:a]\nmax-clients = 50\n', 253, 253),
])
def test_configured_and_distributable_limits(installed, config, limit, slots):
    facts = capacity_report(installed, config)
    assert facts['session_limit'] == limit
    assert facts['client_limit'] == int(config.split()[2])
    assert facts['pool_slots'] == slots
    assert '10.20.' not in json.dumps(facts)
    assert installed.node_report({'checks': facts})[1]['session_limit'] == limit


@pytest.mark.parametrize('config', [
    'max-clients = 1024\n', POOL.replace('/24', ''), POOL.replace('/24', '/32'),
    POOL.replace('/24', '/0'), POOL.replace('/24', '/31'), POOL.replace('.0/24', '.9/24'),
    POOL + 'ipv4-netmask = 255.255.255.0', POOL + 'ipv4-network = 10.1.1.0/24',
    POOL.replace('/24', '/99'), POOL.replace('1024', '0'), POOL.replace('1024', 'auto'),
    POOL + 'max-clients = 2', POOL + 'config-per-group = /unmanaged',
    POOL + 'config-per-user = /unmanaged', POOL + 'explicit-ipv4 = 10.20.30.2',
    POOL + '[vhost:other]\nipv4-network = 192.0.2.0/28',
])
def test_unknown_or_ambiguous_pool_is_not_reported_as_free(installed, config):
    checks = capacity_report(installed, config)
    assert 'session_limit' not in checks
    assert checks['pool_checked'] is True and checks['routing'] is True


@pytest.fixture
def heartbeat(hub):
    h = hub
    n = enroll(h, 'lab')
    now = int(time.time())
    def observe(offset, count, checks, ready=True):
        with patch.object(h.time, 'time', return_value=now + offset):
            current = h.load_nodes()['nodes'][n['id']]
            response = call(h, 'sync_node', key=n['key'], checks=checks, vpn_ready=ready,
                            revision=current['revision'], certificate_expires=now+3600,
                            telemetry={'sessions': count})
            assert response['accounts'] is None
            return call(h, 'nodes')['nodes'][0]
    return h, n, now, observe


def test_capacity_peak_full_pool_reset_gap_and_agent_downgrade(heartbeat):
    h, n, now, observe = heartbeat
    facts = capacity_report(h, POOL)
    card = observe(0, 20, facts)
    assert card['capacity']['limit'] == 253
    assert card['capacity']['free'] == 233 and card['capacity']['spare'] is None
    assert observe(60, 200, facts)['capacity']['spare'] is None
    card = observe(120, 23, facts)
    assert card['capacity_basis'] == 'pool'
    assert card['capacity']['spare'] == 53 and card['capacity']['free'] == 230
    assert card['client_limit'] == 1024 and card['pool_slots'] == 253
    assert 'pool_id' not in json.dumps(card)
    h.running_ocserv_engine = Mock(return_value=None)
    with patch.object(h.time, 'time', return_value=now+120):
        diag = diagnostic(h, n['id'])
    assert diag['session_limit'] == 253 and 'pool_id' not in diag
    for t, count in [(121, 253), (122, 260)]:
        sample = observe(t, count, facts)['capacity']
        assert sample['free'] == sample['spare'] == 0
    other = capacity_report(h, POOL.replace('10.20.', '10.21.'))
    assert observe(123, 12, other)['capacity']['samples'] == 1
    assert observe(189, 12, other)['capacity']['samples'] == 1
    assert observe(190, None, other)['capacity'] is None
    assert observe(191, 8, other)['capacity']['spare'] is None
    old = observe(192, 8, {'session_limit': 1024})
    assert old['capacity_basis'] == 'configured' and 'free' not in old['capacity']
    assert old['pool_slots'] is None and old['listeners'] == {'tcp': None, 'udp': None}
    missing = observe(193, 1, capacity_report(h, 'max-clients = 1024'))
    assert missing['capacity'] is None and missing['pool_slots'] is None
    assert missing['client_limit'] == 1024
    with patch.object(h.time, 'time', return_value=now+259):
        stale = call(h, 'nodes')['nodes'][0]
    assert stale['status'] == 'offline'
    assert stale['client_limit'] is stale['pool_slots'] is stale['capacity'] is None


@pytest.mark.parametrize('key,value', [
    ('pool_slots', True), ('pool_slots', 255), ('pool_slots', 0), ('pool_slots', -1),
    ('pool_checked', 1), ('client_limit', 0), ('client_limit', '1024'),
    ('pool_id', '/tmp/invalid'), ('session_limit', 1024), ('session_limit', None)
])
def test_malformed_pool_cannot_restore_configured_limit(heartbeat, key, value):
    h, _, _, observe = heartbeat
    facts = capacity_report(h, POOL)
    card = observe(0, 1, {**facts, key: value})
    assert card['capacity'] is None and card['status'] == 'ready'


@pytest.mark.parametrize('facts,expected', [
    (BOTH, 'ready'), ({'udp': False}, 'vpn'), (dict(BOTH, tcp=False), 'vpn'),
    (dict(BOTH, udp=False), 'vpn'), (dict(BOTH, udp=1), 'vpn'), (dict(BOTH, tcp=None), 'vpn'),
    ({'listener_probe': True, 'tcp': True}, 'vpn'), ({'listener_probe': True}, 'vpn'),
    ({'tcp': True}, 'vpn'), ({'udp': True}, 'ready'), ({}, 'ready'),
])
def test_ready_agrees_with_diagnostics_and_staged_domain(heartbeat, facts, expected):
    h, node, now, observe = heartbeat
    card = observe(0, 0, facts)
    assert card['status'] == expected
    assert card['listeners'] == {key: facts[key] if type(facts.get(key)) is bool else None
                                 for key in ('tcp', 'udp')}
    h.running_ocserv_engine = Mock(return_value=None)
    detail = diagnostic(h, node['id'])
    assert all(detail.get(key) is value for key, value in card['listeners'].items())
    entry = h.load_nodes()['nodes'][node['id']]
    assert entry['vpn_ready'] is (expected == 'ready')
    change = {'host': 'staged.example.test'}
    h.report_node_setup(change, {'setup': dict(host=change['host'], fingerprint='f'*64),
                                 'checks': facts, 'vpn_ready': True, 'certificate_expires': now+500,
                                 'revision': 'ok'}, now, 'ok')
    assert change['status'] == expected


def test_cached_contradictions_and_future_heartbeats_do_not_display_ready(installed):
    h = installed
    node = dict(last_seen=300, certificate_expires=1000, vpn_ready=True, revision='r', checks={'udp': False})
    assert h.node_status(node, 'r', 300) == 'vpn'
    assert h.node_status(node, 'r', 290) == 'offline'
    assert h.node_status(node, 'r', 366) == 'offline'


def test_hub_keeps_old_and_new_prompt_evidence_separate(hub):
    h = hub
    n = enroll(h, 'login')
    h.running_ocserv_engine = Mock(return_value=None)
    for engine, extra, state in [
        (OTHER, {'legacy_prompt': True}, 'split'), (OTHER, {}, 'unknown'),
        (BASE, {'single_prompt': True}, 'single_oneconnect_split'),
        (BASE, {}, 'unknown'), (dict(BASE, digest=None), {'single_prompt': True}, 'unknown'),
        (OTHER, {'single_prompt': True, 'legacy_prompt': True}, 'unknown'),
        (None, {'single_prompt': True}, 'unknown'),
    ]:
        report(h, n, engine, **extra)
        card = call(h, 'nodes')['nodes'][0]
        assert card['login_form'] == state
        assert 'profile' not in card['engine_sync']
    with patch.object(h.time, 'time', return_value=int(time.time()) + 70):
        assert call(h, 'nodes')['nodes'][0]['login_form'] == 'unknown'


@pytest.mark.parametrize('build,prompt,state', [
    ('system', b'Please enter your username.', 'split'),
    ('system', b'Please enter your username and password.', 'single'),
    ('system', b'Please enter your username. Please enter your username and password.', 'unknown'),
    ('system', b'other', 'unknown'),
    ('mobile-recovery', b'Please enter your username. Please enter your username and password.',
     'single_oneconnect_split'),
])
def test_single_worker_inspection_for_login_form(tmp_path, build, prompt, state):
    s = host(tmp_path, build)
    with s.worker.open('ab') as stream:
        stream.write(prompt)
    if build != 'system':
        sums(s.binary)
    agent = load_module('g4_forms', 'scripts/node-agent.py')
    agent.connectivity_tools = lambda: vars(s.h)
    agent.OCSERV = tmp_path / 'absent'
    s.h.CONFIG = agent.OCSERV
    s.h.ufw_udp_status = lambda *a, **k: None
    facts = agent.report_checks({'port': 443}, {'checks': {'routing': True}})
    assert len(s.calls) == 3
    assert s.h.node_login_form(facts) == state


def test_legacy_socket_presence_alone_is_not_udp_ownership(hub):
    h = hub
    n = enroll(h, 'old')
    h.running_ocserv_engine = Mock(return_value=None)
    for version, owner in [('1.8.74', None), ('1.8.75', True), ('1.8.87', True)]:
        node = h.load_nodes()['nodes'][n['id']]
        call(h, 'sync_node', key=n['key'], version=version, revision=node['revision'],
             checks=dict(nat=True, udp=True), vpn_ready=True, certificate_expires=int(time.time()) + 600)
        card = call(h, 'nodes')['nodes'][0]
        assert card['listeners'] == {'tcp': None, 'udp': owner}
        assert diagnostic(h, n['id']).get('udp') is owner
        assert card['status'] == 'ready'  # The legacy account/routing protocol is unchanged.


@pytest.mark.parametrize('bad', [
    POOL.replace('/24', '/0.0.0.255'), POOL.replace('10.20.30.', '127.0.0.'),
    POOL.replace('10.20.30.', '224.0.0.'), POOL + 'ping-leases = true',
])
def test_unusable_or_shared_pool_is_unknown(installed, bad):
    assert 'session_limit' not in capacity_report(installed, bad)


@pytest.mark.parametrize('key', ['forwarding', 'routing', 'nat'])
def test_report_cannot_override_a_failed_required_check(heartbeat, key):
    _, _, _, observe = heartbeat
    assert observe(0, 3, {**BOTH, key: False})['status'] == 'vpn'
