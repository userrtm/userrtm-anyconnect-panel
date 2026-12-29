"""One customer's grants and opt-in transfer timing. Use the actual preview/commit boundary."""
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_multi_tunnel51 import THREE, enroll_third
from test_node_access74 import details, enroll, sync
from test_pending87 import evidence, tick
from test_server_access86 import (BASE, HEADERS, URL, admin, call, customer, fleet, gated,
                                  hook, hub, installed, nodes, plan, prepared, review)
from test_tunnel_policy import IP, MAIN, ONE, TWO


def access(h, *, selected=(), tunnels=(), node_all=False, tunnel_all=False, general=False):
    return dict(plan(h, paths=tunnels), mode='access', nodes=list(selected), node_all=node_all,
                tunnel_all=tunnel_all, general=general)


def post(admin, body):
    return admin.post(URL, base_url=BASE, headers=HEADERS, json=body)


def commit_access(h, **opts):
    preview, confirmed = review(h, access(h, **opts))
    return call(h, 'set_server_access', **confirmed)


def local_worker(worker, via, name='alice'):
    return dict(Username=name, State='connected', ID=worker, IP=IP[via], vhost=via,
                raw_connected_at=int(time.time()))


def test_mixed_editor_one_write_then_dynamic_and_single_tunnel(prepared, admin, monkeypatch):
    h = prepared
    east, west = [enroll(h, name, private=True, report=True) for name in ('east', 'west')]
    old = h.load_meta()['users']
    before = h.META.read_bytes()
    req = access(h, selected=[east['id']], tunnels=[ONE])
    preview = post(admin, req)
    assert preview.status_code == 200 and not preview.json['blocked']
    change, = preview.json['changes']
    assert change['before_general'] and not change['after_general']
    assert change['after_nodes'] == [east['id']] and change['after_tunnels'] == [ONE]
    assert not change['after_node_all'] and not change['after_tunnel_all']
    assert req['members'][0]['expected_profile'] not in preview.text
    apply = dict(req, preview=False, preview_token=preview.json['preview_token'])
    assert post(admin, dict(apply, nodes=[], node_all=True)).status_code == 409
    assert post(admin, dict(apply, tunnels=[], tunnel_all=True)).status_code == 409
    assert post(admin, dict(apply, nodes=[], tunnels=[], general=True)).status_code == 409
    assert h.META.read_bytes() == before
    with patch.object(h, 'save_meta', wraps=h.save_meta) as save:
        assert post(admin, apply).json['applied'] == 1
        save.assert_called_once()
    assert h.load_meta()['users']['alice'] == dict(old['alice'], nodes=[east['id']], tunnel=ONE)
    assert 'alice' in sync(h, east) and 'alice' not in sync(h, west)
    assert set(details(h)['tunnel_domains']) == {ONE, 'east.example.test'}
    assert commit_access(h, node_all=True, tunnel_all=True)['applied'] == 1
    assert h.load_meta()['users']['alice'] == dict(old['alice'], node_all=True, tunnel='*', tunnel_all=True)
    for node in (east, west):
        assert 'alice' in sync(h, node)
    new = enroll(h, 'new', private=True, report=True)
    assert 'alice' in sync(h, new)
    enroll_third(h, monkeypatch)
    assert set(details(h)['tunnel_domains']) == {ONE, TWO, THREE, 'east.example.test', 'west.example.test', 'new.example.test'}
    assert commit_access(h, tunnels=[TWO])['applied'] == 1
    assert h.load_meta()['users'] == {**old, 'alice':dict(old['alice'], tunnel=TWO)}
    for node in (east, west, new):
        assert 'alice' not in sync(h, node)
    assert [ep['host'] for ep in details(h)['endpoints']] == [TWO]
    assert commit_access(h, general=True)['applied'] == 1
    assert h.load_meta()['users'] == old


