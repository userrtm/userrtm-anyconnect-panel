"""Private-pilot address eligibility. Isolated files, real customer links and local SQLite only."""
import json
import os
import re
import sqlite3
import time

import pytest
from werkzeug.serving import make_ssl_devcert

from test_tunnel_policy import ONE, TWO, IP, MAIN, call, hub, customer, installed, assign, publish
from test_multi_tunnel51 import enroll_third, THREE
from test_node_access74 import enroll
from test_tunnel_policy import move, ref
from test_device_pinned13 import EXPORT, inventory
from test_personal59 import personal
from test_server_access86 import with_inventory
from test_server_access90 import commit_access
from test_restore_integration import load_module
import base64
import html
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

PILOT = 'Userrtm'


def grant(h, **access):
    meta = h.load_meta()
    row = meta['users'][PILOT]
    for key in ('tunnel', 'tunnels', 'tunnel_all', 'nodes', 'node_all'):
        row.pop(key, None)
    row.update(access)
    h.save_meta(meta)


def update_gate(h, key=ONE, **fields):
    registry = h.load_tunnels()
    registry['gateways'][key].update(fields)
    h.save_tunnels(registry)


def sample(h, host=ONE, **changes):
    now = int(time.time())
    values = dict(at=now, domain=host, ms=50, attempts=1, expires=now+8000, error=None, local=None)
    values.update(changes)
    with sqlite3.connect(h.HEALTH_DB) as db:
        db.execute('INSERT INTO samples VALUES(:at,:domain,:ms,:attempts,:expires,:error,:local)', values)


def healthy(h, key):
    now = int(time.time())
    update_gate(h, key, last_seen=now, diagnostic_at=now,
                diagnostic_checks={'wg_handshake': True, 'wg_handshake_at': now, 'forwarding': True})
    sample(h, key)


def fetch(h, *, check=False, name=PILOT):
    row = h.load_meta()['users'][name]
    return call(h, 'customer_setup', token=row['setup_token'], check_only=check,
                skip_web_login=True, include_usage=False)


@pytest.fixture
def pilot(hub, monkeypatch):
    h = hub
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    h.NETWORK.write_text(json.dumps({'primary_host': MAIN, 'subscription_base_url': 'https://panel.example.test'}))
    call(h, 'add_user', username=PILOT, password='synthetic-test-only')
    h.PASSWD.write_text(h.PASSWD.read_text().replace('Userrtm:*:HASH', 'Userrtm:*:$6$synthetic$testingPassword'))
    assign(h, ONE, PILOT)
    assign(h, TWO, 'alice')
    h._real_checks=h.local_device_enabled,h.certificate_local_trust_ready
    h.local_device_enabled = lambda: True
    h.certificate_local_trust_ready = lambda records: True
    h.certificate_node_trust_ready = lambda node, records, key, cache: True
    record = h.load_meta()['users'][PILOT]
    entry = h.users_list()[PILOT]
    h.device_window(PILOT, record, entry, set_until=0, pilot=True)
    h.device_store().issue(PILOT, h.device_generation(record, entry), 'Phone', 'test-import-code-for-lab-only', 2)
    with h.health_database():
        pass
    for key in (ONE, TWO):
        healthy(h, key)
    return h


def test_single_assigned_gateway_and_check_only_do_not_write(pilot):
    h = pilot
    protected = [h.PASSWD, h.CONFIG, h.META, h.TUNNEL, h.device_store().path]
    before = [f.read_bytes() for f in protected]
    details = fetch(h)
    check = fetch(h, check=True)
    assert details['certificate_nodes'] == check['certificate_nodes'] == [ONE]
    assert re.fullmatch('[a-f0-9]{64}', check['certificate_generation'])
    assert details['certificate_generation'] == check['certificate_generation']
    assert {'password', 'web_login_code', 'username', 'profile_token'}.isdisjoint(check)
    assert all(f.read_bytes() == old for f, old in zip(protected, before))
    assert MAIN not in json.dumps(check) and TWO not in json.dumps(check)
    assert 'certificate_nodes' not in fetch(h, name='alice')
    assert 'certificate_generation' not in fetch(h, name='alice', check=True)


