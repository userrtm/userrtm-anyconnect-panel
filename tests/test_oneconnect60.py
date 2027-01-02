"""Verify OneConnect profile links without sending any setup data off-device."""
import re
from html import unescape
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from test_personal59 import BASE, TOKEN, URL, personal, private_web
from test_tunnel_policy import ONE, TWO, call, customer, hub, installed


def links(page):
    return [unescape(value) for value in re.findall(r'href="([^"]+)"', page.text)]


def profiles(page, secrets=()):
    result = []
    for link in links(page):
        if not link.startswith('oneconnect:'):
            continue
        url = urlsplit(link)
        assert (url.netloc, url.path, url.fragment) == ('configuration', '', '')
        assert '+' not in url.query and ' ' not in url.query
        fields = parse_qs(url.query, strict_parsing=True, keep_blank_values=True)
        assert set(fields) == {'desc', 'server', 'port'}
        assert all(len(values) == 1 and values[0] for values in fields.values())
        assert all(secret not in unquote(link) for secret in secrets)
        result.append((fields['server'][0], fields['port'][0], fields['desc'][0]))
    return result


@pytest.fixture
def oneconnect_web(private_web, monkeypatch):
    """Only these compatibility checks opt into the temporarily suspended client."""
    web, _, _ = private_web
    monkeypatch.setattr(web, 'SETUP_CLIENTS', ('oneconnect', 'cisco', 'openconnect'))
    return private_web


@pytest.mark.parametrize('path', ['/setup', URL])
def test_three_choices_and_independent_clients(oneconnect_web, path):
    web, client, data = oneconnect_web
    data.update(web_login_code='single-use-secret', web_login_refresh_seconds=75)
    if path == '/setup':
        web.helper.return_value = {key: data[key] for key in ('network', 'endpoints')}
    choice = client.get(path, base_url=BASE)
    assert choice.status_code == 200 and not profiles(choice)
    assert data['password'] not in choice.text
    if path == URL:
        web.helper.assert_called_once_with(dict(op='customer_status', token=TOKEN, landing=True))
    for target in ('cisco', 'openconnect', 'oneconnect'):
        assert path + '?client=' + target in links(choice)
    page = client.get(path + '?client=oneconnect', base_url=BASE)
    assert page.status_code == 200
    assert page.headers['Referrer-Policy'] == 'no-referrer'
    assert page.headers['Cache-Control'] == 'no-store, private'
    assert data['web_login_code'] not in page.text and data['profile_token'] not in page.text
    assert not any(url.startswith(('anyconnect:', 'openconnect:')) for url in links(page))
    assert [row[:2] for row in profiles(page, [TOKEN, data['username'], data['password']])] == [
        ('vpn.example.test', '443')]
    if path == URL:
        web.helper.assert_called_with(dict(op='customer_setup', token=TOKEN, include_usage=False,
                                           skip_web_login=True, other_client=True))
        assert data['password'] in page.text
    else:
        web.helper.assert_called_with(dict(op='profile'))
        assert 'id="setup-password"' not in page.text and 'id="setup-username"' not in page.text
    for target, prefix in [('openconnect', 'openconnect://'), ('cisco', 'anyconnect:connect?')]:
        existing = client.get(path + '?client=' + target, base_url=BASE)
        assert not profiles(existing)
        assert any(link.startswith(prefix) for link in links(existing))
        if path == URL:
            assert web.helper.call_args.args[0].get('skip_web_login', False) == (target != 'cisco')


def test_host_and_port_are_separate_and_language_preserves_choice(oneconnect_web):
    web, client, data = oneconnect_web
    data.update(endpoints=[dict(host='2001:db8::10', port=4443), dict(host=TWO)])
    for lang in ('tk', 'ru', 'tr', 'en'):
        redirect = client.get(URL + '?client=oneconnect&lang=' + lang, base_url=BASE)
        assert redirect.status_code == 303 and redirect.location == URL + '?client=oneconnect'
        page = client.get(redirect.location, base_url=BASE)
        assert page.headers['Content-Language'] == lang
        rows = profiles(page)
        assert [row[:2] for row in rows] == [('2001:db8::10', '4443'), (TWO, '443')]
        assert rows[0][2] != rows[1][2]