@pytest.mark.parametrize('bad', [
    {'nodes':[], 'tunnels':[]}, {'general':True}, {'node_all':1}, {'tunnel_all':'true'}, {'general':0},
    {'node_all':True, 'nodes':['a'*24]}, {'tunnel_all':True}, {'nodes':['local','local']},
    {'timing':'now'}, {'timing':'wait'}, {'extra':True}, {'nodes':[None]}, {'nodes':['foo']},
    {'tunnels':[None]}, {'tunnels':[ONE, ONE]}, {'members':[]},
])
def test_invalid_access_cannot_leak_general_grants(prepared, admin, bad):
    h = prepared
    before = h.META.read_bytes()
    body = dict(access(h, tunnels=[ONE]), **bad)
    assert post(admin, body).status_code == 400
    with pytest.raises(ValueError):
        call(h, 'set_server_access', **body)
    assert h.META.read_bytes() == before


def test_no_auto_local_or_group_edits_and_retain_legacy_local(prepared, admin):
    h = prepared
    request = access(h, selected=['local'], tunnels=[ONE])
    assert post(admin, request).status_code == 400
    multi = plan(h, paths=[TWO], names=['alice', 'bob'])
    for invalid in [dict(multi, timing='now'), dict(multi, timing='fast'),
                    dict(request, members=multi['members']), dict(multi, timing=True)]:
        assert post(admin, invalid).status_code == 400
        with pytest.raises(ValueError):
            call(h, 'set_server_access', **invalid)
    legacy = h.load_meta()
    legacy['users']['alice']['nodes'] = ['local']
    h.save_meta(legacy)
    assert commit_access(h, selected=['local'], tunnels=[ONE])['applied'] == 1
    assert h.load_meta()['users']['alice'] == dict(legacy['users']['alice'], tunnel=ONE)
    assert commit_access(h, tunnels=[TWO])['applied'] == 1
    assert 'nodes' not in h.load_meta()['users']['alice']


def test_active_combined_access_and_explicit_wait_retain_until_user_closes(prepared):
    h = prepared
    east = enroll(h, 'east', private=True, report=True)
    h.inventory.return_value = [local_worker(19, MAIN)]
    before = h.load_meta()['users']['alice']
    assert commit_access(h, selected=[east['id']], tunnel_all=True)['queued'] == 1
    row = h.load_meta()['users']['alice']
    queue = row.pop('pending_move')
    assert row == before
    start = queue['queued_at']
    grant = dict(nodes=[east['id']], tunnel='*', tunnel_all=True)
    assert queue['grant'] == grant
    h.inventory.return_value = []
    evidence(h, {'alice':dict(reason='user', at=start)})
    assert tick(h, start+1) == 0
    assert tick(h, start+9) == 1
    assert h.load_meta()['users']['alice'] == dict(before, **grant)
    assert 'alice' in sync(h, east)
    h.inventory.return_value = [local_worker(29, ONE)]
    wait = dict(plan(h, paths=[TWO]), timing='wait')
    review_data, approve = review(h, wait)
    assert review_data['pending'][0]['sessions'] == 1 and not review_data['changes']
    assert call(h, 'set_server_access', **approve)['queued'] == 1
    assert h.load_meta()['users']['alice']['pending_move']['grant'] == {'tunnel':TWO}
    h.close_tunnel_sessions.assert_not_called()


