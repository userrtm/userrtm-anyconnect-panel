"""Admin HTTP, accounting and limited automatic failover. No customer data or network calls."""
import json
import time
from unittest.mock import patch

import pytest

import update_panel as updater
from test_update_safety import installation, ROOT
from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import monitor, installed, enable, tick, batches

FIRST = '1' * 24
SECOND = '2' * 24
PREFIX = '/api/nodes/'
ACCESS = dict(revision='a' * 64, mode='add', nodes=[FIRST], members=['test'], preview=True)


@pytest.mark.parametrize('path,operation,payload', [
    (FIRST + '/settings', 'node_settings', {'name': 'West', 'pinned': True}),
    (FIRST + '/align-engine', 'node_align_engine', {}),
    (FIRST + '/align-engine', 'node_align_engine', {'wait': True}),
    (FIRST + '/align-engine', 'node_align_engine', {'profile': 'video'}),
    (FIRST + '/align-engine', 'node_align_engine', {'profile': 'video', 'wait': True}),
    (FIRST + '/align-engine', 'node_align_engine', {'profile': 'restore'}),
    (FIRST + '/align-engine', 'node_align_engine', {'profile': 'login'}),
    (FIRST + '/align-engine', 'node_align_engine', {'profile': 'login', 'wait': True}),
    (FIRST + '/align-engine', 'node_align_engine', {'cancel': 'a' * 24}),
    ('failover', 'node_failover', {'enabled': True}),
    ('access', 'set_node_access', ACCESS),
    ('access', 'set_node_access', dict(ACCESS, preview=False, preview_token='a' * 72)),
    ('access', 'set_node_access', dict(ACCESS, mode='private', members=[], private=True)),
    (FIRST + '/setup', 'node_setup', {'action': 'address', 'ip': '192.0.2.1', 'host': 'node.example.test'}),
])
def test_admin_only_strict_requests(web, path, operation, payload):
    admin = login(web)
    def send(client, **options):
        return client.post(PREFIX + path, base_url=BASE, headers=HEADERS, **options)
    assert send(login(web, name=None), json=payload).status_code == 401
    assert admin.post(PREFIX + path, base_url=BASE, json=payload).status_code == 400
    assert admin.post(PREFIX + path, base_url='http://panel.example.test', headers=HEADERS, json=payload).status_code == 403
    assert send(admin, json=dict(payload, op='restart')).status_code == 400
    assert send(admin, data='{"op":1,"op":2}', content_type='application/json').status_code == 400
    web.helper.assert_not_called()
    actual = send(admin, json=payload)
    assert actual.status_code == 200 and 'no-store' in actual.headers['Cache-Control']
    web.helper.assert_called_once_with(dict(payload, op=operation, **({'id': FIRST} if '/' in path else {})))


def test_enrollment_separate_from_admin_and_no_credential_in_body(web):
    client = login(web, name=None)
    def post(data, key=True):
        headers = {'Authorization': 'Bearer ' + FIRST + '.' + 'b' * 43} if key else {}
        return client.post(PREFIX + 'enroll', base_url=BASE, json=data, headers=headers)
    assert post({}, key=False).status_code == 401
    assert post({'op': 'state'}).status_code == 400
    assert post({'preflight': 1}).status_code == 400
    web.helper.assert_not_called()
    for payload in ({'preflight': True}, {}):
        assert post(payload).status_code == 200
        assert web.helper.call_args.args[0] == dict(payload, op='node_enroll', key=FIRST + '.' + 'b' * 43)


@pytest.mark.parametrize('values', [
    {'nodes': []}, {'nodes': [FIRST, FIRST]}, {'mode': 'transfer'}, {'nodes': ['unknown']},
    {'members': ['test', 'test']}, {'members': ['bad name']}, {'preview': 1}, {'preview': False},
    {'preview': False, 'preview_token': 'a' * 64}, {'private': True}, {'mode': 'private', 'private': True}, {'preview_token': 'a' * 64},
])
def test_node_validation(web, values):
    response = login(web).post(PREFIX + 'access', base_url=BASE, headers=HEADERS, json=dict(ACCESS, **values))
    assert response.status_code == 400 and response.json['code'] == 'node_invalid'
    web.helper.assert_not_called()


def provision(h):
    h.META.write_text('{"users":{}}')
    h.PASSWD.write_text('')
    rev = h.node_accounts()[1]
    nodes = {key: {'name': name, 'host': name + '.example.test', 'port': 443,
                   'last_seen': h.now, 'revision': rev, 'certificate_expires': h.now + 3600,
                   'vpn_ready': True, 'admission': True} for key, name in [(FIRST, 'one'), (SECOND, 'two')]}
    reg = dict(nodes=nodes, active=FIRST, standby=SECOND, admission={'epoch': '', 'slots': {}})
    h.save_nodes(reg)
    return reg


def test_settings_do_not_touch_accounts_or_sessions(monitor):
    h = monitor
    reg = provision(h)
    reg['standby'] = ''
    reg['admission']['slots'][SECOND] = {'test': {'1': {'released': False, 'at': h.now}}}
    h.save_nodes(reg)
    before = h.META.read_bytes()
    for bad in [{'name': ''}, {'pinned': 1}, {'maintenance': 'yes'}, {'name': 'a' * 65}, {'port': 444}]:
        with pytest.raises(ValueError):
            h.locked_action(dict(op='node_settings', id=SECOND, **bad))
    with pytest.raises(ValueError, match='node_in_use'):
        h.locked_action(dict(op='node_settings', id=FIRST, maintenance=True))
    h.locked_action(dict(op='node_settings', id=SECOND, name='Test', pinned=True, maintenance=True))
    current = h.load_nodes()
    assert current['admission'] == reg['admission'] and h.META.read_bytes() == before
    node = current['nodes'][SECOND]
    assert node['pinned'] and node['maintenance'] and node['name'] == 'Test'
    assert h.node_accounts(SECOND)[1] == node['revision']