def test_multiple_and_future_grants_do_not_leak_into_each_other(pilot, monkeypatch):
    h = pilot
    grant(h, tunnel=TWO, tunnels=[TWO, ONE])
    assert fetch(h)['certificate_nodes'] == [TWO, ONE]
    assert MAIN not in fetch(h)['certificate_nodes']
    enroll_third(h, monkeypatch, publish_now=False)
    assert THREE not in fetch(h)['certificate_nodes']
    grant(h, tunnel='*', tunnel_all=True)
    assert THREE not in fetch(h)['certificate_nodes']
    publish(h, THREE)
    assert THREE not in fetch(h)['certificate_nodes']
    healthy(h, THREE)
    assert set(fetch(h)['certificate_nodes']) == {ONE, TWO, THREE}
    grant(h, tunnel=ONE)
    assert fetch(h)['certificate_nodes'] == [ONE]


@pytest.mark.parametrize('bad', [
    {'diagnostic_checks': {'wg_handshake': False}}, {'diagnostic_at': 1},
    {'diagnostic_checks': {'wg_handshake': True, 'forwarding': False}},
    {'last_seen': 1}, {'error':'public_tls'}, {'error':'public_timeout', 'probe_retry':True},
    {'converting':True}, {'progress':{}}, {'path_down':True},
    {'desired': {'target':'local', 'domain': 'pending.test', 'id':'fake'}},
])
def test_bad_entry_keeps_secondary_ready(pilot, bad):
    grant(pilot, tunnel=ONE, tunnels=[ONE,TWO])
    update_gate(pilot, **bad)
    assert fetch(pilot, check=True)['certificate_nodes'] == [TWO]


@pytest.mark.parametrize('bad', [{'error':'public_tls'}, {'expires':1}, {'expires':None}, {'at':1},
                                 {'at':int(time.time())+600}, {'error':'public_banned'}])
def test_unverified_tls_rejected(pilot, bad):
    with sqlite3.connect(pilot.HEALTH_DB) as db:
        db.execute('DELETE FROM samples')
    sample(pilot, **bad)
    assert not fetch(pilot)['certificate_nodes']


def test_local_and_tunnel_prerequisites(pilot):
    h = pilot
    h.local_device_enabled = lambda: False
    assert not fetch(h)['certificate_nodes']
    h.local_device_enabled = lambda: True
    h.certificate_local_trust_ready = lambda records: False
    assert not fetch(h)['certificate_nodes']
    h.certificate_local_trust_ready = lambda records: True
    h.tunnel_hook_ready = lambda: False
    assert not fetch(h)['certificate_nodes']
    h.tunnel_hook_ready = lambda: True
    h.HEALTH_DB.unlink()
    assert not fetch(h)['certificate_nodes']


def test_direct_main_host_must_be_explicit_and_dns_matched(pilot, tmp_path):
    h = pilot
    grant(h, nodes=['local'])
    assert fetch(h)['certificate_nodes'] == []
    old = h.CONFIG.read_text()
    for i, host in enumerate(('foreign.example.test', MAIN)):
        cert, _ = make_ssl_devcert(str(tmp_path / ('endpoint'+str(i))), host=host)
        h.CONFIG.write_text(old + 'server-cert = ' + cert + '\n')
        assert fetch(h)['certificate_nodes'] == ([MAIN] if host == MAIN else [])
    grant(h, tunnel=ONE)
    assert fetch(h)['certificate_nodes'] == [ONE]


