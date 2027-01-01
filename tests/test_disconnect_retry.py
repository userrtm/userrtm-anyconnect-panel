"""Only a witnessed disconnect may retry releasing one specific reservation."""
import http.client
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from test_session_admission import fleet, gated, hook, installed


STOP = {'REASON': 'disconnect', 'USERNAME': 'alice', 'ID': '51'}


@pytest.mark.parametrize('remote', [False, True])
@pytest.mark.parametrize('committed', [False, True])
def test_one_lost_disconnect_or_reply_frees_only_that_slot(gated, remote, committed):
    h, local, (east, west), _ = gated
    target = east.traffic if remote else local
    assert hook(target, 51)
    assert hook(target, 52, name='bob')
    original = (target.GRANTS / 'alice.51').read_text().split()[0]
    calls = []

    def interrupted(payload, deliver):
        calls.append(dict(payload))
        if len(calls) == 1:
            if committed:
                deliver()
                raise http.client.IncompleteRead(b'')
            raise ConnectionResetError('disconnected before delivery')
        return deliver()

    if remote:
        fetch = east.agent.fetch
        east.agent.fetch = lambda config, msg, *, action: interrupted(msg, lambda: fetch(config, msg, action=action))
    else:
        submit = h.locked_action
        h.locked_action = lambda msg: interrupted(msg['admission'], lambda: submit(msg))
    assert target.check_admission(STOP)
    assert calls == [dict(event='disconnect', username='alice', worker='51', grant=original)] * 2
    assert not (target.GRANTS / 'alice.51').exists()
    assert hook(west.traffic, 53)
    assert not hook(west.traffic, 54)
    assert not hook(west.traffic, 55, name='bob')


def test_lost_reply_and_reused_worker_cannot_release_new_connection(gated):
    _, _, (east, west), _ = gated
    assert hook(east.traffic, 51)
    fetch = east.agent.fetch
    grants = []

    def deliver(config, msg, *, action):
        result = fetch(config, msg, action=action)
        if msg['event'] == 'disconnect':
            grants.append(msg['grant'])
            if len(grants) == 1:
                assert hook(east.traffic, 51)
                raise TimeoutError('reply lost')
        return result

    east.agent.fetch = deliver
    assert east.traffic.check_admission(STOP)
    assert len(grants) == 2 and grants[0] == grants[1]
    assert (east.traffic.GRANTS / 'alice.51').read_text().split()[0] != grants[0]
    assert not hook(west.traffic, 53)
    assert hook(east.traffic, 51, event='disconnect')
    assert hook(west.traffic, 53)


@pytest.mark.parametrize('failure,attempts', [('drop', 2), ('busy', 2), ('expired', 1), ('slow', 1), ('auth', 1)])
def test_retry_limit_and_uncertainty_never_free_a_live_slot(gated, failure, attempts):
    _, _, (east, west), _ = gated
    target = east.traffic
    assert hook(target, 51)
    calls = []
    clock = [0]
    target.time = SimpleNamespace(monotonic=lambda: clock[0])

    def fail(config, body, *, action):
        calls.append(body['event'])
        if failure == 'expired':
            target.admission_timeout(None, None)
        if failure == 'slow':
            clock[0] += 2
        if failure == 'busy':
            return {'allowed': False}
        if failure == 'auth':
            raise HTTPError('https://panel.example.test', 401, 'unauthorized', {}, None)
        raise ConnectionResetError()

    east.agent.fetch = fail
    assert not target.check_admission(STOP)
    assert calls == ['disconnect'] * attempts
    assert not hook(west.traffic, 53)


def test_failed_connect_reply_does_not_trigger_a_release_or_second_login(gated):
    _, _, (east, west), _ = gated
    fetch = east.agent.fetch
    calls = []

    def fail(config, msg, *, action):
        calls.append(msg['event'])
        assert fetch(config, msg, action=action)['allowed']
        raise http.client.IncompleteRead(b'')

    east.agent.fetch = fail
    assert not east.traffic.check_admission(dict(STOP, REASON='connect'))
    assert calls == ['connect']
    assert not (east.traffic.GRANTS / 'alice.51').exists()
    assert not hook(west.traffic, 53)


def test_malformed_grant_is_never_forwarded(gated):
    _, _, (east, west), _ = gated
    assert hook(east.traffic, 51)
    (east.traffic.GRANTS / 'alice.51').write_text('invalid 123')
    east.agent.fetch = lambda *a, **k: pytest.fail('must not send unverifiable release')
    assert not east.traffic.check_admission(STOP)
    assert not hook(west.traffic, 53)
