"""Automatic hub access policies with isolated customer files, SQLite and actual helper locking."""
import hashlib
import io
import json
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from test_customer_integrity import customer, installed


ONE, TWO = 'one.example.test', 'two.example.test'
MAIN = 'main.example.test'
IP = {ONE: '10.78.0.2', TWO: '10.78.0.3', MAIN: '192.0.2.14'}


def call(h, op, **args):
    return h.locked_action({'op': op, **args})


@pytest.fixture
def hub(customer):
    h = customer
    h.VPN_DOMAIN.write_text(MAIN)
    h.PASSWD.write_text('alice:*:$6$example$accountOne\n')
    h.CONFIG.write_text(f'tcp-port = 443\nudp-port = 443\nconnect-script = {h.TRAFFIC}\n'
                        f'disconnect-script = {h.TRAFFIC}\n')
    h.HUB_CONFIG.write_text(json.dumps({'endpoint': MAIN + ':51821', 'public_key': 'C' * 43 + '=',
                                        'tcp_port': 443, 'udp_port': 443}))
    h.tunnel_hook_ready = lambda: True
    h.snapshot(h.load_meta())  # Upgrade the original customer’s personal links.
    for domain, address, pub in ((ONE, '8.8.8.8', 'A'), (TWO, '1.1.1.1', 'B')):
        enrollment = call(h, 'tunnel_enroll', domain=domain, automatic=True, public_ip=address)
        call(h, 'tunnel_sync', key=enrollment['key'], wireguard_key=pub * 43 + '=', forwarding_ready=True)
        publish(h, domain)
    return h


def publish(h, domain):
    """Simulate the hub acknowledging a verified domain, without DNS or a real service."""
    registry = h.load_tunnels()
    item = registry['gateways'][domain]
    assert item['hub_address'] == IP[domain]
    item['applied'] = item['desired']
    item['progress']['completed_at'] = int(time.time())
    h.save_tunnels(registry)


def ref(h, name):
    return {'username': name, 'expected_profile': h.load_meta()['users'][name]['profile_token']}


def policy(h):
    return call(h, 'tunnel_policy')


def card(h, gateway):
    return next(row for row in policy(h)['gateways'] if row['id'] == gateway)


def assign(h, gateway, *names, default='', managed=True):
    body = dict(gateway=gateway, managed=managed, members=[ref(h, name) for name in names],
                default=default, revision=policy(h)['revision'])
    result = call(h, 'set_tunnel_policy', **body)
    if result.get('review_required'):
        return call(h, 'set_tunnel_policy', **body, preview_token=result['preview_token'])
    return result


def move(h, name, gateway):
    body = dict(ref(h, name), tunnel=gateway, revision=policy(h)['revision'])
    result = call(h, 'set_user_tunnel', **body)
    if result.get('review_required'):
        return call(h, 'set_user_tunnel', **body, preview_token=result['preview_token'])
    return result


def connect(h, name, via, *, vhost=None):
    return call(h, 'session_admission', admission={
        'event': 'connect', 'worker': '71', 'grant': 'f' * 32, 'username': name,
        'ingress_ip': IP[via], 'vhost': vhost or via,
    })['allowed']


def assert_only(h, name, domain):
    account = h.load_meta()['users'][name]
    for action, field in [('customer_profile', 'profile_token'), ('customer_setup', 'setup_token')]:
        result = call(h, action, token=account[field])
        assert [(entry['host'], entry['port']) for entry in result['endpoints']] == [(domain, 443)]


