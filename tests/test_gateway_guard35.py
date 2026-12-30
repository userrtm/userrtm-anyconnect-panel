"""Protect tunnel administration from stale forms, ambiguous selection and duplicate entry servers."""

import pytest

from admin_fixture import bind_admin_session
from test_restore_integration import load_module
from test_tunnel_policy import MAIN, ONE, TWO, call, customer, hub, installed


BASE = 'https://panel.example.test'
NEW = 'new.example.test'
HEADERS = {'X-CSRF-Token': 'test-token'}


@pytest.fixture
def admin(hub, monkeypatch):
    monkeypatch.setenv('PANEL_SECRET_KEY', 'admin-test')
    monkeypatch.setenv('PANEL_DB', str(hub.PANEL_DATABASE))
    web = load_module('gateway_guard_web', 'app.py')
    web.helper = hub.locked_action
    client = web.app.test_client()
    assert client.get('/api/tunnel', base_url=BASE).status_code == 401
    with client.session_transaction(base_url=BASE) as session:
        bind_admin_session(web, session, 'test', 'test-token')
    return client


def post(client, operation, **payload):
    return client.post('/api/tunnel/' + operation, base_url=BASE, json=payload, headers=HEADERS)


@pytest.mark.parametrize('operation', ['key', 'remove', 'domain', 'route'])
def test_tunnel_write_and_key_never_choose_first_gateway(hub, admin, operation):
    initial = hub.TUNNEL.read_bytes()
    with pytest.raises(ValueError, match='tunnel_invalid'):
        call(hub, 'tunnel_' + operation, force=True)
    for payload in ({}, {'gateway': ''}, {'gateway': None}, {'gateway': [ONE]},
                    {'gateway': ONE, 'registration': None}):
        response = post(admin, operation, force=True, **payload)
        assert response.status_code == 400 and response.json['code'] == 'tunnel_invalid'
    assert hub.TUNNEL.read_bytes() == initial


def test_reenrollment_rejects_all_stale_actions_without_exposing_key(hub, admin):
    def enroll():
        return post(admin, 'enroll', domain=NEW, automatic=True, public_ip='9.9.9.9').json['key']

    def status():
        return admin.get('/api/tunnel', base_url=BASE, query_string={'gateway': NEW})

    old_key = enroll()
    response = status()
    assert 'no-store' in response.headers['Cache-Control']
    gateway = hub.load_tunnels()['gateways'][NEW]
    assert all(value not in response.text for value in (old_key, gateway['key_hash'], gateway['key']))
    registration = response.json['registration']
    assert admin.post('/api/tunnel/remove', base_url=BASE, json={'gateway': NEW, 'force': True}).json['code'] == 'invalid_csrf'
    assert post(admin, 'remove', gateway=NEW, registration=registration, force=True).status_code == 200
    new_key = enroll()
    assert new_key != old_key
    current = status().json['registration']
    assert current != registration
    initial = hub.TUNNEL.read_bytes()
    for operation in ['key', 'remove', 'route', 'domain']:
        result = post(admin, operation, gateway=NEW, registration=registration, force=True)
        assert result.status_code == 409 and result.json['code'] == 'tunnel_changed'
        assert new_key not in result.text
    assert hub.TUNNEL.read_bytes() == initial
    assert post(admin, 'key', gateway=NEW, registration=current).json == {'key': new_key}


def test_heartbeat_keeps_registration_but_domain_change_invalidates_old_confirmation(hub, admin):
    original = call(hub, 'tunnel_status', gateway=ONE)
    registration = original['registration']
    key = call(hub, 'tunnel_key', gateway=ONE)['key']
    call(hub, 'tunnel_sync', key=key, wireguard_key='A' * 43 + '=', forwarding_ready=True, checks={'wg_rx': 42})
    assert call(hub, 'tunnel_status', gateway=ONE)['registration'] == registration
    assert post(admin, 'key', gateway=TWO, registration=registration).json['code'] == 'tunnel_changed'
    changed = post(admin, 'domain', domain=NEW, gateway=ONE, registration=registration, expected=original['desired']['id'])
    assert changed.json['status']['registration'] != registration
    assert post(admin, 'remove', gateway=ONE, registration=registration, force=True).json['code'] == 'tunnel_changed'
    assert call(hub, 'tunnel_status', gateway=ONE)['applied'] == original['applied']


def test_invalid_or_duplicate_ips_and_domains_do_not_write(hub, admin):
    initial = hub.TUNNEL.read_bytes()
    for ip in (None, '', 'not-an-ip', True, 134744072, '10.0.0.1', '224.0.0.1', '::1'):
        response = post(admin, 'enroll', domain=NEW, automatic=True, public_ip=ip)
        assert response.status_code == 400 and response.json['code'] == 'tunnel_ip_invalid'
    for name in ('one', 'https://one.example.test', '127.0.0.1', 42):
        response = post(admin, 'enroll', domain=name, automatic=True, public_ip='9.9.9.9')
        assert response.status_code == 400 and response.json['code'] == 'tunnel_domain_invalid'
    for name in (MAIN, ONE.upper(), TWO):
        response = post(admin, 'enroll', domain=name, automatic=True, public_ip='9.9.9.9')
        assert response.status_code == 409 and response.json['code'] == 'tunnel_domain_used'
    response = post(admin, 'enroll', domain=NEW, automatic=True, public_ip=' 8.8.8.8 ')
    assert response.status_code == 409 and response.json['code'] == 'tunnel_ip_used'
    assert post(admin, 'enroll', domain=NEW, automatic='true').json['code'] == 'tunnel_invalid'
    assert hub.TUNNEL.read_bytes() == initial
