"""Node enrollment, address handover, agent and isolated ledger integration."""
import hashlib
import json
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from test_node_isolation import fleet, installed, panel, record, submit
from test_diagnostics37 import web, login, BASE


HOST = 'replacement.example.test'
IP = '8.8.8.8'
LEAF = b'fixture-leaf'


def setup(h, node, action, **data):
    return panel(h, 'node_setup', id=node.id, action=action, **data)


def exchange(h, ticket, **kwargs):
    return panel(h, 'node_enroll', key=ticket['code'].removeprefix('N1-'), **kwargs)


def healthy(host, revision):
    return {'version': '1.8.74', 'revision': revision, 'vpn_ready': True, 'checks': {'admission': True},
            'certificate_expires': int(time.time()) + 3600,
            'setup': {'host': host, 'fingerprint': hashlib.sha256(LEAF).hexdigest()}}


def fingerprint(h, monkeypatch, leaf=LEAF):
    monkeypatch.setattr(h, 'gateway_ip_matches', lambda host, ip: host == HOST and ip == IP)
    context = Mock()
    socket = context.return_value.wrap_socket.return_value
    socket.__enter__ = Mock(return_value=socket)
    socket.__exit__ = Mock(return_value=False)
    socket.getpeercert.return_value = leaf
    monkeypatch.setattr(h.ssl, 'create_default_context', context)
    connection = Mock()
    connection.return_value.__enter__ = Mock()
    connection.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(h.socket, 'create_connection', connection)
    return connection


def test_setup_ticket_is_separate_single_use_expiring_and_invalidated_by_legacy_sync(fleet, monkeypatch):
    h, (node, other) = fleet
    ticket = setup(h, node, 'install')
    assert ticket['code'].startswith('N1-' + node.id + '.')
    assert ticket['code'].split('.')[1] not in h.NODES.read_text()
    assert panel(h, 'sync_node', key=ticket['code'][3:]) is None
    assert exchange(h, ticket, preflight=True) == {'host': 'east.example.test', 'port': 443}
    listing = panel(h, 'nodes')['nodes']
    assert 'code_hash' not in repr(listing) and 'token_digest' not in repr(listing)
    assert 'encrypted_token' not in repr(listing) and ticket['code'] not in repr(listing)
    current = setup(h, node, 'install')
    assert exchange(h, ticket) is None
    with monkeypatch.context() as clock:
        clock.setattr(h.time, 'time', lambda: current['change']['expires_at'])
        assert exchange(h, current) is None
    result = exchange(h, current)
    assert result['key'] != node.key and exchange(h, current) is None
    status = h.node_setup_view(h.load_nodes()['nodes'][node.id], int(time.time()))
    assert status['status'] == 'syncing' and status['id'] == current['change']['id']
    with pytest.raises(ValueError, match='node_setup_busy'):
        setup(h, node, 'install')
    assert panel(h, 'sync_node', key=node.key) is None
    assert panel(h, 'reveal_node_key', id=node.id)['key'] == result['key']
    assert panel(h, 'sync_node', key=result['key'])['accounts']
    assert 'change' not in h.load_nodes()['nodes'][node.id]
    legacy = setup(h, other, 'install')
    assert panel(h, 'sync_node', key=other.key)['accounts']
    assert exchange(h, legacy) is None
    with pytest.raises(ValueError, match='node_setup_invalid'):
        setup(h, other, 'install')


def test_new_agent_prompt_uses_preflight_before_consuming_code(fleet, monkeypatch):
    h, (node, _) = fleet
    agent = node.agent
    agent.CONFIG.unlink()
    ticket = setup(h, node, 'install')
    checks = Mock(side_effect=ValueError('port conflict'))
    monkeypatch.setattr(agent.getpass, 'getpass', lambda prompt: ticket['code'])
    monkeypatch.setattr(agent, 'fetch', lambda config, data, *, action:
                        panel(h, 'node_enroll', key=config['key'], **data))
    with patch.object(agent.runpy, 'run_path', return_value={'check_node': checks}):
        with pytest.raises(ValueError, match='port conflict'):
            agent.enrollment(True, 'https://panel.example.test:8443')
        assert not agent.CONFIG.exists()
        checks.side_effect = None
        agent.enrollment(True, 'https://panel.example.test:8443')
    saved = agent.read_json(agent.CONFIG, {})
    assert saved['panel'] == 'https://panel.example.test:8443'
    assert saved['key'] == panel(h, 'reveal_node_key', id=node.id)['key']
    assert ticket['code'][3:] not in agent.CONFIG.read_text()
    assert agent.CONFIG.stat().st_mode & 0o777 == 0o600
    assert exchange(h, ticket) is None
    with pytest.raises(ValueError, match='different panel'):
        agent.enrollment(True, 'https://other.example.test')
    with pytest.raises(ValueError, match='already registered'):
        agent.enrollment(True, 'https://panel.example.test:8443')
    agent.enrollment(True)  # Normal --node maintenance reuses the saved registration.
    assert saved == agent.read_json(agent.CONFIG, {})