def test_existing_customers_opt_in_and_both_directions_are_enforced_without_nodes(hub):
    h = hub
    call(h, 'add_user', username='bob', password='fixture')
    assert connect(h, 'alice', ONE) and connect(h, 'bob', ONE)
    assert not card(h, ONE)['managed']
    assign(h, ONE, 'alice')
    assert card(h, ONE)['managed'] and card(h, ONE)['count'] == 1
    assert_only(h, 'alice', ONE)
    assert connect(h, 'alice', ONE)
    assert not connect(h, 'alice', TWO)
    assert not connect(h, 'alice', MAIN)
    assert not connect(h, 'alice', MAIN, vhost=ONE)
    assert not connect(h, 'alice', ONE, vhost=TWO)
    assert not connect(h, 'bob', ONE)
    assert connect(h, 'bob', MAIN) and connect(h, 'bob', TWO)
    bob = h.load_meta()['users']['bob']
    for details in (call(h, 'profile'), call(h, 'customer_profile', token=bob['profile_token']),
                    call(h, 'customer_setup', token=bob['setup_token'])):
        hosts = {ep['host'] for ep in details['endpoints']}
        assert ONE not in hosts
        assert MAIN in hosts
    listed = call(h, 'customers')
    assert listed['tunnel_policy'] == policy(h)
    alice = next(user for user in listed['users'] if user['username'] == 'alice')
    assert (alice['tunnel'], alice['tunnel_domain']) == (ONE, ONE)


def test_more_than_ten_customers_can_use_one_gateway_and_device_limits_are_separate(hub):
    h = hub
    assign(h, ONE, 'alice', default=ONE)
    for i in range(12):
        call(h, 'add_user', username=f'paid{i}', password='fixture', max_same_clients=10)
    call(h, 'disable_user', username='alice')
    assert card(h, ONE)['count'] == 13
    assert not connect(h, 'alice', ONE)
    with pytest.raises(ValueError, match='tunnel_required'):
        call(h, 'add_user', username='unassigned', tunnel='', password='fixture')
    assert 'unassigned' not in h.users_list()
    assert_only(h, 'paid11', ONE)
    call(h, 'enable_user', username='alice')
    assert_only(h, 'alice', ONE)
    assign(h, TWO, default=TWO)
    call(h, 'add_user', username='next', password='fixture')
    assert_only(h, 'next', TWO)
    assert not connect(h, 'next', ONE)
    assert (card(h, ONE)['count'], card(h, TWO)['count']) == (13, 1)
    move(h, 'next', ONE)
    assert_only(h, 'next', ONE)
    assert card(h, ONE)['count'] == 14
    assert h.load_meta()['users']['paid11']['max_same_clients'] == 10


def test_bulk_transfer_is_explicit_atomic_and_keeps_other_members(hub):
    h = hub
    assign(h, ONE, 'alice', default=ONE)
    for name in ('bob', 'carol'):
        call(h, 'add_user', username=name, password='fixture')
    assign(h, TWO, 'carol', default=TWO)
    before = h.META.read_bytes()
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'set_tunnel_policy', gateway=TWO, managed=True, default=TWO, revision=policy(h)['revision'],
             members=[ref(h, 'carol'), ref(h, 'bob'), dict(ref(h, 'alice'), expected_profile='X' * 43)])
    assert h.META.read_bytes() == before
    # A bulk move must never release the receiving group's existing customers by omission.
    with pytest.raises(ValueError, match='tunnel_in_use'):
        assign(h, TWO, 'bob', default=TWO)
    assert h.META.read_bytes() == before
    assign(h, TWO, 'bob', 'carol', default=TWO)
    assert_only(h, 'alice', ONE)
    assert_only(h, 'bob', TWO)
    assert_only(h, 'carol', TWO)
    assert (card(h, ONE)['count'], card(h, TWO)['count']) == (1, 2)


def test_concurrent_admin_forms_are_serialized_and_stale_group_is_rejected(hub):
    h = hub
    call(h, 'add_user', username='bob', password='fixture')
    revision = policy(h)['revision']
    barrier = threading.Barrier(2)

    def enroll(name):
        member = ref(h, name)
        barrier.wait(timeout=5)
        try:
            call(h, 'set_tunnel_policy', gateway=ONE, managed=True, default=ONE, revision=revision,
                 members=[member])
        except ValueError as exc:
            assert str(exc) == 'tunnel_changed'
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(enroll, ('alice', 'bob'))) == 1
    assert card(h, ONE)['count'] == 1
    assert sum(row.get('tunnel') == ONE for row in h.load_meta()['users'].values()) == 1