def test_gate_rotation_and_rename_change_digest_not_heartbeat(pilot):
    h = pilot
    before = fetch(h)
    update_gate(h, last_seen=int(time.time())-1)
    assert fetch(h, check=True)['certificate_generation'] == before['certificate_generation']
    update_gate(h, key_hash='2'*64, hub_key='Z'*43+'=')
    updated = fetch(h)
    assert updated['certificate_nodes'] == [ONE]
    assert updated['certificate_generation'] != before['certificate_generation']
    new = 'current.example.test'
    previous = h.load_tunnels()['gateways'][ONE]
    current = dict(previous['applied'], domain=new, id='e'*24)
    update_gate(h, applied=current, desired=current)
    sample(h, new)
    latest = fetch(h)
    assert latest['certificate_nodes'] == [new] and ONE not in json.dumps(latest['endpoints'])
    assert latest['certificate_generation'] != updated['certificate_generation']


def test_mixed_account_tunnel_failure_does_not_break_node_and_peer_is_bound(pilot, monkeypatch):
    h = pilot
    n = enroll(h, 'east', private=True, port=9443, report=True)
    grant(h, nodes=[n['id']], tunnel=ONE)
    now = int(time.time()) + 2
    monkeypatch.setattr(h.time, 'time', lambda: now)
    payload = dict(key=n['key'], checks={'admission': True, 'device_gateway': 'ready'},
                   certificate_expires=now+3600, vpn_ready=True)
    sync = call(h, 'sync_node', **payload)
    call(h, 'sync_node', revision=sync['revision'], **payload)
    result = fetch(h)
    expected = 'east.example.test:9443'
    assert set(result['certificate_nodes']) == {expected, ONE}
    before = result['certificate_generation']
    registry = h.load_nodes()
    gateway = registry['nodes'][n['id']]
    gateway['token_digest'] = '8'*64
    h.save_nodes(registry)
    after = fetch(h, check=True)
    assert set(after['certificate_nodes']) == {expected, ONE}
    assert after['certificate_generation'] != before
    assert gateway['token_digest'] not in json.dumps(after) and n['key'] not in json.dumps(after)
    h.certificate_node_trust_ready = lambda *args: False
    assert fetch(h)['certificate_nodes'] == [ONE]
    h.certificate_node_trust_ready = lambda *args: True
    h.HEALTH_DB.unlink()
    assert fetch(h)['certificate_nodes'] == [expected]


def test_general_access_does_not_opt_in(pilot):
    grant(pilot)
    assert 'certificate_nodes' not in fetch(pilot, check=True)
    assert 'certificate_generation' not in fetch(pilot)


def test_same_domain_refresh_waits_for_current_tls(pilot):
    h = pilot
    now = int(time.time())
    with sqlite3.connect(h.HEALTH_DB) as db:
        db.execute('UPDATE samples SET at=? WHERE domain=?', (now-10, ONE))
    update_gate(h, progress={'gateway_applied_at':now,'forwarding_id':'new','requested_at':now})
    assert not fetch(h, check=True)['certificate_nodes']
    sample(h)
    assert fetch(h)['certificate_nodes'] == [ONE]


# Personal subscription enrollment for existing and future customers.
def policy(h, enabled):
    previous = call(h, 'customer_link_status')
    return call(h, 'customer_link_enable' if enabled else 'customer_link_disable',
                revision=previous['revision'])


def token(h, name):
    return h.load_meta()['users'][name]['setup_token']


def issue_by_link(h, name='alice', **overrides):
    request = dict(username=name, token=token(h, name), label='Test phone',
                   export_password='synthetic-code-for-lab', direct=True)
    return call(h, 'device_issue', **dict(request, **overrides))


def check(h, uid, account='alice', **overrides):
    request = dict(token=token(h, account), device_id=uid)
    return call(h, 'device_check', **dict(request, **overrides))['active']


@pytest.fixture
def shared(pilot, monkeypatch):
    monkeypatch.setattr(pilot, 'refresh_local_devices', lambda: None)
    assert policy(pilot, True)['enabled'] is True
    return pilot


