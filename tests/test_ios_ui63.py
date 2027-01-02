"""Private iOS setup requests, authorized failover and transport-specific actions."""
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlsplit
from xml.etree import ElementTree

import pytest

from test_oneconnect60 import oneconnect_web
from test_personal59 import BASE, TOKEN, URL, private_web

IOS = {'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) Mobile/15E148'}
IPAD = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) Mobile/15E148'}
ANDROID = {'User-Agent': 'Mozilla/5.0 (Linux; Android 15) Chrome/133.0 Mobile Safari/537.36'}
HOSTS = ['primary.example.test', 'backup.example.test', 'spare.example.test']
OUTSIDE = 'unauthorized.example.test'


class IOSActions(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.profiles, self.backups = [], []
        self.feed(response.text)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag != 'a':
            return
        attrs = dict(attrs)
        if attrs.get('id') == 'ios-reconnect-profile':
            self.profiles.append(attrs['href'])
        if 'ios-backup-link' in attrs.get('class', '').split():
            self.backups.append(attrs['href'])


@pytest.fixture
def assigned(private_web):
    web, client, data = private_web
    data.update(tunnel='assigned', tunnel_domain=HOSTS[0], tunnel_domains=HOSTS.copy(),
                endpoints=[dict(host=h, port=443) for h in HOSTS],
                web_login_code='single-use-secret', web_login_refresh_seconds=75)
    data['network']['backup_host'] = OUTSIDE
    return web, client, data


@pytest.mark.parametrize('agent', [IOS, IPAD])
@pytest.mark.parametrize('app', ['cisco', 'oneconnect'])
def test_private_ios_chooses_stable_authorized_servers(assigned, agent, app, request):
    if app == 'oneconnect':
        request.getfixturevalue('oneconnect_web')
    web, client, data = assigned
    page = client.get(URL + '?client=' + app + '&server=' + OUTSIDE,
                      base_url=BASE, headers=agent)
    assert page.status_code == 200 and OUTSIDE not in page.text
    query = dict(op='customer_setup', token=TOKEN, include_usage=False, prefer_stable_ios=True)
    if app == 'oneconnect':
        query['skip_web_login'] = True
        query['other_client'] = True
    web.helper.assert_called_once_with(query)
    actions = IOSActions(page)
    if app == 'oneconnect':
        assert not actions.profiles and not actions.backups
        assert data['web_login_code'] not in page.text
        return
    profile, = actions.profiles
    if profile.startswith('anyconnect:import?'):
        params = parse_qs(urlsplit(profile).query, strict_parsing=True)
        assert params['type'] == ['profile']
        profile, = params['uri']
    assert profile == (BASE + '/customer-profile/' + data['profile_token'] + '.xml?ios=1&pick='
                       + web.endpoint_key(data['endpoints'][0]))
    assert len(actions.backups) == 2
    for host, url in zip(HOSTS[1:], actions.backups):
        assert url.startswith('anyconnect:connect?')
        fields = parse_qs(urlsplit(url).query, keep_blank_values=True, strict_parsing=True)
        assert fields['host'] == [host] and fields['prefill_username'] == [data['username']]
        assert set(fields) <= {'host', 'prefill_username', 'name'}
        assert not any(secret in unquote(url) for secret in
                       [data['password'], data['web_login_code'], TOKEN, data['profile_token']])


@pytest.mark.parametrize('agent,params,prefer', [
    (IOS, '', True), (IPAD, '', True), ({}, '?ios=1', True),
    (ANDROID, '', False), ({}, '', False), ({}, '?ios=0', False),
])
def test_private_xml_keeps_ios_preference_during_import(assigned, agent, params, prefer):
    web, client, data = assigned
    token = data['profile_token']
    page = client.get('/customer-profile/' + token + '.xml' + params, headers=agent, base_url=BASE)
    assert page.status_code == 200 and page.mimetype == 'application/xml'
    expected = dict(op='customer_profile', token=token)
    if prefer:
        expected['prefer_stable_ios'] = True
    web.helper.assert_called_once_with(expected)
    root = ElementTree.fromstring(page.data)
    assert root.find('.//{*}AutoReconnect').text == 'true'
    assert root.find('.//{*}AutoReconnectBehavior').text == 'ReconnectAfterResume'
    entries = root.findall('.//{*}HostEntry')
    assert [entry.find('{*}HostAddress').text for entry in entries] == HOSTS
    assert [node.text for node in entries[0].findall('{*}BackupServerList/{*}HostAddress')] == HOSTS[1:]
    assert all(value not in page.text for value in (OUTSIDE, token, data['password'], data['web_login_code']))


@pytest.mark.parametrize('path,agent', [
    (URL + '?client=cisco&platform=ios', ANDROID),
    (URL + '?client=oneconnect', ANDROID),
    ('/setup?client=cisco&ios=1', IOS),
    ('/setup?client=oneconnect', IOS),
])
def test_ios_actions_do_not_change_android_or_shared_setup(assigned, path, agent, request):
    if 'client=oneconnect' in path:
        request.getfixturevalue('oneconnect_web')
    web, client, data = assigned
    if path.startswith('/setup?'):
        web.helper.return_value = {k: data[k] for k in ('network', 'endpoints')}
    page = client.get(path, headers=agent, base_url=BASE)
    assert page.status_code == 200
    assert 'prefer_stable_ios' not in web.helper.call_args.args[0]
    actions = IOSActions(page)
    assert not actions.profiles and not actions.backups
    assert '.xml?ios=1' not in unquote(page.text)


@pytest.mark.parametrize('route', ['cisco', 'oneconnect', 'xml'])
@pytest.mark.parametrize('hosts', [[HOSTS[0], OUTSIDE], HOSTS[::-1], HOSTS[:1]])
def test_assigned_mismatch_never_offers_alternatives(assigned, route, hosts, request):
    if route == 'oneconnect':
        request.getfixturevalue('oneconnect_web')
    _, client, data = assigned
    data['endpoints'] = [dict(host=host, port=443) for host in hosts]
    path = ('/customer-profile/' + data['profile_token'] + '.xml?ios=1'
            if route == 'xml' else URL + '?client=' + route)
    page = client.get(path, headers=IOS, base_url=BASE)
    assert page.status_code == 503
    actions = IOSActions(page)
    assert not actions.profiles and not actions.backups
    assert not any(secret in page.text for secret in
                   [data['password'], data['web_login_code'], OUTSIDE, *HOSTS])


def test_single_assigned_server_cannot_gain_backup_from_customer_query(assigned):
    _, client, data = assigned
    data.update(tunnel_domains=HOSTS[:1], endpoints=[dict(host=HOSTS[0])])
    response = client.get(URL + '?client=cisco&backup=' + OUTSIDE, headers=IOS, base_url=BASE)
    assert response.status_code == 200 and OUTSIDE not in response.text
    assert not IOSActions(response).backups


def test_ios_preferences_never_modify_public_xml_or_private_status(assigned):
    web, client, data = assigned
    shared = client.get('/profile.xml?ios=1', headers=IOS, base_url=BASE)
    assert shared.status_code == 200
    web.helper.assert_called_once_with({'op': 'profile'})
    web.helper.reset_mock()
    status = client.get(URL + '?status=1&client=cisco&ios=1', headers=IOS, base_url=BASE)
    assert status.status_code == 200
    web.helper.assert_called_once_with({'op': 'customer_status', 'token': TOKEN})
    assert all(secret not in status.text for secret in [data['profile_token'], data['password'], *HOSTS])


def test_revoked_ios_profile_cannot_open_backup_link(assigned):
    web, client, data = assigned
    web.helper.side_effect = web.CustomerProfileNotFound()
    page = client.get(URL + '?client=cisco', headers=IOS, base_url=BASE)
    assert page.status_code == 404
    actions = IOSActions(page)
    assert not actions.profiles and not actions.backups
    assert data['web_login_code'] not in page.text and data['password'] not in page.text
