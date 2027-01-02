"""Synthetic, fully local mobile enrollment and Cisco profile tests."""
import base64
import os
import subprocess
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from urllib.parse import urlsplit

import pytest
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from test_personal59 import BASE, TOKEN, URL, personal, private_web
from test_tunnel_policy import call, customer, hub, installed
from test_restore_integration import load_module
from html import unescape
from urllib.parse import parse_qs
from test_certificate_ingress import ONE, TWO, PILOT, pilot
from test_oneconnect60 import oneconnect_web

POST = {"username": "demo", "password": "test-initial-credential", "label": "Phone 1"}
CISCO = URL + "?client=cisco"


@pytest.fixture
def authorized(private_web):
    web, client, data = private_web
    data.update(device_login=True, device_enrollment=True)
    page = client.get(CISCO, base_url=BASE)
    assert page.status_code == 200 and 'no-store' in page.cache_control
    csrf = re.search(r"'X-CSRF-Token':\"([0-9a-f]{64})\"", page.text)[1]
    web.helper.reset_mock()
    return web, client, {'Origin': BASE, 'X-CSRF-Token': csrf}


@pytest.mark.parametrize('auth,grant,available', [
    (True, True, True), (False, False, False), (True, False, False),
    ('true', 'true', False), (1, 1, False),
])
def test_enrollment_only_on_approved_personal_page(private_web, auth, grant, available):
    web, client, data = private_web
    data.update(device_login=auth, device_enrollment=grant,
                web_login_code='single-use', web_login_refresh_seconds=75)
    for path in (CISCO, URL, URL + '?client=openconnect', URL + '?status=1', '/setup?client=cisco'):
        page = client.get(path, base_url=BASE)
        assert page.status_code == 200
        assert ('id="device-form"' in page.text) == (available and path == CISCO)
        if auth is True and path != '/setup?client=cisco':
            assert not any(s in page.text for s in ('id="setup-password"', 'single-use', 'fixture'))
    if auth is not True:
        old = client.get(CISCO, base_url=BASE).text
        assert 'prefill_password=single-use' in old and 'value="fixture"' in old
    assert 'id="device-form"' not in client.get(CISCO, base_url=BASE.replace('https:', 'http:')).text
    assert not any(c.args[0]['op'] == 'device_issue' for c in web.helper.call_args_list)


@pytest.mark.parametrize('agent', ['iPhone', 'Android', 'Desktop'])
def test_all_allowed_hosts_and_new_profiles_use_auto(private_web, agent):
    web, client, data = private_web
    path = '/customer-profile/' + data['profile_token'] + '.xml'
    data.update(device_login=True, node_access=True)
    for hosts in (['a.invalid'], ['a.invalid', 'b.invalid:4443', 'c.invalid'], ['c.invalid', 'b.invalid:4443']):
        data.update(tunnel_domain=hosts[0], tunnel_domains=hosts, endpoints=[
            dict(host=h.split(':')[0], port=int(h.split(':')[1]) if ':' in h else 443) for h in hosts])
        key = web.endpoint_key(data['endpoints'][-1])
        fresh = client.get(path + '?pick=' + key, base_url=BASE, headers={'User-Agent': agent})
        assert fresh.status_code == 200 and 'no-store' in fresh.cache_control
        assert all(value not in fresh.text for value in (TOKEN, data['profile_token'], data['password'], data['username']))
        xml = ET.fromstring(fresh.data)
        rows = xml.findall('{*}ServerList/{*}HostEntry')
        assert [row.findtext('{*}HostAddress') for row in rows] == [hosts[-1], *hosts[:-1]]
        assert [e.text for e in xml.findall('.//{*}CertificatePolicy')] == ['Auto'] * len(hosts)
        assert [e.text for e in xml.findall('.//{*}ActivateOnImport')] == ['true']
        assert rows[0].findtext('{*}MobileHostEntryInfo/{*}ActivateOnImport') == 'true'
        assert {e.text for e in xml.findall('.//{*}HostAddress')} == set(hosts)
        assert 'CertificatePolicy' not in client.get(path + '?client=openconnect', base_url=BASE).text
        assert 'CertificatePolicy' not in client.get('/profile.xml', base_url=BASE).text
    data['device_login'] = False
    assert 'CertificatePolicy' not in client.get(path, base_url=BASE).text
    data['device_login'] = True
    data['endpoints'].append({'host': 'unassigned.invalid'})
    assert client.get(path, base_url=BASE).status_code == 503


