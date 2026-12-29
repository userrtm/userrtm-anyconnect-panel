"""Use real Flask routes, helper locks, panel-traffic hooks and isolated customer files."""
import json
import re
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from test_gateway_guard35 import BASE, HEADERS, NEW, admin
from test_restore_integration import load_module
from test_tunnel_policy import (IP, MAIN, ONE, TWO, assert_only, assign, call, card, connect,
                                customer, hub, installed, move, policy, publish, ref)


THREE = 'three.example.test'


@pytest.fixture
def fleet(hub):
    for name in ('bob', 'carol'):
        call(hub, 'add_user', username=name, password='fixture')
    assign(hub, ONE, 'alice')
    assign(hub, TWO, 'bob')
    hub.NETWORK.write_text(json.dumps({'primary_host': MAIN, 'subscription_base_url': BASE}))
    return hub


def payload(h, mode, tunnels=(), names=('alice',), preview=False):
    return {'mode': mode, 'tunnels': list(tunnels), 'preview': preview,
            'members': [ref(h, name) for name in names], 'revision': policy(h)['revision']}


def access(h, *args, **kwargs):
    body = payload(h, *args, **kwargs)
    if not body['preview']:
        review = call(h, 'set_tunnel_access', **dict(body, preview=True))
        body['preview_token'] = review['preview_token']
    return call(h, 'set_tunnel_access', **body)


def post(client, body, path='/api/tunnel-access'):
    return client.post(path, base_url=BASE, headers=HEADERS, json=body)


def user(h, name='alice'):
    return next(row for row in call(h, 'customers')['users'] if row['username'] == name)


def hosts(h, name='alice'):
    record = h.load_meta()['users'][name]
    routes = []
    for op, token in [('customer_profile', 'profile_token'), ('customer_setup', 'setup_token')]:
        details = call(h, op, token=record[token])
        routes.append([entry['host'] for entry in details['endpoints']])
    assert routes[0] == routes[1]
    return routes[0]


def enroll_third(h, monkeypatch, *, publish_now=True):
    entry = call(h, 'tunnel_enroll', domain=THREE, automatic=True, public_ip='9.9.9.9')
    reply = call(h, 'tunnel_sync', key=entry['key'], wireguard_key='D' * 43 + '=', forwarding_ready=True)
    monkeypatch.setitem(IP, THREE, reply['hub']['address'])
    if publish_now:
        publish(h, THREE)


def test_bulk_preview_is_read_only_skips_unchanged_and_never_exposes_secrets(fleet, admin):
    h = fleet
    before = h.META.read_bytes(), h.PASSWD.read_bytes(), h.TUNNEL.read_bytes()
    request = payload(h, 'add', [TWO], names=['alice', 'bob', 'carol'], preview=True)
    preview = post(admin, request)
    assert preview.status_code == 200 and preview.json['disconnect_count'] == 0
    changes = {row['username']: row for row in preview.json['changes']}
    assert set(changes) == {'alice', 'carol'}
    assert changes['alice']['before'] == [ONE] and changes['alice']['after'] == [ONE, TWO]
    assert not changes['alice']['before_all'] and not changes['alice']['after_all']
    assert changes['carol']['before'] == [] and changes['carol']['after'] == [TWO]
    assert (h.META.read_bytes(), h.PASSWD.read_bytes(), h.TUNNEL.read_bytes()) == before
    result = post(admin, dict(request, preview=False, preview_token=preview.json['preview_token']))
    assert result.status_code == 200 and result.json['revision'] == policy(h)['revision']
    assert (card(h, ONE)['count'], card(h, TWO)['count']) == (1, 3)
    assert h.PASSWD.read_bytes() == before[1]
    for record in h.load_meta()['users'].values():
        for key in ('profile_token', 'setup_token'):
            assert record[key] not in preview.text + result.text
    assert call(h, 'tunnel_key', gateway=ONE)['key'] not in preview.text + result.text
    assert post(admin, dict(request, preview=False, preview_token=preview.json['preview_token'])).status_code == 409


def test_secondary_only_change_and_replaced_account_invalidate_entire_request(fleet, admin):
    h = fleet
    old = payload(h, 'all', names=['alice', 'bob'])
    access(h, 'add', [TWO])
    before = h.META.read_bytes()
    assert user(h)['tunnel'] == ONE
    assert post(admin, old).json['code'] == 'tunnel_changed'
    stale = dict(old, revision=policy(h)['revision'])
    stale['members'][-1]['expected_profile'] = 'X' * 43
    assert post(admin, stale).json['code'] == 'tunnel_changed'
    assert h.META.read_bytes() == before


