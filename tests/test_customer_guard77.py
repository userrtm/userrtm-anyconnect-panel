"""Protect assignments, live sessions and existing subscriptions under the real helper lock."""
import json
import time
from types import SimpleNamespace

import pytest

from test_gateway_guard35 import admin
from test_multi_tunnel51 import fleet, payload, post
from test_tunnel_policy import IP, ONE, TWO, call, customer, hub, installed, policy, ref


def test_replacements_require_the_term_seen_by_the_operator(fleet, admin):
    h = fleet
    path = '/api/users/alice/expiry'
    identity = {'expected_profile': ref(h, 'alice')['expected_profile']}
    day = 86400
    now = int(time.time())
    start = now + 10 * day
    old = h.load_meta()['users']['alice'].get('expires_at')
    assert post(admin, dict(identity, expires_at=start, expected_expiry=old), path).status_code == 200
    assert post(admin, dict(identity, add_days=30, renew_from=start), '/api/users/alice/extend').status_code == 200
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    for change in ({'expires_at': now + 15 * day}, {'days': 15}, {'days': None}, {'expires_at': None}):
        for expected in ({}, {'expected_expiry': start}, {'expected_expiry': None}, {'expected_expiry': False}):
            stale = post(admin, {**identity, **change, **expected}, path)
            assert stale.status_code == 409 and stale.json['code'] == 'expiry_changed'
        with pytest.raises(ValueError, match='Subscription changed'):
            call(h, 'set_expiry', username='alice', expected_expiry=start, **change, **identity)
    assert before == (h.META.read_bytes(), h.PASSWD.read_bytes())
    current = start + 30 * day
    assert h.load_meta()['users']['alice']['expires_at'] == current
    assert post(admin, dict(identity, days=None, expected_expiry=current), path).status_code == 200
    assert post(admin, dict(identity, days=8, expected_expiry=current), path).status_code == 409
    assert post(admin, dict(identity, days=8, expected_expiry=None), path).status_code == 200


def live(h):
    rows, commands = [], []

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        assert args[:-1] == ['occtl', 'disconnect', 'id']
        commands.append(args[-1])
        rows[:] = [row for row in rows if str(row['ID']) != args[-1]]
        return SimpleNamespace(returncode=0)

    h.run = control
    return rows, commands


def session(worker, name='alice', started=1800000001):
    return {'ID': worker, 'Username': name, 'State': 'connected', 'vhost': ONE, 'IP': IP[ONE],
            'raw_connected_at': started, 'Bytes In': 1}


def test_tunnel_preview_rechecks_worker_start_account_request_and_deadline(fleet, admin):
    h = fleet
    rows, commands = live(h)
    before = h.META.read_bytes()
    request = payload(h, 'selected', [TWO], preview=True)
    preview = post(admin, request).json
    commit = dict(request, preview=False, preview_token=preview['preview_token'])
    assert preview['disconnect_count'] == 0
    assert post(admin, dict(request, preview=False)).status_code == 409
    for extra in ({'members': [ref(h,'bob')]}, {'mode': 'add'}, {'tunnels': [ONE]}):
        assert post(admin, dict(commit, **extra)).status_code == 409
    rows.append(session(12345))
    assert post(admin, commit).status_code == 409
    review = post(admin, request)
    assert review.json['disconnect_count'] == 0 and not review.json['changes']
    assert [(r['username'], r['sessions']) for r in review.json['pending']] == [('alice', 1)]
    assert all(v not in review.text for v in ('raw_connected_at', IP[ONE], ref(h, 'alice')['expected_profile']))
    commit.update(preview_token=review.json['preview_token'])
    rows[0]['raw_connected_at'] += 1
    assert post(admin, commit).status_code == 409
    rows[0] = session(12346)
    assert post(admin, commit).status_code == 409
    rows[0] = session(12345)
    h.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: review.json['expires_at']
    # Preserve the fixture's health so only the signed deadline changes.
    registry = h.load_tunnels()
    for gateway in registry['gateways'].values():
        gateway['last_seen'] = int(h.time.time())
    h.save_tunnels(registry)
    assert post(admin, commit).json['code'] == 'tunnel_changed'
    assert not commands and h.META.read_bytes() == before
    commit.update(preview_token=post(admin, request).json['preview_token'])
    rows[0]['Bytes In'] += 200
    rows.append(session(54321, name='bob'))
    assert post(admin, commit).status_code == 200
    assert not commands and [r['Username'] for r in rows] == ['alice', 'bob']
    assert h.load_meta()['users']['alice']['tunnel'] == ONE
    assert h.load_meta()['users']['alice']['pending_move']