def test_private_post_is_bound_to_session_link_and_origin(authorized):
    web, client, headers = authorized
    other = web.app.test_client()
    for tab, path, values in ((other, URL, headers), (client, URL, {}),
                               (client, URL + '9', headers), (client, URL, {'Origin': BASE}),
                               (client, URL, {**headers, 'Origin': 'http://subscriptions.example.test'}),
                               (client, URL, {**headers, 'Origin': BASE + '.bad.invalid'}),
                               (client, URL, {**headers, 'X-CSRF-Token': 'fake'})):
        r = tab.post(path, headers=values, json=POST, base_url=BASE)
        assert r.status_code == 403 and 'no-store' in r.cache_control
        assert r.headers['Referrer-Policy'] == 'no-referrer'
    assert client.post(URL + '?trace=1', headers=headers, json=POST, base_url=BASE).status_code == 400
    assert client.post(URL, headers=headers, data=POST, base_url=BASE).status_code == 400
    web.helper.assert_not_called()


@pytest.mark.parametrize('invalid', [
    {'op': 'other'}, {'export_password': 'caller-controlled'}, {'token': 'other'},
    {'username': 'bad user'}, {'username': 1}, {'password': ''}, {'password': None},
    {'password': 'line\nbreak'}, {'password': 'x' * 129}, {'password': 'x' * 4096},
    {'label': ' '}, {'label': None}, {'label': 'n' * 65}, {'label': 'a\u202eb'},
])
def test_invalid_requests_do_not_reach_privileged_helper(authorized, invalid):
    web, client, headers = authorized
    r = client.post(URL, headers=headers, json={**POST, **invalid}, base_url=BASE)
    assert r.status_code == 400
    web.helper.assert_not_called()


def test_link_limit_is_atomic_and_expires(authorized, monkeypatch):
    web, client, headers = authorized
    now = time.time()
    with closing(web.db()):
        pass

    def reserve(i):
        with web.app.test_request_context(URL, base_url=BASE, environ_base={'REMOTE_ADDR': '192.0.2.' + str(i)}):
            return web.device_attempt_delay(TOKEN)

    with ThreadPoolExecutor(max_workers=8) as pool:
        delays = list(pool.map(reserve, range(9)))
    assert delays.count(0) == 5
    response = client.post(URL, headers=headers, json=POST, base_url=BASE)
    assert response.status_code == 429 and 0 < int(response.headers['Retry-After']) <= 900
    web.helper.assert_not_called()
    monkeypatch.setattr(web.time, 'time', lambda: now + 910)
    assert reserve(2) == 0


def test_generic_credential_errors_and_rate_limit(authorized, caplog):
    web, client, headers = authorized
    web.helper.side_effect = RuntimeError(TOKEN + POST['password'])
    for expected in [403] * 5 + [429]:
        response = client.post(URL, headers=headers, json=POST, base_url=BASE)
        assert response.status_code == expected
        assert not any(s in response.text + caplog.text for s in (TOKEN, POST['password']))
    assert web.helper.call_count == 5
    with closing(sqlite3.connect(web.DB_PATH)) as con:
        counters = repr(con.execute('SELECT * FROM login_attempts').fetchall())
        assert not any(s in counters for s in (TOKEN, POST['password'], POST['username']))
    with web.app.test_request_context(URL, base_url=BASE, environ_base={'REMOTE_ADDR': '127.0.0.1'}):
        for i in range(45):
            assert not web.device_attempt_delay(str(i))
        assert web.device_attempt_delay('other') > 0


def test_private_response_contains_only_encrypted_p12_and_independent_password(authorized, tmp_path, caplog):
    web, client, headers = authorized
    store = load_module('identity98', 'scripts/device-identity.py').DeviceStore(tmp_path / 'authority')

    def issue(req):
        assert req == {**POST, 'op': 'device_issue', 'token': TOKEN, 'export_password': req['export_password']}
        assert req['export_password'] != POST['password']
        return store.issue(req['username'], 'a' * 64, req['label'], req['export_password'], 1)

    web.helper.side_effect = issue
    result = client.post(URL, json=POST, base_url=BASE, headers=headers)
    assert result.status_code == 200 and set(result.json) == {'pkcs12', 'export_password'}
    assert 'no-store' in result.cache_control and 'private' in result.cache_control
    assert result.headers['Referrer-Policy'] == 'no-referrer' and not result.location
    contents = base64.b64decode(result.json['pkcs12'], validate=True)
    pin = result.json['export_password']
    assert len(pin) >= 16
    with pytest.raises(ValueError):
        pkcs12.load_key_and_certificates(contents, POST['password'].encode())
    key, cert, _ = pkcs12.load_key_and_certificates(contents, pin.encode())
    assert key and cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == 'demo'
    for value in (TOKEN, POST['password'], pin, result.json['pkcs12']):
        assert value not in str(result.headers) + caplog.text
        assert value.encode() not in web.DB_PATH.read_bytes()


