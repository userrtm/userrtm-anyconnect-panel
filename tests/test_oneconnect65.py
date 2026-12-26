"""OneConnect to Cisco is an explicit switch, never a connection claim."""
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import pytest

from test_ios_ui63 import ANDROID, IPAD, IOS, HOSTS, OUTSIDE, assigned
from test_oneconnect60 import links, oneconnect_web, profiles
from test_personal59 import BASE, TOKEN, URL, private_web
from test_ui_browser import ROOT, browser


pytestmark = pytest.mark.usefixtures('oneconnect_web')


def retry_link(page):
    link, = [url for url in links(page) if url.startswith(URL + '?client=cisco&retry=')]
    return link


@pytest.mark.parametrize('agent', [IOS, IPAD])
@pytest.mark.parametrize('locale', ['tk', 'ru', 'tr', 'en'])
def test_private_retry_keeps_host_and_port_and_separates_credentials(private_web, agent, locale):
    web, client, data = private_web
    data.update(endpoints=[dict(host=HOSTS[0], port=4444), dict(host=HOSTS[0], port=443)],
                web_login_code='single-use-secret', web_login_refresh_seconds=75)
    page = client.get(URL + '?client=oneconnect', headers={**agent, 'Accept-Language': locale}, base_url=BASE)
    assert page.status_code == 200 and web.ONECONNECT_COPY[locale]['retry'] in page.text
    original = profiles(page, [TOKEN, data['password'], data['username'], data['profile_token']])
    assert original[0][:2] == (HOSTS[0], '4444') and original[0][2] in page.text
    assert original[0][2] != original[1][2]
    assert data['profile_token'] not in page.text and data['web_login_code'] not in page.text
    url = retry_link(page)
    assert all(value not in url for value in (HOSTS[0], data['username'], data['password']))
    data['endpoints'].reverse()
    switch = client.get(url + '&lang=' + locale, headers=agent, base_url=BASE)
    assert switch.status_code == 303 and switch.location == url
    cisco = client.get(switch.location, headers=agent, base_url=BASE)
    assert cisco.status_code == 200 and cisco.headers['Content-Language'] == locale
    assert web.helper.call_args.args[0]['skip_web_login'] is True
    assert data['web_login_code'] not in cisco.text
    connect, = [url for url in links(cisco) if url.startswith('anyconnect:connect?')]
    fields = parse_qs(urlsplit(connect).query)
    assert fields['host'] == [HOSTS[0] + ':4444']
    assert fields['prefill_username'] == [data['username']] and 'prefill_password' not in fields
    profile, = [url for url in links(cisco) if url.startswith('anyconnect:import?')]
    target, = parse_qs(urlsplit(profile).query)['uri']
    xml = client.get(target, base_url=BASE)
    assert xml.status_code == 200 and web.helper.call_args.args[0]['prefer_stable_ios']
    document = ElementTree.fromstring(xml.data)
    assert document.find('.//{*}AutoReconnectBehavior').text == 'ReconnectAfterResume'
    assert [entry.text for entry in document.findall('.//{*}HostEntry/{*}HostAddress')] == [
        HOSTS[0] + ':4444', HOSTS[0]]
    assert data['password'] not in xml.text and data['web_login_code'] not in xml.text
    # A reassignment to just the default port cannot silently repurpose the old link.
    data['endpoints'] = [dict(host=HOSTS[0])]
    for path in (url, target):
        stale = client.get(path, headers=agent, base_url=BASE)
        assert stale.status_code == 404 and data['password'] not in stale.text
        assert 'anyconnect:connect' not in stale.text and '<HostAddress>' not in stale.text


def test_retry_revalidates_current_assignment(assigned):
    web, client, data = assigned
    link = retry_link(client.get(URL + '?client=oneconnect', headers=IOS, base_url=BASE))
    data.update(tunnel_domain=HOSTS[1], tunnel_domains=HOSTS[1:] + HOSTS[:1],
                endpoints=[dict(host=h) for h in HOSTS[1:] + HOSTS[:1]], ios_reordered=True)
    cisco = client.get(link + '&server=' + OUTSIDE + '&port=1234', headers=IOS, base_url=BASE)
    assert cisco.status_code == 200 and OUTSIDE not in cisco.text
    fields = [parse_qs(urlsplit(url).query) for url in links(cisco) if url.startswith('anyconnect:connect?')]
    assert [entry['host'][0] for entry in fields] == HOSTS
    assert all('prefill_password' not in entry for entry in fields)
    invalid = client.get(URL + '?client=cisco&retry=' + OUTSIDE, headers=IOS, base_url=BASE)
    assert invalid.status_code == 404 and OUTSIDE not in invalid.text
    assert data['password'] not in invalid.text and data['web_login_code'] not in invalid.text
    data['endpoints'][-1] = dict(host=OUTSIDE)
    assert client.get(link, headers=IOS, base_url=BASE).status_code == 503
    web.helper.side_effect = web.CustomerProfileNotFound()
    assert client.get(link, headers=IOS, base_url=BASE).status_code == 404


@pytest.mark.parametrize('path,agent', [(URL, ANDROID), ('/setup', IOS), (URL, {})])
def test_retry_is_private_and_ios_only(private_web, path, agent):
    _, client, _ = private_web
    page = client.get(path + '?client=oneconnect&platform=ios', headers=agent, base_url=BASE)
    assert page.status_code == 200 and 'oneconnect-retry' not in page.text


def test_retry_mobile_without_external_launch(browser, private_web):
    _, client, data = private_web
    data.update(endpoints=[dict(host=HOSTS[0], port=4444)])
    page = browser.new_page(viewport={'width': 320, 'height': 640}, is_mobile=True, has_touch=True,
                            user_agent=IOS['User-Agent'], color_scheme='dark')
    page.set_default_timeout(4000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        target = urlsplit(route.request.url)
        if target.netloc != urlsplit(BASE).netloc or route.request.method != 'GET':
            errors.append('Unexpected external request')
            return route.abort()
        if target.path == '/static/style.css':
            return route.fulfill(path=ROOT/'static/style.css')
        response = client.get(target.path+'?'+target.query, base_url=BASE,
                              headers={**IOS, 'Accept-Language': 'ru'})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(BASE + URL + '?client=oneconnect')
        page.locator('#oneconnect-retry summary').click()
        assert 'Share logs' in page.locator('#oneconnect-retry').inner_text()
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        page.locator('#oneconnect-cisco').click()
        assert page.locator('#ios-reconnect-profile').is_visible()
        assert page.locator('#setup-cisco-target strong').inner_text() == HOSTS[0] + ':4444'
        assert page.evaluate('document.body.scrollWidth <= innerWidth') and not errors
    finally:
        page.close()
