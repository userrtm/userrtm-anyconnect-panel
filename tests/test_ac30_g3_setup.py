"""Private setup requests with synthetic credentials and isolated helper files."""
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest

from test_personal59 import BASE, TOKEN, URL, personal, private_web
from test_tunnel_policy import call, customer, hub, installed


def test_private_head_validates_assignment_without_granting_credentials(personal, private_web, monkeypatch):
    h, _, token = personal
    web, client, _ = private_web
    web.helper = h.locked_action
    monkeypatch.setattr(h, 'web_login_available', lambda _: True)
    path = '/setup/' + token
    saved = h.META.read_bytes()
    decrypt = Mock(wraps=h.setup_cipher)
    monkeypatch.setattr(h, 'setup_cipher', decrypt)
    for view in ('', '?client=cisco', '?client=openconnect', '?status=1'):
        response = client.head(path + view, base_url=BASE)
        assert response.status_code == 200 and not response.data
        assert 'no-store' in response.cache_control
        assert h.META.read_bytes() == saved
    assert client.head(path + '?client=cisco&pick=' + 'f' * 16, base_url=BASE).status_code == 404
    decrypt.assert_not_called()
    actual = client.get(path + '?client=cisco', base_url=BASE)
    assert 'prefill_password=' in actual.text and 'value="fixture"' in actual.text
    assert len(h.load_meta()['users']['sam']['web_login_codes']) == 1
    decrypt.assert_called_once()


@pytest.mark.parametrize('name,value', [('Sec-Purpose', 'prefetch;prerender'), ('Purpose', 'prefetch'),
                                         ('X-Moz', 'prefetch')])
def test_speculative_setup_has_no_private_body_or_side_effects(private_web, name, value):
    web, client, data = private_web
    data.update(web_login_code='single-use', web_login_refresh_seconds=90)
    for suffix in ('', '?client=cisco', '?client=openconnect', '?status=1'):
        reply = client.get(URL + suffix, base_url=BASE, headers={name: value})
        assert reply.status_code == 204 and not reply.data
        assert reply.headers['Cache-Control'] == 'no-store, private'
        assert reply.headers['Referrer-Policy'] == 'no-referrer'
    web.helper.assert_not_called()


def test_private_failure_does_not_log_helper_output(private_web, caplog):
    web, client, data = private_web
    secret = 'fixture-diagnostic'
    web.helper.side_effect = RuntimeError(secret + TOKEN)
    with caplog.at_level(logging.WARNING):
        for path in ('/customer-profile/' + data['profile_token'] + '.xml', URL + '?client=cisco'):
            reply = client.get(path, base_url=BASE)
            assert reply.status_code == 503
            assert secret not in reply.text and TOKEN not in reply.text
            assert 'no-store' in reply.cache_control
            assert reply.headers['Referrer-Policy'] == 'no-referrer'
    assert secret not in caplog.text and TOKEN not in caplog.text


def test_bad_setup_choice_fails_before_decryption(private_web):
    web, client, _ = private_web
    for path in ('/setup/bad?client=cisco', URL + '?client=cisco&pick=bad',
                 URL + '?client=cisco&retry=bad'):
        reply = client.get(path, base_url=BASE, headers={'User-Agent': 'iPhone'})
        assert reply.status_code == 404 and 'id="setup-password"' not in reply.text
    web.helper.assert_not_called()


