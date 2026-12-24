"""Private last-traffic sampling and aggregate, opt-in reminders on a fixture hub."""
import json
import sqlite3
from types import SimpleNamespace
import time

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import monitor, installed, tick, report, GOOD, enable, batches

PATH = '/api/diagnostics/health/devices'
NAME = 'private-sample'
TOKEN = 'P' * 43


@pytest.fixture
def usage(monitor):
    h = monitor
    h.time = SimpleNamespace(time=lambda: h.now, gmtime=time.gmtime, strftime=time.strftime)
    h.row = dict(Username=NAME, State='connected', ID='14687', raw_connected_at=h.now - 17,
                 TX=4100, RX=900, IP='192.0.2.35', Cookie='private-cookie')
    h.account = dict(created_at=h.now - 120, profile_token=TOKEN, max_same_clients=1)
    h.META.write_text(json.dumps({'users': {NAME: h.account}}))
    h.inventory = [h.row]
    initial = h.health_metrics

    def snapshot():
        item = h.HealthMetrics(initial())
        item.inventory = h.inventory
        return item
    h.health_metrics = snapshot
    return h


def devices(h, enabled=True):
    return h.locked_action({'op': 'vpn_health_devices', 'enabled': enabled})


def test_devices_opt_in_and_request_shape(web, usage):
    h = usage
    admin, guest = login(web), login(web, name=None)
    body = dict(base_url=BASE, headers=HEADERS, json=dict(enabled=True))
    assert guest.post(PATH, **body).status_code == 401
    assert admin.get(PATH, base_url=BASE).status_code == 405
    assert admin.post(PATH, **{**body, 'base_url':'http://panel.example.test'}).status_code == 403
    assert admin.post(PATH, **{**body, 'headers':{}}).status_code == 400
    assert admin.post(PATH + '?enabled=1', **body).status_code == 400
    for data in ['[]', '{}', '{"enabled":true,"enabled":false}', '{"enabled":1}', '{"enabled":true,"chat":"x"}']:
        assert admin.post(PATH, base_url=BASE, headers=HEADERS, content_type='application/json', data=data).status_code == 400
    web.helper.assert_not_called()
    web.helper.side_effect = h.locked_action
    assert admin.post(PATH, **body).status_code == 409
    assert not enable(h)['devices_enabled']
    assert admin.post(PATH, **body).json['devices_enabled']
    assert not admin.post(PATH, **{**body, 'json':dict(enabled=False)}).json['devices_enabled']
    with pytest.raises(ValueError, match='health_invalid'):
        h.locked_action(dict(op='vpn_health_devices', enabled=True, extra=5))
    h.send_health_alerts.assert_not_called()


def test_no_activity_on_first_sample_or_idle_and_no_private_data(usage):
    h = usage
    assert h.last_activity_for(NAME, h.account) is None
    assert not h.HEALTH_DB.exists()
    enable(h)
    tick(h, GOOD)
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) is None
    h.row['RX'] += 10
    current = tick(h, GOOD)
    stamp = h.now
    assert h.last_activity_for(NAME, h.account) == stamp
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) == stamp
    h.row['TX'] += 10
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) == h.now
    assert h.last_activity_for('different', h.account) is None
    assert h.last_activity_for(NAME, dict(h.account, profile_token='B'*43)) is None
    assert h.last_activity_for(NAME, dict(h.account, created_at=h.now)) is None
    assert h.last_activity_for(NAME, {}) is None
    h.send_health_alerts.assert_not_called()
    assert 'activity_counters' not in json.dumps(current)
    for private in (NAME, TOKEN, '192.0.2.35', 'private-cookie'):
        assert private.encode() not in h.HEALTH_DB.read_bytes()
    h.now += h.ACTIVITY_TTL
    assert h.last_activity_for(NAME, h.account) is None
    h.inventory = []
    tick(h, GOOD)
    with sqlite3.connect(h.HEALTH_DB) as db:
        assert db.execute('select count(*) from last_activity').fetchone()[0] == 0


