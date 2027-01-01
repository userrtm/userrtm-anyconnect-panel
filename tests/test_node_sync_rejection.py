"""K2. Real temporary account files, callback hooks and Flask sync responses."""
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from test_session_admission import fleet, gated, hook, installed


def rejection(body, code=401):
    return HTTPError('https://panel.example.test/api/nodes/sync', code, 'Denied', {}, BytesIO(body))


@pytest.mark.parametrize('error', [
    rejection(b''), rejection(b'<html>Login required</html>'), rejection(b'{"error":"Login required"}'),
    rejection(b'{"error":"Invalid node credentials.","extra":1}'),
    rejection(b'{"error":"Invalid node credentials."}' + b' ' * 2048),
    rejection(b'{"error":"Invalid node credentials."}', 403),
])
def test_transient_denial_preserves_only_the_remaining_lease(gated, error):
    _, _, (node, _), _ = gated
    a = node.agent
    before = [p.read_bytes() for p in (a.SNAPSHOT, a.PASSWD, a.LIMITS / 'alice', a.CONFIG)]
    a.fetch = Mock(side_effect=error)
    with pytest.raises(HTTPError):
        a.synchronize()
    assert before == [p.read_bytes() for p in (a.SNAPSHOT, a.PASSWD, a.LIMITS / 'alice', a.CONFIG)]


def test_only_panel_rejection_requests_reenrollment(gated):
    _, _, (node, _), web = gated
    a = node.agent
    a.write_json(a.CONFIG, dict(a.read_json(a.CONFIG, {}), staged=True))
    with web.app.test_client() as client:
        response = client.post('/api/nodes/sync', base_url='https://panel.example.test', json={})
    assert response.status_code == 401
    a.fetch = Mock(side_effect=[rejection(b'Login'), rejection(response.data)])
    with pytest.raises(HTTPError):
        a.synchronize()
    assert not a.read_json(a.CONFIG, {}).get('reenroll') and a.PASSWD.read_bytes()
    with pytest.raises(HTTPError):
        a.synchronize()
    assert a.read_json(a.CONFIG, {})['reenroll'] is True
    assert not a.SNAPSHOT.exists() and not a.PASSWD.read_bytes() and not list(a.LIMITS.iterdir())


def test_expired_gate_requires_a_full_refresh_before_admitting_without_mass_revocation(gated):
    _, _, (node, other), _ = gated
    a = node.agent
    deadline = a.read_json(a.SNAPSHOT, {})['deadline']
    a.boot_seconds = lambda: deadline
    send = a.fetch

    def refresh(config, report, *, action='sync'):
        if action == 'sync':
            assert report['revision'] == ''
            assert not hook(node.traffic, 101)
        return send(config, report, action=action)

    apply = a.apply_accounts

    def apply_while_closed(accounts, **kwargs):
        assert accounts and not hook(node.traffic, 101)
        apply(accounts, **kwargs)

    a.fetch = refresh
    a.apply_accounts = apply_while_closed
    a.synchronize()
    assert a.read_json(a.SNAPSHOT, {})['deadline'] == deadline + 600
    assert hook(node.traffic, 102) and not hook(other.traffic, 103)


@pytest.mark.parametrize('failure', [
    TimeoutError(), rejection(b''), {}, {'accounts': None}, {'revision': '0' * 64}, {'admission': False},
])
def test_failed_expired_refresh_clears_and_recovers_on_next_sync(gated, failure):
    _, _, (node, _), _ = gated
    a = node.agent
    deadline = a.read_json(a.SNAPSHOT, {})['deadline']
    a.boot_seconds = lambda: deadline
    send = a.fetch
    if isinstance(failure, dict) and failure:
        a.fetch = lambda config, report: {**send(config, report), **failure}
    else:
        a.fetch = Mock(side_effect=[failure])
    with pytest.raises((OSError, KeyError, ValueError)):
        a.synchronize()
    assert not a.SNAPSHOT.exists() and not a.PASSWD.read_bytes() and not list(a.LIMITS.iterdir())
    assert not hook(node.traffic, 104)
    a.fetch = send
    a.synchronize()
    assert a.PASSWD.read_bytes() and hook(node.traffic, 105)


def test_lease_expires_during_request(gated):
    _, _, (node, _), _ = gated
    a = node.agent
    deadline = a.read_json(a.SNAPSHOT, {})['deadline']
    a.boot_seconds = lambda: deadline - 1

    def fail(config, report):
        a.boot_seconds = lambda: deadline
        raise rejection(b'Login')

    a.fetch = fail
    with pytest.raises(HTTPError):
        a.synchronize()
    assert not a.SNAPSHOT.exists() and not a.PASSWD.read_bytes()


@pytest.mark.parametrize('interrupted', [True, False])
def test_no_deferral_without_a_working_gate_or_after_interruption(gated, interrupted):
    _, _, (node, _), _ = gated
    a = node.agent
    deadline = a.read_json(a.SNAPSHOT, {})['deadline']
    a.boot_seconds = lambda: deadline
    if interrupted:
        a.fetch = Mock(side_effect=SystemExit)
        with pytest.raises(SystemExit):
            a.synchronize()
        assert not hook(node.traffic, 106)
    else:
        a.has_admission_hooks = lambda: False

    def fail(config, report):
        assert not a.PASSWD.read_bytes()
        raise TimeoutError

    a.fetch = fail
    with pytest.raises(TimeoutError):
        a.synchronize()
