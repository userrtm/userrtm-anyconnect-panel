"""Offline transcript tests for the five-relay protocol assertions."""
import io
import xml.etree.ElementTree as ET

import pytest

import mobile_login66 as lab


HOST = 'relay1.example.test'
USER = '<input name="username" type="text"/>'
PASS = '<input name="password" type="password"/>'
FORM = '<config-auth type="auth-request"><auth><form action="/auth" method="post">{}</form></auth></config-auth>'
COMPLETE = '<config-auth type="complete"><auth id="success"/></config-auth>'
CONTEXT = 'webvpncontext=YWI='
TOKEN = 'webvpn=Zg=='
CONNECTED = b'HTTP/1.1 200 CONNECTED\r\nX-CSTP-Version: 1\r\nX-CSTP-Address: 10.20.30.2\r\n\r\n'
MOBILE = (CONNECTED[:-2] + b'X-CSTP-TCP-Keepalive: false\r\nX-CSTP-Keep: true\r\n'
          b'X-CSTP-Keepalive: 30\r\nX-CSTP-DPD: 300\r\nX-CSTP-Idle-Timeout: none\r\n\r\n')

def dpd(sequence=1, kind=4):
    return b'STF\x01\x00\x04' + bytes([kind, 0]) + sequence.to_bytes(4, 'big')


DPD = dpd()


def response(data, split, cookie='webvpncontext='):
    kind = 'text/xml' if split else 'text/xml; charset=utf-8'
    return (f'HTTP/1.1 200 OK\r\nContent-Type: {kind}\r\nContent-Length: {len(data)}\r\n'
            f'Set-Cookie: webvpnc=ignored\r\nSet-Cookie: {cookie}; Secure; HttpOnly\r\n\r\n{data}').encode()


class Transcript:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.sent = []

    def makefile(self, mode):
        assert mode == 'rb'
        return io.BytesIO(next(self.responses))

    def sendall(self, packet):
        self.sent.append(packet)


@pytest.mark.parametrize('version,patch,client,split', [
    ('1.3.0', False, 'clavister', True), ('1.3.0', False, 'cisco', True),
    ('1.6.1', False, 'clavister', False), ('1.6.1', False, 'cisco', False),
    ('1.6.1', True, 'clavister', True), ('1.6.1', True, 'cisco', False),
    ('1.6.1', True, 'short', True),
])
def test_xml_and_cstp(version, patch, client, split):
    assert lab.split_form(version, patch, client) is split
    auth = [response(FORM.format(USER if split else USER + PASS), split)]
    if split:
        auth.append(response(FORM.format(PASS), split, CONTEXT))
    tls = Transcript(*auth, response(COMPLETE, split, TOKEN))
    cookie = lab.authenticate(tls, HOST, client, 'demo', 'synthetic', split)
    assert cookie == TOKEN and tls.sent[0].startswith(b'GET / HTTP')
    assert all(lab.AGENTS[client].encode() in message for message in tls.sent)
    assert all(message.count(b'X-AnyConnect-Identifier-Platform: apple-ios\r\n') == 1 for message in tls.sent)
    fields = []
    for msg in tls.sent[1:]:
        assert msg.startswith(b'POST /auth HTTP')
        head, body = msg.split(b'\r\n\r\n')
        assert f'Content-Length: {len(body)}'.encode() in head and body.startswith(b'<?xml')
        fields.append({node.tag: node.text for node in ET.fromstring(body).find('auth')})
    if split:
        assert fields == [{'username': 'demo'}, {'password': 'synthetic'}]
        assert ('Cookie: ' + CONTEXT + '\r\n').encode() in tls.sent[-1]
    else:
        assert fields == [{'username': 'demo', 'password': 'synthetic'}]
    cstp = Transcript(CONNECTED)
    lab.connect(cstp, HOST, client, cookie)
    assert cstp.sent[0].startswith(b'CONNECT /CSCOSSLC/tunnel HTTP')
    assert ('Cookie: ' + TOKEN + '\r\n').encode() in cstp.sent[0]
    assert b'synthetic' not in cstp.sent[0] and CONTEXT.encode() not in cstp.sent[0]
    assert cstp.sent[1] == b'STF\x01\x00\x01\x05\x00\xb0'


@pytest.mark.parametrize('client', ['cisco', 'clavister'])
def test_mobile_control_and_idle_probe(client, monkeypatch):
    sleeps = []
    monkeypatch.setattr(lab.time, 'sleep', sleeps.append)
    control = Transcript(MOBILE.replace(b'false', b'true'))
    lab.connect(control, HOST, client, TOKEN, sleep_fix=False)
    assert not sleeps and len(control.sent) == 2
    with pytest.raises(lab.ProtocolError, match='TCP-Keepalive'):
        lab.connect(Transcript(MOBILE), HOST, client, TOKEN, sleep_fix=False)
    fixed = Transcript(MOBILE + DPD)
    lab.connect(fixed, HOST, client, TOKEN, sleep_fix=True)
    assert fixed.sent[0].count(b'X-AnyConnect-Identifier-Platform: apple-ios\r\n') == 1
    assert sleeps == [35]
    assert fixed.sent == [*control.sent[:1], dpd(kind=3), control.sent[-1]]