@pytest.fixture(scope="module")
def mobile_browser():
    import shutil
    from pathlib import Path
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        executable = os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("google-chrome")
        if not executable and not Path(driver.chromium.executable_path).exists():
            executable = shutil.which("chromium")
            if not executable:
                pytest.skip("Install Chromium or set CHROMIUM_EXECUTABLE to run browser tests")
        instance = driver.chromium.launch(executable_path=executable)
        yield instance
        instance.close()


@pytest.mark.parametrize('agent,language,width', [
    ('iPhone', 'tr', 360), ('Android', 'tk', 375), ('Android', 'ru', 320), ('iPhone', 'en', 392),
])
def test_local_browser_file_and_import_password(mobile_browser, private_web, tmp_path, agent, language, width):
    web, client, data = private_web
    data.update(device_login=True, device_enrollment=True)
    store = load_module('identity98_mobile', 'scripts/device-identity.py').DeviceStore(tmp_path / 'authority')
    errors, requests, calls = [], [], []

    def authorize(req):
        if req['op'] == 'device_issue':
            calls.append(req['op'])
            if req['username'] != POST['username'] or req['password'] != POST['password']:
                raise RuntimeError('private failure')
            return store.issue(req['username'], 'a' * 64, req['label'], req['export_password'], 1)
        return data

    def serve(route):
        req = route.request
        parts = urlsplit(req.url)
        requests.append(req.url)
        if parts.netloc != urlsplit(BASE).netloc or parts.path not in ('/static/style.css', URL):
            errors.append('external request')
            return route.abort()
        headers = {'User-Agent': agent, 'Accept-Language': language}
        if req.method == 'POST':
            assert not parts.query and req.headers['origin'] == BASE
            headers.update({'Origin': req.headers['origin'], 'X-CSRF-Token': req.headers['x-csrf-token']})
            response = client.post(URL, headers=headers, json=req.post_data_json, base_url=BASE)
        else:
            response = client.open(parts.path + '?' + parts.query, base_url=BASE,
                                   method=req.method, headers=headers)
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    web.helper.side_effect = authorize
    page = mobile_browser.new_page(viewport={'width': width, 'height': 820}, user_agent=agent,
                                    is_mobile=True, has_touch=True, accept_downloads=True)
    page.set_default_timeout(5000)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.route('**/*', serve)
    try:
        page.goto(BASE + CISCO)
        assert page.locator('#device-title').inner_text() == web.DEVICE_SETUP_COPY[language]['title']
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.locator('#device-user').fill(POST['username'])
        page.locator('#device-password').fill('bad-credential')
        page.locator('#device-form button').click()
        page.locator('#device-status').wait_for(state='visible')
        assert page.locator('#device-status').inner_text() == web.DEVICE_SETUP_COPY[language]['error']
        assert not page.locator('#device-password').input_value()
        page.locator('#device-password').fill(POST['password'])
        page.locator('#device-form button').click()
        page.locator('#device-result').wait_for(state='visible')
        assert page.locator('#device-form').count() == 0
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        pin = page.locator('#device-export').input_value()
        assert len(pin) >= 16 and pin != POST['password']
        assert page.locator('#device-export').evaluate('input => input.scrollWidth <= input.clientWidth')
        assert page.locator('a[href^="anyconnect:import?"]').count() == 1
        assert page.locator('#device-download').get_attribute('href').startswith('blob:')
        with page.expect_download() as downloaded:
            page.locator('#device-download').click()
        assert downloaded.value.suggested_filename == 'UserrTM.p12'
        archive = downloaded.value.path().read_bytes()
        key, cert, _ = pkcs12.load_key_and_certificates(archive, pin.encode())
        assert key and cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == 'demo'
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        assert page.locator('#device-export').input_value() == pin
        assert all(secret not in str(requests) + page.evaluate('JSON.stringify([localStorage,sessionStorage])')
                   for secret in (pin, POST['password'], base64.b64encode(archive).decode()))
        if agent == 'iPhone':
            page.locator('#device-done').click()
        else:
            page.evaluate("Date.now = () => Infinity; document.dispatchEvent(new Event('visibilitychange'))")
        assert not page.locator('#device-export').input_value()
        assert page.locator('#device-download').get_attribute('href') is None
        assert calls == ['device_issue', 'device_issue'] and not errors
    finally:
        page.close()


