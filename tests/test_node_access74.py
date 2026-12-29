"""Isolated node policies using real helper locks, sync snapshots and connection hooks."""
import json
import time
from types import SimpleNamespace

import pytest

from test_gateway_guard35 import BASE, HEADERS, admin
from test_tunnel_policy import ONE, TWO, IP, MAIN, call, hub, customer, installed, assign
from test_session_admission import gated, fleet, hook


def enroll(h, name, private=False, port=443, *, report=False):
    node = call(h, 'add_node', name=name, host=name + '.example.test', port=port, private=private)
    h.local_admission_inventory = lambda _: []
    sync(h, node, report=report)
    return node


def sync(h, node, *, report=True):
    opts = dict(key=node['key'], checks={'admission': True}, certificate_expires=int(time.time()) + 3600,
                vpn_ready=True)
    data = call(h, 'sync_node', **opts)
    acknowledged = call(h, 'sync_node', revision=data['revision'], **opts)
    assert acknowledged['accounts'] is None
    if report:
        usage = dict(usage_ticket=acknowledged['usage_ticket'], available=True, users={}, session_control=True,
                     sampled_at=int(time.time()), sample_time=int(time.monotonic() * 1000))
        assert call(h, 'node_usage', key=node['key'], usage=usage)['received']
    return data['accounts']


def plan(h, mode, ids=(), users=('alice',), **extra):
    return dict(revision=call(h, 'node_access')['revision'], mode=mode, nodes=list(ids),
                members=list(users), preview=True, **extra)


def apply(h, mode, *args, **kwargs):
    req = plan(h, mode, *args, **kwargs)
    preview = call(h, 'set_node_access', **req)
    return call(h, 'set_node_access', **dict(req, preview=False, preview_token=preview['preview_token']))


def details(h, name='alice'):
    row = h.load_meta()['users'][name]
    actual = call(h, 'customer_profile', token=row['profile_token'])
    setup = call(h, 'customer_setup', token=row['setup_token'])
    assert actual['endpoints'] == setup['endpoints']
    return actual


@pytest.fixture
def acl(hub):
    h = hub
    h.NETWORK.write_text(json.dumps({'primary_host': MAIN, 'subscription_base_url': BASE}))
    east = enroll(h, 'east', private=True, port=9443, report=True)
    west = enroll(h, 'west', report=True)
    return h, east, west


def test_private_enrollment_preview_confirm_and_no_general_leak(acl, admin):
    h, east, west = acl
    key, other = east['id'], west['id']
    assert sync(h, east) == {}
    assert 'alice' in sync(h, west)
    with pytest.raises(ValueError, match='tunnel_private'):
        call(h, 'route_nodes', active=key, standby='')
    before = h.META.read_bytes(), h.NODES.read_bytes(), h.PASSWD.read_bytes()
    path = '/api/nodes/access'
    view = admin.get(path, base_url=BASE)
    assert view.status_code == 200 and view.json['customers'][0]['general']
    req = plan(h, 'selected', [key])
    assert admin.post(path, base_url=BASE, json=req).status_code == 400
    post = lambda data: admin.post(path, base_url=BASE, headers=HEADERS, json=data)
    resp = post(req)
    assert resp.status_code == 200 and resp.json['changes'][0]['after'] == [key]
    assert resp.json['changes'][0]['before_general'] and not resp.json['changes'][0]['after_general']
    assert east['key'] not in view.text + resp.text
    assert h.load_meta()['users']['alice']['profile_token'] not in view.text + resp.text
    assert before == (h.META.read_bytes(), h.NODES.read_bytes(), h.PASSWD.read_bytes())
    commit = dict(req, preview=False, preview_token=resp.json['preview_token'])
    assert post(dict(commit, nodes=[other])).status_code == 409
    assert post(commit).status_code == 200
    assert post(commit).status_code == 409
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username':'alice', 'ingress_ip': IP[MAIN]})
    assert not h.tunnel_allows(h.load_meta(), other, {'username': 'alice'})
    assert h.tunnel_allows(h.load_meta(), key, {'username': 'alice'})
    assert 'alice' in sync(h, east) and 'alice' not in sync(h, west)
    assert details(h)['tunnel_domain'] == 'east.example.test:9443'
    assert h.PASSWD.read_bytes() == before[2]
    cards = {n['id']: n for n in call(h, 'nodes')['nodes']}
    assert cards[key]['count'] == 1 and cards[other]['count'] == 0
    assert all(n['status'] == 'ready' for n in cards.values())
    with pytest.raises(ValueError, match='node_in_use'):
        call(h, 'remove_node', id=key)
    with pytest.raises(ValueError, match='node_required'):
        apply(h, 'remove', [key])


