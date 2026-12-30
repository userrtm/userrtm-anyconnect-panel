"""Structural checks for the large-directory paths. No timing thresholds or live services."""
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_node_access74 import enroll
from test_tunnel_policy import ONE, TWO, call, customer, hub, installed


def test_single_account_access_uses_one_metadata_snapshot_on_public_fleet(hub):
    h = hub
    node = enroll(h, 'public', report=True)
    row = h.load_meta()['users']['alice']
    ref = sha256(b'favorite.v1:' + row['profile_token'].encode()).hexdigest()
    with patch.object(h, 'load_meta', wraps=h.load_meta) as metadata, \
            patch.object(h, 'users_list', wraps=h.users_list) as credentials:
        first = call(h, 'node_access', favorite_id=ref)
        metadata.assert_called_once()
        credentials.assert_called_once()
    assert first['customers'][0]['general'] is True
    assert next(item for item in first['nodes'] if item['id'] == node['id'])['ready']
    assert first['revision'] == call(h, 'node_access')['revision']
    # A new read after a credential change has to compute readiness again.
    h.PASSWD.write_text('alice:*:!locked\n')
    updated = call(h, 'node_access', favorite_id=ref)
    assert not next(item for item in updated['nodes'] if item['id'] == node['id'])['ready']


@pytest.mark.parametrize('bad,reason', [
    ({'tunnel': ''}, 'tunnel_invalid'),
    ({'tunnel': '*'}, 'tunnel_invalid'),
    ({'tunnel': None}, 'tunnel_invalid'),
    ({'tunnel': ONE, 'tunnels': [ONE]}, 'tunnel_invalid'),
    ({'tunnel': ONE, 'tunnels': [ONE, TWO, ONE]}, 'tunnel_invalid'),
    ({'nodes': []}, 'node_invalid'),
    ({'nodes': [None]}, 'node_invalid'),
    ({'nodes': ['local', 'local']}, 'node_invalid'),
])
def test_fast_grant_validation_still_fails_closed(hub, bad, reason):
    h = hub
    meta = h.load_meta()
    meta['users']['alice'].update(bad)
    assert not h.general_access(meta['users']['alice'])
    h.save_meta(meta)
    with pytest.raises(ValueError, match=reason):
        call(h, 'customers')


@pytest.mark.parametrize('enabled,threads,expect_pause', [(True, 1, True), (False, 1, False), (True, 2, False)])
def test_large_read_restores_collector_settings_after_failure(installed, monkeypatch, enabled, threads, expect_pause):
    h = installed
    # Use a stub so the test cannot change the collector of another pytest thread.
    events = []
    monkeypatch.setattr(h, 'gc', SimpleNamespace(isenabled=lambda: enabled,
                        disable=lambda: events.append('disable'), enable=lambda: events.append('enable')))
    monkeypatch.setattr(h, 'threading', SimpleNamespace(active_count=lambda: threads))
    h.META.write_bytes(b' ' * (1024 * 1024) + b'{}')
    with pytest.raises(RuntimeError, match='metadata is invalid'):
        call(h, 'customers')
    assert events == (['disable', 'enable'] if expect_pause else [])
    events.clear()
    h.META.write_text('{"users":{}}')
    with h.directory_read('customers'):
        assert not events
