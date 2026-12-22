"""Limit selections across the actual panel helper, local occtl adapter and two node agents."""
import json
import re
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_node_isolation import fleet, installed, load_module, panel
from test_telegram_api import BASE, HEADERS, admin

NOW = 1800000070
PROFILE = 's' * 43
URL = '/api/users/alice/limit'
REF = dict(expected_profile=PROFILE, expected_limit=10, max_same_clients=2)


def session(pid, label, seconds=250, user='alice'):
    return {'ID': pid, 'Username': user, 'State': 'connected', 'raw_connected_at': NOW - seconds,
            'Device Type': label, 'Device Platform': 'Android', 'User Agent': 'OpenConnect',
            'DTLS cipher': 'DTLS', 'IP': '192.0.2.7', 'RX': 1, 'TX': 1}


def fake_occtl(t, label, rows, calls):
    t.live_sessions = lambda **kwargs: list(rows)

    def invoke(args, **kw):
        assert args[:-1] == ['occtl', '--', 'disconnect', 'id']
        calls.append((label, int(args[-1])))
        return SimpleNamespace(returncode=0)
    t.subprocess = SimpleNamespace(run=invoke, TimeoutExpired=t.subprocess.TimeoutExpired)


@pytest.fixture
def lab(fleet, admin, monkeypatch, tmp_path):
    h, (a, b) = fleet
    api, client = admin
    meta = h.load_meta()
    meta['users']['alice']['profile_token'] = PROFILE
    h.save_meta(meta)
    monkeypatch.setattr(api, 'helper', h.locked_action)
    local = load_module('selection_traffic', 'helper/panel-traffic')
    local.DB = tmp_path / 'empty.db'
    h.runpy = SimpleNamespace(run_path=lambda _: vars(local))
    local_rows = [session(50, 'Local One'), session(51, 'Local Two', 270), session(45, 'Other', user='bob')]
    calls = []
    fake_occtl(local, 'local', local_rows, calls)
    clock = [NOW]
    monkeypatch.setattr(time, 'time', lambda: clock[0])
    for n in (a, b):
        n.host = h.load_nodes()['nodes'][n.id]['host']
        n.rows = [session(50, n.host, 330)]
        fake_occtl(n.traffic, n.host, n.rows, calls)
        n.agent.runpy = SimpleNamespace(run_path=lambda _, t=n.traffic: vars(t))
        n.agent.synchronize()
        n.agent.synchronize()
    def send(suffix, body=None, headers=HEADERS):
        return client.post(URL + suffix, headers=headers, json=body or REF, base_url=BASE)
    return SimpleNamespace(h=h, a=a, b=b, calls=calls, local=local, rows=local_rows, send=send, clock=clock)


def preview(lab):
    response = lab.send('/preview')
    assert response.status_code == 200, response.json
    assert response.cache_control.no_store
    return response.json


def payload(view):
    return dict(REF, revision=view['revision'],
                disconnect=[entry['id'] for entry in view['sessions'] if entry['model'] in ('Local Two', 'east.example.test')])


def files(lab):
    h = lab.h
    return {p: p.read_bytes() for p in (h.META, h.NODES, h.USER_CONFIG_DIR / 'alice')}


def test_select_exact_workers_across_two_nodes_and_panel(lab):
    before = files(lab)
    view = preview(lab)
    assert files(lab) == before and not lab.calls
    assert view['required'] == 2 and view['expires_at'] > NOW
    sessions = view['sessions']
    assert len({s['id'] for s in sessions}) == len(sessions) == 4
    assert {s['model'] for s in sessions} == {'Local One', 'Local Two', lab.a.host, lab.b.host}
    assert all(s['transport'] == 'dtls' and re.fullmatch('[a-f0-9]{64}', s['id']) for s in sessions)
    assert {s['host'] for s in sessions if s['kind'] == 'node'} == {lab.a.host, lab.b.host}
    for secret in ('192.0.2.7', PROFILE, lab.a.key, '50:', 'Other', 'accountOne', 'session_keys'):
        assert secret not in json.dumps(view)
    # A new sample and a different occtl iteration order are not different sessions.
    lab.a.agent.synchronize()
    lab.rows.reverse()
    saved = lab.send('/apply', payload(view))
    assert saved.status_code == 200, saved.json
    assert saved.json['queued'] == saved.json['disconnected'] == 1
    assert saved.json['unavailable'] == 0
    assert lab.calls == [('local', 51)]
    assert lab.h.load_meta()['users']['alice']['max_same_clients'] == 2
    assert (lab.h.USER_CONFIG_DIR / 'alice').read_text() == 'max-same-clients = 2\n'
    assert lab.send('/apply', payload(view)).json['code'] == 'limit_changed'
    assert lab.send('/preview', dict(REF, expected_limit=2, max_same_clients=1)).json['code'] == 'limit_pending'
    lab.a.agent.synchronize()
    lab.a.agent.synchronize()
    lab.b.agent.synchronize()
    assert lab.calls == [('local', 51), (lab.a.host, 50)]


@pytest.mark.parametrize('bad', ['duplicate', 'extra', 'wrong', 'missing', 'revision', 'target',
                                 'original', 'other', 'stale', 'replacement', 'minute', 'gone'])