def test_failover_off_until_opt_in_and_only_once(monitor):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    before = h.META.read_bytes()
    h.check_node_failover(reg, SECOND, h.now + 120)
    assert reg['active'] == FIRST
    h.locked_action({'op': 'node_failover', 'enabled': True})
    reg = h.load_nodes()
    def beat(seconds):
        reg['nodes'][SECOND]['last_seen'] = h.now + seconds
        h.check_node_failover(reg, SECOND, h.now + seconds)
    for t in (60, 75, 76, 80, 90):
        beat(t)
    assert reg['active'] == FIRST
    h.check_node_failover(reg, FIRST, h.now + 95)
    beat(106)
    beat(121)
    assert reg['active'] == FIRST
    beat(136)
    assert reg['active'] == SECOND and reg['standby'] == FIRST and 'auto_failover' not in reg
    assert h.META.read_bytes() == before


@pytest.mark.parametrize('change', [{'private': True}, {'maintenance': True}, {'usage_pending': True},
                                    {'revision': ''}, {'vpn_ready': False}, {'certificate_expires': 0}])
def test_failover_requires_synchronized_eligible_general_pair(monitor, change):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    reg['nodes'][SECOND].update(change)
    h.save_nodes(reg)
    with pytest.raises(ValueError, match='node_failover_required'):
        h.locked_action({'op': 'node_failover', 'enabled': True})
    assert reg == h.load_nodes()


def test_daily_monthly_metrics_transport_unknown_and_stale(monitor):
    h = monitor
    day = 20000 * 86400
    now = day + 200
    node = {'last_seen': now}
    def sample(stamp, size, transport):
        row = dict(sessions=2, upload=size, download=2 * size, **transport)
        return h.normalize_usage(dict(available=True, recording=True, sample_time=stamp,
                                       users={'one': row, 'two': dict(row, sessions=0, dtls=0)}), stamp)
    a = sample(now - 15, 1000, {'dtls': 1})
    h.measure_node_usage(a, {}, now - 15)
    assert 'daily' not in a['periods']
    b = sample(now, 1150, {'dtls': 1})
    h.measure_node_usage(b, a, now)
    h.read_node_usage = lambda key: b
    view = h.node_metrics(FIRST, node, now)
    assert view['online'] == 1 and (view['tls'], view['dtls']) == (1, 1)
    assert view['monthly'] == view['daily'] == 900
    assert view['up_bps'] == 20 and view['down_bps'] == 40
    b['users']['one'].pop('transport_known')
    view = h.node_metrics(FIRST, node, now)
    assert view['online'] == 1 and view['dtls'] is view['tls'] is None
    stale = h.node_metrics(FIRST, node, now + 90)
    assert stale['daily'] == 900 and stale['online'] is stale['down_bps'] is None
    assert h.node_metrics(FIRST, node, now + 86400)['daily'] is None
    assert h.node_metrics(FIRST, node, now + 32 * 86400)['monthly'] is None


def test_node_outage_and_recovery_only_for_existing_alert_destination(monitor):
    h = monitor
    reg = provision(h)
    reg['nodes'][SECOND].pop('last_seen')
    h.save_nodes(reg)
    enable(h)
    tick(h, None, seconds=80)
    assert batches(h) == []
    result = tick(h, None)
    assert batches(h) == [['open']]
    assert any(a['domain'] == 'one.example.test' and a['kind'] == 'node' for a in result['alerts'])
    with patch.object(h, 'time', time):
        assert 'Node raporu' in h._health_message(h.send_health_alerts.call_args.args[1])
    for _ in range(2):
        reg['nodes'][FIRST]['last_seen'] = h.now
        h.save_nodes(reg)
        tick(h, None)
    assert batches(h) == [['open'], ['resolved']]


@pytest.mark.parametrize('permission', ['private', 'maintenance', 'nodes', 'node_all'])
def test_legacy_rollback_never_opens_restricted_nodes(installation, permission):
    installation.cli('--local', str(ROOT))
    if permission in ('nodes', 'node_all'):
        path = updater.STATUS.with_name('users.json')
        saved = json.loads(path.read_bytes())
        saved['users']['alice'][permission] = [FIRST] if permission == 'nodes' else True
    else:
        path = updater.STATUS.with_name('nodes.json')
        saved = {'nodes': {FIRST: {permission: True}}}
    path.write_text(json.dumps(saved))
    for file in ('helper/ocserv-panel-helper', 'helper/panel-traffic', 'update_panel.py'):
        target = updater.FILES[file]
        marker = b'TUNNEL_POLICY_VERSION = 1' if file == 'helper/panel-traffic' else b'NODE_ACCESS_VERSION = 1'
        older = target.read_bytes().replace(marker, b'')
        with pytest.raises(RuntimeError, match='active node policy'):
            updater.apply_release({target: (older, 0o755, (0, 0))})
    assert updater.check_node_compatibility({})
