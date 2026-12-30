"""Offline VPS replacement on a real temporary node registry, traffic ledger and admission slots."""
import hashlib
import json
import re
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_node_isolation import fleet, installed, panel, record, submit
from test_node_setup74 import exchange, fingerprint, healthy, IP, setup
from test_session_admission import gated, hook


HOST = 'east.example.test'


def card(ctx):
    return next(row for row in panel(ctx.h, 'nodes')['nodes'] if row['id'] == ctx.old.id)


def preview(ctx):
    change = card(ctx)['change']
    assert change['status'] == 'ready'
    revision = change['offline_revision']
    assert re.fullmatch('[a-f0-9]{64}', revision)
    return dict(change_id=change['id'], offline_revision=revision)


def apply(ctx, details):
    return setup(ctx.h, ctx.old, 'apply_offline', **details)


def snapshot(ctx):
    h = ctx.h
    return tuple(path.read_bytes() for path in (
        h.NODES, h.META, h.PASSWD, h.node_usage_path(ctx.old.id), h.node_usage_path(ctx.other.id)))


def rejected(ctx, details):
    before = snapshot(ctx)
    with pytest.raises(ValueError):
        apply(ctx, details)
    assert snapshot(ctx) == before


def stage(ctx, age=66):
    h, old = ctx.h, ctx.old
    ctx.now = ctx.start + age
    ticket = setup(h, old, 'replace', host=HOST, ip=IP)
    ctx.change_id = ticket['change']['id']
    ctx.key = exchange(h, ticket)['key']
    staged = panel(h, 'sync_node', key=ctx.key)
    assert staged['accounts'] == {} and staged['staged']
    ctx.health = healthy(HOST, staged['revision'])
    assert panel(h, 'sync_node', key=ctx.key, **ctx.health)['accounts'] == {}


@pytest.fixture
def offline(gated, monkeypatch):
    h, _, (old, other), _ = gated
    ctx = SimpleNamespace(h=h, old=old, other=other, start=int(time.time()))
    ctx.now = ctx.start
    h.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: ctx.now
    # Keep one private customer on each node. A real hook reserves both device slots.
    meta = h.load_meta()
    meta['users']['alice'].update(nodes=[old.id], expires_at=ctx.now + 7200)
    meta['users']['bob'].update(nodes=[other.id], max_same_clients=1)
    h.save_meta(meta)
    record(old, 'alice', 99, 'First phone')
    old.agent.synchronize()
    other.agent.synchronize()
    assert hook(old.traffic, 101)
    assert hook(other.traffic, 202, name='bob')
    old.traffic.live_sessions = lambda: [
        {'Username': 'alice', 'State': 'connected', 'ID': 101, 'RX': 0, 'TX': 0,
         'raw_connected_at': ctx.start, 'DTLS cipher': 'DTLS1.2'}
    ]
    old.agent.synchronize()
    panel(h, 'sync_node', key=old.key, version='1.8.74', telemetry={'sessions': 1})
    registry = h.load_nodes()
    assert registry['nodes'][old.id]['telemetry']['sessions'] == 1
    registry.update(active=old.id, standby=other.id, selection_saved=True)
    registry['nodes'][old.id].update(ip='1.1.1.1', pinned=True)
    h.save_nodes(registry)
    ctx.connection = fingerprint(h, monkeypatch)
    h.gateway_ip_matches = lambda host, ip: host == HOST and ip == IP
    return ctx


@pytest.mark.parametrize('age', [66, 659, 660])
def test_fast_switch_keeps_accounts_routes_history_and_other_sessions(offline, age):
    ctx = offline
    h, old, other = ctx.h, ctx.old, ctx.other
    stage(ctx, age)
    initial = snapshot(ctx)
    before = h.load_nodes()
    details = preview(ctx)
    old_credential = old.key
    old_ticket = before['nodes'][old.id]['usage_ticket']
    assert preview(ctx) == details and snapshot(ctx) == initial
    # Ordinary apply cannot dispose of a stale connection without explicit consent.
    with pytest.raises(ValueError, match='node_in_use'):
        setup(h, old, 'apply', change_id=ctx.change_id)
    assert snapshot(ctx) == initial
    assert apply(ctx, details) == {'applied': True}
    ctx.connection.assert_called_with((IP, 443), timeout=4)
    after = h.load_nodes()
    changed = after['nodes'][old.id]
    assert set(after['nodes']) == set(before['nodes'])
    assert (changed['host'], changed['ip'], changed['port']) == (HOST, IP, 443)
    assert changed['pinned'] and changed['name'] == before['nodes'][old.id]['name']
    assert (after['active'], after['standby']) == (old.id, other.id)
    assert after['nodes'][other.id] == before['nodes'][other.id]
    assert old.id not in after['admission']['slots']
    assert after['admission']['slots'][other.id] == before['admission']['slots'][other.id]
    assert 'change' not in changed
    assert changed['usage_epoch'] != before['nodes'][old.id].get('usage_epoch')
    assert h.read_node_usage(old.id)['users']['alice']['partial']
    assert snapshot(ctx)[1:3] == initial[1:3] and snapshot(ctx)[4] == initial[4]
    rejected(ctx, details)

    # Reconnecting the powered-off VPS cannot recover the new grant or write old counters.
    committed = snapshot(ctx)
    assert panel(h, 'sync_node', key=old_credential) is None
    assert panel(h, 'node_admission', key=old_credential, admission={'event': 'connect'}) is None
    assert panel(h, 'node_usage', key=old_credential, usage={'usage_ticket': old_ticket}) is None
    assert snapshot(ctx) == committed
    fresh = panel(h, 'sync_node', key=ctx.key)
    assert set(fresh['accounts']) == {'alice'}
    line, expiry, limit = fresh['accounts']['alice']
    assert (line, expiry, limit) == (h.users_list()['alice'], ctx.start + 7200, 1)
    assert set(panel(h, 'sync_node', key=other.key)['accounts']) == {'bob'}
    # New generation starts at zero while retaining the previous cumulative sample.
    next_node = SimpleNamespace(key=ctx.key)
    assert submit(h, next_node, fresh['usage_ticket'], sample=1, total=7)
    assert h.read_node_usage(old.id)['users']['alice']['upload'] == 106
    proof = hashlib.sha256(f"{fresh['usage_epoch']}\0\0{line}".encode()).hexdigest()
    for worker, expected in [('303', True), ('304', False)]:
        req = dict(event='connect', username='alice', grant='a' * 32, worker=worker, proof=proof)
        assert panel(h, 'node_admission', key=ctx.key, admission=req)['allowed'] is expected