def test_replacement_isolated_until_tls_and_confirmed_then_preserves_acl_history(fleet, monkeypatch):
    h, (node, _) = fleet
    record(node, 'alice', 99, 'First phone')
    node.agent.synchronize()
    registry = h.load_nodes()
    registry['nodes'][node.id].update(pinned=True, private=True, maintenance=False, admission=True)
    registry['admission'] = {'epoch': '', 'slots': {node.id: {'alice': {}}}}
    registry['active'] = node.id
    registry['auto_failover'] = {'enabled': True}
    h.save_nodes(registry)
    meta = h.load_meta()
    meta['users']['alice']['nodes'] = [node.id]
    h.save_meta(meta)
    ticket = setup(h, node, 'replace', host=HOST, ip=IP)
    change = ticket['change']['id']
    candidate = exchange(h, ticket)
    assert exchange(h, ticket) is None
    assert h.load_nodes()['nodes'][node.id]['host'] == 'east.example.test'
    assert panel(h, 'sync_node', key=node.key)['accounts'].keys() == {'alice'}
    assert panel(h, 'node_usage', key=candidate['key'], usage={}) is None
    assert panel(h, 'node_admission', key=candidate['key'], admission={}) is None
    with pytest.raises(ValueError, match='node_setup_wait'):
        setup(h, node, 'apply', change_id=change)
    before = panel(h, 'sync_node', key=candidate['key'])
    assert before['accounts'] == {} and 'usage_ticket' not in before
    reply = panel(h, 'sync_node', key=candidate['key'], **healthy(HOST, before['revision']))
    assert reply['accounts'] == {} and reply['staged']
    monkeypatch.setattr(h, 'gateway_ip_matches', lambda host, ip: False)
    with pytest.raises(ValueError, match='node_setup_dns'):
        setup(h, node, 'apply', change_id=change, _verified_change='forged')
    fingerprint(h, monkeypatch, b'wrong')
    with pytest.raises(ValueError, match='node_setup_tls'):
        setup(h, node, 'apply', change_id=change)
    connection = fingerprint(h, monkeypatch)
    active = h.load_nodes()
    active['admission']['slots'][node.id]['alice']['42'] = {'at': int(time.time())}
    h.save_nodes(active)
    with pytest.raises(ValueError, match='node_in_use'):
        setup(h, node, 'apply', change_id=change)
    active['admission']['slots'][node.id]['alice'].clear()
    h.save_nodes(active)
    with monkeypatch.context() as failed:
        failed.setattr(h, 'save_nodes', Mock(side_effect=OSError('disk full')))
        with pytest.raises(OSError, match='disk full'):
            setup(h, node, 'apply', change_id=change)
    assert h.read_node_usage(node.id)['users']['alice']['upload'] == 99
    assert panel(h, 'reveal_node_key', id=node.id)['key'] == node.key
    assert setup(h, node, 'apply', change_id=change) == {'applied': True}
    connection.assert_called_with((IP, 443), timeout=4)
    assert panel(h, 'sync_node', key=node.key) is None
    with pytest.raises(ValueError, match='node_setup_stale'):
        setup(h, node, 'apply', change_id=change)
    after = h.load_nodes()
    updated = after['nodes'][node.id]
    assert updated['private'] and updated['pinned'] and not updated['maintenance']
    assert updated['host'] == HOST and updated['ip'] == IP
    assert node.id not in after['admission']['slots']
    assert after['active'] == node.id and 'auto_failover' not in after
    assert h.load_meta() == meta
    node.key = candidate['key']
    for i, total in enumerate((5, 6, 6), 1):
        fresh = panel(h, 'sync_node', key=node.key)
        assert fresh['accounts'].keys() == {'alice'}
        assert fresh['usage_epoch']
        assert submit(h, node, fresh['usage_ticket'], sample=i, total=total)
        assert h.read_node_usage(node.id)['users']['alice']['upload'] == 99 + total