def test_mixed_grants_with_shared_limit_and_no_host_fallback(acl):
    h, east, west = acl
    key, other = east['id'], west['id']
    assign(h, ONE, 'alice')
    apply(h, 'add', [key])
    assert [ep['host'] for ep in details(h)['endpoints']] == [ONE, 'east.example.test']
    assert 'alice' in sync(h, east) and not sync(h, west)
    for via, ok in [(ONE, True), (TWO, False), (MAIN, False)]:
        assert h.tunnel_allows(h.load_meta(), 'local', {'username':'alice', 'ingress_ip':IP[via], 'vhost':via}) == ok
    apply(h, 'add', ['local'])
    for via, ok in [(ONE, True), (TWO, False), (MAIN, True)]:
        assert h.tunnel_allows(h.load_meta(), 'local', {'username':'alice', 'ingress_ip':IP[via], 'vhost':via}) == ok
    apply(h, 'transfer', [key, other])
    assert set(details(h)['tunnel_domains']) == {MAIN, ONE, 'west.example.test'}
    assert not sync(h, east) and 'alice' in sync(h, west)
    apply(h, 'remove', [other, 'local'])
    assert [ep['host'] for ep in details(h)['endpoints']] == [ONE]
    assert not sync(h, west)
    assert not sync(h, east)


def test_all_nodes_is_dynamic_not_local_and_detach_stays_explicit(acl):
    h, east, west = acl
    apply(h, 'all')
    for node in (east, west):
        assert 'alice' in sync(h, node)
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username':'alice', 'ingress_ip':IP[MAIN]})
    next_node = enroll(h, 'new', private=True)
    assert 'alice' in sync(h, next_node)
    assert len(details(h)['endpoints']) == 3
    apply(h, 'remove', [next_node['id']])
    assert not sync(h, next_node)
    added = enroll(h, 'later', private=True)
    assert not sync(h, added)
    assert set(details(h)['tunnel_domains']) == {'east.example.test:9443', 'west.example.test'}


def test_dynamic_private_switch_excludes_shared_profiles_and_keeps_assignments(acl):
    h, east, west = acl
    w = west['id']
    call(h, 'route_nodes', active=w, standby='')
    with pytest.raises(ValueError, match='node_in_use'):
        apply(h, 'private', [w], users=[], private=True)
    call(h, 'route_nodes', active='', standby='')
    apply(h, 'private', [w], users=[], private=True)
    assert not sync(h, west)
    assert all(e['host'] != 'west.example.test' for e in details(h)['endpoints'])
    apply(h, 'private', [w], users=[], private=False)
    assert 'alice' in sync(h, west)


def test_real_agent_rejects_stale_credentials_and_maintenance_preserves_workers(gated):
    h, local, (east, west), web = gated
    h.VPN_DOMAIN.write_text(MAIN)
    h.CONFIG.write_text(f'tcp-port = 443\nconnect-script = {h.TRAFFIC}\n')
    h.tunnel_hook_ready = lambda: True
    h.run = lambda *a, **k: SimpleNamespace(returncode=0, stdout='[]')
    for node in (east, west):
        node.agent.synchronize()
    assert hook(west.traffic, 20)
    req = plan(h, 'selected', [east.id])
    preview = call(h, 'set_node_access', **req)
    assert preview['disconnect_count'] == 0 and not preview['changes']
    assert [(r['username'], r['sessions']) for r in preview['pending']] == [('alice', 1)]
    assert hook(west.traffic, 20, event='disconnect')
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'set_node_access', **dict(req, preview=False, preview_token=preview['preview_token']))
    apply(h, 'selected', [east.id])
    assert 'alice' in west.agent.PASSWD.read_text()
    assert not hook(west.traffic, 21)
    assert not hook(local, 22)
    assert hook(east.traffic, 23)
    for node in (east, west):
        node.agent.synchronize()
    assert 'alice' not in west.agent.PASSWD.read_text()
    assert 'alice' in east.agent.PASSWD.read_text()
    west.agent.synchronize()  # Acknowledge the new, smaller snapshot before targeting it.
    apply(h, 'add', [west.id])
    west.agent.synchronize()
    assert not hook(west.traffic, 24)
    call(h, 'node_settings', id=east.id, maintenance=True)
    assert 'alice' in h.node_accounts(east.id)[0]
    assert hook(east.traffic, 23, event='disconnect')
    assert not hook(east.traffic, 25)
    assert hook(west.traffic, 26)
    assert not hook(east.traffic, 27, name='bob')


