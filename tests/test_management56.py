"""Management-only metadata and health changes using isolated service fixtures."""
import json
import time

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS
from test_tunnel_policy import ONE, TWO, IP, call, customer, hub, installed, assign, card, policy, ref, assert_only
from test_gateway_metrics import inventory, session, metrics
from test_health_dispatch53 import enable, report, monitor, tick, GOOD, batches


def post_to(web, h):
    web.helper.side_effect = h.locked_action
    client = login(web)
    return lambda path, payload, headers=HEADERS: client.post('/api/' + path, base_url=BASE, headers=headers, json=payload)


def test_card_display_is_admin_only_and_revision_protected(hub, web):
    h = hub
    post = post_to(web, h)
    assign(h, ONE, 'alice')
    prev = h.load_tunnels()['gateways'][ONE]
    data = dict(gateway=ONE, alias='  Giriş B  ', pinned=True, capacity=8, revision=policy(h)['revision'])
    assert post('tunnel-display', data, {}).status_code == 400
    result = post('tunnel-display', data)
    assert result.status_code == 200 and result.json['revision'] != data['revision']
    entry = card(h, ONE)
    assert entry['registered_at'] and entry['domain'] == ONE and entry['alias'] == 'Giriş B'
    assert entry['pinned'] and entry['capacity'] == 8 and not card(h, TWO)['alias']
    after = h.load_tunnels()['gateways'][ONE]
    assert after.pop('display') == dict(alias='Giriş B', capacity=8, pinned=True)
    assert after == prev
    assert_only(h, 'alice', ONE)
    assert post('tunnel-display', dict(data, pinned=False)).status_code == 409
    data['revision'] = policy(h)['revision']
    for changes in (dict(alias='a'*49), dict(pinned=1), dict(capacity=True), dict(capacity=-1),
                    dict(capacity=100001), dict(alias='a\nb'), dict(managed=False)):
        assert post('tunnel-display', {**data, **changes}).status_code == 400
    assert post('tunnel-display', dict(data, alias='', pinned=False, capacity=0)).status_code == 200
    assert not card(h, ONE)['alias']


def test_notes_do_not_reach_customer_profiles_and_reject_stale_form(hub, web):
    h = hub
    post = post_to(web, h)
    path = 'users/alice/note'
    note = 'örnek özel\nadmin-only'
    data = dict(expected_profile=ref(h, 'alice')['expected_profile'], note=note)
    assert post(path, data, {}).status_code == 400
    assert post(path, data).status_code == 200
    assert h.load_meta()['users']['alice']['note'] == note
    assert 'admin-only' in json.dumps(h.snapshot(h.load_meta()))
    assert 'admin-only' not in json.dumps(policy(h))
    for op, token in [('customer_profile', 'profile_token'), ('customer_setup', 'setup_token')]:
        assert 'admin-only' not in json.dumps(call(h, op, token=h.load_meta()['users']['alice'][token]))
    for changes in (dict(note='x'*301), dict(note='x\x00'), dict(note=1), dict(note='',expected_profile='X'*43)):
        assert post(path, {**data, **changes}).status_code in (400,409)
    assert h.load_meta()['users']['alice']['note'] == note
    assert post(path, dict(data, note=' ')).status_code == 200
    assert 'note' not in h.load_meta()['users']['alice']