def test_normal_path_when_old_evidence_has_already_expired(offline):
    ctx = offline
    stage(ctx, 661)
    assert 'offline_revision' not in card(ctx)['change']
    assert setup(ctx.h, ctx.old, 'apply', change_id=ctx.change_id) == {'applied': True}


@pytest.mark.parametrize('source', ['heartbeat', 'usage', 'slot'])
@pytest.mark.parametrize('age', [65, 0, -1])
def test_fresh_old_evidence_blocks_stale_or_replayed_approval(offline, source, age):
    ctx = offline
    stage(ctx, 120)
    details = preview(ctx)
    h = ctx.h
    stamp = ctx.now - age
    if source == 'usage':
        report = h.read_node_usage(ctx.old.id)
        report['received_at'] = stamp
        h.node_usage_path(ctx.old.id).write_text(json.dumps(report))
    else:
        registry = h.load_nodes()
        if source == 'heartbeat':
            registry['nodes'][ctx.old.id]['last_seen'] = stamp
        else:
            registry['admission']['slots'][ctx.old.id]['alice']['101']['at'] = stamp
        h.save_nodes(registry)
    assert 'offline_revision' not in card(ctx)['change']
    rejected(ctx, details)


def test_returning_agent_during_external_check_aborts_commit(offline, monkeypatch):
    ctx = offline
    stage(ctx)
    details = preview(ctx)
    h = ctx.h
    before = snapshot(ctx)
    original = h.prepare_node_setup

    def during_check(req):
        result = original(req)
        assert panel(h, 'sync_node', key=ctx.old.key)['accounts']
        return result

    monkeypatch.setattr(h, 'prepare_node_setup', during_check)
    with pytest.raises(ValueError):
        apply(ctx, details)
    ctx.connection.assert_called_once()
    assert snapshot(ctx)[1:] == before[1:]
    assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == '1.1.1.1'
    assert 'offline_revision' not in card(ctx)['change']
    assert panel(h, 'sync_node', key=ctx.key)['accounts'] == {}


@pytest.mark.parametrize('field,value', [
    ('offline_revision', None), ('offline_revision', True), ('offline_revision', '0' * 64),
    ('offline_revision', 'bad'), ('change_id', 'b' * 24), ('change_id', None),
])
def test_explicit_revision_and_current_change_are_required(offline, field, value):
    ctx = offline
    stage(ctx)
    details = preview(ctx)
    if value is None:
        del details[field]
    else:
        details[field] = value
    rejected(ctx, details)


@pytest.mark.parametrize('fault', ['dns', 'certificate', 'stale_candidate', 'expired', 'changed_leaf', 'new_ticket'])
def test_only_the_reviewed_fresh_verified_target_can_take_over(offline, fault, monkeypatch):
    ctx = offline
    stage(ctx)
    details = preview(ctx)
    h = ctx.h
    if fault == 'dns':
        h.gateway_ip_matches = lambda *a: False
    if fault == 'certificate':
        fingerprint(h, monkeypatch, b'wrong')
        h.gateway_ip_matches = lambda *a: True
    if fault == 'stale_candidate':
        ctx.now += 66
    if fault == 'expired':
        ctx.now = h.load_nodes()['nodes'][ctx.old.id]['change']['expires_at']
    if fault == 'changed_leaf':
        new_leaf = b'changed'
        ctx.health['setup']['fingerprint'] = hashlib.sha256(new_leaf).hexdigest()
        panel(h, 'sync_node', key=ctx.key, **ctx.health)
        fingerprint(h, monkeypatch, new_leaf)
        h.gateway_ip_matches = lambda *a: True
    if fault == 'new_ticket':
        setup(h, ctx.old, 'cancel', change_id=ctx.change_id)
        stage(ctx)
        details['change_id'] = ctx.change_id
    rejected(ctx, details)