def test_existing_future_and_pilot_are_independent(shared):
    h = shared
    assert fetch(h)['certificate_nodes'] == [ONE]
    original = inventory(h)
    pilot_id, = original
    assert check(h, pilot_id, PILOT)
    assert fetch(h, name='alice')['certificate_nodes'] == []
    assign(h, TWO, 'alice', default=TWO)
    call(h, 'add_user', username='new_customer', password='synthetic-password', max_same_clients=1)
    files = [h.META, h.PASSWD, h.TUNNEL, h.CONFIG, *(h.USER_CONFIG_DIR.iterdir())]
    protected = {p: p.read_bytes() for p in files}
    for name in ('alice', 'new_customer'):
        account = ref(h, name)
        assert call(h, 'customer_profile', token=account['expected_profile'])['device_login']
        for head in (False, True):
            page = fetch(h, name=name, check=head)
            assert page['device_subscription'] and page['device_direct'] and page['device_enrollment']
            assert page['certificate_nodes'] == [] and not page.get('password')
            if head:
                assert {'profile_token', 'username', 'web_login_code', 'password'}.isdisjoint(page)
        result = issue_by_link(h, name)
        assert check(h, result['id'], name) and not check(h, pilot_id, name)
        assert not check(h, result['id'], PILOT)
        for head in (False, True):
            page = fetch(h, name=name, check=head)
            assert page['certificate_nodes'] == [TWO] and ONE not in json.dumps(page)
        summary = call(h, 'device_list', **account)
        assert summary['subscription'] and summary['self_service'] and summary['direct']
        assert 'pilot_control' not in summary and 'idle_nodes' not in summary
    first = inventory(h)
    another = issue_by_link(h, 'new_customer')
    summary = call(h, 'device_list', **ref(h, 'new_customer'))
    assert summary['limit'] == 1 and len(summary['devices']) == 2
    assert not check(h, another['id'], 'alice')
    assert original.items() <= first.items() < inventory(h).items()
    assert len(inventory(h)) == len(original) + 3
    assert not policy(h, False)['enabled']
    with pytest.raises(ValueError):
        issue_by_link(h)
    assert 'device_subscription' not in fetch(h, name='alice')
    assert fetch(h)['device_direct'] and fetch(h)['certificate_nodes'] == [ONE]
    assert h.device_admitted('new_customer', h.load_meta()['users']['new_customer'],
                             'ac98-' + another['id'])
    assert {p: p.read_bytes() for p in files} == protected


def test_temporary_grant_and_other_clients_keep_their_own_behavior(personal, monkeypatch):
    h, _, private = personal
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    monkeypatch.setattr(h, 'refresh_local_devices', lambda: None)
    def other():
        return call(h, 'customer_setup', token=private, skip_web_login=True, other_client=True)

    before = other()
    assert before['password'] == 'fixture'
    policy(h, True)
    assert not fetch(h, name='sam')['password'] and other() == before
    issue_by_link(h, 'sam')
    assert other() == before
    policy(h, False)
    grant = ref(h, 'sam')
    call(h, 'device_allow', **grant)
    path = h.META.parent / 'device-login' / 'enroll-sam'
    marker = path.read_bytes()
    assert other()['password'] is None
    policy(h, True)
    assert not other()['password'] and not other().get('device_direct')
    for op in ('device_allow', 'device_cancel'):
        with pytest.raises(ValueError):
            call(h, op, **grant)
    issue_by_link(h, 'sam')
    assert path.read_bytes() == marker
    policy(h, False)
    assert fetch(h, name='sam')['device_enrollment']
    assert not fetch(h, name='sam').get('device_direct')