def test_swapping_members_invalidates_open_form_even_when_counts_match(hub):
    h = hub
    call(h, 'add_user', username='bob', password='fixture')
    assign(h, ONE, 'alice')
    old = assign(h, TWO, 'bob')
    move(h, 'alice', TWO)
    new = move(h, 'bob', ONE)
    assert new['gateways'] == old['gateways'] and new['revision'] != old['revision']
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'set_user_tunnel', **ref(h, 'alice'), tunnel='', revision=old['revision'])
    assert_only(h, 'alice', TWO)
    assert_only(h, 'bob', ONE)


def test_transfer_retains_links_and_prevents_stale_form_from_moving_replacement(hub):
    h = hub
    assign(h, ONE, 'alice')
    old = ref(h, 'alice')
    stale = policy(h)['revision']
    assign(h, TWO, default=TWO)
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'set_user_tunnel', **old, tunnel=TWO, revision=stale)
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'add_user', username='stale', password='fixture', tunnel=ONE, tunnel_revision=stale)
    meta = h.load_meta()
    before = meta['users']['alice']
    password_file = h.PASSWD.read_bytes()
    h.issue_web_login_code(meta, before, h.users_list()['alice'])
    assert before['web_login_codes']
    move(h, 'alice', TWO)
    after = h.load_meta()['users']['alice']
    assert all(before[key] == after[key] for key in ('profile_token', 'setup_token', 'max_same_clients'))
    assert h.PASSWD.read_bytes() == password_file and not after.get('web_login_codes')
    assert (card(h, ONE)['count'], card(h, TWO)['count']) == (0, 1)
    assert_only(h, 'alice', TWO)
    assert connect(h, 'alice', TWO) and not connect(h, 'alice', ONE)
    call(h, 'delete_user', **old)
    assert card(h, TWO)['count'] == 0
    call(h, 'add_user', username='alice', password='fixture', tunnel=ONE)
    assert ref(h, 'alice') != old
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'set_user_tunnel', **old, tunnel=TWO, revision=policy(h)['revision'])
    assert_only(h, 'alice', ONE)
    assert not connect(h, 'alice', TWO)


def test_no_implicit_release_or_force_removal_of_protected_tunnel(hub):
    h = hub
    assign(h, ONE, 'alice')
    with pytest.raises(ValueError, match='tunnel_in_use'):
        assign(h, ONE)
    with pytest.raises(ValueError, match='tunnel_in_use'):
        assign(h, ONE, managed=False)
    for force in (False, True):
        with pytest.raises(ValueError, match='tunnel_in_use'):
            call(h, 'tunnel_remove', gateway=ONE, force=force)
    assert_only(h, 'alice', ONE)
    move(h, 'alice', '')
    assert card(h, ONE)['count'] == 0
    assert not connect(h, 'alice', ONE)
    assert connect(h, 'alice', MAIN)
    assign(h, ONE, managed=False)
    assert connect(h, 'alice', ONE)


def test_no_enrollment_before_hook_or_verified_gateway_is_ready(hub):
    h = hub
    h.tunnel_hook_ready = lambda: False
    assert not policy(h)['hook_ready']
    with pytest.raises(ValueError, match='tunnel_hook'):
        assign(h, ONE, 'alice')
    h.tunnel_hook_ready = lambda: True
    registry = h.load_tunnels()
    registry['gateways'][ONE].pop('applied')
    h.save_tunnels(registry)
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        assign(h, ONE, 'alice')
    assert not h.load_meta()['users']['alice'].get('tunnel')


def test_stale_gateway_cannot_receive_new_customers_or_trigger_fallback(hub):
    h = hub
    assign(h, ONE, 'alice', default=ONE)
    registry = h.load_tunnels()
    registry['gateways'][ONE]['last_seen'] -= h.NODE_HEARTBEAT_MAX_AGE + 1
    h.save_tunnels(registry)
    assert not card(h, ONE)['ready']
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        call(h, 'add_user', username='bob', password='fixture')
    assert 'bob' not in h.users_list() and 'bob' not in h.load_meta()['users']
    assert_only(h, 'alice', ONE)
    assert not connect(h, 'alice', TWO)


