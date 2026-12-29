"""Refresh an already open setup page after the server commits a new assignment."""
import json
from urllib.parse import urlsplit

import pytest

from test_offline_move_nodes import fleet, gated, installed, nodes, remote_move
from test_personal59 import BASE, TOKEN, URL, private_web
from test_ui_browser import ROOT, browser, pw


OLD = 'a4' * 16
NEW = 'f7' * 16
HEADER = 'X-Access-Revision'


def test_real_queued_node_move_changes_private_revision_only_when_applied(remote_move, private_web):
    case = remote_move
    h = case.h
    web, client, _ = private_web
    web.helper = h.locked_action
    h.NETWORK.write_text(json.dumps({'primary_host': 'main.example.test', 'subscription_base_url': BASE}))
    user = h.load_meta()['users']['alice']
    path = '/setup/' + user['setup_token']

    def revision():
        response = client.head(path + '?status=1', base_url=BASE)
        assert response.status_code == 200 and not response.data
        assert 'example.test' not in response.headers[HEADER]
        return response.headers[HEADER]

    before = revision()
    initial = client.get(path + '?client=cisco', base_url=BASE)
    assert before in initial.text and 'west.example.test' in initial.text
    assert 'east.example.test' not in initial.text and user['pending_move']['id'] not in initial.text
    for seconds in (15, 30, 45, 60):
        case.poll(seconds)
        case.queued()
        assert revision() == before
    case.poll(75)
    case.arrived(75)
    after = revision()
    updated = client.get(path + '?client=cisco', base_url=BASE)
    assert after != before and after in updated.text and before not in updated.text
    assert 'east.example.test' in updated.text and 'west.example.test' not in updated.text
    assert revision() == after


def test_private_status_header_only_contains_valid_revision(private_web):
    web, client, data = private_web
    data['access_revision'] = OLD
    response = client.head(URL + '?status=1', base_url=BASE)
    web.helper.assert_called_once_with(dict(op='customer_status', token=TOKEN, check_only=True))
    assert response.status_code == 200 and not response.data
    assert response.headers[HEADER] == OLD
    assert response.headers['Cache-Control'] == 'no-store, private'
    assert response.headers['Referrer-Policy'] == 'no-referrer'
    assert all(value not in str(response.headers) for value in (TOKEN, data['profile_token'], data['password']))
    for path in (URL + '?status=1', URL, '/setup?client=cisco'):
        response = client.get(path, base_url=BASE)
        assert response.status_code == 200 and HEADER not in response.headers and OLD not in response.text
    for marker in (None, {}, [OLD], 17, OLD.upper(), OLD[:-1], OLD + '\r\nX-Test: bad', TOKEN):
        data['access_revision'] = marker
        response = client.head(URL + '?status=1', base_url=BASE)
        assert response.status_code == 200 and HEADER not in response.headers
        assert HEADER not in client.get(URL + '?client=cisco', base_url=BASE).text


@pytest.mark.parametrize('app,selection', [('cisco', ''), ('cisco', 'pick'), ('cisco', 'retry'),
                                           ('openconnect', 'pick')])
def test_visible_private_page_follows_committed_move(browser, private_web, app, selection):
    web, client, data = private_web
    old_host, new_host = 'old.example.test', 'new.example.test'
    endpoint = dict(host=old_host, port=443)
    data.update(access_revision=OLD, node_access=True, tunnel_domain=old_host,
                tunnel_domains=[old_host], endpoints=[endpoint])
    canonical = BASE + URL + '?client=' + app
    initial = canonical + ('&' + selection + '=' + web.endpoint_key(endpoint) if selection else '')
    page = browser.new_page(viewport=dict(width=360, height=800), user_agent='iPhone', is_mobile=True)
    page.set_default_timeout(4000)
    visits, errors = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""const schedule = window.setTimeout;
        window.setTimeout = (fn, delay, ...args) => {
            if (fn.name === 'refreshSubscription' && delay === 30000) {
                window.checkAccess = fn;
                return 0;
            }
            return schedule(fn, delay, ...args);
        };""")

    def serve(route):
        request = route.request
        target = urlsplit(request.url)
        if target.netloc == urlsplit(BASE).netloc and target.path == '/static/style.css':
            return route.fulfill(path=ROOT / 'static/style.css')
        if target.path != URL or target.netloc != urlsplit(BASE).netloc or request.method not in ('GET', 'HEAD'):
            errors.append('Unexpected request')
            return route.abort()
        visits.append((request.method, target.query))
        response = client.open(target.path + '?' + target.query, method=request.method,
                               base_url=BASE, headers={'User-Agent': 'iPhone', 'Accept-Language': 'ru'})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(initial)
        target = page.locator('#setup-' + app + '-target strong')
        pw.expect(target).to_have_text(old_host)
        history = page.evaluate('history.length')
        # A queued move has not changed the grant. Missing or unavailable status must not loop.
        for marker in (OLD, None, 'invalid'):
            data['access_revision'] = marker
            page.evaluate('window.checkAccess()')
        web.helper.side_effect = RuntimeError('busy')
        page.evaluate('window.checkAccess()')
        web.helper.side_effect = None
        assert visits == [('GET', urlsplit(initial).query)] + [('HEAD', 'status=1')] * 4
        assert page.url == initial
        data.update(access_revision=NEW, tunnel_domain=new_host, tunnel_domains=[new_host],
                    endpoints=[dict(host=new_host, port=443)])
        with page.expect_navigation(url=canonical):
            page.evaluate('void window.checkAccess()')
        pw.expect(target).to_have_text(new_host)
        assert page.evaluate('history.length') == history and old_host not in page.content()
        assert new_host in page.locator('.setup-connect').get_attribute('href')
        assert visits[-2:] == [('HEAD', 'status=1'), ('GET', 'client=' + app)]
        assert [method for method, _ in visits].count('GET') == 2
        page.evaluate('window.checkAccess()')
        assert visits[-1] == ('HEAD', 'status=1')
        # Only the open page changes selection. Never authorize a stale explicit destination.
        if selection:
            assert client.get(initial, headers={'User-Agent': 'iPhone'}).status_code == 404
        web.helper.side_effect = web.CustomerProfileNotFound()
        page.evaluate('window.checkAccess()')
        assert page.locator('#setup-password, .setup-connect').count() == 0
        assert page.url == canonical and not errors
    finally:
        page.close()