def test_selecting_all_is_dynamic_even_if_current_list_is_identical(fleet, monkeypatch):
    h = fleet
    access(h, 'selected', [ONE, TWO])
    preview = access(h, 'all', preview=True)
    change, = preview['changes']
    assert not change['before_all'] and change['after_all']
    assert set(change['before']) == set(change['after']) == {ONE, TWO}
    old_revision = policy(h)['revision']
    access(h, 'all')
    assert policy(h)['revision'] != old_revision
    assert h.load_meta()['users']['alice']['tunnel_all'] is True
    assert access(h, 'add', [ONE], preview=True)['changes'] == []
    enroll_third(h, monkeypatch, publish_now=False)
    assert not card(h, THREE)['eligible'] and not connect(h, 'alice', THREE)
    assert THREE not in hosts(h)
    planned = payload(h, 'all', names=['bob'])
    publish(h, THREE)
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'set_tunnel_access', **planned)
    assert not card(h, THREE)['managed'] and card(h, THREE)['eligible']
    assert card(h, THREE)['count'] == 1
    assert set(hosts(h)) == set(user(h)['tunnels']) == {ONE, TWO, THREE}
    assert user(h)['tunnel_all'] is True
    assert connect(h, 'alice', THREE) and not connect(h, 'bob', THREE)
    before = h.META.read_bytes()
    # A removal cannot silently broaden the account to general access or
    # bind an explicit list to an unmanaged entry.
    with pytest.raises(ValueError):
        access(h, 'remove', [ONE])
    assert h.META.read_bytes() == before


def test_remove_from_all_becomes_explicit_and_never_implies_general_access(fleet, monkeypatch):
    h = fleet
    access(h, 'all')
    access(h, 'remove', [TWO])
    assert_only(h, 'alice', ONE)
    assert not user(h)['tunnel_all'] and user(h)['tunnels'] == [ONE]
    enroll_third(h, monkeypatch)
    assert not connect(h, 'alice', THREE)
    with pytest.raises(ValueError):
        access(h, 'remove', [ONE])
    assert_only(h, 'alice', ONE)
    access(h, 'general')
    assert user(h)['tunnels'] == [] and not user(h)['tunnel_all']
    assert not connect(h, 'alice', ONE) and connect(h, 'alice', MAIN)
    assert set(hosts(h)).isdisjoint({ONE, TWO})


@pytest.mark.parametrize('mode', ['selected', 'all'])
def test_actual_ocserv_hook_validates_peer_domain_and_account(fleet, tmp_path, mode):
    h = fleet
    access(h, mode, [ONE, TWO] if mode == 'selected' else [])
    hook = load_module('multi_tunnel_hook', 'helper/panel-traffic')
    hook.NODE_CONFIG, hook.NODE_REGISTRY, hook.GRANTS = tmp_path / 'unused', h.NODES, tmp_path / 'grants'
    hook.runpy = SimpleNamespace(run_path=lambda _: vars(h))
    event = {'REASON': 'connect', 'USERNAME': 'alice', 'ID': '51', 'IP_REAL': IP[ONE], 'VHOST': ONE}
    assert hook.check_admission(event)
    assert hook.check_admission(dict(event, IP_REAL='::ffff:' + IP[TWO], VHOST=TWO.upper()))
    assert not hook.check_admission(dict(event, IP_REAL=IP[TWO]))
    assert not hook.check_admission(dict(event, IP_REAL=IP[MAIN], IP_REMOTE=IP[ONE]))
    assert not hook.check_admission(dict(event, IP_REAL='10.78.0.199'))
    assert not hook.check_admission(dict(event, IP_REAL='', REMOTE_HOSTNAME=ONE))
    assert not hook.check_admission(dict(event, USERNAME='bob'))
    call(h, 'disable_user', username='alice')
    assert not hook.check_admission(event)


