"""Use real isolated account files and Flask, with no external service manager."""
from unittest.mock import Mock

from admin_fixture import bind_admin_session
from test_restore_integration import load_module
from test_tunnel_policy import customer, hub, installed


def test_customer_open_skips_system_probes_without_caching_accounts(hub, monkeypatch):
    h = hub
    monkeypatch.setenv('PANEL_SECRET_KEY', 'offline')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    web = load_module('panel_open_web', 'app.py')
    web.helper = h.locked_action
    client = web.app.test_client()
    base = 'https://panel.example.test'
    headers = {'X-Panel-View': 'customers'}
    for path in ('/api/state', '/api/state/service'):
        assert client.get(path, headers=headers, base_url=base).status_code == 401
    with client.session_transaction(base_url=base) as session:
        bind_admin_session(web, session, 'offline')
    # A slow or broken service manager must not delay the first account list.
    h.run = Mock(side_effect=AssertionError('unexpected host command'))
    h.service_status = Mock(return_value={'active': 'active', 'since': 'just now'})
    h.service_logs = Mock(return_value={'logs': 'connected'})
    h.ufw_udp_status = Mock(side_effect=AssertionError('unexpected firewall check'))
    first = client.get('/api/state', headers=headers, base_url=base)
    assert first.status_code == 200 and 'no-store' in first.cache_control
    assert first.json['service_deferred'] and 'service' not in first.json and 'logs' not in first.json
    assert first.json['users'][0]['username'] == 'alice'
    assert 'dns_routing' in first.json['settings'] and 'telegram_backup' in first.json['settings']
    assert 'speed' not in first.json['settings']
    meta = h.load_meta()
    meta['users']['alice']['max_same_clients'] = 3
    h.save_meta(meta)
    assert client.get('/api/state', headers=headers, base_url=base).json['users'][0]['max_same_clients'] == 3
    h.service_status.assert_not_called()
    h.service_logs.assert_not_called()
    summary = client.get('/api/state/service', base_url=base)
    assert 'no-store' in summary.cache_control and 'private' in summary.cache_control
    assert summary.json == {'service': {'active': 'active', 'since': 'just now'}, 'logs': 'connected'}
    h.run.assert_not_called()
    h.ufw_udp_status.assert_not_called()
    # Old clients and subsequent full refreshes still receive the complete state.
    h.maintenance_state = lambda: {'speed': {'udp_active': True}}
    full = client.get('/api/state', base_url=base).json
    assert full['settings']['speed']['udp_active'] and full['service'] == summary.json['service']
    assert 'service_deferred' not in full
    h.service_logs.side_effect = RuntimeError('sensitive backend details')
    failed = client.get('/api/state/service', base_url=base)
    assert failed.status_code == 503 and 'sensitive' not in failed.text
