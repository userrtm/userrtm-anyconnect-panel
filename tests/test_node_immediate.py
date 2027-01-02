"""Approved VPS cutovers with active accounts, real registry locks and synthetic agents."""
import hashlib
import json
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from socket import create_connection as dial
from ssl import create_default_context as trusted_context
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_ac30_offline_replace import (
    HOST, IP, card, fleet, gated, installed, offline, panel, snapshot, stage, submit,
)
from test_diagnostics37 import BASE, HEADERS, login, web
from test_gateway_reload import certificate
from test_node_setup74 import setup, healthy, fingerprint
from test_session_admission import hook


def consent(ctx, *, immediate=True):
    change = card(ctx)['change']
    assert change['action'] == 'replace' and change['status'] == 'ready'
    result = dict(change_id=change['id'], replacement_revision=change['replacement_revision'])
    if immediate:
        result.update(action='apply_immediate', confirm_disconnect=True)
    else:
        result.update(action='apply')
    return result


def confirm(ctx, details):
    return setup(ctx.h, ctx.old, **details)


def refused(ctx, body, error=None):
    before = snapshot(ctx)
    with pytest.raises(ValueError, match=error):
        confirm(ctx, body)
    assert snapshot(ctx) == before


def release(ctx):
    ctx.old.traffic.live_sessions = lambda: []
    assert hook(ctx.old.traffic, 101, event='disconnect')
    ctx.old.agent.synchronize()


@pytest.mark.parametrize('age', [0, 1, 65, 66, 659, 660, 661])
def test_no_wait_preserves_42_grants_history_devices_and_other_node(offline, age):
    ctx = offline
    h, old, other = ctx.h, ctx.old, ctx.other
    meta = h.load_meta()
    with h.PASSWD.open('a') as credentials:
        for i in range(41):
            name = 'member%02d' % i
            credentials.write(f'{name}:*:$6$example$account{i:02d}\n')
            access = ({'nodes': [old.id]}, {'nodes': [old.id, other.id]}, {'node_all': True})[i % 3]
            meta['users'][name] = dict(status='active', expires_at=ctx.now+8000+i,
                                       max_same_clients=1+i%4, **access)
        credentials.write('disabled:*:$6$example$disabledAccount\n')
        meta['users']['disabled'] = dict(status='disabled', nodes=[old.id])
    h.save_meta(meta)
    stage(ctx, age)
    approval = consent(ctx)
    assert 'offline_revision' not in approval
    initial = snapshot(ctx)
    old_state = h.load_nodes()
    accounts = h.node_accounts(old.id)
    other_accounts = h.node_accounts(other.id)
    assert len(accounts[0]) == 42 and 'bob' not in accounts[0]
    assert card(ctx)['change']['sessions_in_use'] is (age <= 660)
    if age <= 660:
        refused(ctx, consent(ctx, immediate=False), 'node_in_use')
    assert confirm(ctx, approval) == {'applied': True}
    assert ctx.now == ctx.start + age
    after = h.load_nodes()
    assert h.node_accounts(old.id) == accounts
    assert h.node_accounts(other.id) == other_accounts
    assert h.failover_pair(after) == h.failover_pair(old_state)
    assert after['nodes'][other.id] == old_state['nodes'][other.id]
    assert after['admission']['slots'][other.id] == old_state['admission']['slots'][other.id]
    assert old.id not in after['admission']['slots']
    assert after['nodes'][old.id]['ip'] == IP
    assert after['nodes'][old.id]['pinned']
    assert snapshot(ctx)[1:3] == initial[1:3] and snapshot(ctx)[4] == initial[4]
    assert h.read_node_usage(old.id)['users']['alice']['device_history']
    assert h.read_node_usage(old.id)['users']['alice']['partial']
    refused(ctx, approval)
    # Even a late disconnect, traffic report or agent sync cannot alter the new owner.
    committed = snapshot(ctx)
    assert panel(h, 'sync_node', key=old.key) is None
    assert panel(h, 'node_admission', key=old.key, admission={'event':'disconnect'}) is None
    assert panel(h, 'node_usage', key=old.key, usage={'usage_ticket':old_state['nodes'][old.id]['usage_ticket']}) is None
    assert snapshot(ctx) == committed
    fresh = panel(h, 'sync_node', key=ctx.key)
    assert fresh['accounts'] == accounts[0]
    assert submit(h, SimpleNamespace(key=ctx.key), fresh['usage_ticket'], sample=1, total=7)
    assert h.read_node_usage(old.id)['users']['alice']['upload'] == 106
    line = fresh['accounts']['alice'][0]
    proof = hashlib.sha256(f"{fresh['usage_epoch']}\0\0{line}".encode()).hexdigest()
    for worker, expected in [('303', True), ('304', False)]:
        req = dict(event='connect', username='alice', grant='a'*32, worker=worker, proof=proof)
        assert panel(h, 'node_admission', key=ctx.key, admission=req)['allowed'] is expected


