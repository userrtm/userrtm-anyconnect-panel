"""Private multi-tunnel imports, using isolated data and browser fixtures."""
from urllib.parse import parse_qs, urljoin, urlsplit
from xml.etree import ElementTree as ET

import pytest

from test_gateway_guard35 import BASE as PANEL, admin
from test_ios_ui63 import ANDROID, HOSTS, IOS, OUTSIDE, assigned
from test_multi_tunnel51 import THREE, access, enroll_third, fleet
from test_oneconnect60 import links
from test_personal59 import BASE, TOKEN, URL, private_web
from test_tunnel_policy import ONE, TWO, assign, customer, hub, installed
from test_ui_browser import ROOT, browser


def bundle(page, client):
    if client == 'cisco':
        uri, = [link for link in links(page) if link.startswith('anyconnect:import?')]
        params = parse_qs(urlsplit(uri).query, strict_parsing=True)
        assert params['type'] == ['profile']
        return params['uri'][0]
    uri, = [link for link in links(page) if '/customer-profile/' in link]
    assert parse_qs(urlsplit(uri).query)['download'] == ['1']
    return uri


def check_xml(xml, target, allowed, client):
    assert xml.status_code == 200 and xml.mimetype == 'application/xml'
    assert 'no-store' in xml.headers['Cache-Control']
    doc = ET.fromstring(xml.data)
    rows = doc.findall('{*}ServerList/{*}HostEntry')
    addresses = [row.findtext('{*}HostAddress') for row in rows]
    assert addresses[0] == target and len(addresses) == len(set(addresses)) == len(allowed)
    assert set(addresses) == set(allowed)
    active = '{*}MobileHostEntryInfo/{*}ActivateOnImport'
    assert rows[0].findtext(active) == 'true' and len(doc.findall('.//{*}ActivateOnImport')) == 1
    assert doc.findtext('.//{*}AutoReconnectBehavior') == 'ReconnectAfterResume'
    assert 'Fips' not in xml.text and 'FIPS' not in xml.text
    if client == 'openconnect':
        assert xml.headers['Content-Disposition'] == 'attachment; filename="UserrTM-OpenConnect.xml"'
        assert [node.text for node in doc.findall('.//{*}HostAddress')] == addresses
        assert [row.findtext('{*}HostName') for row in rows] == addresses
    else:
        for host, row in zip(addresses, rows):
            backups = row.findall('{*}BackupServerList/{*}HostAddress')
            assert [node.text for node in backups] == [item for item in addresses if item != host]
    return rows


@pytest.mark.parametrize('app,agent', [('cisco', IOS), ('cisco', ANDROID), ('openconnect', ANDROID)])
def test_choose_every_tunnel_and_recheck_on_download(assigned, app, agent):
    web, client, data = assigned
    root = URL + '?client=' + app
    initial = client.get(root, base_url=BASE, headers=agent)
    options = [link for link in links(initial) if link.startswith('?client=' + app + '&pick=')]
    assert len(options) == 2
    for target, path in zip(HOSTS, [root] + [URL + o for o in options]):
        page = client.get(path, base_url=BASE, headers=agent)
        assert page.status_code == 200 and OUTSIDE not in page.text
        assert ('class="setup-guide setup-fips"' in page.text) == (app == 'cisco' and agent == IOS)
        if path != root:
            assert web.helper.call_args.args[0]['skip_web_login']
            assert data['web_login_code'] not in page.text
            changed = client.get(path + '&lang=tk', base_url=BASE, headers=agent)
            assert changed.status_code == 303 and changed.location == path
        uri = bundle(page, app)
        assert parse_qs(urlsplit(uri).query)['pick'] == [web.endpoint_key(dict(host=target))]
        assert all(secret not in uri for secret in (data['password'], TOKEN, data['web_login_code']))
        # The downloader can see a different order than the setup page.
        data.update(tunnel_domain=HOSTS[-1], tunnel_domains=HOSTS[::-1],
                    endpoints=[dict(host=h) for h in HOSTS[::-1]])
        xml = client.get(uri, base_url=BASE)
        entries = check_xml(xml, target, HOSTS, app)
        assert all(secret not in xml.text for secret in
                   (data['password'], data['username'], data['web_login_code'], TOKEN, data['profile_token'], OUTSIDE))
        if app == 'cisco':
            fields = [parse_qs(urlsplit(u).query) for u in links(page) if u.startswith('anyconnect:connect?')]
            names = {row.findtext('{*}HostAddress'): row.findtext('{*}HostName') for row in entries}
            assert fields[0]['host'] == [target] and len(fields) == len(names)
            for i, params in enumerate(fields):
                assert params['name'] == [names[params['host'][0]]]
                if i or path != root:
                    assert 'prefill_password' not in params
        else:
            assert [u for u in links(page) if u.startswith('openconnect://')][0] == 'openconnect://' + target
        data.update(tunnel_domain=HOSTS[0], tunnel_domains=HOSTS.copy(),
                    endpoints=[dict(host=h) for h in HOSTS])


