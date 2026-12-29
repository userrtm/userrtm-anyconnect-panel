"""Private setup and asset delivery, using the real helper and disposable local accounts."""
import fcntl
import gzip
import subprocess
import time
from unittest.mock import Mock

import pytest

from test_personal59 import personal, private_web, BASE, TOKEN, URL
from test_tunnel_policy import call, customer, hub, installed


def test_app_chooser_does_not_depend_on_credentials_endpoints_or_live_traffic(personal, private_web, monkeypatch):
    h, _, token = personal
    web, client, _ = private_web
    web.helper = h.locked_action
    before = h.META.read_bytes()
    path = '/setup/' + token
    for name in ('setup_cipher', 'issue_web_login_code', 'setup_account_info', 'get_settings',
                 'profile_details', 'load_nodes', 'load_tunnels', 'read_tunnel_sessions'):
        monkeypatch.setattr(h, name, Mock(side_effect=AssertionError(name)))
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        result = call(h, 'customer_status', token=token, landing=True)
        assert result == {'pending_usage': True, 'expires_at': None, 'limit': 2}
        page = client.get(path, base_url=BASE, headers={'Accept-Language':'tr', 'User-Agent':'Android'})
        assert page.status_code == 200 and web.SETUP_LANGUAGES['tr']['unlimited'] in page.text
        assert 'no-store' in page.cache_control and page.headers['Referrer-Policy'] == 'no-referrer'
        assert page.text.count('class="setup-app-choice ') == 2
        assert all(value not in page.text for value in ('fixture', 'id="setup-password"', 'id="setup-username"',
                                                       h.load_meta()['users']['sam']['profile_token']))
        assert call(h, 'customer_status', token=token, device_report=True) == {'username':'sam'}
    assert h.META.read_bytes() == before


def test_background_usage_never_holds_writer_or_returns_revoked_account(personal, monkeypatch):
    h, _, token = personal
    def during_sample(**kw):
        # A writer can make progress even while the usage reader is running.
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            meta = h.load_meta()
            meta['users']['sam']['setup_token'] = TOKEN
            h.save_meta(meta)
        return []
    monkeypatch.setattr(h, 'read_tunnel_sessions', during_sample)
    with pytest.raises(ValueError, match='not found'):
        call(h, 'customer_status', token=token)
    for view in ({'landing': True}, {'device_report': True}, {'check_only': True}):
        with pytest.raises(ValueError, match='not found'):
            call(h, 'customer_status', token=token, **view)


def test_customer_setup_uses_shared_lock_only_without_code_issuance(personal, monkeypatch):
    h, _, token = personal
    original = h.profile_details
    exclusive = []
    def observe(*args, **kwargs):
        with h.CUSTOMER_LOCK.open('a') as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                exclusive.append(True)
            else:
                exclusive.append(False)
        return original(*args, **kwargs)
    monkeypatch.setattr(h, 'profile_details', observe)
    monkeypatch.setattr(h, 'web_login_available', lambda _: True)
    for skip in [True, False, 'true']:
        result = call(h, 'customer_setup', token=token, skip_web_login=skip)
        assert bool(result['web_login_code']) == (skip is not True)
    assert exclusive == [False, True, True]


@pytest.mark.parametrize('lang', ['tr','tk','ru','en'])
def test_temporary_failure_and_revocation_are_distinct(private_web, lang):
    web, client, data = private_web
    headers = {'Accept-Language':lang, 'Accept-Encoding':'gzip'}
    web.helper.side_effect = RuntimeError('private-diagnostic')
    temporary = client.get(URL, base_url=BASE, headers=headers)
    assert temporary.status_code == 503 and temporary.headers.get('Retry-After') == '3'
    assert web.SETUP_CARD_COPY[lang]['retry'] in temporary.text and 'href=""' in temporary.text
    web.helper.side_effect = web.CustomerProfileNotFound()
    revoked = client.get(URL, base_url=BASE, headers=headers)
    assert revoked.status_code == 404 and 'Retry-After' not in revoked.headers
    assert web.SETUP_CARD_COPY[lang]['retry'] not in revoked.text
    for page in [temporary, revoked]:
        assert 'Content-Encoding' not in page.headers and 'no-store' in page.cache_control
        assert all(value not in page.text for value in ('private-diagnostic',data['password'],data['profile_token'],
                                                        'class="setup-app-choice ', 'id="setup-password"'))
    web.helper.side_effect = None
    data['expires_at'] = int(time.time()) + 120
    assert client.get(URL, base_url=BASE, headers=headers).status_code == 200