def test_pending_domain_keeps_verified_name_and_rename_follows_registration(hub):
    h = hub
    assign(h, ONE, 'alice', default=ONE)
    applied = call(h, 'tunnel_status', gateway=ONE)['applied']
    new = 'renamed.example.test'
    call(h, 'tunnel_domain', gateway=ONE, expected=applied['id'], domain=new)
    assert_only(h, 'alice', ONE)
    publish(h, ONE)
    assert card(h, ONE)['domain'] == new and card(h, ONE)['count'] == 1
    assert policy(h)['default'] == ONE
    assert_only(h, 'alice', new)
    assert connect(h, 'alice', ONE, vhost=new)
    assert not connect(h, 'alice', TWO, vhost=new)


def test_assigned_customer_excluded_from_node_sync_even_with_old_valid_credentials(hub):
    h = hub
    node = call(h, 'add_node', host='east.example.test', name='East')
    h.local_admission_inventory = lambda _: []
    sync = call(h, 'sync_node', key=node['key'], checks={'admission': True, 'initial_workers': {}})
    credential = sync['accounts']['alice'][0]
    epoch = sync['usage_epoch']
    proof = hashlib.sha256(f'{epoch}\0\0{credential}'.encode()).hexdigest()
    admission = {'event': 'connect', 'worker': '12', 'grant': '2' * 32,
                 'username': 'alice', 'proof': proof}
    assert call(h, 'node_admission', key=node['key'], admission=admission)['allowed']
    release = dict(admission, event='disconnect')
    assert call(h, 'node_admission', key=node['key'], admission=release)['allowed']
    usage = dict(usage_ticket=sync['usage_ticket'], available=True, users={}, session_control=True,
                 sampled_at=int(time.time()), sample_time=int(time.monotonic() * 1000))
    assert call(h, 'node_usage', key=node['key'], usage=usage)['received']
    assign(h, ONE, 'alice')
    assert 'alice' not in call(h, 'sync_node', key=node['key'])['accounts']
    assert not call(h, 'node_admission', key=node['key'],
                    admission=dict(admission, worker='15', ingress_ip=IP[ONE], vhost=ONE))['allowed']
    assert connect(h, 'alice', ONE)
    assert not connect(h, 'alice', TWO)


def test_backup_restores_exclusive_membership_and_default(hub, tmp_path):
    h = hub
    assign(h, ONE, 'alice')
    assign(h, TWO, default=TWO)
    _, backup = h.create_backup(tmp_path / 'incoming.zip')
    move(h, 'alice', TWO)

    def stopped_host(args, **kw):
        if args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        assert args[0] == 'ocserv'
        return SimpleNamespace(returncode=0)

    h.run = stopped_host
    assert h.apply_backup_archive(backup)['restored']
    assert policy(h)['default'] == TWO
    assert (card(h, ONE)['count'], card(h, TWO)['count']) == (1, 0)
    assert_only(h, 'alice', ONE)
    assert connect(h, 'alice', ONE) and not connect(h, 'alice', TWO)


@pytest.mark.parametrize('bad_script', ['', 'connect-script = /opt/custom-script',
                                        '[vhost one.example.test]\nconnect-script = /opt/custom-script'])
def test_missing_or_overridden_hook_cannot_replace_valid_backup(hub, bad_script):
    h = hub
    assign(h, ONE, 'alice')
    path, saved = h.create_backup()
    if bad_script.startswith('[vhost'):
        h.CONFIG.write_text(h.CONFIG.read_text() + bad_script + '\n')
    else:
        h.CONFIG.write_text('tcp-port = 443\nudp-port = 443\n' + bad_script + '\n')
    with pytest.raises(ValueError, match='tunnel_hook'):
        h.create_backup(path)
    assert path.read_bytes() == saved