@pytest.mark.parametrize('app', ['cisco', 'openconnect'])
def test_all_tunnels_live_permissions_and_reassignment(fleet, admin, monkeypatch, app):
    enroll_third(fleet, monkeypatch)
    assign(fleet, THREE, 'carol')
    access(fleet, 'all')
    row = fleet.load_meta()['users']['alice']
    path = '/setup/' + row['setup_token']
    page = admin.get(path + '?client=' + app, base_url=PANEL)
    choice = [l for l in links(page) if l.startswith('?client=' + app + '&pick=')][-1]
    selected = admin.get(path + choice, base_url=PANEL)
    uri = bundle(selected, app)
    target = ET.fromstring(admin.get(uri, base_url=PANEL).data).findtext('.//{*}HostEntry/{*}HostAddress')
    assert target in {ONE, TWO, THREE}
    check_xml(admin.get(uri, base_url=PANEL), target, {ONE, TWO, THREE}, app)
    remaining = sorted({ONE, TWO, THREE} - {target})
    access(fleet, 'selected', remaining)
    for stale in (uri, path + choice, path + '?client=' + app + '&pick=unlisted.example.test'):
        result = admin.get(stale, base_url=PANEL)
        assert result.status_code == 404 and target not in result.text
        assert 'id="setup-password"' not in result.text and '<HostAddress>' not in result.text
    now = admin.get(path + '?client=' + app, base_url=PANEL)
    assert target not in now.text
    check_xml(admin.get(bundle(now, app), base_url=PANEL), remaining[0], remaining, app)


@pytest.mark.parametrize('app', ['cisco', 'openconnect'])
@pytest.mark.parametrize('lang,width', [('tk', 360), ('ru', 320), ('en', 375), ('tr', 390)])
def test_pick_on_phone(browser, assigned, app, lang, width):
    web, client, data = assigned
    headers = IOS if app == 'cisco' else ANDROID
    page = browser.new_page(viewport=dict(width=width, height=800), user_agent=headers['User-Agent'],
                            has_touch=True, is_mobile=True, color_scheme='dark' if width <= 360 else 'light')
    errors = []
    page.set_default_timeout(5000)
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        parts = urlsplit(route.request.url)
        if parts.netloc != urlsplit(BASE).netloc:
            errors.append('Unexpected external request')
            return route.abort()
        if parts.path == '/static/style.css':
            return route.fulfill(path=ROOT/'static/style.css')
        response = client.get(parts.path + '?' + parts.query, base_url=BASE,
                              headers={**headers, 'Accept-Language': lang})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(BASE + URL + '?client=' + app)
        assert page.locator('.setup-import b').inner_text() == '3'
        assert page.locator('.tunnel-launch').count() == 2
        second = page.locator('.tunnel-pick').last
        expected = urljoin(page.url, second.get_attribute('href'))
        second.click()
        page.wait_for_url(expected)
        assert page.locator('#setup-' + app + '-target strong').inner_text() == HOSTS[-1]
        assert page.locator('#setup-server-address').input_value() == HOSTS[-1]
        assert page.locator('.setup-language a[lang="tr"]').get_attribute('href').endswith(urlsplit(expected).query)
        assert page.locator('.setup-fips').count() == (app == 'cisco')
        if app == 'cisco':
            page.locator('.setup-fips summary').click()
            assert 'Settings → VPN FIPS Mode' in page.locator('.setup-fips p').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert page.locator('.subscription-card, #setup-reveal').count() == 0
        assert not errors
    finally:
        page.close()