def test_all_works_without_managed_policy_but_never_means_manual_or_general(hub):
    h = hub
    manual = 'manual.example.test'
    call(h, 'tunnel_enroll', domain=manual)
    registry = h.load_tunnels()
    registry['gateways'][manual]['applied'] = {'target': 'local', 'domain': manual}
    h.save_tunnels(registry)
    with pytest.raises(ValueError):
        access(h, 'selected', [ONE])
    access(h, 'all')
    assert set(hosts(h)) == {ONE, TWO}
    assert connect(h, 'alice', ONE) and connect(h, 'alice', TWO)
    assert not connect(h, 'alice', MAIN) and not connect(h, 'alice', MAIN, vhost=manual)
    assert not connect(h, 'alice', MAIN, vhost=ONE)
    assert not h.tunnel_allows(h.load_meta(), 'remote-node', {'username': 'alice', 'ingress_ip': IP[ONE]})
    assert 'alice' not in h.node_accounts()[0]
    registry = h.load_tunnels()
    for domain in (ONE, TWO):
        registry['gateways'][domain]['removing'] = True
    h.save_tunnels(registry)
    with pytest.raises(ValueError):
        hosts(h)
    assert not connect(h, 'alice', ONE) and not connect(h, 'alice', MAIN)


def test_second_authorized_gateway_cannot_bypass_shared_device_limit(fleet):
    h = fleet
    access(h, 'all', names=['bob'])
    assert user(h, 'bob')['max_same_clients'] == 1
    node = call(h, 'add_node', host='external.example.test', name='External')
    h.local_admission_inventory = lambda _: []
    result = call(h, 'sync_node', key=node['key'], checks={'admission': True, 'initial_workers': {}})
    assert 'bob' not in result['accounts']
    first = dict(event='connect', worker='81', grant='a' * 32, username='bob', ingress_ip=IP[ONE], vhost=ONE)
    second = dict(first, worker='82', grant='b' * 32, ingress_ip=IP[TWO], vhost=TWO)
    assert call(h, 'session_admission', admission=first)['allowed']
    assert not call(h, 'session_admission', admission=second)['allowed']
    assert call(h, 'session_admission', admission=dict(first, event='disconnect'))['allowed']
    assert call(h, 'session_admission', admission=second)['allowed']


@pytest.mark.parametrize('bad', [
    {'tunnel': ONE, 'tunnels': [TWO, ONE]}, {'tunnel': ONE, 'tunnels': [ONE, ONE]},
    {'tunnel': ONE, 'tunnel_all': True}, {'tunnel': '*'}, {'tunnels': [ONE, TWO]},
])
def test_invalid_saved_selection_cannot_turn_into_general_or_all(fleet, bad):
    h = fleet
    meta = h.load_meta()
    meta['users']['alice'].pop('tunnel')
    meta['users']['alice'].update(bad)
    h.save_meta(meta)
    assert not any(connect(h, 'alice', gateway) for gateway in (MAIN, ONE, TWO))
    with pytest.raises(ValueError):
        hosts(h)
    with pytest.raises(ValueError):
        h.create_backup()


def test_multi_and_all_obey_the_existing_admission_hook_guard(fleet):
    h = fleet
    h.tunnel_hook_ready = lambda: False
    before = h.META.read_bytes()
    for mode, keys in [('selected', [ONE, TWO]), ('all', [])]:
        with pytest.raises(ValueError, match='tunnel_hook'):
            access(h, mode, keys)
        options = {'tunnels': keys} if keys else {'tunnel_all': True}
        with pytest.raises(ValueError, match='tunnel_hook'):
            call(h, 'add_user', username='new', password='fixture', tunnel_revision=policy(h)['revision'], **options)
    assert h.META.read_bytes() == before


def test_legacy_group_edit_keeps_other_members_multi_and_future_access(fleet, monkeypatch):
    h = fleet
    access(h, 'selected', [ONE, TWO])
    access(h, 'all', names=['bob'])
    assign(h, TWO, 'alice', 'bob', 'carol', default=TWO)
    enroll_third(h, monkeypatch)
    assert hosts(h, 'alice') == [ONE, TWO]
    assert user(h, 'bob')['tunnel_all'] and connect(h, 'bob', THREE)
    assert_only(h, 'carol', TWO)
    assert policy(h)['default'] == TWO
    assert (card(h, ONE)['count'], card(h, TWO)['count'], card(h, THREE)['count']) == (2, 3, 1)