def test_real_helper_authentication_and_single_use_window(personal, private_web, monkeypatch):
    # Only the service manager is replaced. Run the actual helper, its account
    # lock, system password verification, persistent grant store and exporter.
    h, _, token = personal
    web, client, _ = private_web
    web.helper = h.locked_action
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    monkeypatch.setattr(h, 'refresh_local_devices', lambda: None)
    digest = subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'],
                                     input=POST['password'].encode()).decode().strip()
    accounts = h.users_list()
    accounts['sam'] = 'sam:*:' + digest
    h.PASSWD.write_text(''.join(f'{entry}\n' for entry in accounts.values()))
    expected = h.load_meta()['users']['sam']['profile_token']
    url = '/setup/' + token
    saved = h.META.read_bytes(), h.PASSWD.read_bytes()
    admin = dict(username='sam', expected_profile=expected)
    assert 'id="device-form"' not in client.get(url + '?client=cisco', base_url=BASE).text
    assert call(h, 'device_allow', **admin)['until']
    get = client.get(url + '?client=cisco', base_url=BASE)
    csrf = re.search(r"'X-CSRF-Token':\"([0-9a-f]{64})\"", get.text)[1]
    headers = {'Origin': BASE, 'X-CSRF-Token': csrf}

    def post(**fields):
        return client.post(url, json=dict(POST, username='sam') | fields, base_url=BASE, headers=headers)

    assert post(username='alice').status_code == post(password='incorrect').status_code == 403
    assert not call(h, 'device_list', **admin)['devices']
    delivered = post()
    assert delivered.status_code == 200 and post().status_code == 403
    data = call(h, 'device_list', **admin)
    assert not data['until'] and len(data['devices']) == 1
    assert h.META.read_bytes() == saved[0] and h.PASSWD.read_bytes() == saved[1]
    assert 'CertificatePolicy' in client.get('/customer-profile/' + expected + '.xml', base_url=BASE).text
    for app in ('cisco', 'openconnect'):
        body = client.get(url + '?client=' + app, base_url=BASE).text
        assert 'id="device-form"' not in body and 'id="setup-password"' not in body
    assert not call(h, 'device_revoke', **admin, device_id=data['devices'][0]['id'])['devices']
    assert post().status_code == 403


# Personal subscription enrollment for existing and future customers.
HOST = 'vpn.example.test'


def headers(page):
    match = re.search(r"'X-CSRF-Token':\"([0-9a-f]{64})\"", page.text)
    assert match
    return {'Origin': BASE, 'X-CSRF-Token': match[1]}


@pytest.fixture
def direct_web(private_web):
    web, client, data = private_web
    data.update(device_subscription=True, device_enrollment=True, device_login=True, device_direct=True,
                device_self_service=True, certificate_nodes=[HOST], access_revision='2' * 32)
    return web, client, data


