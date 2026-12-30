"""Synthetic profile downloads and post-authentication hooks, not a Cisco client or cookie exchange."""
import time
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from test_diagnostics37 import BASE, web
from test_ios_routing63 import FIRST, NOW, SECOND, THIRD, routes
from test_node_isolation import fleet, installed
from test_session_admission import gated, hook


@pytest.mark.parametrize('agent,query,primary', [
    ('iPhone', 'ios=1', SECOND),
    ('Android', 'client=cisco', FIRST),
    ('Android', 'client=openconnect', FIRST),
])
def test_download_after_health_change_keeps_selected_address(routes, web, agent, query, primary):
    # The fixture has two recent failures on FIRST and an unauthorized fourth gateway.
    web.helper = routes.locked_action
    client = web.app.test_client()
    saved = routes.META.read_bytes()
    token = routes.load_meta()['users']['alice']['profile_token']
    url = f'/customer-profile/{token}.xml?{query}'

    def download(path):
        response = client.get(path, base_url=BASE, headers={'User-Agent': agent})
        assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
        assert all(value not in response.text for value in (token, 'alice', 'fixture', 'Password'))
        root = ET.fromstring(response.data)
        auto = root.find('{*}ClientInitialization/{*}AutoReconnect')
        assert auto.text == 'true' and auto.get('UserControllable') == 'false'
        assert auto.findtext('{*}AutoReconnectBehavior') == 'ReconnectAfterResume'
        rows = root.findall('{*}ServerList/{*}HostEntry')
        assert rows[0].findtext('{*}MobileHostEntryInfo/{*}ActivateOnImport') == 'true'
        return {row.findtext('{*}HostAddress'): row.findtext('{*}HostName') for row in rows}

    before = download(url)
    assert next(iter(before)) == primary and set(before) == {FIRST, SECOND, THIRD}
    with routes.health_database() as (db, _):
        db.execute('UPDATE samples SET error=NULL')
    routes.time.time = lambda: NOW + 20
    assert next(iter(download(url))) == FIRST
    pinned = download(url + '&pick=' + web.endpoint_key({'host': primary}))
    assert next(iter(pinned)) == primary and pinned == before
    assert routes.META.read_bytes() == saved


@pytest.mark.parametrize('gap,address', [(10, '198.51.100.8'), (20, '2001:db8::8')])
@pytest.mark.parametrize('state', ['active', 'expired', 'disabled'])
def test_new_worker_after_ip_change_obeys_current_access(gated, gap, address, state):
    h, local, (east, west), _ = gated
    now = int(time.time())
    h.time = local.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: now
    meta = h.load_meta()
    meta['users']['alice']['expires_at'] = now + (gap if state == 'expired' else 300)
    h.save_meta(meta)
    assert hook(east.traffic, 71, name='bob')
    neighbor = h.load_nodes()['admission']['slots'][east.id]['bob']
    original = dict(USERNAME='alice', ID='72', REASON='connect', IP_REAL='192.0.2.2')
    assert local.check_admission(original)
    now += gap
    # Loss of data alone does not release the active reservation.
    assert not hook(west.traffic, 73)
    assert local.check_admission(dict(original, REASON='disconnect', STATS_DURATION=str(gap)))
    if state == 'disabled':
        meta['users']['alice']['status'] = 'disabled'
        h.save_meta(meta)
    attempt = dict(original, ID='74', IP_REAL=address)
    assert local.check_admission(attempt) is (state == 'active')
    assert not hook(west.traffic, 75)
    assert h.load_nodes()['admission']['slots'][east.id]['bob'] == neighbor


@pytest.mark.parametrize('source', ['local', 'node'])
def test_rejected_second_connect_cannot_erase_active_workers_release(gated, source):
    h, local, (east, west), _ = gated
    server = local if source == 'local' else east.traffic
    assert hook(server, 81)
    assert not hook(server, 81)
    assert not hook(west.traffic, 82)
    assert hook(server, 81, event='disconnect')
    assert hook(server, 83)
    assert not hook(west.traffic, 84)


@pytest.mark.parametrize('source', ['local', 'node'])
def test_delayed_disconnect_after_ip_change_keeps_reused_worker(gated, source):
    h, local, (east, west), _ = gated
    server = local if source == 'local' else east.traffic
    now = int(time.time())
    h.time = server.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: now
    original = dict(USERNAME='alice', ID='85', REASON='connect', IP_REAL='192.0.2.2')
    assert server.check_admission(original)
    now += 90
    ended = dict(original, REASON='disconnect', STATS_DURATION='90')
    assert server.check_admission(ended)
    now += 10
    current = dict(original, IP_REAL='198.51.100.8')
    assert server.check_admission(current)
    now += 10
    assert server.check_admission(ended)
    assert not hook(west.traffic, 86)
    assert server.check_admission(dict(current, REASON='disconnect', STATS_DURATION='10'))
    assert hook(west.traffic, 87)