def test_personal_xml_and_mobile_setup_offer_only_authorized_addresses(fleet, admin, monkeypatch):
    h = fleet
    enroll_third(h, monkeypatch)
    access(h, 'selected', [TWO, ONE])
    account = h.load_meta()['users']['alice']
    assert account['tunnel'] == TWO and account['tunnels'] == [TWO, ONE]
    assert hosts(h) == [TWO, ONE]
    path = '/customer-profile/' + account['profile_token'] + '.xml'
    xml = admin.get(path, base_url=BASE)
    assert xml.status_code == 200
    entries = ET.fromstring(xml.data).findall('.//{*}HostEntry')
    assert [item.findtext('{*}HostAddress') for item in entries] == [TWO, ONE]
    for entry, alternate in zip(entries, [ONE, TWO]):
        assert [node.text for node in entry.findall('{*}BackupServerList/{*}HostAddress')] == [alternate]
    assert THREE not in xml.text and MAIN not in xml.text
    page = admin.get('/setup/' + account['setup_token'] + '?client=openconnect', base_url=BASE)
    assert page.status_code == 200
    assert re.findall(r'href="openconnect://([^"]+)" data-openconnect', page.text) == [TWO, ONE]
    assert not connect(h, 'alice', THREE) and THREE not in hosts(h)
    assert set(hosts(h, 'carol')).isdisjoint({ONE, TWO})
    assert_only(h, 'bob', TWO)


def test_existing_all_profile_gains_new_verified_address_and_backups_without_reissue(fleet, admin, monkeypatch):
    h = fleet
    access(h, 'all')
    path = '/customer-profile/' + ref(h, 'alice')['expected_profile'] + '.xml'
    enroll_third(h, monkeypatch, publish_now=False)
    assert THREE not in admin.get(path, base_url=BASE).text
    publish(h, THREE)
    profile = admin.get(path, base_url=BASE)
    assert profile.status_code == 200 and 'no-store' in profile.headers['Cache-Control']
    entries = ET.fromstring(profile.data).findall('.//{*}HostEntry')
    expected = {ONE, TWO, THREE}
    assert {row.findtext('{*}HostAddress') for row in entries} == expected
    for row in entries:
        backups = row.findall('{*}BackupServerList/{*}HostAddress')
        assert {node.text for node in backups} == expected - {row.findtext('{*}HostAddress')}


def test_selected_profile_fails_over_only_inside_selection_and_tracks_rename(fleet, monkeypatch):
    h = fleet
    enroll_third(h, monkeypatch)
    access(h, 'selected', [ONE, TWO])
    registry = h.load_tunnels()
    registry['gateways'][ONE]['error'] = 'public_timeout'
    h.save_tunnels(registry)
    routes = hosts(h)
    assert routes[0] == TWO and set(routes) <= {ONE, TWO}
    call(h, 'tunnel_domain', gateway=TWO, expected=registry['gateways'][TWO]['desired']['id'], domain=NEW)
    publish(h, TWO)
    assert NEW in hosts(h) and TWO not in hosts(h)
    assert connect(h, 'alice', TWO, vhost=NEW) and not connect(h, 'alice', TWO)
    registry = h.load_tunnels()
    del registry['gateways'][ONE], registry['gateways'][TWO]
    h.save_tunnels(registry)
    with pytest.raises(ValueError):
        hosts(h)
    assert not connect(h, 'alice', THREE) and not connect(h, 'alice', MAIN)


@pytest.mark.parametrize('options', [{'tunnels': [TWO, ONE]}, {'tunnel_all': True}, {'tunnel': TWO}])
def test_create_writes_the_requested_access_and_returns_only_private_links(fleet, admin, options):
    h = fleet
    request = dict(username='david', password='fixture', tunnel_revision=policy(h)['revision'], **options)
    result = post(admin, request, '/api/users')
    assert result.status_code == 201 and 'shared_profile_url' not in result.json
    assert 'fixture' not in result.text
    row = user(h, 'david')
    assert row['tunnel_all'] == bool(options.get('tunnel_all'))
    assert set(row['tunnels']) == set(hosts(h, 'david')) == ({TWO} if 'tunnel' in options else {ONE, TWO})
    assert not connect(h, 'david', MAIN)
    assert post(admin, dict(request, username='stale'), '/api/users').status_code == 409
    assert 'stale' not in h.users_list()


def test_reject_ambiguous_creation_and_unmanaged_routes_without_writes(fleet, admin, monkeypatch):
    h = fleet
    enroll_third(h, monkeypatch)
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    request = dict(username='invalid', password='fixture', tunnel_revision=policy(h)['revision'])
    for options in ({'tunnel': ONE, 'tunnels': [TWO]}, {'tunnels': [ONE], 'tunnel_all': True},
                    {'tunnel': '*'}, {'tunnels': [ONE, ONE]}, {'tunnels': [THREE]}, {'tunnel_all': 'true'}):
        assert post(admin, {**request, **options}, '/api/users').status_code in (400, 409)
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == before