@pytest.mark.parametrize('name', ['app.js', 'style.css'])
def test_only_public_assets_compressed_with_separate_validators(private_web, name):
    web, client, _ = private_web
    path = '/static/' + name
    gz = {'Accept-Encoding':'gzip, br'}
    raw = client.get(path, base_url=BASE)
    zipped = client.get(path, base_url=BASE, headers=gz)
    assert raw.status_code == zipped.status_code == 200
    assert raw.mimetype == zipped.mimetype
    assert 'Content-Encoding' not in raw.headers and zipped.headers['Content-Encoding'] == 'gzip'
    assert 'Accept-Encoding' in raw.vary and 'Accept-Encoding' in zipped.vary
    assert raw.get_etag() != zipped.get_etag()
    assert gzip.decompress(zipped.data) == raw.data and len(zipped.data) < len(raw.data)/2
    head = client.head(path, base_url=BASE, headers=gz)
    assert head.content_length == len(zipped.data) and not head.data
    cached = client.get(path, base_url=BASE, headers={**gz, 'If-None-Match':zipped.headers['ETag']})
    assert cached.status_code == 304 and 'Accept-Encoding' in cached.vary
    identity = client.get(path, base_url=BASE, headers={'Accept-Encoding':'gzip;q=0, identity;q=1',
                                                        'If-None-Match': zipped.headers['ETag']})
    assert identity.status_code == 200 and identity.data == raw.data
    assert client.get(path, base_url=BASE, headers={**gz, 'Range':'bytes=0-8'}).data == raw.data[:9]
    for private in [URL, URL+'?client=cisco', URL+'?status=1', '/api/customers', '/login']:
        reply = client.get(private, base_url=BASE, headers=gz)
        assert 'Content-Encoding' not in reply.headers and 'no-store' in reply.cache_control


def test_fast_helper_restart_retries_only_the_read_only_chooser(private_web):
    web, client, data = private_web
    web.helper.side_effect = [OSError('restarting'), dict(expires_at=None, limit=2, pending_usage=True)]
    page = client.get(URL, base_url=BASE)
    assert page.status_code == 200 and 'class="setup-app-choice ' in page.text
    assert data['password'] not in page.text
    assert [item.args[0] for item in web.helper.call_args_list] == [
        dict(op='customer_status', token=TOKEN, landing=True)] * 2
    for url, problem, status in (
        (URL, web.CustomerProfileNotFound(), 404),
        (URL, subprocess.TimeoutExpired('helper', 6), 503),
        (URL+'?client=cisco', RuntimeError('restart'), 503),
    ):
        web.helper.reset_mock()
        web.helper.side_effect = [problem]
        assert client.get(url, base_url=BASE).status_code == status
        assert web.helper.call_count == 1


@pytest.mark.parametrize('operation,options', [
    ('customer_status', {'landing': True}), ('customer_setup', {'skip_web_login': True}),
    ('customer_setup', {}), ('customer_status', {'check_only': True}),
])
def test_busy_account_fails_before_issuing_codes(personal, monkeypatch, operation, options):
    h, _, token = personal
    before = h.META.read_bytes()
    # Advance only the helper's clock and genuinely contend on the lock.
    clock = Mock(wraps=time)
    clock.monotonic.side_effect = [10.0, 10.1, 12.1]
    clock.sleep = Mock()
    monkeypatch.setattr(h, 'time', clock)
    with h.CUSTOMER_LOCK.open('a') as busy:
        fcntl.flock(busy, fcntl.LOCK_EX)
        with pytest.raises(RuntimeError, match='Setup temporarily busy'):
            call(h, operation, token=token, **options)
    clock.sleep.assert_called_once_with(0.02)
    assert h.META.read_bytes() == before


def test_unreadable_saved_copy_never_blocks_valid_setup_or_issues_a_code(personal, private_web, monkeypatch):
    h, _, token = personal
    web, client, _ = private_web
    web.helper = h.locked_action
    link = '/setup/' + token
    secret = h.SECRET_KEY.read_bytes()
    password_file = h.PASSWD.read_bytes()
    meta = h.META.read_bytes()
    saved = h.load_meta()['users']['sam']['setup_password']
    h.SECRET_KEY.write_bytes(b'other-fixture-key')
    monkeypatch.setattr(h, 'web_login_available', Mock(side_effect=AssertionError('unexpected code request')))
    for target in web.SETUP_CLIENTS:
        page = client.get(link+'?client='+target, base_url=BASE, headers={'Accept-Language':'tr'})
        assert page.status_code == 200 and 'no-store' in page.cache_control
        assert 'id="setup-missing-password"' in page.text and 'id="setup-username" value="sam"' in page.text
        assert 'id="setup-password" value=""' in page.text and 'prefill_password' not in page.text
        assert all(text not in page.text for text in ('fixture', saved))
    assert h.PASSWD.read_bytes() == password_file and h.META.read_bytes() == meta
    assert h.SECRET_KEY.read_bytes() == b'other-fixture-key'
    with pytest.raises(ValueError, match='not found'):
        call(h, 'customer_setup', token=TOKEN)
    h.SECRET_KEY.write_bytes(secret)
    assert call(h, 'customer_setup', token=token, skip_web_login=True)['password'] == 'fixture'