@pytest.mark.parametrize('fault', [
    'expired', 'disabled', 'locked', 'moved', 'retired', 'setup-duplicate',
    'profile-duplicate', 'profile-as-setup', 'setup-as-profile', 'not-ready',
])
def test_revalidate_owner_and_readiness_under_lock(shared, fault, monkeypatch):
    h = shared
    uid = issue_by_link(h)['id']
    before = inventory(h)
    meta = h.load_meta()
    row, different = meta['users']['alice'], meta['users'][PILOT]
    old = row['setup_token']
    if fault == 'expired':
        row['expires_at'] = int(time.time()) - 1
    elif fault == 'disabled':
        row['status'] = 'disabled'
    elif fault == 'locked':
        h.PASSWD.write_text(h.PASSWD.read_text().replace('alice:*:', 'alice:*:!'))
    elif fault == 'moved':
        monkeypatch.setattr(h, 'move_id', lambda record: 'pending')
    elif fault == 'retired':
        row['setup_token'] = 'Z' * 43
    elif fault == 'setup-duplicate':
        different['setup_token'] = old
    elif fault == 'profile-duplicate':
        different['profile_token'] = row['profile_token']
    elif fault == 'profile-as-setup':
        different['profile_token'] = old
    elif fault == 'setup-as-profile':
        different['setup_token'] = row['profile_token']
    else:
        monkeypatch.setattr(h, 'local_device_enabled', lambda: False)
    h.save_meta(meta)
    with pytest.raises(ValueError):
        issue_by_link(h, token=old)
    with pytest.raises(ValueError):
        check(h, uid, token=old)
    assert inventory(h) == before


def test_cross_account_payloads_and_revoked_phones_are_rejected(shared):
    h = shared
    first, second = issue_by_link(h)['id'], issue_by_link(h)['id']
    before = inventory(h)
    for payload in ({'token': token(h, PILOT)}, {'token': ref(h, 'alice')['expected_profile']},
                    {'password': 'fixture'}, {'subscription': True}, {'direct': 1}, {'direct': False}):
        with pytest.raises(ValueError):
            issue_by_link(h, **payload)
    for payload in ({'username': PILOT}, {'username': 'alice'}, {'name': 'alice'}, {'username': None}):
        with pytest.raises(ValueError):
            check(h, first, **payload)
    assert inventory(h) == before
    call(h, 'device_revoke', device_id=first, **ref(h, 'alice'))
    assert not check(h, first) and check(h, second)
    assert inventory(h) == {uid: record for uid, record in before.items() if uid != first}
    h.PASSWD.write_text(h.PASSWD.read_text().replace('alice:*:', 'alice:*:changed'))
    assert not check(h, second)
    assert fetch(h, name='alice')['certificate_nodes'] == []


def test_shared_profile_only_includes_public_proven_endpoints(shared, tmp_path):
    h = shared
    call(h, 'add_user', username='general', password='synthetic')
    assert h.general_access(h.load_meta()['users']['general'])
    issue_by_link(h, 'general')
    assert not fetch(h, name='general')['certificate_nodes']
    cert, _ = make_ssl_devcert(str(tmp_path / 'endpoint'), host=MAIN)
    h.CONFIG.write_text(h.CONFIG.read_text() + 'server-cert = ' + cert + '\n')
    assert fetch(h, name='general')['certificate_nodes'] == [MAIN]
    move(h, 'alice', ONE)
    assign(h, TWO, managed=False)
    for head in (False, True):
        page = fetch(h, name='general', check=head)
        assert set(page['certificate_nodes']) == {MAIN, TWO}
        assert ONE not in json.dumps(page)


