"""Admin-only capacity changes, bounded input and safe responses."""
import subprocess

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS


PATH = '/api/diagnostics/raise-capacity'
BODY = {'confirm': '16-to-100'}


def test_only_authenticated_https_post_with_csrf(web):
    assert login(web, name=None).post(PATH, base_url=BASE, headers=HEADERS, json=BODY).status_code == 401
    client = login(web)
    assert client.get(PATH, base_url=BASE).status_code == 405
    assert client.post(PATH, base_url=BASE, json=BODY).status_code == 400
    assert client.post(PATH, base_url=BASE.replace('https:', 'http:'), headers=HEADERS, json=BODY).status_code == 403
    web.helper.assert_not_called()


@pytest.mark.parametrize('bad', [
    b'{}', b'[]', b'null', b'{"confirm":100}', b'{"confirm":null}', b'{"confirm":[]}',
    b'{"confirm":"16-to-100","op":"repair_nat"}', b'{"confirm":"64-to-16"}',
    b'{"confirm":"16-to-64","confirm":"16-to-100"}', b'{"confirm":"16-to-100"}' + b' ' * 128,
    b'{"confirm":"16-to-101"}', b'{"confirm":"16-to-100 "}', b'{"confirm":"16-to-100"', b'\xff',
])
def test_invalid_body_never_reaches_privileged_helper(web, bad):
    response = login(web).post(PATH, base_url=BASE, headers=HEADERS, data=bad, content_type='application/json')
    assert response.status_code == 400 and response.json['code'] == 'capacity_invalid'
    web.helper.assert_not_called()


def test_no_query_arguments_or_forms(web):
    client = login(web)
    assert client.post(PATH + '?max=100', base_url=BASE, headers=HEADERS, json=BODY).status_code == 400
    assert client.post(PATH, base_url=BASE, headers=HEADERS, data=BODY).status_code == 400
    web.helper.assert_not_called()


@pytest.mark.parametrize('change,target', [('16-to-100', 100), ('16-to-64', 64), ('64-to-100', 100)])
@pytest.mark.parametrize('changed', [True, False])
def test_exact_change_only(web, change, target, changed):
    web.helper.return_value = {'changed': changed, 'ocserv_max_clients': target, 'internal': 'private'}
    response = login(web).post(PATH, base_url=BASE, headers=HEADERS, json={'confirm': change})
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    assert response.json == {'changed': changed, 'ocserv_max_clients': target}
    web.helper.assert_called_once_with({'op': 'raise_capacity', 'confirm': change})


@pytest.mark.parametrize('failure,code,status', [
    (RuntimeError('capacity_changed'), 'capacity_changed', 409),
    (RuntimeError('capacity_busy'), 'capacity_busy', 409),
    (RuntimeError('capacity_rollback_failed'), 'capacity_rollback_failed', 500),
    (RuntimeError('private output'), 'capacity_failed', 500),
    (subprocess.TimeoutExpired('private', 5), 'capacity_failed', 500),
    (ValueError('capacity_invalid'), 'capacity_invalid', 400),
])
def test_only_safe_error_codes(web, failure, code, status):
    web.helper.side_effect = failure
    response = login(web).post(PATH, base_url=BASE, headers=HEADERS, json=BODY)
    assert response.status_code == status and response.json == {'code': code, 'error': code}


@pytest.mark.parametrize('bad', [None, {}, {'ocserv_max_clients': 64, 'changed': True},
                                 {'ocserv_max_clients': 100, 'changed': 1}])
def test_invalid_result_is_not_success(web, bad):
    web.helper.return_value = bad
    response = login(web).post(PATH, base_url=BASE, headers=HEADERS, json=BODY)
    assert response.status_code == 500 and response.json['code'] == 'capacity_failed'
