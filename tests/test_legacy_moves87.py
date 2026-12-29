"""Existing node, tunnel and account dialogs must preserve active customer grants."""
import time

import pytest

from test_customer_guard77 import live, session
from test_multi_tunnel51 import access, fleet
from test_node_access74 import acl, apply, plan, sync
from test_tunnel_policy import ONE, TWO, assign, call, customer, hub, installed, move


def test_mixed_tunnel_batch_preserves_live_grant_and_rejects_overlaps(fleet):
    h = fleet
    original = h.load_meta()['users']
    rows, commands = live(h)
    rows.append(session(17))
    customers = ['alice', 'carol']
    result = access(h, 'selected', [TWO], names=customers, preview=True)
    assert [r['username'] for r in result['changes']] == ['carol']
    assert [(r['username'], r['sessions']) for r in result['pending']] == [('alice', 1)]
    assert result['disconnect_count'] == 0
    assert h.load_meta()['users'] == original
    assert access(h, 'selected', [TWO], names=customers)['queued'] == 1
    after = h.load_meta()['users']
    assert after['carol']['tunnel'] == TWO
    assert after['bob'] == original['bob']
    pending = after['alice'].pop('pending_move')
    assert pending['grant'] == {'tunnel': TWO} and pending['sources'] == ['local']
    assert after['alice'] == original['alice']
    with pytest.raises(ValueError, match='move_pending'):
        move(h, 'alice', '')
    assert not commands and rows == [session(17)]


def test_explicit_security_removal_cancels_pending_after_confirmation(fleet):
    h = fleet
    access(h, 'add', [TWO])
    rows, commands = live(h)
    rows.append(session(17))
    assert move(h, 'alice', TWO)['queued'] == 1
    review = access(h, 'remove', [TWO], preview=True)
    assert not review['pending'] and review['changes'][0]['cancel_pending']
    assert 'pending_move' in h.load_meta()['users']['alice']
    access(h, 'remove', [TWO])
    saved = h.load_meta()['users']['alice']
    assert 'pending_move' not in saved and saved['tunnel'] == ONE
    assert not commands and rows == [session(17)]


def test_mixed_node_transfer_waits_for_active_remote_customer(acl):
    h, east, west = acl
    customers = ['alice', 'bob']
    call(h, 'add_user', username='bob', password='fixture')
    # The stub ocpasswd command does not create a usable credential snapshot.
    h.PASSWD.write_text('alice:*:$6$example$accountOne\nbob:*:$6$example$accountTwo\n')
    sync(h, east)
    sync(h, west)
    apply(h, 'selected', [east['id']], users=customers)
    sync(h, east)
    sync(h, west)
    now = int(time.time())
    ack = call(h, 'sync_node', key=east['key'], checks={'admission': True},
               certificate_expires=now+3600, vpn_ready=True,
               revision=h.load_nodes()['nodes'][east['id']]['revision'])
    request = plan(h, 'transfer', [east['id'], west['id']], users=customers)
    previous = h.load_meta()['users']
    # Unacknowledged telemetry must block the whole batch, including Bob.
    with pytest.raises(ValueError, match='tunnel_sessions'):
        call(h, 'set_node_access', **request)
    assert h.load_meta()['users'] == previous
    usage = dict(usage_ticket=ack['usage_ticket'], available=True, session_control=True,
                 users={'alice': dict(sessions=1, session_keys=[f'214:{now-5}'])},
                 sampled_at=now, sample_time=int(time.monotonic() * 1000))
    assert call(h, 'node_usage', key=east['key'], usage=usage)['received']
    preview = call(h, 'set_node_access', **request)
    assert preview['disconnect_count'] == 0 and not preview['remote_pending']
    assert [row['username'] for row in preview['changes']] == ['bob']
    assert [(r['username'], r['sessions']) for r in preview['pending']] == [('alice', 1)]
    commit = dict(request, preview=False, preview_token=preview['preview_token'])
    assert call(h, 'set_node_access', **commit)['queued'] == 1
    users = h.load_meta()['users']
    assert users['bob']['nodes'] == [west['id']]
    pending = users['alice'].pop('pending_move')
    assert pending['grant'] == {'nodes': [west['id']]} and pending['sources'] == [east['id']]
    assert users['alice'] == previous['alice']
    assert set(h.node_accounts(east['id'])[0]) == {'alice'}
    assert set(h.node_accounts(west['id'])[0]) == {'bob'}
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'set_node_access', **commit)


def test_mixed_grants_preserve_tunnel_and_current_login_until_user_stops(acl):
    h, east, west = acl
    assign(h, ONE, 'alice')
    apply(h, 'add', [east['id']])
    sync(h, east)
    sync(h, west)
    meta = h.load_meta()
    original = meta['users']['alice']
    original['web_login_codes'] = [{'example': 'retained'}]
    h.save_meta(meta)
    rows, commands = live(h)
    rows.append(session(17))
    assert apply(h, 'transfer', [east['id'], west['id']])['queued'] == 1
    current = h.load_meta()['users']['alice']
    pending = current.pop('pending_move')
    assert current == original
    assert pending['sources'] == ['local']
    assert pending['grant'] == {'nodes': [west['id']], 'tunnel': ONE}
    assert not commands and rows == [session(17)]