def test_address_requires_current_identity_and_external_check_then_local_approval(fleet, monkeypatch):
    h, (node, other) = fleet
    initial = panel(h, 'sync_node', key=node.key)
    with pytest.raises(ValueError, match='node_setup_upgrade'):
        setup(h, node, 'address', ip=IP)
    state = healthy('east.example.test', initial['revision'])
    state['checks'] = {}
    panel(h, 'sync_node', key=node.key, **state)
    with pytest.raises(ValueError, match='node_setup_address'):
        setup(h, node, 'address', ip='127.0.0.1')
    with pytest.raises(ValueError, match='node_setup_domain'):
        setup(h, node, 'address', ip=IP, host='west.example.test')
    change = setup(h, node, 'address', host=HOST, ip=IP)['change']['id']
    with pytest.raises(ValueError, match='node_setup_busy'):
        setup(h, node, 'replace', ip=IP)
    panel(h, 'sync_node', key=node.key, **state)
    with pytest.raises(ValueError, match='node_setup_wait'):
        setup(h, node, 'apply', change_id=change)
    state['setup']['host'] = HOST
    assert panel(h, 'sync_node', key=node.key, **state)['host'] == 'east.example.test'
    fingerprint(h, monkeypatch)
    assert setup(h, node, 'apply', change_id=change)['applied']
    assert panel(h, 'sync_node', key=node.key)['host'] == HOST
    agent = node.agent
    with pytest.raises(ValueError, match='address changed'):
        agent.synchronize()
    agent.write_json(agent.CONFIG, {**agent.read_json(agent.CONFIG, {}), 'next_host': HOST})
    agent.synchronize()
    saved = agent.read_json(agent.CONFIG, {})
    assert saved['host'] == HOST and 'next_host' not in saved and saved['key'] == node.key


def test_cancel_invalidates_candidate_without_altering_current_node(fleet):
    h, (node, _) = fleet
    node.agent.synchronize()
    ticket = setup(h, node, 'replace', ip=IP)
    key = exchange(h, ticket)['key']
    assert panel(h, 'sync_node', key=key)['accounts'] == {}
    assert setup(h, node, 'cancel', change_id=ticket['change']['id'])['cancelled']
    assert panel(h, 'sync_node', key=key) is None
    assert panel(h, 'sync_node', key=node.key)['accounts']
    assert setup(h, node, 'replace', ip=IP)['change']['id'] != ticket['change']['id']


def test_cancel_after_exchange_revokes_initial_key_before_first_heartbeat(fleet):
    h, (node, _) = fleet
    ticket = setup(h, node, 'install')
    key = exchange(h, ticket)['key']
    assert setup(h, node, 'cancel', change_id=ticket['change']['id'])['cancelled']
    assert panel(h, 'sync_node', key=key) is None
    assert exchange(h, ticket) is None
    assert exchange(h, setup(h, node, 'install'))['key'] != key


def test_restored_node_requires_replacement_but_never_enrolled_legacy_node_accepts_install(fleet, tmp_path):
    h, (node, pending) = fleet
    node.agent.synchronize()
    stage = tmp_path / 'restore'
    path = stage / h.BACKUP_NODES
    path.parent.mkdir(parents=True)
    path.write_bytes(h.NODES.read_bytes())
    h.isolate_restored_nodes(stage, h.load_meta())
    h.NODES.write_bytes(path.read_bytes())
    statuses = {row['id']: row['status'] for row in panel(h, 'nodes')['nodes']}
    assert statuses[node.id] == 'offline' and statuses[pending.id] == 'pending'
    with pytest.raises(ValueError, match='node_setup_invalid'):
        setup(h, node, 'install')
    assert setup(h, node, 'replace', ip=IP)['change']['action'] == 'replace'
    assert exchange(h, setup(h, pending, 'install'))['key']


def test_authenticated_intent_is_read_only_scoped_and_rejects_stale_domain_commands(web, fleet, monkeypatch):
    h, (node, other) = fleet
    agent = node.agent
    panel(h, 'sync_node', key=node.key, version='1.8.74')
    change = setup(h, node, 'address', host=HOST, ip=IP)['change']
    client = login(web, name=None)
    web.helper = h.locked_action
    uri = '/api/nodes/intent'
    def request(key, body=None, base=BASE):
        return client.post(uri, base_url=base, headers={'Authorization': 'Bearer ' + key},
                           json={} if body is None else body)
    before = h.NODES.read_bytes()
    assert request(node.key, base='http://panel.example.test').status_code == 401
    assert request('0' * 24 + '.' + 'b' * 43).status_code == 401
    assert request(node.key, {'id': other.id}).status_code == 400
    assert request(other.key).json == {'pending': False}
    assert request(node.key).json == {'pending': True, 'host': HOST, 'current': 'east.example.test', 'id': change['id']}
    assert h.NODES.read_bytes() == before
    monkeypatch.setattr(agent, 'fetch', lambda current, body, *, action: request(current['key'], body).json)
    issue = Mock()
    monkeypatch.setattr(agent, 'certificate', issue)
    config = agent.read_json(agent.CONFIG, {})
    assert agent.verify_domain_intent(config, HOST, change['id']) == change['id']
    with pytest.raises(ValueError, match='stale'):
        agent.add_domain('wrong.example.test')
    setup(h, node, 'cancel', change_id=change['id'])
    with pytest.raises(ValueError, match='stale'):
        agent.add_domain(HOST)
    setup(h, node, 'address', host=HOST, ip=IP)
    with pytest.raises(ValueError, match='stale'):
        agent.add_domain(HOST, change['id'])
    issue.assert_not_called()


