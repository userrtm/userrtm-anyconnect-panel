"""Offline tests of the one-way interruption probe, without local network changes."""
import json

import pytest

import downlink72 as lab


def samples():
    sent = {i: i / 10 for i in range(140)}
    seen = [(i, 100 + i / 10 + .01) for i in range(71, 140)]
    counters = {'lost': {'packets': 70}, 'reconnect': {'packets': 0},
                'uplink': {'bytes': 140 * lab.SIZE}, 'via_tcp': {'bytes': 69 * lab.SIZE}}
    return sent, seen, counters


def test_downlink_requires_working_uplink_continuous_tls_and_no_reconnect():
    sent, seen, counters = samples()
    assert lab.report(sent, seen, 100, counters) == pytest.approx((7.11, 70, 140, 69))
    for key, bad in [('lost', {'packets': 0}), ('reconnect', {'packets': 1}),
                     ('uplink', {'bytes': 80 * lab.SIZE}), ('via_tcp', {'bytes': 69 * lab.SIZE - 1})]:
        with pytest.raises(AssertionError):
            lab.report(sent, seen, 100, {**counters, key: bad})
    for cut in [0, 40, 125]:
        interrupted = {seq: when for seq, when in sent.items() if not cut <= seq < cut + 11}
        with pytest.raises(AssertionError, match='Upstream stalled'):
            lab.report(interrupted, seen, 100, counters)
    with pytest.raises(AssertionError, match='timely TLS'):
        lab.report(sent, seen[29:], 100, counters)
    with pytest.raises(AssertionError, match='Incomplete TLS'):
        lab.report(sent, seen[:-1], 100, counters)


def test_client_keeps_sending_in_silence_and_checks_echo(monkeypatch):
    clock = [0]
    sent = []

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def connect(self, addr):
            assert addr == (lab.HUB, 1234)

        def settimeout(self, t):
            self.wait = t

        def send(self, data):
            sent.append(data)

        def recv(self, size):
            if len(sent) < 70:
                clock[0] += self.wait
                raise TimeoutError
            return next(inbox)

    monkeypatch.setattr(lab.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(lab.socket, 'socket', lambda *args: Client())
    frame = lab.packet(3, 69)
    inbox = iter([frame, b'done'])
    assert lab.receive(3, 1234) == [(69, pytest.approx(6.9))]
    assert sent == [lab.packet(3, i) for i in range(70)]
    for invalid in [lab.packet(1, 69), b'', frame[:-1], frame[:-1] + bytes([frame[-1] ^ 1])]:
        inbox = iter([invalid])
        with pytest.raises(AssertionError, match='Invalid downlink'):
            lab.receive(3, 1234)


def test_filters_are_one_way_scoped_and_cleaned_up(monkeypatch):
    assert [r.strip() for r in lab.FILTER.splitlines() if ' drop' in r] == [
        'iifname "mobile" udp sport 443 counter name "lost" drop']
    assert 'oifname "mobile" udp dport 443 counter name "uplink"' in lab.FILTER
    assert 'iifname "mobile" tcp sport 443 counter name "via_tcp"' in lab.FILTER
    rows = {i: {'IPv4': f'10.20.30.{i}'} for i in range(1, 6)}
    installed = set()
    order = iter(rows)

    def simulate(args, **kw):
        if args == ['ip', 'netns', 'identify']:
            return 'five-42-h'
        assert args[:3] == ['ip', 'netns', 'exec']
        i = int(args[3][-1])
        assert args[3] == f'five-42-c{i}' and i in rows
        if args[4] != 'nft':
            return json.dumps([])
        if args[5:] == ['-f', '-']:
            assert kw['input'] == lab.FILTER
            if i == 5:
                raise RuntimeError('Test install failure')
            installed.add(i)
        else:
            assert args[5:] == ['delete', 'table', 'ip', 'downlink72']
            installed.remove(i)
        return ''

    class Server:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def bind(self, addr):
            assert addr[0] == lab.HUB

        def getsockname(self):
            return lab.HUB, 1234

        def settimeout(self, t):
            pass

        def recvfrom(self, n):
            i = next(order)
            return lab.packet(i, 0), (rows[i]['IPv4'], 1000 + i)

    monkeypatch.setattr(lab.subprocess, 'check_output', simulate)
    monkeypatch.setattr(lab.socket, 'socket', lambda *args: Server())
    monkeypatch.delenv('LAB_RECOVERY', raising=False)
    with pytest.raises(RuntimeError, match='five-relay'):
        lab.exercise('five-42', rows)
    monkeypatch.setenv('LAB_RECOVERY', '1')
    with pytest.raises(RuntimeError, match='five-relay'):
        lab.exercise('five-41', rows)
    with pytest.raises(RuntimeError, match='install failure'):
        lab.exercise('five-42', rows)
    assert not installed