def test_invalid_or_stale_previews_never_change_limits(lab, bad):
    if bad == 'minute':
        lab.rows[1]['raw_connected_at'] = NOW - NOW % 60
    body = payload(preview(lab))
    selected = body['disconnect']
    if bad == 'duplicate':
        selected[0] = selected[1]
    if bad == 'extra':
        selected.append('b' * 64)
    if bad == 'wrong':
        selected[1] = 'a' * 64
    if bad == 'missing':
        selected.clear()
    if bad == 'revision':
        body['revision'] = 'f' * 64
    if bad == 'target':
        body['max_same_clients'] = 1
    if bad == 'original':
        body['expected_limit'] = 9
    if bad == 'other':
        body['expected_profile'] = 'X' * 43
    if bad == 'stale':
        lab.clock[0] += 91
    if bad == 'replacement':
        lab.rows[1]['raw_connected_at'] -= 1
    if bad == 'gone':
        lab.a.rows.clear()
        lab.a.agent.synchronize()
    before = files(lab)
    result = lab.send('/apply', body)
    assert result.status_code in (400, 409) and result.json['code'] in (
        'limit_selection', 'limit_changed', 'customer_changed', 'limit_unavailable')
    assert files(lab) == before and not lab.calls


@pytest.mark.parametrize('reason', ['stale', 'acquiring', 'unknown', 'duplicate', 'no-start', 'offline'])
def test_untrusted_or_incomplete_inventory_blocks_selection(lab, reason):
    if reason == 'stale':
        lab.clock[0] += 46
    if reason == 'acquiring':
        panel(lab.h, 'sync_node', key=lab.a.key)
    if reason == 'unknown':
        lab.rows.append({})
    if reason == 'duplicate':
        lab.rows.append(lab.rows[1])
    if reason == 'no-start':
        lab.b.rows[0].pop('raw_connected_at')
        lab.b.agent.synchronize()
    if reason == 'offline':
        lab.local.live_sessions = lambda **kw: None
        lab.h.run = lambda *a, **k: SimpleNamespace(returncode=1, stdout='')
    before = files(lab)
    result = lab.send('/preview')
    assert result.status_code == 409 and result.json['code'] == 'limit_unavailable'
    assert not lab.calls and files(lab) == before


def test_no_trimming_needed_and_csrf_protected(lab):
    opts = dict(REF, max_same_clients=5)
    assert lab.send('/preview', opts, headers={}).status_code == 400
    assert lab.send('/apply', opts, headers={}).status_code == 400
    assert lab.send('', opts).status_code == 409
    view = lab.send('/preview', opts).json
    assert view['required'] == 0
    saved = lab.send('/apply', dict(opts, revision=view['revision'], disconnect=[]))
    assert saved.status_code == 200
    assert lab.calls == [] and saved.json['max_same_clients'] == 5
    assert lab.send('', dict(REF, expected_limit=5, max_same_clients=7)).status_code == 200


def test_dealer_reduction_still_uses_token_contract(lab, admin, monkeypatch, tmp_path):
    api, client = admin
    token = tmp_path / 'api-token'
    token.write_text('fixture-token')
    monkeypatch.setattr(api, 'API_TOKEN_FILE', token)
    result = client.post('/api/v1/customers/alice/limit', base_url=BASE,
                         headers={'Authorization': 'Bearer fixture-token'}, json={'max_same_clients': 2})
    assert result.status_code == 200 and result.json['max_same_clients'] == 2
    assert lab.h.load_meta()['users']['alice']['max_same_clients'] == 2
    assert not lab.calls


@pytest.mark.parametrize('legacy', [True, False])
def test_only_ordered_legacy_samples_fall_back_to_indexed_labels(lab, legacy, monkeypatch):
    original = lab.h.read_node_usage

    def usage(source):
        body = original(source)
        row = body['users']['alice']
        row['devices'] = [{'model': 'Old phone'}]
        if legacy:
            row.pop('session_details', None)
        else:
            row['session_details'] = {}
        return body

    monkeypatch.setattr(lab.h, 'read_node_usage', usage)
    models = [s['model'] for s in preview(lab)['sessions'] if s['kind'] == 'node']
    assert models == (['Old phone'] if legacy else ['']) * 2


def test_failed_registry_write_restores_limit_and_meta(lab, monkeypatch):
    before = files(lab)
    monkeypatch.setattr(lab.h, 'save_nodes', Mock(side_effect=OSError('disk')))
    result = lab.send('/apply', payload(preview(lab)))
    assert result.status_code == 400 and files(lab) == before and lab.calls == []


@pytest.mark.parametrize('duplicate', [True, False])
def test_disappearing_worker_not_replaced_by_someone_else(lab, duplicate):
    view = preview(lab)
    changed = lab.rows + [lab.rows[1]] if duplicate else [lab.rows[0], lab.rows[2]]
    lab.local.live_sessions = Mock(side_effect=[lab.rows, changed])
    result = lab.send('/apply', payload(view))
    assert result.json['disconnected'] == 0 and result.json['unavailable'] == 1
    lab.a.rows[0]['raw_connected_at'] -= 120
    lab.a.agent.synchronize()
    assert not lab.calls


@pytest.mark.parametrize('action', ['expired', 'changed'])
def test_undelivered_choices_do_not_fall_back_to_automatic_ejection(lab, action):
    assert lab.send('/apply', payload(preview(lab))).status_code == 200
    if action == 'expired':
        lab.clock[0] += 46
    else:
        assert lab.send('', dict(REF, expected_limit=2, max_same_clients=7)).status_code == 200
    for node in (lab.a, lab.b):
        node.agent.synchronize()
        node.agent.synchronize()
    lab.h.enforce_shared_limits()
    for node in (lab.a, lab.b):
        node.agent.synchronize()
    assert lab.calls == [('local', 51)]