def test_assignment_order_and_no_fallback_to_unapproved_host(oneconnect_web):
    _, client, data = oneconnect_web
    data.update(tunnel='assigned', tunnel_domain=TWO, tunnel_domains=[TWO, ONE],
                endpoints=[dict(host=TWO), dict(host=ONE)])
    other = 'outside.example.test'
    data['network']['backup_host'] = other
    path = URL + '?client=oneconnect&server=' + other + '&port=1234&username=bogus&password=sentinel'
    page = client.get(path, base_url=BASE)
    assert other not in page.text
    assert [row[:2] for row in profiles(page, ['bogus', 'sentinel'])] == [(TWO, '443'), (ONE, '443')]
    for domains in ([TWO, other], [ONE, TWO], [TWO], []):
        data['endpoints'] = [dict(host=host) for host in domains]
        rejected = client.get(path, base_url=BASE)
        assert rejected.status_code == 503 and not profiles(rejected)
        assert data['password'] not in rejected.text


@pytest.mark.parametrize('bad_endpoint', [
    dict(host='https://invalid.example.test/'),
    dict(host='bogus:sentinel@invalid.example.test'),
    dict(host='invalid.example.test?user=bogus&password=sentinel#fragment'),
    dict(host='fe80::1%scope'),
    dict(host=ONE, port=0),
    dict(host=ONE, port=65536),
    dict(host=ONE, port='443&password=sentinel'),
])
def test_invalid_profile_fields_fail_closed(oneconnect_web, bad_endpoint):
    _, client, data = oneconnect_web
    data.update(endpoints=[dict(host=TWO), bad_endpoint])
    page = client.get(URL + '?client=oneconnect', base_url=BASE)
    assert page.status_code == 503 and not profiles(page)
    assert 'sentinel' not in page.text and data['password'] not in page.text


def test_qr_is_local_and_profile_works_without_the_encoder(oneconnect_web, monkeypatch):
    web, client, _ = oneconnect_web
    url = URL + '?client=oneconnect'
    page = client.get(url, base_url=BASE)
    assert 'id="oneconnect-qr"' in page.text
    assert 'const panelQr' in page.text and 'const csrf' not in page.text
    assert not re.search(r'<script\b[^>]*\bsrc=', page.text)
    nonce = re.search(r"'nonce-([^']+)'", page.headers['Content-Security-Policy'])[1]
    scripts = re.findall(r'<script\b[^>]*>', page.text)
    assert all(f'nonce="{nonce}"' in tag for tag in scripts)
    monkeypatch.setattr(web, 'setup_qr_library', lambda: '')
    fallback = client.get(url, base_url=BASE)
    assert fallback.status_code == 200 and profiles(fallback) == profiles(page)
    assert 'id="oneconnect-qr"' not in fallback.text


def test_missing_password_and_expired_subscription(oneconnect_web):
    web, client, data = oneconnect_web
    data['password'] = None
    page = client.get(URL + '?client=oneconnect', base_url=BASE)
    assert page.status_code == 200 and profiles(page)
    assert web.SETUP_LANGUAGES['tr']['missing_password'] in page.text
    assert 'data-copy="setup-password"' not in page.text
    web.helper.side_effect = web.CustomerProfileNotFound()
    expired = client.get(URL + '?client=oneconnect', base_url=BASE)
    assert expired.status_code == 404 and not profiles(expired)
    assert 'id="setup-password"' not in expired.text
    assert 'vpn.example.test' not in expired.text


def test_profile_import_does_not_consume_a_cisco_login_slot(personal, monkeypatch):
    h, now, token = personal
    monkeypatch.setattr(h, 'web_login_available', lambda endpoint: True)
    cisco = call(h, 'customer_setup', token=token)
    assert cisco['web_login_code']
    before = h.META.read_bytes()
    profile = call(h, 'customer_setup', token=token, include_usage=True, skip_web_login=True)
    assert profile['password'] == 'fixture'
    assert not profile.get('web_login_code') and not profile.get('web_login_refresh_seconds')
    assert h.META.read_bytes() == before
    meta = h.load_meta()
    meta['users']['sam']['expires_at'] = now - 1
    h.save_meta(meta)
    with pytest.raises(ValueError, match='inactive or expired'):
        call(h, 'customer_setup', token=token, skip_web_login=True)
