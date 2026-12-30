"""Replacement recovery through the Flask API and a pair of disposable node directories."""
import fcntl
import ssl
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

from test_diagnostics37 import BASE, web
from test_node_isolation import fleet, installed, load_module, panel
from test_node_setup74 import HOST, IP, exchange, fingerprint, healthy, setup


def failure(status=401, body=b'{"error":"Invalid node credentials."}'):
    return HTTPError(BASE, status, 'failure', {}, BytesIO(body))


@pytest.fixture
def lab(fleet, web, monkeypatch):
    h, (node, other) = fleet
    agent = node.agent
    panel(h, 'sync_node', key=node.key)
    agent.CONFIG.unlink()
    agent.OCSERV.touch()
    agent.repair_transport = lambda **kwargs: None
    agent.has_admission_hooks = lambda: True
    agent.local_health = lambda config: {k: v for k, v in healthy(config['host'], '').items() if k != 'revision'}
    web.helper = h.locked_action
    h.runpy = SimpleNamespace(run_path=lambda _: {"live_sessions": lambda: []})
    prompt = Mock()
    monkeypatch.setattr(agent.getpass, 'getpass', prompt)

    def send(config, report, *, action='sync'):
        assert config['panel'] == BASE
        with web.app.test_client() as client:
            response = client.post('/api/nodes/' + action, base_url=BASE, json=report,
                                   headers={'Authorization': 'Bearer ' + config['key']})
        if response.status_code != 200:
            raise failure(response.status_code, response.data)
        return response.get_json()

    def prepare():
        ticket = setup(h, node, 'replace', host=HOST, ip=IP)
        prompt.return_value = ticket['code']
        return ticket

    agent.fetch = send
    return SimpleNamespace(h=h, node=node, other=other, a=agent, prompt=prompt, prepare=prepare)


def test_cancel_before_timer_new_code_transient_sync_and_activation(lab, monkeypatch, capsys):
    h, node, a = lab.h, lab.node, lab.a
    initial = lab.prepare()
    a.enrollment(origin=BASE)
    old = a.read_json(a.CONFIG, {})
    a.synchronize()
    setup(h, node, 'cancel', change_id=initial['change']['id'])
    # No timer callback since cancellation. An explicit panel rejection is
    # needed before we may prompt for a code for this same staged node.
    current = lab.prepare()
    a.enrollment(origin=BASE)
    new = a.read_json(a.CONFIG, {})
    assert new['key'] != old['key'] and new['staged'] and not new.get('reenroll')
    assert a.CONFIG.stat().st_mode & 0o777 == 0o600
    assert exchange(h, current) is None
    assert panel(h, 'sync_node', key=old['key']) is None
    assert not a.PASSWD.read_bytes()
    with monkeypatch.context() as m:
        fetch = a.fetch
        attempts = []

        def transient(config, report, **kwargs):
            attempts.append(kwargs.get('action', 'sync'))
            if len(attempts) == 1:
                raise failure(503)
            return fetch(config, report, **kwargs)

        m.setattr(a, 'fetch', transient)
        a.synchronize()
        assert attempts == ['sync', 'sync']
    a.synchronize()
    assert not a.PASSWD.read_bytes()
    assert h.load_nodes()['nodes'][node.id]['change']['status'] == 'ready'
    fingerprint(h, monkeypatch)
    assert setup(h, node, 'apply', change_id=current['change']['id']) == {'applied': True}
    a.synchronize()
    assert not a.read_json(a.CONFIG, {}).get('staged')
    assert b'alice:' in a.PASSWD.read_bytes()
    assert panel(h, 'sync_node', key=node.key) is None
    out = ''.join(capsys.readouterr())
    assert 'Confirm the switch' in out
    for secret in (initial['code'][3:], current['code'][3:], old['key'], new['key']):
        assert secret not in out


def test_rejected_consumed_code_is_actionable_without_overwriting_saved_key(lab, capsys):
    a = lab.a
    initial = lab.prepare()
    a.enrollment(origin=BASE)
    setup(lab.h, lab.node, 'cancel', change_id=initial['change']['id'])
    with pytest.raises(HTTPError):
        a.synchronize()
    prior = a.CONFIG.read_bytes()
    with pytest.raises(ValueError, match='HTTP 401.*fresh N1-') as err:
        a.enrollment(origin=BASE)
    assert a.CONFIG.read_bytes() == prior
    assert initial['code'][3:] not in str(err.value) + ''.join(capsys.readouterr())
    assert 'already used' in str(err.value)