def test_restore_without_admission_hook_is_rejected_before_service_changes(hub):
    h = hub
    assign(h, ONE, 'alice')
    archive, _ = h.create_backup()
    with zipfile.ZipFile(archive) as source:
        files = {path: source.read(path) for path in source.namelist()}
    # Keep the ZIP checksum and file hash valid so the restore must check policy consistency.
    config = b'tcp-port = 443\nudp-port = 443\n'
    files['root/' + h.BACKUP_CONFIG] = config
    manifest = json.loads(files['manifest.json'])
    manifest['files'][h.BACKUP_CONFIG]['sha256'] = hashlib.sha256(config).hexdigest()
    files['manifest.json'] = json.dumps(manifest)
    outgoing = io.BytesIO()
    with zipfile.ZipFile(outgoing, 'w') as destination:
        for path, data in files.items():
            destination.writestr(path, data)
    before = (h.META.read_bytes(), h.CONFIG.read_bytes())
    h.run = lambda *a, **kw: pytest.fail('A service command was issued before archive validation')
    with pytest.raises(ValueError, match='tunnel_hook'):
        h.apply_backup_archive(outgoing.getvalue())
    assert (h.META.read_bytes(), h.CONFIG.read_bytes()) == before


def test_primary_backup_and_other_published_gateways_cannot_override_personal_route(hub):
    h = hub
    call(h, 'add_user', username='bob', password='fixture')
    # The legacy profile selected the first ingress and listed it as a VPN endpoint too.
    h.NETWORK.write_text(json.dumps({'primary_host': ONE, 'primary_port': 443,
                                     'backup_host': MAIN, 'backup_port': 443}))
    call(h, 'route_nodes', active=h.tunnel_choice(ONE), standby='local')
    assign(h, ONE, 'alice')
    assign(h, TWO, 'bob')
    assert_only(h, 'alice', ONE)
    assert_only(h, 'bob', TWO)
    public = call(h, 'profile')['endpoints']
    assert [endpoint['host'] for endpoint in public] == [MAIN]


def test_missing_assigned_tunnel_does_not_select_another_endpoint(hub):
    h = hub
    call(h, 'add_user', username='bob', password='fixture')
    call(h, 'add_user', username='carol', password='fixture')
    assign(h, ONE, 'alice')
    assign(h, TWO, 'bob')
    account = h.load_meta()['users']['alice']
    registry = h.load_tunnels()
    del registry['gateways'][ONE]
    h.save_tunnels(registry)
    assert not card(h, ONE)['ready'] and card(h, ONE)['count'] == 1
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        h.create_backup()
    for action, field in [('customer_profile', 'profile_token'), ('customer_setup', 'setup_token')]:
        with pytest.raises(ValueError, match='tunnel_unavailable'):
            call(h, action, token=account[field])
    for route in [ONE, TWO, MAIN]:
        assert not connect(h, 'alice', route)
    assert connect(h, 'bob', TWO)
    assert not connect(h, 'bob', ONE)
    assert_only(h, 'bob', TWO)
    assert connect(h, 'carol', MAIN) and not connect(h, 'carol', ONE, vhost=MAIN)
    move(h, 'alice', TWO)
    assert_only(h, 'alice', TWO)
    assign(h, ONE, managed=False)
    assert card(h, TWO)['count'] == 2


def test_unassigned_gets_safe_general_backup_when_both_selected_hosts_are_managed(hub):
    h = hub
    h.NETWORK.write_text(json.dumps({'primary_host': ONE, 'primary_port': 443,
                                     'backup_host': MAIN, 'backup_port': 443}))
    call(h, 'route_nodes', active=h.tunnel_choice(ONE), standby=h.tunnel_choice(TWO))
    assign(h, ONE, 'alice')
    assign(h, TWO)
    assert [entry['host'] for entry in call(h, 'profile')['endpoints']] == [MAIN]


def test_missing_hub_metadata_cannot_silently_reset_assignments(hub):
    h = hub
    assign(h, ONE, 'alice')
    h.META.unlink()
    assert not connect(h, 'alice', TWO)
    with pytest.raises(RuntimeError, match='Missing hub customer metadata'):
        call(h, 'customers')
    assert not h.META.exists()