def test_safe_confirmation_does_not_override_a_new_login_during_tls(offline, monkeypatch):
    ctx = offline
    stage(ctx, 0)
    safe = consent(ctx, immediate=False)
    release(ctx)
    assert not card(ctx)['change']['sessions_in_use']
    assert consent(ctx, immediate=False) == safe
    original = ctx.h.prepare_node_setup

    def during(req):
        target = original(req)
        assert hook(ctx.old.traffic, 198)
        return target

    with monkeypatch.context() as m:
        m.setattr(ctx.h, 'prepare_node_setup', during)
        with pytest.raises(ValueError, match='node_in_use'):
            confirm(ctx, safe)
    assert card(ctx)['ip'] == '1.1.1.1'
    assert hook(ctx.old.traffic, 198, event='disconnect')
    assert confirm(ctx, safe) == {'applied': True}


@pytest.mark.parametrize('change', ['heartbeat', 'target_identity', 'source_identity', 'pair'])
def test_during_external_checks_only_routine_updates_are_allowed(offline, monkeypatch, change):
    ctx = offline
    h = ctx.h
    stage(ctx, 0)
    approval = consent(ctx)
    original = h.prepare_node_setup

    def during(req):
        target = original(req)
        if change == 'heartbeat':
            ctx.now += 1
            ctx.old.agent.synchronize()
            assert panel(h, 'sync_node', key=ctx.key, **ctx.health)['staged']
        else:
            registry = h.load_nodes()
            node = registry['nodes'][ctx.old.id]
            if change == 'target_identity':
                h.save_node_token(node['change'], 'z'*43)
            elif change == 'source_identity':
                node['name'] += ' modified'
            else:
                registry['active'], registry['standby'] = registry['standby'], registry['active']
            h.save_nodes(registry)
        return target

    monkeypatch.setattr(h, 'prepare_node_setup', during)
    if change == 'heartbeat':
        assert confirm(ctx, approval)['applied']
    else:
        with pytest.raises(ValueError, match='node_setup_stale'):
            confirm(ctx, approval)
        assert card(ctx)['ip'] == '1.1.1.1'


@pytest.mark.parametrize('fault', ['dns', 'certificate', 'stale', 'expired', 'changed_leaf', 'cancel', 'ledger'])
def test_immediate_never_skips_target_checks_or_usage_integrity(offline, monkeypatch, fault):
    ctx = offline
    stage(ctx, 0)
    approval = consent(ctx)
    h = ctx.h
    if fault == 'dns':
        h.gateway_ip_matches = lambda *a: False
    elif fault == 'certificate':
        fingerprint(h, monkeypatch, b'another')
        h.gateway_ip_matches = lambda *a: True
    elif fault == 'stale':
        ctx.now += 66
    elif fault == 'expired':
        ctx.now = card(ctx)['change']['expires_at']
    elif fault == 'changed_leaf':
        ctx.health['setup']['fingerprint'] = hashlib.sha256(b'new').hexdigest()
        panel(h, 'sync_node', key=ctx.key, **ctx.health)
    elif fault == 'cancel':
        setup(h, ctx.old, 'cancel', change_id=ctx.change_id)
    else:
        h.node_usage_path(ctx.old.id).write_bytes(b'{')
        assert 'replacement_revision' not in card(ctx)['change']
    refused(ctx, approval)
    assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == '1.1.1.1'


def test_immediate_cannot_be_used_for_address_only_or_same_ip(offline):
    ctx = offline
    h = ctx.h
    change = setup(h, ctx.old, 'address', host=HOST, ip=IP)['change']
    panel(h, 'sync_node', key=ctx.old.key, **healthy(HOST, h.node_accounts(ctx.old.id)[1]))
    assert card(ctx)['change']['status'] == 'ready'
    assert 'replacement_revision' not in card(ctx)['change']
    body = dict(action='apply_immediate', confirm_disconnect=True, change_id=change['id'], replacement_revision='a'*64)
    refused(ctx, body)
    setup(h, ctx.old, 'cancel', change_id=change['id'])
    registry = h.load_nodes()
    registry['nodes'][ctx.old.id]['ip'] = IP
    h.save_nodes(registry)
    stage(ctx, 0)
    assert 'replacement_revision' not in card(ctx)['change']
    refused(ctx, dict(body, change_id=ctx.change_id))


def test_registry_write_failure_rolls_back_ledger_and_keeps_source(offline, monkeypatch):
    ctx = offline
    stage(ctx, 0)
    approval = consent(ctx)
    initial = snapshot(ctx)
    with monkeypatch.context() as m:
        m.setattr(ctx.h, 'save_nodes', Mock(side_effect=OSError('disk full')))
        with pytest.raises(OSError):
            confirm(ctx, approval)
    after = snapshot(ctx)
    assert json.loads(after[3]) == json.loads(initial[3])
    assert after[:3] == initial[:3] and after[4] == initial[4]
    assert confirm(ctx, approval)['applied']


def test_two_immediate_approvals_commit_only_once(offline, monkeypatch):
    ctx = offline
    stage(ctx, 0)
    approval = consent(ctx)
    original = ctx.h.prepare_node_setup
    both = Barrier(2, timeout=10)

    def verify(req):
        result = original(req)
        both.wait()
        return result

    def submit_once():
        try:
            return confirm(ctx, approval)['applied']
        except ValueError:
            return False

    monkeypatch.setattr(ctx.h, 'prepare_node_setup', verify)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: submit_once(), range(2))) == [False, True]
    assert ctx.h.read_node_usage(ctx.old.id)['users']['alice']['upload'] == 99


