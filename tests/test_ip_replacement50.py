"""Move a managed ingress without editing customer files or contacting a VPS."""
import base64
import fcntl
import json
import time
from unittest.mock import Mock

import pytest

from test_gateway_guard35 import BASE, NEW, admin, post
from test_restore_integration import load_module
from test_tunnel_policy import (IP, ONE, TWO, assert_only, assign, call, card, connect,
                                customer, hub, installed, policy, publish)


OLD_IP, NEW_IP = '8.8.8.8', '9.9.9.9'
OLD_WG, OTHER_WG, NEW_WG, RETRY_WG = (base64.b64encode(letter * 32).decode()
                                       for letter in (b'a', b'b', b'd', b'e'))


@pytest.fixture
def managed(hub):
    registry = hub.load_tunnels()
    registry['gateways'][ONE]['hub_key'] = OLD_WG
    registry['gateways'][TWO]['hub_key'] = OTHER_WG
    hub.save_tunnels(registry)
    assign(hub, ONE, 'alice', default=ONE)
    call(hub, 'add_user', username='bob', password='fixture')
    hub.gateway_ip_matches = Mock(return_value=True)
    return hub


def status(h, gateway=ONE):
    return call(h, 'tunnel_status', gateway=gateway)


def replace(h, client, mode, ip=NEW_IP, gateway=ONE):
    return post(client, 'replace', gateway=gateway, registration=status(h, gateway)['registration'],
                mode=mode, **({'public_ip': ip} if mode != 'cancel' else {}))


def sync(client, token, wireguard_key, **report):
    return client.post('/api/tunnel/sync', base_url=BASE, headers={'Authorization': 'Bearer ' + token},
                       json={'wireguard_key': wireguard_key, **report})


def test_same_vps_keeps_key_customers_and_previously_renamed_domain(managed, admin):
    h = managed
    before = status(h)
    call(h, 'tunnel_domain', gateway=ONE, domain=NEW, expected=before['desired']['id'])
    publish(h, ONE)
    before = status(h)
    original = call(h, 'tunnel_key', gateway=ONE)['key']
    files = h.META.read_bytes(), h.PASSWD.read_bytes()
    assert before['public_ip'] == OLD_IP
    response = replace(h, admin, 'ip')
    assert response.status_code == 200 and 'key' not in response.json
    h.gateway_ip_matches.assert_called_with(NEW, NEW_IP)
    current = response.json['status']
    assert current['registration'] != before['registration']
    assert current['public_ip'] == NEW_IP and current['applied']['domain'] == NEW
    assert post(admin, 'replace', gateway=ONE, registration=before['registration'],
                mode='vps', public_ip=OLD_IP).json['code'] == 'tunnel_changed'
    assert sync(admin, original, OLD_WG, forwarding_ready=True).json['hub']['address'] == IP[ONE]
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == files
    assert policy(h)['default'] == ONE and card(h, ONE)['count'] == 2
    assert_only(h, 'alice', NEW)
    assert connect(h, 'alice', ONE, vhost=NEW) and not connect(h, 'alice', TWO)


def test_replacement_dns_requires_only_the_expected_ipv4(hub, monkeypatch):
    resolve = Mock()
    monkeypatch.setattr(hub.socket, 'getaddrinfo', resolve)
    for addresses in ([], [OLD_IP], [NEW_IP, OLD_IP], [NEW_IP, '2001:db8::1'], [NEW_IP, NEW_IP]):
        resolve.return_value = [(None, None, None, '', (value, 80)) for value in addresses]
        assert hub.gateway_ip_matches(ONE, NEW_IP) == (set(addresses) == {NEW_IP})
    resolve.side_effect = hub.socket.gaierror()
    assert not hub.gateway_ip_matches(ONE, NEW_IP)