@pytest.mark.parametrize('case', ['reused', 'decrease', 'ambiguous', 'before', 'missing', 'gap', 'expired', 'blocked'])
def test_uncertain_samples_never_create_activity_or_limit_notices(usage, case):
    h = usage
    enable(h)
    devices(h)
    tick(h, GOOD)
    h.row['TX'] += 18
    if case == 'reused':
        h.row['raw_connected_at'] += 3
    elif case == 'decrease':
        h.row['RX'] -= 1
    elif case == 'ambiguous':
        h.inventory.append(dict(h.row))
    elif case == 'before':
        h.row['raw_connected_at'] = h.account['created_at'] - 300
    elif case == 'missing':
        h.inventory = None
    elif case == 'gap':
        h.now += h.HEALTH_GAP
    elif case in ('expired','blocked'):
        changes = dict(expires_at=h.now) if case == 'expired' else dict(status='disabled')
        h.META.write_text(json.dumps({'users':{NAME:dict(h.account, **changes)}}))
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) is None
    if case not in ('reused','decrease'):  # Valid occupancy does not require byte movement.
        h.send_health_alerts.assert_not_called()


def test_limit_is_confirmed_by_account_and_reminders_are_coalesced(usage):
    h = usage
    enable(h)
    devices(h)
    h.account['max_same_clients'] = 2
    h.META.write_text(json.dumps({'users':{NAME:h.account}}))
    tick(h, GOOD)
    tick(h, GOOD)
    h.inventory.append(dict(h.row, ID='22188'))
    tick(h, GOOD)
    h.send_health_alerts.assert_not_called()
    current = tick(h, GOOD)
    assert not current['alerts']
    event = dict(kind='devices', domain=None, state='reminder', at=h.now, count=1)
    assert current['events'] == [event]
    message = h._health_message([dict(event, domain='hidden.example.test', username=NAME, ip='192.0.2.1')])
    assert message.endswith('hesaplar · 1') and NAME not in message and 'hidden' not in message
    assert h._health_message([dict(event, count=True)]) is None
    for _ in range(22):
        tick(h, GOOD)
    assert batches(h) == [['reminder']]
    h.inventory.pop()
    tick(h, GOOD)
    h.inventory.append(dict(h.row, ID='23111'))
    tick(h, GOOD)
    tick(h, GOOD)
    assert batches(h) == [['reminder'], ['reminder']]
    h.inventory.pop()
    tick(h, GOOD)
    h.inventory.append(dict(h.row, ID='23115'))
    tick(h, GOOD)
    tick(h, GOOD)
    assert len(batches(h)) == 2


def test_pending_device_reminder_is_revoked_on_disable_or_chat_change(usage):
    h = usage
    enable(h)
    devices(h)
    h.send_health_alerts.return_value = False
    tick(h, GOOD)
    assert tick(h, GOOD)['delivery'] == 'failed'
    assert not devices(h, False)['devices_enabled']
    tick(h, GOOD, seconds=310)
    assert batches(h) == [['reminder']]
    devices(h)
    tick(h, GOOD)
    h.save_telegram_settings({**h.telegram_settings(), 'chat_id': '-88'})
    assert not tick(h, GOOD)['devices_enabled']
    assert not enable(h)['devices_enabled']
    assert batches(h) == [['reminder']]


def test_fresh_correlated_remote_samples_only(usage):
    h = usage
    h.inventory = []
    h.load_nodes = lambda: dict(nodes={'one':dict(usage_scoped=True, revision='synced', last_seen=h.now)})
    h.node_accounts = lambda: ({NAME: []}, 'synced')
    key = f'94:{h.now-85}'
    values = [5, 6]
    h.read_node_usage = lambda name: dict(available=True, sampled_at=h.now, received_at=h.now, users={
        NAME:dict(sessions=1, session_keys=[key], live_counters={key:values})})
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) is None
    values[1] += 5
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) == h.now
    saved = h.now
    h.node_accounts = lambda: ({NAME: []}, 'new')
    values[1] += 10
    tick(h, GOOD)
    assert h.last_activity_for(NAME, h.account) == saved


def test_admin_favorite_is_opaque_and_rotates(web):
    client = login(web)
    web.helper.side_effect = lambda _: dict(users=[dict(username=NAME, profile_token=TOKEN)])
    value = client.get('/api/customers', base_url=BASE).json['users'][0]['favorite_id']
    assert len(value) == 64 and TOKEN not in value and NAME not in value
    web.helper.side_effect = lambda _: dict(users=[dict(username=NAME, profile_token='V'*43)])
    assert client.get('/api/customers', base_url=BASE).json['users'][0]['favorite_id'] != value