def test_node_requires_assigned_acknowledged_revision_and_current_trust(shared, monkeypatch):
    h = shared
    node = enroll(h, 'east', private=True, port=9443, report=True)
    meta = h.load_meta()
    row = meta['users']['alice']
    row.pop('tunnel')
    row['nodes'] = [node['id']]
    h.save_meta(meta)
    payload = dict(key=node['key'], checks={'admission': True, 'device_gateway': 'ready'},
                   certificate_expires=int(time.time()) + 3600, vpn_ready=True)
    with pytest.raises(ValueError):
        issue_by_link(h)
    sync = call(h, 'sync_node', **payload)
    call(h, 'sync_node', revision=sync['revision'], **payload)
    issued = issue_by_link(h)
    assert not fetch(h, name='alice')['certificate_nodes']
    monkeypatch.setattr(h.time, 'time', lambda: issued['created_at'] + 2)
    call(h, 'sync_node', revision=sync['revision'], **payload)
    assert fetch(h, name='alice')['certificate_nodes'] == ['east.example.test:9443']
    assert fetch(h)['certificate_nodes'] == [ONE]
    h.certificate_node_trust_ready = lambda *args: False
    assert not fetch(h, name='alice', check=True)['certificate_nodes']


# Full Flask → locked helper → local device registry.
BASE = 'https://panel.example.test'


@pytest.fixture
def site(pilot, monkeypatch, tmp_path):
    h = pilot
    monkeypatch.setenv('PANEL_SECRET_KEY', 'local-integration-only')
    monkeypatch.setenv('PANEL_DB', str(tmp_path / 'flask.sqlite3'))
    web = load_module('customer_link_flow', 'app.py')
    web.app.config['TESTING'] = True
    web._pickup_root = lambda: tmp_path
    web.helper = h.locked_action
    # The fixture already simulates trust reports from running VPN services.
    h.refresh_local_devices = lambda: None
    h.device_gateway_command = lambda *a, **k: pytest.fail('unexpected VPN command')
    return h, web


def change_policy(h, enabled):
    old = call(h, 'customer_link_status')
    assert old['enabled'] is not enabled
    action = 'customer_link_enable' if enabled else 'customer_link_disable'
    assert call(h, action, revision=old['revision'])['enabled'] is enabled
    assert call(h, 'customer_link_status')['enabled'] is enabled


def protected(h):
    paths = (h.PASSWD, h.CONFIG, h.META, h.NETWORK, h.NODES, h.TUNNEL,
             h.device_store().path.parent / ('enroll-' + PILOT), *h.USER_CONFIG_DIR.iterdir())
    return {path: path.read_bytes() for path in paths if path.is_file()}


def phone(h, name):
    generation = h.device_generation(h.load_meta()['users'][name], h.users_list()[name])
    return h.device_store().issue(name, generation, 'Previous phone', EXPORT, 10)['id']


def visit(h, client, name, agent='iPhone'):
    path = '/setup/' + h.load_meta()['users'][name]['setup_token']
    page = client.get(path + '?client=cisco', base_url=BASE, headers={'User-Agent': agent})
    assert page.status_code == 200 and 'no-store' in page.cache_control
    assert 'id="phone-wizard"' in page.text and 'id="setup-password"' not in page.text
    assert f'id="device-user" type="hidden" value="{name}"' in page.text
    csrf = re.search(r"'X-CSRF-Token':\s*\"([0-9a-f]{64})\"", page.text)[1]
    return path, {'Origin': BASE, 'X-CSRF-Token': csrf, 'User-Agent': agent}, page


def issue(client, path, headers, name, expected=200):
    response = client.post(path, headers=headers, base_url=BASE,
                           json={'username': name, 'direct': True, 'label': 'New phone'})
    assert response.status_code == expected and 'no-store' in response.cache_control
    if expected != 200:
        assert 'pkcs12' not in response.json and 'receipt' not in response.json
        return
    result = response.json
    raw = base64.b64decode(result['pkcs12'], validate=True)
    key, cert, _ = pkcs12.load_key_and_certificates(raw, result['export_password'].encode())
    assert key and cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == name
    pickup = '/setup/' + result['pickup'] + '?cert13=download'
    assert client.head(pickup, base_url=BASE).status_code == 200
    assert client.get(pickup, base_url=BASE).data == raw
    assert client.get(pickup, base_url=BASE).status_code == 404
    return result


