"""One-device Android loss and reconnect on real temporary Node files and hooks."""
import copy
import os
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_session_admission import fleet, gated, hook, installed, load_module

AGENT = 'OpenConnect VPN Agent (Java) v9.12-dirty'
LIMIT = b'max-same-clients = 1\n'
FAST = LIMIT + b'dpd = 60\nmobile-dpd = 60\n'


def sample():
    device = dict(platform='Android', agent=AGENT, model='')
    return dict(available=True, users={'alice': dict(
        sessions=1, devices=[device.copy()], last_device=device.copy(),
        device_history=[dict(device, last_seen=int(time.time()))])})


@pytest.fixture
def agent(tmp_path):
    a = load_module('android_agent', 'scripts/node-agent.py')
    a.OCSERV = tmp_path / 'ocserv.conf'
    a.OCSERV.write_text('config-per-user = ' + str(a.LIMITS) + '/\ndpd = 90\nmobile-dpd = 300\n')
    return a


def targets(a, report, limit=1):
    return a.android_dpd_targets(report, {'alice': ['alice:*:fixture', 0, limit]})


@pytest.mark.parametrize('bad', [
    {'agent': 'Cisco AnyConnect'}, {'agent': 'OpenConnect VPN Agent (Java)X'},
    {'platform': 'apple-ios'}, {'platform': ''}, {'agent': ''},
    {'platform': None}, {'agent': 7}, None,
])
@pytest.mark.parametrize('where', ['history', 'last', 'active'])
def test_unknown_or_mixed_clients_keep_their_existing_timing(agent, bad, where):
    data = sample()
    assert targets(agent, data) == {'alice'}
    row = data['users']['alice']
    d = None if bad is None else dict(row['last_device'], **bad)
    if where == 'history':
        row['device_history'].append(d)
    elif where == 'last':
        row['last_device'] = d
    else:
        row['devices'] = [d]
    assert not targets(agent, data)


@pytest.mark.parametrize('setting', [
    'mobile-dpd = 45', 'dpd = 61', 'config-per-group = /admin',
    'default-user-config = /other', 'config-per-user = /custom',
    '[vhost:test.example]\nmobile-dpd = 180', 'supplemental-config = radius',
])
def test_custom_config_is_not_overridden(agent, setting):
    with agent.OCSERV.open('a') as f:
        f.write(setting + '\n')
    assert not targets(agent, sample())


def test_unavailable_stale_or_incomplete_measurement_cannot_select_accounts(agent):
    assert not targets(agent, None)
    assert not targets(agent, {'available': True, 'users': []})
    assert not targets(agent, dict(sample(), available=False))
    assert not targets(agent, sample(), limit=2)
    for change in (dict(device_history=[]), dict(devices=[]), dict(sessions=2),
                   dict(device_history=sample()['users']['alice']['device_history'] * 31)):
        data = sample()
        data['users']['alice'].update(change)
        assert not targets(agent, data)
    data = sample()
    row = data['users']['alice']
    row.update(sessions=0, devices=[])
    assert targets(agent, data) == {'alice'}
    row['device_history'][0]['last_seen'] -= 31*86400
    assert not targets(agent, data)
    agent.OCSERV.unlink()
    assert not targets(agent, sample())


def test_full_30_entry_node_report_and_mixed_oldest_device(agent):
    data = sample()
    row = data['users']['alice']
    first = row['device_history'][0]
    row['device_history'] = [dict(first, last_seen=first['last_seen'] - 300*i) for i in range(30)]
    assert targets(agent, data) == {'alice'}
    row['device_history'][-1].update(platform='apple-ios', agent='Cisco')
    assert not targets(agent, data)


def save_device(t, event, worker, **extra):
    env = dict(USERNAME='alice', REASON=event, ID=str(worker), **extra)
    with patch.dict(os.environ, env, clear=True):
        t.save_session()