@pytest.mark.parametrize('bad', ['other-node', 'legacy-key', 'different-panel', 'changed-host'])
def test_new_code_must_match_local_staged_node(lab, bad):
    a = lab.a
    initial = lab.prepare()
    a.enrollment(origin=BASE)
    setup(lab.h, lab.node, 'cancel', change_id=initial['change']['id'])
    with pytest.raises(HTTPError):
        a.synchronize()
    before = a.CONFIG.read_bytes()
    if bad == 'changed-host':
        ticket = setup(lab.h, lab.node, 'replace', host='other.example.test', ip=IP)
    else:
        ticket = lab.prepare()
    lab.prompt.return_value = {'other-node': 'N1-' + lab.other.key, 'legacy-key': lab.node.key}.get(bad, ticket['code'])
    with pytest.raises(ValueError, match='same|different panel'):
        a.enrollment(origin='https://other.example.test' if bad == 'different-panel' else BASE)
    assert a.CONFIG.read_bytes() == before
    assert exchange(lab.h, ticket, preflight=True)


@pytest.mark.parametrize('why', ['valid-staged', 'proxy-denial', 'timeout', 'activated'])
def test_only_explicit_staged_rejection_can_prompt_again(lab, why):
    a = lab.a
    lab.prepare()
    a.enrollment(origin=BASE)
    before = a.read_json(a.CONFIG, {})
    if why == 'activated':
        before.pop('staged')
        a.write_json(a.CONFIG, before)
        a.fetch = Mock(side_effect=AssertionError)
    if why in ('timeout', 'proxy-denial'):
        a.fetch = Mock(side_effect=TimeoutError() if why == 'timeout' else failure(401, b'Proxy login'))
    lab.prompt.reset_mock()
    with pytest.raises((ValueError, HTTPError, TimeoutError)):
        a.enrollment(origin=BASE)
    lab.prompt.assert_not_called()
    assert a.read_json(a.CONFIG, {}) == before


def test_concurrent_enrollment_cannot_consume_code_or_overwrite_winner(lab):
    a = lab.a
    ticket = lab.prepare()
    winner = {'panel': BASE, 'host': HOST, 'port': 443, 'key': lab.node.key}

    def race(prompt):
        # The operator may take several minutes to paste a code.
        with (a.RUNTIME / 'sync.lock').open('a') as timer:
            fcntl.flock(timer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            a.write_json(a.CONFIG, winner)
        return ticket['code']

    lab.prompt.side_effect = race
    with pytest.raises(ValueError, match='registration changed'):
        a.enrollment(origin=BASE)
    assert a.read_json(a.CONFIG, {}) == winner
    assert exchange(lab.h, ticket, preflight=True)


def test_only_exchange_holds_timer_lock_and_lost_reply_is_not_replayed(lab):
    a = lab.a
    ticket = lab.prepare()
    send = a.fetch
    requests = []

    def interrupted(config, report, *, action):
        assert action == 'enroll'
        requests.append(report)
        with (a.RUNTIME / 'sync.lock').open('a') as timer:
            if report:
                fcntl.flock(timer, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return send(config, report, action=action)
            with pytest.raises(BlockingIOError):
                fcntl.flock(timer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            send(config, report, action=action)
            raise TimeoutError()

    a.fetch = interrupted
    with pytest.raises(TimeoutError):
        a.enrollment(origin=BASE)
    assert requests == [{'preflight': True}, {}]
    assert not a.CONFIG.exists() and exchange(lab.h, ticket) is None


@pytest.mark.parametrize('error,retry', [
    (failure(503), True), (failure(502), True), (failure(504), True),
    (TimeoutError(), True), (URLError(ConnectionResetError()), True),
    (failure(401), False), (failure(403), False), (failure(429), False),
    (URLError(ssl.SSLCertVerificationError()), False), (ValueError(), False),
])
def test_first_sync_retry_is_bounded_and_excludes_auth_and_tls_errors(error, retry, monkeypatch):
    agent = load_module('retry_first_sync', 'scripts/node-agent.py')
    wait = Mock()
    monkeypatch.setattr(agent.time, 'sleep', wait)
    agent.fetch = Mock(side_effect=[error, TimeoutError()])
    with pytest.raises((OSError, ValueError)) as caught:
        agent.sync_report({'staged': True}, {'revision': ''})
    assert agent.fetch.call_count == (2 if retry else 1)
    if retry:
        assert isinstance(caught.value, TimeoutError)
        wait.assert_called_once_with(0.5)
    else:
        assert caught.value is error
        wait.assert_not_called()


@pytest.mark.parametrize('config,revision', [({}, ''), ({'staged': True, 'reenroll': True}, ''),
                                             ({'staged': True}, 'a' * 64)])
def test_existing_sync_not_replayed(config, revision):
    agent = load_module('retry_existing_sync', 'scripts/node-agent.py')
    agent.fetch = Mock(side_effect=TimeoutError)
    with pytest.raises(TimeoutError):
        agent.sync_report(config, {'revision': revision})
    agent.fetch.assert_called_once_with(config, {'revision': revision})