def test_two_private_pages_and_immediate_revocation(personal, private_web, monkeypatch):
    h, now, first = personal
    web, client, _ = private_web
    second = call(h, 'add_user', username='second', password='synthetic-other')['setup_token']
    monkeypatch.setattr(h, 'web_login_available', lambda _: True)

    def serve(payload):
        try:
            return h.locked_action(payload)
        except ValueError as error:
            if str(error) in ('Profile is inactive or expired.', 'Profile not found.'):
                raise web.CustomerProfileNotFound() from None
            raise

    web.helper = serve
    barrier = Barrier(2, timeout=5)

    def open_setup(token):
        with web.app.test_client() as tab:
            barrier.wait()
            page = tab.get('/setup/' + token + '?client=openconnect', base_url=BASE)
            assert page.status_code == 200 and 'no-store' in page.cache_control
            assert 'prefill_password=' not in page.text
            return page.text

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(open_setup, (first, second))
    assert 'value="fixture"' in a and 'synthetic-other' not in a
    assert 'value="synthetic-other"' in b and 'value="fixture"' not in b
    meta = h.load_meta()
    meta['users']['sam']['expires_at'] = now - 1
    meta['users']['second']['setup_token'] = TOKEN
    h.save_meta(meta)
    for token in (first, second):
        for suffix in ('', '?status=1', '?client=cisco', '?client=openconnect'):
            reply = client.get('/setup/' + token + suffix, base_url=BASE)
            assert reply.status_code == 404 and 'id="setup-password"' not in reply.text
    assert not h.load_meta()['users']['second']['web_login_codes']


def test_private_profile_reuses_local_settings_without_collecting_members(personal, monkeypatch):
    h, _, token = personal
    meta = h.load_meta()
    meta['tunnel_policy'] = {'managed': ['one.example.test']}
    meta['users']['alice']['tunnel'] = 'one.example.test'
    h.save_meta(meta)
    h.save_nodes(dict(h.load_nodes(), active='local', selection_saved=True))
    local = Mock(wraps=h.get_settings)
    original = h.tunnel_membership
    collected = []

    def observe(*args, **kwargs):
        members, default = original(*args, **kwargs)
        collected.extend(name for names in members.values() for name in names)
        return members, default

    monkeypatch.setattr(h, 'get_settings', local)
    monkeypatch.setattr(h, 'tunnel_membership', observe)
    details = call(h, 'customer_setup', token=token, skip_web_login=True)
    assert 'one.example.test' not in [item['host'] for item in details['endpoints']]
    local.assert_called_once()
    assert not collected
    # Corrupted unrelated grants must still make the profile fail closed.
    meta['users']['alice']['tunnel'] = 'unlisted.example.test'
    h.save_meta(meta)
    with pytest.raises(ValueError, match='tunnel_invalid'):
        call(h, 'customer_setup', token=token, skip_web_login=True)


def test_idle_status_does_not_load_traffic_script_without_device_data(personal, monkeypatch):
    h, _, token = personal
    run = Mock(wraps=h.runpy.run_path)
    monkeypatch.setattr(h.runpy, 'run_path', run)
    idle = call(h, 'customer_status', token=token)
    assert idle['sessions'] == 0 and idle['devices'] == []
    run.assert_not_called()
    monkeypatch.setattr(h, 'read_tunnel_sessions', lambda **kw: [
        {'Username': 'sam', 'State': 'connected', 'ID': 7, 'Device Type': 'Pixel 8',
         'Device Platform': 'Android', 'RX': '1', 'TX': '2'}])
    active = call(h, 'customer_status', token=token)
    assert active['sessions'] == 1 and active['devices'] == [{'label': 'Pixel 8', 'live': True}]
    run.assert_called_once_with(h.TRAFFIC)


def test_large_cisco_code_keeps_one_use_limit_and_private_storage(personal):
    h, _, token = personal
    meta = h.load_meta()
    meta['users'].update({f'user{i}': {'note': 'gün'} for i in range(10000)})
    row = meta['users']['sam']
    entry = h.users_list()['sam']
    codes = [h.issue_web_login_code(meta, row, entry) for _ in range(7)]
    saved = h.load_meta()
    assert saved == meta and len(saved['users']['sam']['web_login_codes']) == 6
    assert h.META.stat().st_mode & 0o777 == 0o600
    assert not any(code in h.META.read_text() for code in codes)
    assert h.verify_web_auth('sam', codes[-1].encode())
    assert not h.verify_web_auth('sam', codes[-1].encode())
    assert call(h, 'customer_status', token=token, device_report=True) == {'username': 'sam'}