@pytest.mark.parametrize('transport', ['TLS', 'DTLS'])
@pytest.mark.parametrize('platform', ['Android', ''])
def test_control_only_peer_keeps_slot_until_confirmed_disconnect(gated, platform, transport):
    h, local, (east, west), _ = gated
    a, t = east.agent, east.traffic
    paths = [a.PASSWD, a.CONFIG, h.PASSWD, h.META]
    old = [p.read_bytes() for p in paths]
    a.OCSERV.write_text(a.initial_certificate_config('/chain.pem', '/key.pem', 443))
    original = a.OCSERV.read_bytes()
    commands = []
    def record(*args, **kwargs):
        commands.append(args)
        return SimpleNamespace(returncode=0, stdout='[]')
    a.command = record
    assert hook(t, 51)
    save_device(t, 'connect', 51, USER_AGENT=AGENT, DEVICE_PLATFORM=platform)
    row = dict(State='connected', Username='alice', ID=51, RX=0, TX=0,
               raw_connected_at=int(time.time()), **{'TLS cipher': 'TLS', 'User-Agent': AGENT})
    if transport == 'DTLS':
        row['DTLS cipher'] = 'DTLS'
    t.live_sessions = lambda: [row]
    a.synchronize()
    path = a.LIMITS / 'alice'
    assert path.read_bytes() == FAST
    stamp = path.stat().st_ino
    assert (a.LIMITS / 'bob').read_bytes() == LIMIT
    assert (west.agent.LIMITS / 'alice').read_bytes() == LIMIT
    # Zero user bytes never mean a dead peer. No churn on the cached lease pass.
    a.synchronize()
    assert path.stat().st_ino == stamp
    assert not hook(west.traffic, 52)
    assert not hook(local, 53)
    assert a.OCSERV.read_bytes() == original
    assert old == [p.read_bytes() for p in paths]
    assert not any('disconnect' in c or 'terminate' in c or 'systemctl' in c for c in commands)
    # Model ocserv's authenticated close. A new login must not require
    # toggling the subscription and a second device must still be rejected.
    assert hook(t, 51, event='disconnect')
    save_device(t, 'disconnect', 51, STATS_BYTES_IN='12', STATS_BYTES_OUT='34')
    t.live_sessions = lambda: []
    a.synchronize()
    assert path.read_bytes() == FAST
    assert hook(t, 54)
    assert not hook(west.traffic, 55)
    with sqlite3.connect(t.DB) as db:
        assert db.execute("SELECT up, down FROM usage WHERE username='alice'").fetchone() == (12, 34)
    # When a different device appears, do not keep the Android policy.
    save_device(t, 'connect', 54, USER_AGENT='Cisco Secure Client', DEVICE_PLATFORM='apple-ios')
    t.live_sessions = lambda: [dict(row, ID=54, **{'User-Agent': 'Cisco Secure Client',
                                                  'Device Platform': 'apple-ios'})]
    a.synchronize()
    assert path.read_bytes() == LIMIT
    assert not hook(local, 56)


def test_dpd_hint_never_changes_secrets_or_survives_account_replacement(gated):
    _, _, (node, _), _ = gated
    a = node.agent
    accounts = a.read_json(a.SNAPSHOT, {})['accounts']
    before = copy.deepcopy(accounts)
    path = a.LIMITS / 'alice'
    a.apply_accounts(accounts, android_dpd={'alice'})
    assert path.read_bytes() == FAST
    a.apply_accounts(accounts)
    assert path.read_bytes() == FAST and accounts == before
    accounts['alice'][2] = 2
    a.apply_accounts(accounts, android_dpd={'alice'})
    assert path.read_bytes() == b'max-same-clients = 2\n'
    a.apply_accounts(before, android_dpd={'alice'})
    assert path.read_bytes() == FAST
    accounts['alice'][2] = 1
    accounts['alice'][0] = 'alice:*:$6$example$accountReplaced'
    a.command = lambda *a, **k: SimpleNamespace(returncode=3, stdout='')
    a.apply_accounts(accounts, android_dpd={'alice'})
    assert path.read_bytes() == LIMIT