def verify_servers(h, web, client, name, allowed):
    path, _, page = visit(h, client, name)
    creates = [parse_qs(urlsplit(html.unescape(uri)).query)
               for uri in re.findall(r'data-create="([^"]+)"', page.text)]
    assert len(creates) == len(allowed) and {c['host'][0] for c in creates} == allowed
    assert all(c['usecert'] == ['true'] and c['certcommonname'] == [name] for c in creates)
    details = fetch(h, name=name, check=True)
    assert 'password' not in details and 'username' not in details and 'profile_token' not in details
    assert set(details['certificate_nodes']) == allowed
    for host in allowed | {MAIN, ONE}:
        key = web.endpoint_key({'host': host, 'port': 443})
        head = client.head(path + '?client=cisco&verify=' + key, base_url=BASE)
        assert head.status_code == 200 and not head.data
        assert head.headers['X-Selection-Ready'] == ('1' if host in allowed else '0')
    token = h.load_meta()['users'][name]['profile_token']
    xml = client.get('/customer-profile/' + token + '.xml', base_url=BASE)
    assert xml.status_code == 200
    profile = ElementTree.fromstring(xml.data)
    assert {e.text for e in profile.findall('.//{*}HostAddress')} == allowed
    assert [e.text for e in profile.findall('.//{*}CertificatePolicy')] == ['Auto'] * len(allowed)


def test_rollout_is_additive_for_current_and_future_customers(site):
    h, web = site
    assign(h, TWO, 'alice', default=TWO)
    for _ in range(7):
        phone(h, PILOT)
    old = phone(h, 'alice')
    prior, files = inventory(h), protected(h)
    assert len(prior) == 9
    assert not fetch(h, name='alice').get('device_direct')
    change_policy(h, True)
    assert protected(h) == files and inventory(h) == prior
    assert h.device_admitted('alice', h.load_meta()['users']['alice'], 'ac98-' + old)
    # This account did not exist when the operator turned enrollment on.
    call(h, 'add_user', username='new_customer', password='synthetic-password', max_same_clients=1)
    assert h.load_meta()['users']['new_customer']['tunnel'] == TWO
    files = protected(h)
    for name, agent in [('alice', 'iPhone'), ('new_customer', 'Android')]:
        client = web.app.test_client()
        path, headers, page = visit(h, client, name, agent)
        if name == 'new_customer':
            assert 'id="phone-wizard" open' in page.text
        assert inventory(h) == prior
        result = issue(client, path, headers, name)
        uid = result['receipt'].split('.')[0]
        after = inventory(h)
        assert set(after) - set(prior) == {uid} and prior.items() <= after.items()
        verify_servers(h, web, client, name, {TWO})
        body = dict(action='restore', pkcs12=result['pkcs12'], receipt=result['receipt'])
        restored = client.post(path, base_url=BASE, headers=headers, json=body)
        assert restored.status_code == 200
        assert all(restored.json[k] == result[k] for k in ('pkcs12', 'export_password', 'receipt'))
        assert inventory(h) == after and protected(h) == files
        prior = after
    assert len(prior) == 11
    verify_servers(h, web, web.app.test_client(), PILOT, {ONE})
    change_policy(h, False)
    assert not fetch(h, name='alice').get('device_direct')
    assert fetch(h, name=PILOT)['device_direct'] is True
    assert protected(h) == files and inventory(h) == prior
    assert h.device_admitted('alice', h.load_meta()['users']['alice'], 'ac98-' + old)