@pytest.mark.parametrize('group', [True, False])
def test_direct_edit_with_live_impact_requires_explicit_review(fleet, admin, group):
    h = fleet
    rows, commands = live(h)
    rows.append(session(17))
    if group:
        path = '/api/tunnel-policy'
        body = dict(gateway=TWO, managed=True, default='', members=[ref(h, 'bob'), ref(h, 'alice')])
    else:
        path = '/api/users/alice/tunnel'
        body = dict(tunnel=TWO, expected_profile=ref(h, 'alice')['expected_profile'])
    body.update(revision=policy(h)['revision'])
    before = h.META.read_bytes()
    review = post(admin, body, path)
    assert review.status_code == 409 and review.json['code'] == 'tunnel_review'
    assert review.json['disconnect_count'] == 0 and not review.json['changes']
    assert [(r['username'], r['sessions']) for r in review.json['pending']] == [('alice', 1)]
    rows.append(session(18))
    assert post(admin, dict(body, preview_token=review.json['preview_token']), path).status_code == 409
    assert before == h.META.read_bytes() and not commands
    revised = post(admin, body, path)
    assert revised.json['disconnect_count'] == 0
    assert revised.json['pending'][0]['sessions'] == 2
    assert post(admin, dict(body, preview_token=revised.json['preview_token']), path).status_code == 200
    assert not commands and len(rows) == 2
    assert h.load_meta()['users']['alice']['tunnel'] == ONE
    assert h.load_meta()['users']['alice']['pending_move']


@pytest.mark.parametrize('group', [True, False])
def test_direct_edit_previews_without_mutations_and_revalidates_impact(fleet, admin, group):
    h = fleet
    rows, commands = live(h)
    if group:
        path = '/api/tunnel-policy'
        body = dict(gateway=TWO, managed=True, default='', members=[ref(h, 'bob'), ref(h, 'alice')])
    else:
        path = '/api/users/alice/tunnel'
        body = dict(tunnel=TWO, expected_profile=ref(h, 'alice')['expected_profile'])
    body.update(revision=policy(h)['revision'])
    before = h.META.read_bytes()
    for malformed in (False, None, 1, 'true'):
        assert post(admin, dict(body, preview=malformed), path).status_code == 400
    assert post(admin, dict(body, preview=True, preview_token='a'*72), path).status_code == 400
    preview = post(admin, dict(body, preview=True), path)
    assert preview.status_code == 200 and preview.json['disconnect_count'] == 0
    assert [row['username'] for row in preview.json['changes']] == ['alice']
    assert h.META.read_bytes() == before and not commands
    rows.append(session(17))
    assert post(admin, dict(body, preview_token=preview.json['preview_token']), path).status_code == 409
    updated = post(admin, dict(body, preview=True), path)
    assert updated.status_code == 200 and updated.json['disconnect_count'] == 0
    assert updated.json['pending'][0]['sessions'] == 1
    assert before == h.META.read_bytes() and not commands
    assert post(admin, dict(body, preview_token=updated.json['preview_token']), path).status_code == 200
    assert h.load_meta()['users']['alice']['tunnel'] == ONE and not commands
    assert h.load_meta()['users']['alice']['pending_move']


def test_one_to_one_hundred_selected_accounts_keep_everything_but_their_grants(fleet, admin):
    h = fleet
    names = [f'test{i:03}' for i in range(100)]
    for i, name in enumerate(names):
        call(h, 'add_user', username=name, password='sample', max_same_clients=1 + i % 10, days=i+1, tunnel=ONE)
    credentials = h.PASSWD.read_bytes()
    for count, destination in ((1, TWO), (50, ONE), (100, TWO)):
        before = h.load_meta()['users']
        request = payload(h, 'selected', [destination], names[:count], preview=True)
        preview = post(admin, request)
        assert preview.status_code == 200
        assert post(admin, dict(request, preview=False, preview_token=preview.json['preview_token'])).status_code == 200
        after = h.load_meta()['users']
        for name, row in before.items():
            expected = dict(row)
            if name in names[:count] and row['tunnel'] != destination:
                expected['tunnel'] = destination
                expected.pop('web_login_codes', None)  # Existing one-time code revocation on access change.
            assert after[name] == expected
        assert h.PASSWD.read_bytes() == credentials