def test_bulk_access_validates_csrf_mode_members_and_targets(fleet, admin):
    h = fleet
    before = h.META.read_bytes()
    request = payload(h, 'selected', [ONE, TWO])
    assert admin.post('/api/tunnel-access', json=request, base_url=BASE).json['code'] == 'invalid_csrf'
    for extra in ({'members': []}, {'members': request['members'] * 2}, {'tunnels': []},
                  {'tunnels': [ONE, ONE]}, {'tunnels': [ONE, 'missing.test']}, {'tunnels': ['*']},
                  {'preview': 'false'}, {'mode': 'unknown'}, {'mode': 'all'}, {'mode': 'general'},
                  {'revision': None}, {'unexpected': 'extra'}):
        assert post(admin, {**request, **extra}).status_code in (400, 409)
    assert h.META.read_bytes() == before


@pytest.mark.parametrize('pending', [False, True])
def test_preview_then_commit_disconnects_only_workers_excluded_by_change(fleet, admin, pending):
    h = fleet
    access(h, 'add', [TWO])
    rows = [{'Username': name, 'ID': i, 'State': 'connected', 'vhost': via, 'Remote IP': IP[via]}
            for i, (name, via) in enumerate([('alice', ONE), ('alice', TWO), ('bob', TWO)], 41)]
    rows.append({'Username': 'alice', 'ID': 44, 'State': 'pre-auth', 'Remote IP': IP[TWO]})
    commands = []

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        assert args == ['occtl', 'disconnect', 'id', '42']
        assert h.load_meta()['users']['alice']['tunnel'] == ONE
        commands.append(args)
        if not pending:
            rows[:] = [row for row in rows if row['ID'] != 42]
        return SimpleNamespace(returncode=0)

    h.run = control
    before = h.META.read_bytes()
    request = payload(h, 'remove', [TWO], preview=True)
    preview = post(admin, request)
    assert preview.json['disconnect_count'] == 1
    assert not commands and h.META.read_bytes() == before
    result = post(admin, dict(request, preview=False, preview_token=preview.json['preview_token']))
    assert result.status_code == 200 and bool(result.json.get('sessions_pending')) == pending
    assert '_check_closed' not in result.json and len(commands) == 1
    assert connect(h, 'alice', ONE) and not connect(h, 'alice', TWO) and connect(h, 'bob', TWO)


def test_read_failure_blocks_entire_bulk_edit(fleet):
    h = fleet
    before = h.META.read_bytes()
    h.run = lambda *a, **k: SimpleNamespace(returncode=1, stdout='')
    with pytest.raises(ValueError, match='tunnel_sessions'):
        access(h, 'selected', [ONE, TWO], names=['alice', 'bob'])
    assert h.META.read_bytes() == before


def test_all_to_general_waits_for_both_public_and_private_workers(fleet, monkeypatch):
    h = fleet
    enroll_third(h, monkeypatch)
    access(h, 'all')
    rows = [{'Username': 'alice', 'ID': i, 'State': 'connected', 'vhost': via, 'IP': IP[via]}
            for i, via in enumerate([THREE, ONE], 31)]

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        pytest.fail('A move must never issue an occtl disconnect')

    h.run = control
    preview = access(h, 'general', preview=True)
    assert preview['disconnect_count'] == 0 and not preview['changes']
    assert preview['pending'][0]['sessions'] == 2
    assert len(rows) == 2
    assert access(h, 'general')['queued'] == 1
    assert [row['ID'] for row in rows] == [31, 32]
    assert connect(h, 'alice', THREE) and connect(h, 'alice', ONE)
    assert h.load_meta()['users']['alice']['tunnel_all']


def test_backup_restore_preserves_all_selected_and_legacy_single_move(fleet, tmp_path):
    h = fleet
    access(h, 'selected', [ONE, TWO])
    access(h, 'all', names=['bob'])
    _, archive = h.create_backup(tmp_path / 'access.zip')
    move(h, 'alice', TWO)
    move(h, 'bob', TWO)
    for name in ('alice', 'bob'):
        assert_only(h, name, TWO)
        assert not connect(h, name, ONE)

    def stopped_host(args, **kw):
        if args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        assert args[0] == 'ocserv'
        return SimpleNamespace(returncode=0)

    h.run = stopped_host
    assert h.apply_backup_archive(archive)['restored']
    assert hosts(h) == [ONE, TWO] and h.load_meta()['users']['bob']['tunnel_all'] is True
    assert connect(h, 'bob', ONE) and not connect(h, 'bob', MAIN)