def test_failed_registry_write_restores_old_ledger_and_all_grants(offline, monkeypatch):
    ctx = offline
    stage(ctx)
    h = ctx.h
    details = preview(ctx)
    before = snapshot(ctx)
    with monkeypatch.context() as failed:
        failed.setattr(h, 'save_nodes', Mock(side_effect=OSError('disk full')))
        with pytest.raises(OSError, match='disk full'):
            apply(ctx, details)
    assert h.load_nodes() == json.loads(before[0])
    assert h.read_node_usage(ctx.old.id) == json.loads(before[3])
    assert snapshot(ctx)[1:3] == before[1:3] and snapshot(ctx)[4] == before[4]
    assert panel(h, 'reveal_node_key', id=ctx.old.id)['key'] == ctx.old.key
    assert apply(ctx, preview(ctx)) == {'applied': True}


def test_removing_an_offline_node_cannot_reuse_a_replacement_approval(offline):
    ctx = offline
    stage(ctx)
    h = ctx.h
    details = preview(ctx)
    before = snapshot(ctx)
    with pytest.raises(ValueError):
        panel(h, 'remove_node', id=ctx.old.id, **details)
    assert snapshot(ctx) == before
    setup(h, ctx.old, 'cancel', change_id=ctx.change_id)
    rejected(ctx, details)
    with pytest.raises(ValueError):
        panel(h, 'remove_node', id=ctx.old.id)


def test_offline_action_cannot_turn_an_address_edit_into_replacement(offline):
    ctx = offline
    h = ctx.h
    change = setup(h, ctx.old, 'address', host=HOST, ip=IP)['change']
    revision = h.node_accounts(ctx.old.id)[1]
    panel(h, 'sync_node', key=ctx.old.key, **healthy(HOST, revision))
    assert card(ctx)['change']['status'] == 'ready'
    assert 'offline_revision' not in card(ctx)['change']
    rejected(ctx, dict(change_id=change['id'], offline_revision='a' * 64))


@pytest.mark.parametrize('previous', [IP, '', None])
def test_existing_ip_is_optional_but_known_identical_address_is_not_a_new_vps(offline, previous):
    ctx = offline
    registry = ctx.h.load_nodes()
    old = registry['nodes'][ctx.old.id]
    if previous is None:
        del old['ip']
    else:
        old['ip'] = previous
    ctx.h.save_nodes(registry)
    stage(ctx)
    if previous == IP:
        assert 'offline_revision' not in card(ctx)['change']
        rejected(ctx, dict(change_id=ctx.change_id, offline_revision='a' * 64))
    else:
        assert apply(ctx, preview(ctx)) == {'applied': True}


@pytest.mark.parametrize('evidence', ['telemetry', 'slot', 'none'])
def test_fast_switch_only_if_stale_sessions_actually_block_normal_replacement(offline, evidence):
    ctx = offline
    registry = ctx.h.load_nodes()
    if evidence != 'telemetry':
        registry['nodes'][ctx.old.id]['telemetry'] = None
    if evidence != 'slot':
        registry['admission']['slots'].pop(ctx.old.id)
    ctx.h.save_nodes(registry)
    stage(ctx)
    if evidence == 'none':
        assert 'offline_revision' not in card(ctx)['change']
        assert setup(ctx.h, ctx.old, 'apply', change_id=ctx.change_id) == {'applied': True}
    else:
        assert apply(ctx, preview(ctx)) == {'applied': True}


def test_readiness_refresh_is_safe_but_an_unreadable_ledger_stops_the_switch(offline):
    ctx = offline
    stage(ctx)
    details = preview(ctx)
    ctx.now += 3
    assert panel(ctx.h, 'sync_node', key=ctx.key, **ctx.health)['staged']
    assert preview(ctx) == details
    ctx.h.node_usage_path(ctx.old.id).write_bytes(b'{')
    assert 'offline_revision' not in card(ctx)['change']
    rejected(ctx, details)


def test_two_confirmations_cannot_apply_one_replacement_twice(offline, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    ctx = offline
    stage(ctx)
    details = preview(ctx)
    verified = ctx.h.prepare_node_setup
    barrier = Barrier(2, timeout=10)

    def verify(req):
        result = verified(req)
        barrier.wait()
        return result

    monkeypatch.setattr(ctx.h, 'prepare_node_setup', verify)

    def confirm():
        try:
            return apply(ctx, details)['applied']
        except ValueError:
            return False

    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(confirm) for _ in range(2)]
        assert sorted(call.result() for call in calls) == [False, True]
    assert panel(ctx.h, 'reveal_node_key', id=ctx.old.id)['key'] == ctx.key
    assert ctx.h.read_node_usage(ctx.old.id)['users']['alice']['upload'] == 99