def test_immediate_local_only_targets_incompatible_worker_after_commit(prepared, admin):
    h = prepared
    commit_access(h, tunnels=[ONE, TWO])
    rows = [local_worker(19, ONE), local_worker(21, TWO), local_worker(35, MAIN, 'bob')]
    h.inventory.return_value = rows
    request = dict(plan(h, paths=[TWO]), timing='now')
    before = h.META.read_bytes()
    preview = post(admin, request)
    assert preview.status_code == 200 and preview.json['online_count'] == 2
    assert preview.json['disconnect_count'] == 1 and not preview.json['pending']
    assert preview.json['changes'][0]['sessions'] == 2
    assert h.META.read_bytes() == before
    assert '19:' not in preview.text and '21:' not in preview.text
    apply = dict(request, preview=False, preview_token=preview.json['preview_token'])
    assert post(admin, dict(apply, timing='wait')).status_code == 409
    # Another worker or another ingress invalidates confirmation even when counts are identical.
    rows[0]['ID'] = 97
    assert post(admin, apply).status_code == 409
    rows[0]['ID'] = 19
    rows[0]['raw_connected_at'] += 10
    assert post(admin, apply).status_code == 409
    rows[0]['raw_connected_at'] -= 10
    rows[0]['IP'], rows[1]['IP'] = IP[TWO], IP[ONE]
    assert post(admin, apply).status_code == 409
    rows[0]['IP'], rows[1]['IP'] = IP[ONE], IP[TWO]
    assert h.META.read_bytes() == before
    commands = []

    def run(cmd, **kwargs):
        assert h.load_meta()['users']['alice']['tunnel'] == TWO
        assert 'tunnels' not in h.load_meta()['users']['alice']
        commands.append(cmd)
        assert cmd == ['occtl', 'disconnect', 'id', '19']
        rows.pop(0)
        return SimpleNamespace(returncode=0)

    traffic = h.runpy.run_path(h.TRAFFIC)
    # Replace only this isolated traffic module's subprocess facade.
    facade = SimpleNamespace(run=run, TimeoutExpired=h.subprocess.TimeoutExpired)
    with patch.dict(traffic, subprocess=facade), patch.object(h, 'read_tunnel_sessions', return_value=rows):
        result = post(admin, apply)
        assert result.status_code == 200
        assert result.json['applied'] == 1 and result.json['queued'] == 0
        assert not result.json.get('sessions_pending') and not result.json['remote_pending']
        assert len(commands) == 1 and [r['ID'] for r in rows] == [21, 35]
        assert post(admin, apply).status_code == 409
    assert json.loads(before)['users']['bob'] == h.load_meta()['users']['bob']
    h.close_tunnel_sessions.assert_not_called()


def test_local_unknown_closure_does_not_claim_customer_disconnected(prepared, admin):
    h = prepared
    h.inventory.return_value = [local_worker(19, MAIN)]
    request = dict(plan(h, paths=[TWO]), timing='now')
    preview = post(admin, request)
    assert preview.json['disconnect_count'] == 1
    apply = dict(request, preview=False, preview_token=preview.json['preview_token'])
    with patch.dict(h.runpy.run_path(h.TRAFFIC), disconnect_sessions=Mock(side_effect=RuntimeError)):
        result = post(admin, apply)
    assert result.status_code == 200 and result.json['applied'] == 1
    assert result.json['sessions_pending'] and not result.json.get('remote_pending')
    assert h.load_meta()['users']['alice']['tunnel'] == TWO
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username':'alice', 'ingress_ip':IP[MAIN]})


def test_minute_only_worker_requires_unambiguous_identity(prepared):
    h = prepared
    now = int(time.time())
    row = local_worker(19, MAIN)
    del row['raw_connected_at']
    row['Connected at'] = time.strftime('%Y-%m-%d %H:%M', time.gmtime(now))
    h.inventory.return_value = [row]
    request = dict(plan(h, paths=[TWO]), timing='now')
    with patch.object(h.time, 'time', return_value=now), pytest.raises(ValueError, match='tunnel_sessions'):
        call(h, 'set_server_access', **request)
    assert 'tunnel' not in h.load_meta()['users']['alice']


def test_missing_state_unavailable_destination_and_io_failure_never_disconnect(prepared):
    h = prepared
    h.inventory.return_value = [local_worker(19, MAIN)]
    before = h.META.read_bytes()
    body = dict(plan(h, paths=[TWO]), timing='now')
    traffic = h.runpy.run_path(h.TRAFFIC)
    close = Mock()
    with patch.dict(traffic, disconnect_sessions=close):
        preview = call(h, 'set_server_access', **body)
        apply = dict(body, preview=False, preview_token=preview['preview_token'])
        with patch.object(h, 'save_meta', side_effect=OSError('full')):
            with pytest.raises(OSError):
                call(h, 'set_server_access', **apply)
        h.inventory.return_value = [{}]
        assert call(h, 'set_server_access', **body)['blocked']
        with pytest.raises(ValueError):
            call(h, 'set_server_access', **apply)
        h.inventory.return_value = [dict(local_worker(19, MAIN), IP='bad')]
        with pytest.raises(ValueError, match='tunnel_sessions'):
            call(h, 'set_server_access', **apply)
        h.inventory.return_value = [local_worker(19, MAIN)]
        registry = h.load_tunnels()
        registry['gateways'][TWO]['last_seen'] = 1
        h.save_tunnels(registry)
        with pytest.raises(ValueError, match='tunnel_unavailable'):
            call(h, 'set_server_access', **apply)
        close.assert_not_called()
    assert h.META.read_bytes() == before


