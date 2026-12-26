"""Offline transcript and namespace guard checks for the mobile outage test."""
import io
import json
from types import SimpleNamespace

import pytest

import mobile_login66 as lab


MOBILE = (b'HTTP/1.1 200 CONNECTED\r\nX-CSTP-Version: 1\r\nX-CSTP-Address: 10.20.30.2\r\n'
          b'X-CSTP-TCP-Keepalive: false\r\nX-CSTP-Keep: true\r\nX-CSTP-Keepalive: 30\r\n'
          b'X-CSTP-DPD: 300\r\nX-CSTP-Idle-Timeout: none\r\n\r\n')
HOST = 'relay1.example.test'
PROBE = b'STF\x01\0\0\x03\0'
DPD = b'STF\x01\0\x04\x04\0' + bytes(range(4))
LOCAL = b'\x0a\x14\x1e\x02'
HUB = b'\xc6\x12\x01\x01'


def echo_reply():
    echo = bytes(4) + bytes(range(36))
    echo = echo[:2] + lab.checksum(echo) + echo[4:]
    ip = bytes.fromhex('4500003c0000000040010000') + HUB + LOCAL
    ip = ip[:10] + lab.checksum(ip) + ip[12:]
    return b'STF\x01\x00\x3c\0\0' + ip + echo


class Session:
    def __init__(self, response):
        self.events = []
        self.now = 0
        self.response = response
        self.drops = 3
        self.ns = 'five-2026-c1'
        self.port = 46000

    def sendall(self, packet):
        self.events.append(('send', self.now, packet))

    def makefile(self, mode):
        assert mode == 'rb'
        session = self

        class File(io.BytesIO):
            def read(self, size):
                session.events.append(('read', session.now))
                return super().read(size)
        return File(self.response)

    def sleep(self, seconds):
        self.events.append(('sleep', seconds))
        self.now += seconds

    def getsockname(self):
        return ('192.0.2.6', self.port)

    def getpeername(self):
        return ('192.0.2.5', 443)

    def run(self, args, **kwargs):
        assert kwargs['check'] and kwargs['timeout'] == 5
        if args == ['nft', '-f', '-']:
            self.events.append(('filter', self.now, kwargs['input']))
        else:
            assert args == ['nft', 'delete', 'table', 'ip', f'lab_silence_{self.port}']
            self.events.append(('remove', self.now))

    def output(self, args, **kwargs):
        if args == ['ip', 'netns', 'identify']:
            return self.ns
        assert args == ['nft', '-j', 'list', 'chain', 'ip', f'lab_silence_{self.port}', 'silent']
        return json.dumps({'nftables': [{'metainfo': {}}, {'rule': {'expr': [
            {'match': {}}, {'counter': {'packets': self.drops}}, {'drop': None}]}}]})


@pytest.fixture
def tls(monkeypatch):
    s = Session(MOBILE + PROBE * 18 + DPD + echo_reply())
    monkeypatch.setattr(lab, 'subprocess', SimpleNamespace(check_output=s.output, run=s.run))
    monkeypatch.setattr(lab, 'time', SimpleNamespace(monotonic=lambda: s.now, sleep=s.sleep))
    monkeypatch.setattr(lab, 'os', SimpleNamespace(urandom=lambda n: bytes(range(n))))
    return s


@pytest.mark.parametrize('client', ['clavister', 'cisco'])
@pytest.mark.parametrize('long', [True, False])
def test_one_tls_stream_stays_silent_until_wake(tls, client, long, capsys):
    if client == 'clavister':
        tls.response = tls.response.replace(b'DPD: 300', b'DPD: 90')
    lab.connect(tls, HOST, client, 'synthetic-cookie', mobile=True, sleep_fix=True, long_idle=long)
    duration = 955 if long else 35
    assert tls.now == duration
    assert tls.events[0][0:2] == ('send', 0)
    assert tls.events[0][2].startswith(b'CONNECT ')
    assert (b'Identifier-Platform: apple-ios' in tls.events[0][2]) == (client == 'cisco')
    assert all(event[1] == duration for event in tls.events[1:] if event[0] in ('read', 'send'))
    if long:
        assert tls.events[1][0:2] == ('filter', 0)
        rules = tls.events[1][2]
        assert 'create table ip lab_silence_46000' in rules
        assert 'ip saddr 192.0.2.6 ip daddr 192.0.2.5 tcp sport 46000 tcp dport 443 counter drop' in rules
        assert tls.events[2:5] == [('sleep', 320), ('remove', 320), ('sleep', 635)]
    else:
        assert tls.events[1] == ('sleep', 35)
        assert not any(e[0] in ('filter', 'remove') for e in tls.events)
    packets = [event[2] for event in tls.events[1:] if event[0] == 'send']
    assert packets[0] == DPD[:6] + b'\x03' + DPD[7:]
    assert packets[1:19] == [PROBE[:6] + b'\x04\0'] * 18
    assert len(packets) == 21 and packets[-1][6] == 5
    request = packets[-2]
    assert request[:8] == b'STF\x01\x00\x3c\0\0'
    assert request[20:28] == LOCAL + HUB and request[28:30] == b'\x08\0'
    assert request[32:] == bytes(range(36))
    assert lab.checksum(request[8:28]) == lab.checksum(request[28:]) == b'\0\0'
    assert 'synthetic-cookie' not in capsys.readouterr().out


@pytest.mark.parametrize('bad', ['name', 'subnet', 'port', 'counter'])
def test_scope_and_counter_fail_closed(tls, bad):
    if bad == 'name':
        tls.ns = ''
    elif bad == 'subnet':
        tls.ns = 'five-304-c2'
    elif bad == 'port':
        tls.port = 443
    else:
        tls.drops = 0
    with pytest.raises(lab.ProtocolError):
        lab.drop_socket_replies(tls)
    if bad == 'counter':
        assert tls.events[-1] == ('remove', 320)
    else:
        assert not tls.events


@pytest.mark.parametrize('data', [b'', PROBE + DPD, DPD + echo_reply(), DPD[:-1] + b'x' + echo_reply(),
                                  PROBE + DPD + echo_reply()[:-1] + b'x', PROBE + DPD + PROBE * 128])
def test_wake_requires_fresh_control_and_tun_data(tls, data):
    tls.response = MOBILE + data
    with pytest.raises(lab.ProtocolError):
        lab.connect(tls, HOST, 'cisco', 'fixture', mobile=True, sleep_fix=True, long_idle=True)
    assert ('remove', 320) in tls.events
    assert sum(e[0] == 'send' and e[2].startswith(b'CONNECT') for e in tls.events) == 1


def test_reject_incorrect_clavister_policy_before_outage(tls):
    with pytest.raises(lab.ProtocolError, match='DPD'):
        lab.connect(tls, HOST, 'clavister', 'fixture', mobile=True, sleep_fix=True, long_idle=True)
    assert len(tls.events) == 1 and tls.now == 0


def test_checksum_known_ipv4_example():
    assert lab.checksum(bytes.fromhex('450000730000400040110000c0a80001c0a800c7')) == b'\xb8\x61'