def test_malformed_duplicate_stale_and_offline_targets_never_commit(acl):
    h, east, west = acl
    request = plan(h, 'selected', [east['id']])
    before = h.META.read_bytes()
    for delta in ({'nodes': []}, {'nodes': [east['id'], east['id']]}, {'nodes':['f'*24]},
                  {'preview':False}, {'members':['alice','alice']}, {'members':['alice', 'missing']},
                  {'revision':'stale'}, {'mode':'unknown'}):
        with pytest.raises(ValueError):
            call(h, 'set_node_access', **dict(request, **delta))
    preview = call(h, 'set_node_access', **request)
    registry = h.load_nodes()
    registry['nodes'][east['id']]['last_seen'] = 1
    h.save_nodes(registry)
    with pytest.raises(ValueError, match='node_unavailable'):
        call(h, 'set_node_access', **dict(request, preview=False, preview_token=preview['preview_token']))
    assert before == h.META.read_bytes()


def test_preserve_link_limit_and_traffic_on_assignment_and_validate_backup(acl, tmp_path):
    h, east, west = acl
    before = h.load_meta()['users']['alice']
    apply(h, 'selected', [east['id']])
    after = h.load_meta()['users']['alice']
    assert {k: v for k,v in after.items() if k != 'nodes'} == before
    _, archive = h.create_backup(tmp_path/'node-access.zip')
    h.validate_backup_archive(archive)
    meta = h.load_meta()
    meta['users']['alice']['nodes'] = ['a'*24]
    h.save_meta(meta)
    with pytest.raises(ValueError, match='node_invalid'):
        h.create_backup(tmp_path/'bad-node-access.zip')


def test_expired_preview_and_changed_membership_require_new_confirmation(acl, monkeypatch):
    h, east, west = acl
    payload = plan(h, 'selected', [east['id']])
    preview = call(h, 'set_node_access', **payload)
    request = dict(payload, preview=False, preview_token=preview['preview_token'])
    before = h.META.read_bytes()
    with monkeypatch.context() as clock:
        clock.setattr(h.time, 'time', lambda: preview['expires_at'] + 1)
        reg = h.load_nodes()
        for item in reg['nodes'].values():
            item['last_seen'] = int(h.time.time())
        h.save_nodes(reg)
        with pytest.raises(ValueError, match='node_changed'):
            call(h, 'set_node_access', **request)
    assert h.META.read_bytes() == before
    meta = h.load_meta()
    meta['users']['alice']['profile_token'] = 'y' * 43
    h.save_meta(meta)
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'set_node_access', **request)


def test_local_creation_and_mixed_permissions_without_replacing_tunnel_default(acl):
    h, east, west = acl
    assign(h, ONE, 'alice', default=ONE)
    key = east['id']
    call(h, 'add_user', username='jack', password='fixture', nodes=[key], tunnel='')
    call(h, 'add_user', username='mixed', password='fixture', nodes=[key], tunnel=ONE)
    call(h, 'add_user', username='native', password='fixture', nodes=['local'])
    call(h, 'add_user', username='normal', password='fixture')
    assert details(h, 'jack')['tunnel_domain'] == 'east.example.test:9443'
    assert details(h, 'mixed')['tunnel_domains'] == [ONE, 'east.example.test:9443']
    assert [ep['host'] for ep in details(h, 'native')['endpoints']] == [MAIN]
    assert [ep['host'] for ep in details(h, 'normal')['endpoints']] == [ONE]
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username':'native', 'ingress_ip': IP[ONE]})
    assert h.tunnel_allows(h.load_meta(), 'local', {'username':'native', 'ingress_ip': IP[MAIN]})
    assert not h.tunnel_allows(h.load_meta(), key, {'username': 'native'})
    with pytest.raises(ValueError, match='node_invalid'):
        call(h, 'add_user', username='invalid', password='fixture', node_all=True, nodes=[key])