def test_prolonged_idle_uses_same_connection_and_detects_late_drop(monkeypatch):
    sleeps = []
    monkeypatch.setattr(lab.time, 'sleep', sleeps.append)
    fixed = Transcript(MOBILE + b''.join(dpd(i) for i in range(1, 5)))
    lab.connect(fixed, HOST, 'clavister', TOKEN, sleep_fix=True, long_idle=True)
    assert sleeps == [35, 300, 300, 300]
    assert fixed.sent[1:-1] == [dpd(i, 3) for i in range(1, 5)]
    with pytest.raises(lab.ProtocolError, match='DPD response'):
        lab.connect(Transcript(MOBILE + b''.join(dpd(i) for i in range(1, 4))), HOST, 'cisco', TOKEN,
                    sleep_fix=True, long_idle=True)


def test_read_interleaved_cstp_before_dpd():
    tls = Transcript()
    other = b'STF\x01\x00\x04\x00\x00dataSTF\x01\x00\x00\x07\x00'
    lab.probe_dpd(tls, io.BytesIO(other + dpd(42, 3) + dpd(2)), 2)
    assert tls.sent == [dpd(2, 3), dpd(42)]
    with pytest.raises(lab.ProtocolError, match='Unmatched'):
        lab.probe_dpd(tls, io.BytesIO(other + dpd(1)), 2)
    for packet in [other * 64, b'STF\x01\xff\xff\x00\x00', dpd(2, 5), dpd(2, 9), b'bad!' + dpd(2)]:
        with pytest.raises(lab.ProtocolError, match='DPD response'):
            lab.probe_dpd(tls, io.BytesIO(packet + dpd(2)), 2)


@pytest.mark.parametrize('reply', [
    MOBILE.replace(b'X-CSTP-TCP-Keepalive: false\r\n', b''),
    MOBILE.replace(b'false', b'true'),
    MOBILE.replace(b'false', b'true\r\nX-CSTP-TCP-Keepalive: false'),
    MOBILE.replace(b'false', b'false\r\nx-cstp-tcp-keepalive: false'),
    MOBILE.replace(b'DPD: 300', b'DPD: 90'),
    MOBILE.replace(b'Keep: true', b'Keep: false'),
    MOBILE.replace(b'Keepalive: 30', b'Keepalive: 0'),
    MOBILE.replace(b'Idle-Timeout: none', b'Idle-Timeout: 300'),
])
def test_reject_bad_mobile_policy(reply):
    with pytest.raises(lab.ProtocolError, match='X-CSTP-'):
        lab.connect(Transcript(reply + DPD), HOST, 'clavister', TOKEN, sleep_fix=True)


@pytest.mark.parametrize('data', [b'', DPD[:-1], b'STF\x01\x00\x00\x03\x00'])
def test_idle_probe_rejects_missing_or_invalid_response(data, monkeypatch):
    monkeypatch.setattr(lab.time, 'sleep', lambda seconds: None)
    with pytest.raises(lab.ProtocolError, match='DPD response'):
        lab.connect(Transcript(MOBILE + data), HOST, 'cisco', TOKEN, sleep_fix=True)


@pytest.mark.parametrize('challenge,completion', [
    (response(FORM.format(PASS), True), None),
    (response(FORM.format(USER + PASS), True, CONTEXT), None),
    (response(FORM.format(PASS), False, CONTEXT), None),
    (response(FORM.format(PASS), True, CONTEXT), response(COMPLETE, True)),
    (response(FORM.format(PASS), True, CONTEXT), response(FORM.format(PASS), True, TOKEN)),
])
def test_reject_incomplete_login(challenge, completion):
    tls = Transcript(response(FORM.format(USER), True), challenge, completion)
    with pytest.raises(lab.ProtocolError):
        lab.authenticate(tls, HOST, 'clavister', 'demo', 'synthetic', True)
    if completion is None:
        assert all(b'synthetic' not in packet for packet in tls.sent)


@pytest.mark.parametrize('reply', [
    CONNECTED.replace(b'CONNECTED', b'OK'),
    CONNECTED.replace(b'200', b'401'),
    CONNECTED.replace(b'10.20.30.2', b'192.0.2.1'),
    CONNECTED.replace(b'X-CSTP-Version', b'Ignored'),
])
def test_reject_false_tunnel_success(reply):
    with pytest.raises(lab.ProtocolError):
        lab.connect(Transcript(reply), HOST, 'clavister', TOKEN)


def test_paced_downlink_size_content_and_loss():
    import mobile_downlink66 as traffic

    full = range(len(traffic.STREAM))
    assert traffic.report(full) == ([[4, 4]] * 3, 12 * (64 + 1200))
    for n in full:
        data = traffic.packet(1, n)
        assert data[0] == n and len(data) == traffic.STREAM[n] and data != traffic.packet(2, n)
    counts, size = traffic.report([n for n in full if n not in {0, 1, 8, 17}])
    assert counts == [[3, 3], [3, 4], [4, 3]] and size == 10 * (64 + 1200)
    # Duplicate packets cannot hide a server-to-client large datagram failure.
    with pytest.raises(AssertionError, match='pass 1'):
        traffic.report([n for n in full if n not in {1, 3}] + [5, 5])