def test_cards_and_details_agree_on_orphans_and_reuse_existing_measurements(hub):
    h = hub
    now = int(time.time())
    inventory(h, [session('alice', IP[ONE], ONE), session('alice', IP[ONE], ONE),
                  session('deleted', IP[ONE], ONE), session('alice', IP[TWO], TWO)])
    with h.health_database() as (db, _):
        h.health_add_hour(db, ONE, h.health_hour(now), rx=20, tx=30, seconds=15)
        db.execute('INSERT INTO samples(at,domain,ms) VALUES (?,?,?)', (now, ONE, 300))
        db.execute('INSERT INTO samples(at,domain,error) VALUES (?,?,?)', (now, TWO, 'public_timeout'))
    current = metrics(h)
    assert h.run.call_count == 1
    assert current[ONE]['tls'] is True and current[TWO]['tls'] is False
    assert current[ONE]['today_bytes'] == current[ONE]['month_bytes'] == 50
    assert current[TWO]['today_bytes'] is None
    assert h.card_health(h.load_tunnels()['gateways'], now + 181)[ONE][1] is None
    detail = next(s for s in h.server_presence()['servers'] if s['id'] == ONE)
    assert current[ONE]['online'] == len(detail['users']) == 1
    assert current[ONE]['sessions'] == sum(detail['users'].values()) == 2
    assert current[ONE]['unlinked_sessions'] == detail['unlinked_sessions'] == 1
    assert current[TWO]['sessions'] == 1 and current[TWO]['unlinked_sessions'] == 0
    assert 'deleted' not in json.dumps(detail)


def test_account_observations_do_not_include_identities(hub):
    h = hub
    now = int(time.time())
    meta = h.load_meta()
    meta['users'].update(soon={'expires_at':now+86400}, late={'expires_at':now+86401},
                         ended={'expires_at':now}, blocked={'status':'disabled', 'expires_at':now+1})
    h.save_meta(meta)
    rows = [session(n) for n in ('soon','ended','blocked','orphan','alice')]
    counts = h.account_overview(rows, now)
    assert counts == {'unclosed':3,'expiring':1}
    assert h.account_overview(rows+[session(None)], now) is None
    for kind in ('expiring','unclosed'):
        message = h._health_message([dict(kind=kind, at=now, state='open', accounts=2,
                                          domain='hidden.example.test', note='private', username='alice')])
        assert message.endswith(' · 2') and all(w not in message for w in ('hidden','private','alice'))


def test_reminders_are_independent_opt_in_and_count_only(monitor, web):
    h = monitor
    post = post_to(web, h)
    path = 'diagnostics/health/accounts'
    assert post(path, dict(enabled=True)).status_code == 409
    assert post(path, dict(enabled=1)).status_code == 400
    assert post(path, dict(enabled=True), {}).status_code == 400
    assert not enable(h)['accounts_enabled']
    original = h.health_metrics
    counts = dict(expiring=3, unclosed=1)
    h.health_metrics = lambda: dict(original(), _accounts=counts)
    tick(h, GOOD)
    h.send_health_alerts.assert_not_called()
    assert post(path, dict(enabled=True)).json['accounts_enabled']
    tick(h, GOOD)
    assert batches(h) == [['reminder']]
    assert h.send_health_alerts.call_args.args[1] == [
        dict(kind='expiring', domain=None, state='reminder', at=h.now, accounts=3)]
    result = tick(h, GOOD)
    assert batches(h) == [['reminder'], ['open']]
    assert result['events'][0]['accounts'] == 1 and '_accounts' not in json.dumps(result)
    counts = None
    assert tick(h, GOOD)['alerts']
    counts = dict(expiring=3, unclosed=0)
    assert tick(h, GOOD)['alerts']
    assert not tick(h, GOOD)['alerts']
    assert batches(h) == [['reminder'], ['open'], ['resolved']]
    tick(h, GOOD, seconds=86400)
    assert batches(h)[-1] == ['reminder']
    assert not enable(h, False)['accounts_enabled']
    assert not enable(h)['accounts_enabled']
    assert not report(h)['recovery']['enabled']


def test_stopping_account_alerts_drops_only_their_queued_messages(monitor):
    h = monitor
    enable(h)
    call(h,'vpn_health_accounts',enabled=True)
    h.send_health_alerts.return_value = False
    original = h.health_metrics
    h.health_metrics = lambda: dict(original(), queue=10, _accounts=dict(unclosed=1,expiring=1))
    tick(h, GOOD)
    tick(h, GOOD)
    call(h,'vpn_health_accounts',enabled=False)
    h.send_health_alerts.return_value = True
    tick(h, GOOD, seconds=301)
    assert [r['kind'] for r in h.send_health_alerts.call_args.args[1]] == ['queue']
