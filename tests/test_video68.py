"""Offline checks for the DTLS interruption and paced media probe."""
import json
from types import SimpleNamespace

import pytest

import video68 as lab


def test_recovery_requires_all_bursts_real_loss_and_tcp_bytes():
    frames = list(range(49, lab.TOTAL))
    size = 3 * 32 * 1200
    counters = {'lost': {'packets': 30}, 'via_tcp': {'bytes': size}}
    assert lab.report((105.2, frames), 100, counters) == pytest.approx((5.2, 30, size))
    for delay in (-1, 0, 8, 20):
        with pytest.raises(AssertionError, match='fallback'):
            lab.report((100 + delay, frames), 100, counters)
    for i in [lab.PROBES, lab.PROBES + lab.PER_BURST, lab.TOTAL - 1]:
        partial = [n for n in frames if n != i] + [frames[0]]
        with pytest.raises(AssertionError, match='Incomplete'):
            lab.report((104, partial), 100, counters)
    with pytest.raises(AssertionError, match='drops'):
        lab.report((104, frames), 100, dict(counters, lost={'packets': 0}))
    with pytest.raises(AssertionError, match='TLS'):
        lab.report((104, frames), 100, dict(counters, via_tcp={'bytes': size - 1}))


def test_frame_validation(monkeypatch):
    frames = [lab.packet(1, i) for i in range(50, lab.TOTAL)]
    sent = []
    inbox = iter(frames)
    sock = SimpleNamespace(connect=lambda address: None, settimeout=lambda t: None,
                           send=sent.append, recv=lambda n: next(inbox))

    class Endpoint:
        def __enter__(self):
            return sock

        def __exit__(self, *exc):
            pass

    monkeypatch.setattr(lab.socket, 'socket', lambda *args: Endpoint())
    assert lab.receive(1, 1234)[1] == list(range(50, lab.TOTAL))
    assert sent == [b'\x01']
    for data in (lab.packet(2, 51), frames[0][:-1], b'', frames[0][:-1] + bytes([frames[0][-1] ^ 1])):
        inbox = iter([data])
        with pytest.raises(AssertionError, match='Bad frame'):
            lab.receive(1, 1234)


def test_filters_stay_in_disposable_namespaces_and_are_removed_on_failure(monkeypatch):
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
            return json.dumps([1, []])
        if args[5:] == ['-f', '-']:
            assert kw['input'] == lab.FILTER
            if i == 4:
                raise RuntimeError('Test install failure')
            installed.add(i)
        else:
            assert args[5:] == ['delete', 'table', 'ip', 'video68']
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
            return bytes([i]), (rows[i]['IPv4'], 1000 + i)

    monkeypatch.setattr(lab.subprocess, 'check_output', simulate)
    monkeypatch.setattr(lab.socket, 'socket', lambda *args: Server())
    with pytest.raises(RuntimeError, match='five-relay'):
        lab.exercise('five-41', rows)
    with pytest.raises(RuntimeError, match='install failure'):
        lab.exercise('five-42', rows)
    assert not installed