def test_installer_passes_panel_address_not_credentials_to_node_agent():
    scripts = Path(__file__).resolve().parents[1] / 'scripts'
    assert 'exec bash "$APP_SRC/scripts/install-node.sh" "$@"' in (scripts / 'install-core.sh').read_text()
    install = (scripts / 'install-node.sh').read_text()
    assert 'node-agent.py" enroll --preflight "$@"' in install
    assert install.index('enroll --preflight') < install.index('apt-get')


def test_acme_requires_all_dns_answers_on_public_interfaces_and_tcp_80_free():
    from types import SimpleNamespace
    from test_restore_integration import load_module

    check = load_module('install_preflight74', 'scripts/install-preflight.py')
    interfaces = [{'addr_info': [{'local': IP, 'scope': 'global'}, {'local': '10.0.0.1', 'scope': 'global'}]}]
    response = SimpleNamespace(stdout=json.dumps(interfaces))
    with patch.object(check.socket, 'getaddrinfo', return_value=[(0, 0, 0, '', (IP, 80))]) as resolve, \
            patch.object(check.subprocess, 'run', return_value=response), patch.object(check, 'check_port') as port:
        check.check_node_acme(HOST)
        port.assert_called_once_with(80, 'tcp')
        port.side_effect = ValueError('TCP/80 busy')
        with pytest.raises(ValueError, match='busy'):
            check.check_node_acme(HOST)
        for group in (['10.0.0.1'], [IP, '1.1.1.1'], [IP, '2001:4860:4860::8888'], []):
            resolve.return_value = [(0, 0, 0, '', (ip, 80)) for ip in group]
            with pytest.raises(ValueError, match='DNS'):
                check.check_node_acme(HOST)


def test_dual_domain_certificate_reload_and_cancel_preserve_old_name_and_policy(fleet, monkeypatch, tmp_path):
    from test_gateway_reload import certificate, OLD
    h, (node, _) = fleet
    agent = node.agent
    previous = agent.initial_certificate_config('/old.pem', '/old.key', 443).replace('1.1.1.1', '9.9.9.9')
    agent.OCSERV.write_text(previous)
    config = {**agent.read_json(agent.CONFIG, {}), 'host': OLD}
    agent.write_json(agent.CONFIG, config)
    files = certificate(tmp_path / 'issued', HOST)
    calls = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(agent, 'command', calls)
    agent.certificate({**config, 'host': HOST}, files, also_cover=OLD)
    assert 'dns = 9.9.9.9' in agent.OCSERV.read_text()
    assert any('--signal=HUP' in call.args for call in calls.call_args_list)
    assert all('restart' not in call.args for call in calls.call_args_list)
    for name in (OLD, HOST):
        assert any(call.args[:2] == ('openssl', 'verify') and name in call.args for call in calls.call_args_list)

    agent.OCSERV.write_text(previous)
    staged = previous.replace('/old.pem', f'/etc/letsencrypt/live/{HOST}/fullchain.pem')
    staged = staged.replace('/old.key', f'/etc/letsencrypt/live/{HOST}/privkey.pem')
    issue = Mock(side_effect=lambda *a, **k: agent.OCSERV.write_text(previous if k.get('rollback') else staged))
    monkeypatch.setattr(agent, 'certificate', issue)
    monkeypatch.setattr(agent, 'fetch', Mock(return_value={'pending': True, 'id': 'a' * 24,
                                                          'host': HOST, 'current': OLD}))
    agent.add_domain(HOST)
    pending = agent.read_json(agent.CONFIG, {})
    assert pending['host'] == OLD and pending['next_host'] == HOST
    assert pending['previous_pair'] == ['/old.pem', '/old.key']
    agent.rollback_domain(pending)
    assert issue.call_args.args[0]['host'] == OLD
    assert issue.call_args.args[1] == ['/old.pem', '/old.key']
    assert issue.call_args.kwargs == {'rollback': True}
    assert agent.OCSERV.read_text() == previous and agent.read_json(agent.CONFIG, {}) == config
    for invalid in ('*.new.host', 'http://example.test', '-invalid.test', '127.0.0.1', OLD):
        with pytest.raises(ValueError, match='staged'):
            agent.add_domain(invalid)
