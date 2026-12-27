"""Private lab sessions. No traffic is sent to a device or external network."""
import json
import subprocess
from types import SimpleNamespace
import pytest

from test_restore_integration import installed
from test_flow66 import probe
from test_diagnostics37 import web, login, probe as post, PROBE


def measure(p, receive, **options):
    h = p.h
    original = h.run
    p.delta = (3000000, 100000)

    def simulate(args, timeout):
        if args[0] != 'env':
            return original(args, timeout)
        assert args[:8] == ['env', 'LC_ALL=C', 'ping', '-4', '-n', '-I', 'vpns2', '-c']
        assert args[8:17] == ['4', '-i', '0.2', '-W', '1', '-w', '2', '-M', 'do']
        assert args[17] == '-s' and args[19:] == [p.rows[2]['IPv4']]
        assert timeout == 2.5
        size = int(args[18]) + 28
        assert p.elapsed == 3 and 84 <= size <= 1262
        p.pings.append(size)
        n = receive(size)
        if n is None:
            raise subprocess.TimeoutExpired('ping', 2)
        return SimpleNamespace(returncode=int(not n), stdout=f'4 packets transmitted, {n} received,\n')

    h.run = simulate
    req = dict(op='client_probe', username='alice', expected_profile='A'*43, gateway=p.names[2], video=True)
    req.update(options)
    out = h.client_probe(req)
    for private in ('192.168', '10.78.', 'alice', 'vpns', 'fixture', 'example.test', 'AAAA'):
        assert private not in json.dumps(out)
    return out


@pytest.mark.parametrize('received,verdict,confirmed', [
    (lambda n: 4, 'ok', 1262),
    (lambda n: 0, 'inconclusive', None),
    (lambda n: 4 if n <= 1240 else 0, 'smaller', 1231),
    (lambda n: 4 if n <= 1200 else 0, 'smaller', 1200),
    (lambda n: 4 if n == 84 else 0, 'inconclusive', None),
    (lambda n: 2 if n == 1262 else 4, 'unstable', 1200),
    (lambda n: 2 if n == 84 else 4, 'unstable', 1262),
    (lambda n: 0 if n == 1200 else 4, 'unstable', 1262),
    (lambda n: None if n == 1262 else 4, 'inconclusive', 1200),
    (lambda n: None if n == 1231 else (0 if n == 1262 else 4), 'inconclusive', 1200),
])
def test_sizes_and_flow(probe, received, verdict, confirmed):
    h = probe.h
    files = [h.CONFIG, h.META, h.PASSWD]
    before = [f.read_bytes() for f in files]
    out = measure(probe, received)
    assert out['status'] == 'ok' and out['total'] == out['tested'] == 1
    assert 'samples' not in out
    video = out['video']
    assert video['negotiated'] == 'dtls' and video['mtu'] == 1262
    assert video['down_bps'] == 8000000 and video['tcp_bps'] == 8
    assert video['verdict'] == verdict and video['confirmed_mtu'] == confirmed
    assert len(set(probe.pings)) == len(probe.pings) <= 5
    assert video['sizes'] == [dict(size=n, received=received(n), sent=4) for n in sorted(probe.pings)]
    assert [f.read_bytes() for f in files] == before


def test_no_outer_tcp_telemetry(probe):
    probe.tcp = lambda _: ''
    probe.rows[2]['DTLS cipher'] = '(no dtls)'
    out = measure(probe, lambda n: 4)
    assert out['video']['negotiated'] == 'tls' and out['video']['tcp_bps'] is None


@pytest.mark.parametrize('when', ['before', 'first', 'second', 'last'])
def test_stop_on_session_change(probe, when):
    def replace():
        probe.rows[2]['ID'] = 9999
    if when == 'before':
        probe.mutate = replace
    def receive(n):
        if n == {'first': 1262, 'second': 1231, 'last': 1215}.get(when):
            replace()
        return 4 if n <= 1200 else 0
    assert measure(probe, receive)['status'] == 'changed'
    assert len(probe.pings) == {'before': 0, 'first': 3, 'second': 4, 'last': 5}[when]


def test_two_sessions_not_combined(probe):
    probe.rows[3]['IP'] = probe.rows[2]['IP']
    out = measure(probe, lambda n: 4)
    assert out['reason'] == 'single' and out['tested'] == 0 and not probe.pings


@pytest.mark.parametrize('bad', [{'size': 1050}, {'peer': '10.0.0.3'}, {'video': 1}, {'video': 'yes'},
                                  {'gateway': 'nowhere'}, {'expected_profile': 'Z'*43}])
def test_invalid_selection(probe, bad):
    assert measure(probe, lambda n: 4, **bad)['status'] == 'unavailable'
    assert not probe.pings


def test_admin_route_video_is_strict_and_uses_same_rate_limit(web):
    client = login(web)
    for bad in [dict(video=1), dict(video=None), dict(video=False), dict(video='true'),
                dict(video=True, host='test'), dict(video=True, size=1)]:
        assert post(client, **bad).status_code == 400
    web.helper.assert_not_called()
    web.helper.return_value = dict(status='ok', video={'mtu': 1254})
    assert post(client, video=True).get_json() == web.helper.return_value
    web.helper.assert_called_once_with({'op': 'client_probe', **PROBE, 'video': True})
    for _ in range(web.PROBE_LIMITS['client'] - 1):
        assert post(client).status_code == 200
    assert post(client, video=True).status_code == 429
