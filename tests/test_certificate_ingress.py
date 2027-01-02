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