@pytest.mark.parametrize('address', [NEW_IP, OLD_IP])
def test_vps_switches_only_on_new_agent_sync_and_preserves_assignments(managed, admin, address):
    h = managed
    old = call(h, 'tunnel_key', gateway=ONE)['key']
    original = status(h)
    files = h.META.read_bytes(), h.PASSWD.read_bytes()
    other = h.load_tunnels()['gateways'][TWO]
    h.run = Mock(side_effect=AssertionError('Replacement must not issue service or disconnect commands'))
    response = replace(h, admin, 'vps', ip=address)
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    staged = response.json['status']
    key = response.json['key']
    assert key != old and key not in h.TUNNEL.read_text()
    assert staged['registration'] != original['registration']
    assert staged['public_ip'] == OLD_IP and staged['replacement_ip'] == address
    assert post(admin, 'key', gateway=ONE, registration=staged['registration']).json == {'key': key}
    view = admin.get('/api/tunnel', base_url=BASE, query_string={'gateway': ONE})
    assert all(secret not in view.text for secret in (old, key))
    assert sync(admin, old, OLD_WG, forwarding_ready=True, checks={'tcp_rx': 345}).status_code == 200
    assert status(h)['registration'] == staged['registration']
    assert connect(h, 'alice', ONE)
    assert_only(h, 'bob', ONE)
    pending = h.TUNNEL.read_bytes()
    assert post(admin, 'domain', gateway=ONE, domain=NEW, expected=staged['desired']['id'],
                registration=staged['registration']).json['code'] == 'tunnel_changed'
    assert replace(h, admin, 'vps').json['code'] == 'tunnel_changed'
    for bad in (None, 'malformed', 'A' * 43 + '=', OLD_WG, OTHER_WG):
        assert sync(admin, key, bad).status_code >= 400
        assert h.TUNNEL.read_bytes() == pending

    # A fresh gateway obtains its WireGuard address before it can report readiness.
    first = sync(admin, key, NEW_WG)
    assert first.status_code == 200 and first.json['hub']['address'] == IP[ONE]
    current = status(h)
    assert current['registration'] != staged['registration']
    assert current['desired']['id'] != original['desired']['id']
    assert not current.get('replacement_ip') and current['public_ip'] == address
    assert current['phase'] != 'complete' and not current['progress'].get('gateway_applied_at')
    assert call(h, 'tunnel_traffic_sample', gateway=ONE)['sample_at'] is None
    assert sync(admin, old, OLD_WG, forwarding_ready=True).status_code == 401
    assert post(admin, 'replace', gateway=ONE, registration=staged['registration'],
                mode='cancel').json['code'] == 'tunnel_changed'
    assert sync(admin, key, NEW_WG, forwarding_ready=True).status_code == 200
    worker = load_module('replacement_hub', 'scripts/tunnel-hub.py')
    assert worker.peers(h.load_tunnels()) == {NEW_WG: IP[ONE], OTHER_WG: IP[TWO]}
    worker.update_results(vars(h), {ONE: (original['desired'], None)})
    assert not card(h, ONE)['ready']
    worker.update_results(vars(h), {ONE: (current['desired'], None)})
    assert card(h, ONE)['ready'] and card(h, ONE)['count'] == 2
    assert policy(h)['default'] == ONE
    assert h.load_tunnels()['gateways'][TWO] == other
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == files
    h.run.assert_not_called()
    for name in ('alice', 'bob'):
        assert_only(h, name, ONE)
        assert connect(h, name, ONE) and not connect(h, name, TWO)


def test_fresh_enrollment_can_retry_if_first_vps_never_forwarded(managed, admin):
    h = managed
    first = replace(h, admin, 'vps').json['key']
    assert sync(admin, first, NEW_WG).status_code == 200
    prior = status(h)
    second = replace(h, admin, 'vps').json['key']
    assert first != second
    assert sync(admin, second, RETRY_WG, forwarding_ready=True, checks={'tcp_rx': 345}).status_code == 200
    assert sync(admin, first, NEW_WG).status_code == 401
    current = status(h)
    assert not current['progress'].get('gateway_applied_at')
    assert call(h, 'tunnel_traffic_sample', gateway=ONE)['sample_at'] is None
    assert current['desired']['id'] != prior['desired']['id']
    assert current['desired']['domain'] == current['applied']['domain'] == ONE
    assert card(h, ONE)['count'] == 2 and policy(h)['default'] == ONE
    assert_only(h, 'alice', ONE)


