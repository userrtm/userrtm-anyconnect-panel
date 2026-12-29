"""Authenticated admin-only settings. No live VPN or customer data."""
from unittest.mock import Mock

import pytest

from test_telegram_api import BASE, HEADERS, admin

URL = '/api/settings/expiry-retention'
VALID = {'expected_days': 0, 'days': 3, 'due': 2}


@pytest.mark.parametrize('bad', [
    {}, [], dict(VALID, op='delete_user'), dict(VALID, days=True), dict(VALID, days=3.0),
    dict(VALID, days=1), dict(VALID, days='7'), dict(VALID, days=None), dict(VALID, expected_days=False),
    dict(VALID, due=-1), dict(VALID, due=True), dict(VALID, days=0), dict(VALID, username='a'),
])
def test_retention_rejects_bad_requests(admin, monkeypatch, bad):
    panel, client = admin
    helper = Mock()
    monkeypatch.setattr(panel, 'helper', helper)
    assert client.post(URL, base_url=BASE, headers=HEADERS, json=bad).status_code == 400
    helper.assert_not_called()


def test_retention_requires_admin_csrf_https_no_duplicate_keys(admin, monkeypatch):
    panel, client = admin
    helper = Mock()
    monkeypatch.setattr(panel, 'helper', helper)
    raw = '{"days":3,"days":7,"expected_days":0,"due":0}'
    assert client.post(URL, base_url=BASE, headers=HEADERS, data=raw, content_type='application/json').status_code == 400
    assert client.post(URL, base_url=BASE, json=VALID).status_code != 200
    assert client.post(URL, base_url='http://panel.example.test', headers=HEADERS, json=VALID).status_code != 200
    assert client.post(URL+'?days=3', base_url=BASE, headers=HEADERS, json=VALID).status_code == 400
    assert panel.app.test_client().post(URL, base_url=BASE, headers=HEADERS, json=VALID).status_code != 200
    helper.assert_not_called()


def test_settings_are_saved_once_and_stale_review_has_distinct_response(admin, monkeypatch):
    panel, client = admin
    view = dict(days=3, due3=2, due7=1)
    helper = Mock(return_value=view)
    monkeypatch.setattr(panel, 'helper', helper)
    assert client.post(URL, base_url=BASE, headers=HEADERS, json=VALID).json == view
    helper.assert_called_once_with(dict(VALID, op='expiry_retention'))
    helper.side_effect = RuntimeError('retention_changed')
    assert client.post(URL, base_url=BASE, headers=HEADERS, json=VALID).status_code == 409
    helper.side_effect = RuntimeError('private diagnostic')
    result = client.post(URL, base_url=BASE, headers=HEADERS, json=VALID)
    assert result.status_code == 503 and b'private' not in result.data