@pytest.mark.parametrize('bad', [
    {'confirm_disconnect':None}, {'confirm_disconnect':False}, {'confirm_disconnect':1},
    {'confirm_disconnect':'true'}, {'action':'cancel'}, {'action':'apply'}, {'action':'apply_offline'},
    {'replacement_revision':None}, {'replacement_revision':True}, {'replacement_revision':'0'*63},
    {'change_id':None}, {'change_id':'x'*24}, {'change_id':[]}, {'ip':IP}, {'force':True},
    {'offline_revision':'b'*64}, {'node_revision':'c'*64},
])
def test_exact_consent_required_at_http_and_helper_boundaries(offline, web, bad):
    ctx = offline
    stage(ctx, 0)
    body = {k:v for k,v in {**consent(ctx), **bad}.items() if v is not None}
    uri = f'/api/nodes/{ctx.old.id}/setup'
    assert login(web).post(uri, base_url=BASE, headers=HEADERS, json=body).status_code == 400
    web.helper.assert_not_called()
    refused(ctx, body)
    ctx.connection.assert_not_called()


def test_immediate_requires_https_admin_csrf_and_single_json_intent(web, monkeypatch):
    uri = '/api/nodes/' + 'a'*24 + '/setup'
    body = dict(action='apply_immediate', change_id='b'*24, replacement_revision='c'*64, confirm_disconnect=True)
    admin = login(web)
    visitor = login(web, name=None)
    assert visitor.post(uri, base_url=BASE, headers=HEADERS, json=body).status_code == 401
    assert admin.post(uri, base_url=BASE, json=body).status_code == 400
    assert admin.post(uri, base_url='http://panel.example.test', headers=HEADERS, json=body).status_code == 403
    assert admin.post(uri+'?force=1', base_url=BASE, headers=HEADERS, json=body).status_code == 400
    duplicate = json.dumps(body)[:-1] + ', "confirm_disconnect": true}'
    assert admin.post(uri, base_url=BASE, headers=HEADERS, data=duplicate, content_type='application/json').status_code == 400
    web.helper.assert_not_called()
    save = Mock()
    monkeypatch.setattr(web, 'write_activity', save)
    web.record_event(dict(op='node_setup', id='a'*24, **body))
    save.assert_called_once_with(web.EVENT_LABELS['node_setup'], 'a'*24+' · apply_immediate')


@pytest.mark.parametrize('case', ['ok', 'wrong_host', 'wrong_leaf'])
def test_immediate_uses_real_tls_before_activation(offline, tmp_path, case):
    """Only DNS and the route are substituted. The handshake is confined to loopback."""
    ctx = offline
    stage(ctx, 0)
    h = ctx.h
    cert, key = certificate(tmp_path / 'issued', 'wrong.example.test' if case == 'wrong_host' else HOST)
    leaf = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    ctx.health['setup']['fingerprint'] = '0'*64 if case == 'wrong_leaf' else leaf
    assert panel(h, 'sync_node', key=ctx.key, **ctx.health)['staged']
    body = consent(ctx)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(4)

        def serve():
            with listener.accept()[0] as raw:
                raw.settimeout(4)
                try:
                    with server.wrap_socket(raw, server_side=True):
                        pass
                except ssl.SSLError:
                    if case != 'wrong_host':
                        raise

        def route(address, timeout):
            assert address == (IP, 443)
            return dial(listener.getsockname(), timeout)

        h.socket = SimpleNamespace(create_connection=route)
        h.ssl = SimpleNamespace(create_default_context=lambda: trusted_context(cafile=str(cert)))
        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(serve)
            if case == 'ok':
                assert confirm(ctx, body) == {'applied': True}
            else:
                refused(ctx, body, 'node_setup_tls')
            worker.result(timeout=5)


def test_old_agent_gets_definitive_rejection_and_drops_local_accounts(offline, gated):
    from io import BytesIO
    from urllib.error import HTTPError

    ctx = offline
    h, _, _, application = gated
    stage(ctx, 0)
    old = ctx.old.agent
    assert old.PASSWD.read_bytes() and old.SNAPSHOT.exists()
    assert confirm(ctx, consent(ctx))['applied']

    def request(config, report, *, action='sync'):
        with application.app.test_client() as client:
            response = client.post('/api/nodes/' + action, base_url=BASE, json=report,
                                   headers={'Authorization': 'Bearer ' + config['key']})
        assert response.status_code == 401
        raise HTTPError(BASE, response.status_code, 'Denied', {}, BytesIO(response.data))

    old.fetch = request
    with pytest.raises(HTTPError):
        old.synchronize()
    assert not old.SNAPSHOT.exists() and not old.PASSWD.read_bytes() and not list(old.LIMITS.iterdir())
    assert ctx.other.agent.PASSWD.read_bytes()
    assert set(panel(h, 'sync_node', key=ctx.key)['accounts']) == {'alice'}