def test_old_node_that_received_credentials_requires_upgrade(hub):
    h = hub
    node = call(h, 'add_node', host='east.example.test', name='East')
    assert 'alice' in call(h, 'sync_node', key=node['key'])['accounts']
    before = h.META.read_bytes()
    with pytest.raises(ValueError, match='tunnel_update_nodes'):
        assign(h, ONE, 'alice')
    assert h.META.read_bytes() == before
    h.local_admission_inventory = lambda _: []
    ack = call(h, 'sync_node', key=node['key'], checks={'admission': True, 'initial_workers': {}})
    with pytest.raises(ValueError, match='tunnel_sessions'):
        assign(h, ONE, 'alice')
    assert h.META.read_bytes() == before
    usage = dict(usage_ticket=ack['usage_ticket'], available=True, users={}, session_control=True,
                 sampled_at=int(time.time()), sample_time=int(time.monotonic() * 1000))
    assert call(h, 'node_usage', key=node['key'], usage=usage)['received']
    assign(h, ONE, 'alice')
    assert 'alice' not in call(h, 'sync_node', key=node['key'])['accounts']


def test_failed_queue_write_preserves_original_access_and_open_workers(hub, monkeypatch):
    h = hub
    call(h, 'add_user', username='bob', password='fixture')
    assign(h, ONE, 'alice', 'bob')
    assign(h, TWO)
    rows = [
        {'Username': 'alice', 'ID': 11, 'State': 'connected', 'vhost': ONE, 'IP': IP[ONE]},
        {'Username': 'bob', 'ID': 12, 'State': 'connected', 'vhost': ONE, 'IP': IP[ONE]},
        {'Username': 'alice', 'ID': 13, 'State': 'connected', 'vhost': TWO, 'IP': '::ffff:' + IP[TWO]},
        {'Username': 'alice', 'ID': 14, 'State': 'connected', 'vhost': ONE},
        {'Username': 'alice', 'ID': 15, 'State': 'connected', 'vhost': TWO, 'IP': IP[MAIN]},
    ]
    closed = []

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        closed.append(args)
        return SimpleNamespace(returncode=1)
    h.run = control
    h.sys.stderr = io.StringIO()
    with monkeypatch.context() as m:
        m.setattr(h, 'save_meta', lambda data: (_ for _ in ()).throw(OSError('disk full')))
        with pytest.raises(OSError):
            move(h, 'alice', TWO)
    assert not closed
    assert 'pending_move' not in h.load_meta()['users']['alice']
    assert move(h, 'alice', TWO)['queued'] == 1
    assert not closed
    account = h.load_meta()['users']['alice']
    assert account['tunnel'] == ONE and account['pending_move']
    assert connect(h, 'alice', ONE) and not connect(h, 'alice', TWO)
    assert connect(h, 'bob', ONE)
    assert 'pending_move' not in h.load_meta()['users']['bob']
    assert len(rows) == 5


def test_unreadable_live_inventory_aborts_move_before_commit(hub):
    h = hub
    assign(h, ONE, 'alice')
    assign(h, TWO)
    before = h.META.read_bytes()
    h.run = lambda *a, **k: SimpleNamespace(returncode=1, stdout='')
    with pytest.raises(ValueError, match='tunnel_sessions'):
        move(h, 'alice', TWO)
    assert h.META.read_bytes() == before


def test_selected_account_waits_for_all_workers_even_across_repeated_sweeps(hub):
    h = hub
    assign(h, ONE, 'alice')
    assign(h, TWO)
    rows = [{'Username': name, 'ID': i, 'State': 'connected', 'vhost': ONE, 'IP': IP[ONE]}
            for i, name in enumerate(('alice', 'bob', 'alice'), 1)]
    commands = []

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        commands.append(args)
        assert args[:-1] == ['occtl', 'disconnect', 'id']
        assert args[-1] in ('1', '3')
        rows[:] = [row for row in rows if str(row['ID']) != args[-1]]
        return SimpleNamespace(returncode=0)

    h.run = control
    result = move(h, 'alice', TWO)
    assert not result.get('sessions_pending') and '_check_closed' not in result
    assert not commands and result['queued'] == 1
    assert [row['Username'] for row in rows] == ['alice', 'bob', 'alice']
    rows.pop(0)
    h.expire_users(retry_inactive=True)
    assert not commands and h.load_meta()['users']['alice']['tunnel'] == ONE
    assert h.load_meta()['users']['alice']['pending_move']