@pytest.mark.parametrize('name', ['demo', 'iphone_2', 'userrtm', 'X' * 32, PILOT])
def test_account_scoped_profile_and_private_ready_check(direct_web, name):
    web, client, data = direct_web
    data.update(username=name, device_subscription=name != PILOT, certificate_nodes=[HOST, ONE],
                endpoints=[dict(host=HOST, port=443), dict(host=TWO, port=443)])
    key = web.endpoint_key(data['endpoints'][0])
    page = client.get(CISCO, base_url=BASE, headers={'User-Agent': 'iPhone'})
    assert page.status_code == 200 and 'no-store' in page.cache_control
    assert 'id="phone-wizard"' in page.text and 'id="device-form"' in page.text
    for secret in ('id="device-password"', 'id="setup-password"', data['password'], data['profile_token'], ONE, TWO):
        assert secret not in page.text
    create, = re.findall(r'data-create="([^"]+)"', page.text)
    fields = parse_qs(urlsplit(unescape(create)).query)
    assert fields == {'host': [HOST], 'usecert': ['true'], 'certcommonname': [name],
                      'name': [name + ' ' + key.upper()]}
    data.pop('username')  # The check-only helper returns no customer name.
    check = client.head(CISCO + '&verify=' + key, base_url=BASE)
    assert check.status_code == 200 and check.headers['X-Selection-Ready'] == '1'
    assert check.headers['X-Access-Revision'] in page.text
    assert web.helper.call_args.args[0]['check_only'] is True
    data['certificate_nodes'] = []
    check = client.head(CISCO + '&verify=' + key, base_url=BASE)
    assert check.headers['X-Selection-Ready'] == '0'
    assert check.headers['X-Access-Revision'] not in page.text


def test_only_authenticated_cisco_owner_can_post_direct(direct_web):
    web, client, data = direct_web
    form = {'username': data['username'], 'label': 'Phone', 'direct': True}
    auth = headers(client.get(CISCO, base_url=BASE))
    web.helper.reset_mock()
    for tab, path, body, extra in (
        (web.app.test_client(), URL, form, {}),
        (client, URL + '9', form, {}),
        (client, URL, dict(form, username=PILOT), {}),
        (client, URL, dict(form, username='Demo'), {}),
        (client, URL, form, {'Sec-Fetch-Site': 'cross-site'}),
        (client, URL, form, {'Origin': 'https://unknown.example.test'}),
    ):
        result = tab.post(path, headers={**auth, **extra}, json=body, base_url=BASE)
        assert result.status_code == 403
    for bad in (dict(form, direct=1), dict(form, direct=False), dict(form, password='extra')):
        assert client.post(URL, headers=auth, json=bad, base_url=BASE).status_code == 400
    web.helper.assert_not_called()
    # The signed form cannot grant permission if the operator disabled the mode.
    web.helper.side_effect = ValueError('not enabled')
    result = client.post(URL, headers=auth, json=form, base_url=BASE)
    assert result.status_code == 403 and result.json == {'code': 'enrollment_failed'}
    request = web.helper.call_args.args[0]
    assert request == dict(form, token=TOKEN, op='device_issue', export_password=request['export_password'])


def test_no_direct_capability_from_an_older_helper_or_shared_link(direct_web, oneconnect_web):
    web, client, data = direct_web
    data.pop('device_subscription')
    page = client.get(CISCO, base_url=BASE)
    assert 'id="phone-wizard"' not in page.text
    auth = headers(page)
    web.helper.reset_mock()
    assert client.post(URL, headers=auth, json=dict(username='demo', label='Phone', direct=True),
                       base_url=BASE).status_code == 403
    web.helper.assert_not_called()
    for path in ('/setup?client=cisco', URL + '?client=openconnect', URL + '?client=oneconnect'):
        assert 'id="phone-wizard"' not in client.get(path, base_url=BASE).text
        if path.startswith(URL):
            assert web.helper.call_args.args[0]['other_client'] is True