def test_staged_private_gateway_stays_out_of_shared_profiles(managed, admin):
    h = managed
    assert replace(h, admin, 'vps').status_code == 200
    h.NETWORK.write_text(json.dumps({'primary_host': OLD_IP, 'backup_host': NEW_IP}))
    assert [entry['host'] for entry in call(h, 'profile')['endpoints']] == [TWO]
    assert_only(h, 'alice', ONE)


def test_dns_runs_outside_customer_lock_and_stale_result_cannot_overwrite_change(managed, admin):
    h = managed

    def stale_lookup(domain, ip):
        # A concurrent administrator edits the same gateway during DNS propagation.
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            registry = h.load_tunnels()
            state = registry['gateways'][ONE]
            state['desired']['id'] = state['applied']['id'] = 'f' * 24
            h.save_tunnels(registry)
        return True

    h.gateway_ip_matches.side_effect = stale_lookup
    assert replace(h, admin, 'vps').json['code'] == 'tunnel_changed'
    assert status(h)['desired']['id'] == 'f' * 24
    assert not status(h).get('replacement_ip')


@pytest.mark.parametrize('expire', [False, True])
def test_cancellation_and_expiry_revoke_only_pending_key(managed, admin, monkeypatch, expire):
    h = managed
    old = call(h, 'tunnel_key', gateway=ONE)['key']
    key = replace(h, admin, 'vps').json['key']
    for response in (replace(h, admin, 'ip', gateway=TWO),
                     post(admin, 'enroll', domain=NEW, automatic=True, public_ip=NEW_IP)):
        assert response.json['code'] == 'tunnel_ip_used'
    if expire:
        later = time.time() + 3601
        monkeypatch.setattr(h.time, 'time', lambda: later)
    else:
        assert replace(h, admin, 'cancel').status_code == 200
    assert not status(h).get('replacement_ip')
    assert status(h)['public_ip'] == OLD_IP
    assert sync(admin, key, NEW_WG).status_code == 401
    assert sync(admin, old, OLD_WG, forwarding_ready=True).status_code == 200
    assert call(h, 'tunnel_key', gateway=ONE)['key'] == old
    assert replace(h, admin, 'ip', gateway=TWO).status_code == 200


def test_replacement_rejects_stale_or_invalid_requests_without_writes(managed, admin):
    h = managed
    before = h.TUNNEL.read_bytes()
    body = dict(gateway=ONE, mode='vps', public_ip=NEW_IP)
    assert admin.post('/api/tunnel/replace', base_url=BASE, json=body).json['code'] == 'invalid_csrf'
    assert post(admin, 'replace', **body).status_code == 400
    assert post(admin, 'replace', **body, registration=status(h, TWO)['registration']).status_code == 409
    assert replace(h, admin, 'other').status_code == 400
    for mode in ('ip', 'vps'):
        for invalid in ('10.0.0.1', '::1', 'bad', 1234, None):
            assert replace(h, admin, mode, invalid).json['code'] == 'tunnel_ip_invalid'
        assert replace(h, admin, mode, '1.1.1.1').json['code'] == 'tunnel_ip_used'
    assert replace(h, admin, 'ip', OLD_IP).json['code'] == 'tunnel_ip_same'
    h.gateway_ip_matches.return_value = False
    for mode in ('ip', 'vps'):
        assert replace(h, admin, mode).json['code'] == 'tunnel_ip_dns'
    assert h.TUNNEL.read_bytes() == before


def test_legacy_or_pending_domain_cannot_be_replaced(managed, admin):
    h = managed
    call(h, 'tunnel_enroll', domain='manual.example.test')
    call(h, 'tunnel_domain', gateway=ONE, domain=NEW, expected=status(h)['desired']['id'])
    before = h.TUNNEL.read_bytes()
    for gateway in (ONE, 'manual.example.test'):
        assert replace(h, admin, 'vps', gateway=gateway).status_code in (400, 409)
    assert h.TUNNEL.read_bytes() == before