def test_immediate_node_sync_revokes_only_moved_account(nodes):
    h, _, (east, west) = nodes
    assert hook(west.traffic, 211)
    assert hook(west.traffic, 212, name='bob')
    live = [local_worker(211, MAIN), local_worker(212, MAIN, 'bob')]
    west.traffic.live_sessions = lambda: live
    west.agent.synchronize()
    body = dict(plan(h, node=east.id), timing='now')
    preview = call(h, 'set_server_access', **body)
    assert preview['remote_pending'] and preview['disconnect_count'] == 1
    assert preview['online_count'] == 1 and not preview['pending']
    result = call(h, 'set_server_access', **dict(body, preview=False, preview_token=preview['preview_token']))
    assert result['applied'] == 1 and result['remote_pending'] and not result['queued']
    assert not hook(west.traffic, 121)
    commands = []

    def run(*cmd, **kwargs):
        if cmd[:2] == ('occtl', 'disconnect'):
            commands.append(cmd)
            assert cmd == ('occtl', 'disconnect', 'id', '211')
            live.pop(0)
        return SimpleNamespace(returncode=0, stdout=json.dumps(live))

    west.agent.command = run
    west.agent.synchronize()
    assert len(commands) == 1 and [item['Username'] for item in live] == ['bob']
    assert 'alice' not in west.agent.PASSWD.read_text()
    assert 'bob' in west.agent.PASSWD.read_text()
    assert 'alice' in east.agent.PASSWD.read_text()


@pytest.mark.parametrize('change', ['second', 'route', 'both'])
def test_immediate_never_disconnects_reused_worker_after_grant_write(prepared, admin, change):
    """Two rows can have the same legacy minute key even on a recent occtl."""
    h = prepared
    commit_access(h, tunnels=[ONE, TWO])
    # Keep both starts in one minute without moving the test clock behind
    # the gateway heartbeat or the administrator's signed login.
    now = int(time.time()) + 1
    if now % 60 == 59:
        now += 1
    original = local_worker(19, ONE)
    original['raw_connected_at'] = now
    original['Connected at'] = time.strftime('%Y-%m-%d %H:%M', time.gmtime(now))
    h.inventory.return_value = [original]
    request = dict(plan(h, paths=[TWO]), timing='now')
    with patch.object(h.time, 'time', return_value=now):
        preview = post(admin, request)
    assert preview.status_code == 200 and preview.json['disconnect_count'] == 1
    replacement = dict(original)
    if change != 'route':
        replacement['raw_connected_at'] += 1
    if change != 'second':
        replacement.update(IP=IP[TWO], vhost=TWO)
    traffic = h.runpy.run_path(h.TRAFFIC)
    invoke = Mock(return_value=SimpleNamespace(returncode=0))
    facade = SimpleNamespace(run=invoke, TimeoutExpired=h.subprocess.TimeoutExpired)
    save = h.save_meta

    def switch_session(*args, **kwargs):
        save(*args, **kwargs)
        h.inventory.return_value = [replacement]

    confirmed = dict(request, preview=False, preview_token=preview.json['preview_token'])
    with patch.object(h.time, 'time', return_value=now + 1), patch.object(h, 'save_meta', side_effect=switch_session), \
            patch.dict(traffic, subprocess=facade), patch.object(h, 'read_tunnel_sessions', return_value=[replacement]):
        assert traffic['session_key'](original) == traffic['session_key'](replacement)
        response = post(admin, confirmed)
    assert response.status_code == 200 and response.json['sessions_pending']
    invoke.assert_not_called()
    assert h.load_meta()['users']['alice']['tunnel'] == TWO