def test_active_customer_round_trip_and_revocation(pilot, private_web, monkeypatch, tmp_path):
    h = pilot
    web, client, _ = private_web
    web.helper = h.locked_action
    monkeypatch.setattr(web, '_pickup_root', lambda: tmp_path)
    monkeypatch.setattr(h, 'refresh_local_devices', lambda: None)
    monkeypatch.setattr(h, 'customer_link_enabled', lambda: True)
    row = h.load_meta()['users']['alice']
    path = '/setup/' + row['setup_token']
    url = path + '?client=cisco'
    protected = [h.PASSWD, h.CONFIG, h.META, h.TUNNEL, h.NETWORK]
    saved = [p.read_bytes() for p in protected]
    page = client.get(url, base_url=BASE)
    assert 'id="phone-wizard" open' in page.text and 'id="device-password"' not in page.text
    auth = headers(page)
    form = dict(username='alice', label='Phone', direct=True)
    result = client.post(path, headers=auth, json=form, base_url=BASE)
    assert result.status_code == 200
    ticket = '/setup/' + result.json['pickup'] + '?cert13=download'
    pin = result.json['export_password']
    bundle = base64.b64decode(result.json['pkcs12'])
    key, cert, _ = pkcs12.load_key_and_certificates(bundle, pin.encode())
    assert key and cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == 'alice'
    assert client.head(ticket, base_url=BASE).status_code == 200
    assert client.get(ticket, base_url=BASE).data == bundle
    assert client.get(ticket, base_url=BASE).status_code == 404
    page = client.get(url, base_url=BASE)
    assert 'certcommonname=alice' in page.text and TWO in page.text and ONE not in page.text
    restore = dict(action='restore', pkcs12=result.json['pkcs12'], receipt=result.json['receipt'])
    again = client.post(path, headers=auth, json=restore, base_url=BASE)
    assert again.status_code == 200 and again.json['export_password'] == pin
    assert [p.read_bytes() for p in protected] == saved
    # Another subscription in the same browser cannot use the receipt.
    other = '/setup/' + h.load_meta()['users'][PILOT]['setup_token']
    alt = headers(client.get(other + '?client=cisco', base_url=BASE))
    assert client.post(other, headers=alt, json=restore, base_url=BASE).status_code == 403
    assert client.post(path, headers=auth, json=form, base_url=BASE).status_code == 403
    version = h.device_generation(row, h.users_list()['alice'])
    device, = h.device_store().list_devices('alice', version)
    assert h.device_store().revoke('alice', version, device['id'])
    assert client.post(path, headers=auth, json=restore, base_url=BASE).status_code == 403
    assert client.get('/setup/' + again.json['pickup'] + '?cert13=download', base_url=BASE).status_code == 404


@pytest.mark.parametrize('agent,width', [('iPhone', 375), ('Android', 360)])
def test_mobile_customer_can_create_then_restore_without_new_record(
        mobile_browser, pilot, private_web, monkeypatch, tmp_path, agent, width):
    h = pilot
    web, client, _ = private_web
    web.helper = h.locked_action
    monkeypatch.setattr(web, '_pickup_root', lambda: tmp_path)
    monkeypatch.setattr(h, 'refresh_local_devices', lambda: None)
    monkeypatch.setattr(h, 'customer_link_enabled', lambda: True)
    row = h.load_meta()['users']['alice']
    path = '/setup/' + row['setup_token']
    errors, posts = [], []

    def serve(route):
        req = route.request
        parts = urlsplit(req.url)
        if parts.netloc != urlsplit(BASE).netloc or parts.path not in ('/static/style.css', path):
            errors.append('unexpected request')
            return route.abort()
        values = {'User-Agent': agent, 'Accept-Language': 'tr'}
        if req.method == 'POST':
            assert not parts.query and req.headers['origin'] == BASE
            values.update({'Origin': BASE, 'X-CSRF-Token': req.headers['x-csrf-token']})
            body = req.post_data_json
            posts.append(body.get('action', 'issue'))
            assert 'password' not in body
            response = client.post(path, headers=values, json=body, base_url=BASE)
        else:
            response = client.open(parts.path + '?' + parts.query, base_url=BASE,
                                   method=req.method, headers=values)
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page = mobile_browser.new_page(viewport={'width': width, 'height': 820}, user_agent=agent,
                                   is_mobile=True, has_touch=True)
    page.set_default_timeout(7000)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.route('**/*', serve)
    try:
        page.goto(BASE + path + '?client=cisco')
        assert page.locator('#device-password,#setup-password').count() == 0
        assert page.locator('#device-user').input_value() == 'alice'
        page.locator('#device-form button').click()
        page.locator('#device-result').wait_for(state='visible')
        page.locator('#phone-restore:enabled').wait_for(state='attached')
        pin = page.locator('#device-export').input_value()
        assert len(pin) >= 16 and page.locator('button[data-copy="device-export"]').is_visible()
        assert page.locator('#phone-open').get_attribute('href').startswith('anyconnect:import?type=pkcs12')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.reload()
        assert page.locator('#device-add-node').get_attribute('data-profile').startswith('alice ')
        assert page.locator('#setup-cisco-target strong').inner_text() == TWO
        page.locator('#phone-wizard summary').first.click()
        page.locator('#phone-restore').click()
        page.locator('#device-result').wait_for(state='visible')
        assert page.locator('#device-export').input_value() == pin
        assert posts == ['issue', 'restore'] and not errors
        version = h.device_generation(row, h.users_list()['alice'])
        assert len(h.device_store().list_devices('alice', version)) == 1
    finally:
        page.close()