@pytest.mark.parametrize('bad_status', ['expired', 'disabled', 'past_due'])
def test_account_lifecycle_always_takes_priority_over_mixed_grants(acl, bad_status):
    h, east, west = acl
    assign(h, ONE, 'alice')
    apply(h, 'add', [east['id'], 'local'])
    meta = h.load_meta()
    row = meta['users']['alice']
    if bad_status == 'past_due':
        row['expires_at'] = int(time.time()) - 1
    else:
        row['status'] = bad_status
    h.save_meta(meta)
    for endpoint in [MAIN, ONE]:
        assert not h.tunnel_allows(meta, 'local', {'username':'alice', 'ingress_ip':IP[endpoint], 'vhost':endpoint})
    assert not h.tunnel_allows(meta, east['id'], {'username': 'alice'})
    data = sync(h, east)
    assert 'alice' not in data or (bad_status == 'past_due' and data['alice'][1] < time.time())
    with pytest.raises(ValueError):
        details(h)


def test_bulk_permissions_are_atomic_and_credential_snapshots_match_per_node(acl):
    h, east, west = acl
    meta = h.load_meta()
    names = [f'client{index}' for index in range(1200)]
    with h.PASSWD.open('a') as f:
        for i, name in enumerate(names):
            meta['users'][name] = {'profile_token': 'x' * 43, 'status': 'active', 'max_same_clients': i%3 + 1}
            f.write(f'{name}:*:$6$example$accountOne\n')
    h.save_meta(meta)
    sync(h, west)
    previous = h.PASSWD.read_bytes()
    apply(h, 'selected', [east['id']], users=names)
    assert set(sync(h, east)) == set(names)
    assert set(sync(h, west)) == {'alice'}
    apply(h, 'transfer', [east['id'], west['id']], users=names[:600])
    remote = h.load_nodes()['nodes']
    revisions = h.node_revisions(remote)
    for key in remote:
        assert revisions[key] == h.node_accounts(key)[1]
    assert set(sync(h, east)) == set(names[600:])
    assert set(sync(h, west)) == {'alice', *names[:600]}
    assert h.PASSWD.read_bytes() == previous


def test_stale_agent_legacy_cannot_receive_private_credentials(acl):
    h, east, west = acl
    apply(h, 'selected', [east['id']])
    sync(h, east)
    reg = h.load_nodes()
    reg['nodes'][east['id']].pop('admission')
    h.save_nodes(reg)
    assert 'alice' not in call(h, 'sync_node', key=east['key'])['accounts']
    with pytest.raises(ValueError, match='tunnel_update_nodes'):
        apply(h, 'general')
    h.META.unlink()
    h.TUNNEL.unlink()
    with pytest.raises(RuntimeError, match='Missing node customer metadata'):
        call(h, 'sync_node', key=west['key'])


def test_selective_authorization_preserves_live_tunnel_and_other_accounts(acl):
    h, east, west = acl
    assign(h, ONE, 'alice')
    calls = []
    workers = [{'Username':'alice', 'ID':'31', 'IP':IP[ONE], 'State':'connected', 'vhost':ONE},
               {'Username':'bob', 'ID':'32', 'IP':IP[MAIN], 'State':'connected'}]
    def run(args, **kw):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps(workers))
    h.run = run
    apply(h, 'add', [east['id']])
    assert not h.incompatible_tunnel_sessions(h.load_meta(), h.load_tunnels()['gateways'])
    assert all('disconnect' not in args for args in calls)
    assert 'alice' in sync(h, east)
    assert not sync(h, west)
    assert h.PASSWD.read_text().startswith('alice:*:')


def test_general_reset_cannot_leave_empty_profile(acl):
    h, east, west = acl
    apply(h, 'selected', [east['id']])
    h.TUNNEL.unlink()
    h.NETWORK.write_text(json.dumps({'primary_host':'', 'backup_host':'', 'subscription_base_url': BASE}))
    before = h.META.read_bytes()
    with pytest.raises(ValueError, match='node_required'):
        apply(h, 'general')
    assert before == h.META.read_bytes()