def test_link_and_phone_receipts_remain_account_scoped(site):
    h, web = site
    change_policy(h, True)
    client = web.app.test_client()
    path, headers, _ = visit(h, client, 'alice')
    result = issue(client, path, headers, 'alice')
    uid = result['receipt'].split('.')[0]
    before = inventory(h)
    payload = dict(action='restore', receipt=result['receipt'], pkcs12=result['pkcs12'])
    fresh = web.app.test_client()
    _, other_headers, _ = visit(h, fresh, 'alice')
    assert fresh.post(path, base_url=BASE, json=payload, headers=other_headers).status_code == 403
    pilot_path, pilot_headers, _ = visit(h, client, PILOT)
    assert client.post(pilot_path, base_url=BASE, json=payload, headers=pilot_headers).status_code == 403
    issue(client, pilot_path, pilot_headers, 'alice', expected=403)
    records = h.load_meta()['users']
    for name in ('alice', PILOT):
        result = call(h, 'device_check', token=records[name]['setup_token'], device_id=uid)
        assert result['active'] is (name == 'alice')
    assert not h.device_admitted(PILOT, records[PILOT], 'ac98-' + uid)
    assert inventory(h) == before


def test_open_page_cannot_issue_after_policy_is_disabled(site):
    h, web = site
    change_policy(h, True)
    client = web.app.test_client()
    path, headers, _ = visit(h, client, 'alice')
    before = inventory(h)
    change_policy(h, False)
    issue(client, path, headers, 'alice', expected=403)
    assert inventory(h) == before


@pytest.mark.parametrize('node_only', [True, False])
def test_assigned_node_is_listed_only_after_issuer_sync(site, monkeypatch, node_only):
    h, web = site
    east = enroll(h, 'east', private=True, report=True)
    west = enroll(h, 'west', private=True, report=True)
    with_inventory(h)
    commit_access(h, selected=[east['id']], tunnels=[] if node_only else [TWO])
    now = int(time.time()) + 2
    monkeypatch.setattr(h.time, 'time', lambda: now)

    def report(node):
        opts = dict(key=node['key'], checks={'admission': True, 'device_gateway': 'ready'},
                    certificate_expires=now+3600, vpn_ready=True)
        data = call(h, 'sync_node', **opts)
        call(h, 'sync_node', revision=data['revision'], **opts)

    report(east)
    report(west)
    change_policy(h, True)
    client = web.app.test_client()
    path, headers, _ = visit(h, client, 'alice')
    issue(client, path, headers, 'alice')
    allowed = set() if node_only else {TWO}
    assert set(fetch(h, name='alice')['certificate_nodes']) == allowed
    now += 1
    report(east)
    report(west)
    allowed.add('east.example.test')
    verify_servers(h, web, client, 'alice', allowed)
    row = h.load_meta()['users']['alice']
    assert h.tunnel_allows(h.load_meta(), east['id'], {'username': 'alice'})
    assert not h.tunnel_allows(h.load_meta(), west['id'], {'username': 'alice'})
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username': 'alice', 'ingress_ip': IP[ONE], 'vhost': ONE})
    assert row['nodes'] == [east['id']]


def test_existing_session_and_shared_limit_survive_switch_and_issuance(site):
    h, web = site
    enroll(h, 'east', private=True, report=True)
    records = h.load_meta()
    records['users']['alice']['max_same_clients'] = 1
    h.save_meta(records)
    (h.USER_CONFIG_DIR / 'alice').write_text('max-same-clients = 1\n')

    def request(worker, **extra):
        data = dict(event='connect', username='alice', worker=str(worker), grant=f'{worker:032x}',
                    ingress_ip=IP[TWO], vhost=TWO)
        return call(h, 'session_admission', admission={**data, **extra})

    assert request(101)['allowed']
    assert '101' in h.load_nodes()['admission']['slots']['local']['alice']
    files = protected(h)
    change_policy(h, True)
    client = web.app.test_client()
    path, headers, _ = visit(h, client, 'alice')
    result = issue(client, path, headers, 'alice')
    group = 'ac98-' + result['receipt'].split('.')[0]
    assert request(101)['allowed']
    assert not request(102, device_group=group)['allowed']
    assert protected(h) == files
    # The original phone releases its own slot. No implicit disconnection.
    assert request(101, event='disconnect')['allowed']
    accepted = request(102, device_group=group)
    assert accepted['allowed'] and accepted['device_allowed']
