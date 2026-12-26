"""Synthetic XML/CSTP client for the five private Linux network namespaces only."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import ipaddress
import os
import re
import runpy
import socket
import ssl
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path


AGENTS = {
    'clavister': 'Clavister OneConnect VPN/3.6.5 (iOS test fixture)',
    'short': 'Clavister OneConnect/3.6.5 (iOS test fixture)',
    'cisco': 'Cisco AnyConnect VPN Agent for Apple iOS (test fixture)',
}


class ProtocolError(Exception):
    """Report only fixed error labels, never server responses, tokens or passwords."""


def require(ok, label):
    if not ok:
        raise ProtocolError(label)


def split_form(version, patched, client):
    return version == '1.3.0' or (patched and client in ('clavister', 'short'))


def send(tls, host, client, method, uri, cookie='', fields=None):
    headers = [f'{method} {uri} HTTP/1.1', f'Host: {host}', 'User-Agent: ' + AGENTS[client],
               'X-AnyConnect-Identifier-Platform: apple-ios', 'X-Aggregate-Auth: 1', 'X-Transcend-Version: 1']
    if cookie:
        headers.append('Cookie: ' + cookie)
    body = b''
    if fields:
        reply = ET.Element('config-auth', client='vpn', type='auth-reply')
        auth = ET.SubElement(reply, 'auth')
        for field, value in fields.items():
            ET.SubElement(auth, field).text = value
        body = ET.tostring(reply, encoding='utf-8', xml_declaration=True)
        headers += ['Content-Type: text/xml', f'Content-Length: {len(body)}']
    if method == 'CONNECT':
        headers += ['X-CSTP-Version: 1', 'X-CSTP-Address-Type: IPv4', 'X-CSTP-MTU: 1320']
    tls.sendall(('\r\n'.join(headers) + '\r\n\r\n').encode('ascii') + body)


def extract_cookie(headers, name):
    candidates = [s.split(';', 1)[0] for s in headers.get_all('Set-Cookie', [])
                  if s.startswith(name + '=')]
    require(len(candidates) == 1 and re.fullmatch(name + r'=[a-zA-Z0-9+/]+={0,2}', candidates[0]),
            'Missing or invalid ' + name + ' cookie')
    return candidates[0]


def xml_reply(tls, split, expected):
    with http.client.HTTPResponse(tls) as response:
        response.begin()
        require(response.status == 200, 'Unexpected login status')
        mime = 'text/xml' if split else 'text/xml; charset=utf-8'
        require(response.getheader('Content-Type') == mime, 'Unexpected XML content type')
        require(response.length is not None and 0 < response.length <= 65536, 'Invalid XML length')
        doc = ET.fromstring(response.read())
        require(doc.tag == 'config-auth', 'Invalid XML root')
        if not expected:
            require(doc.get('type') == 'complete' and doc.find("./auth[@id='success']") is not None
                    and doc.find('.//form') is None, 'Login did not complete')
            return extract_cookie(response.headers, 'webvpn')
        forms = doc.findall('./auth/form')
        require(doc.get('type') == 'auth-request' and len(forms) == 1
                and forms[0].get('action') == '/auth' and forms[0].get('method') == 'post',
                'Missing login form or unexpected destination')
        fields = [(node.get('name'), node.get('type')) for node in forms[0].findall('.//input')]
        require(fields == expected, 'Unexpected login fields')
        if expected == [('password', 'password')]:
            return extract_cookie(response.headers, 'webvpncontext')


def authenticate(tls, host, client, user, password, split):
    send(tls, host, client, 'GET', '/')
    username = [('username', 'text')]
    secret = [('password', 'password')]
    xml_reply(tls, split, username if split else username + secret)
    if split:
        send(tls, host, client, 'POST', '/auth', fields={'username': user})
        context = xml_reply(tls, split, secret)
        send(tls, host, client, 'POST', '/auth', context, {'password': password})
    else:
        send(tls, host, client, 'POST', '/auth', fields={'username': user, 'password': password})
    return xml_reply(tls, split, [])


def probe_dpd(tls, stream, sequence):
    # The CONNECT stream can already contain tunnel packets, for instance
    # multicast data from the private TUN. Only accept this exact echoed probe.
    tag = sequence.to_bytes(4, 'big')
    tls.sendall(b'STF\x01\x00\x04\x03\x00' + tag)
    counts = {0: 0, 3: 0, 7: 0}
    deadline = time.monotonic() + 6
    for _ in range(128):
        require(time.monotonic() < deadline, 'CSTP DPD response timed out')
        head = stream.read(8)
        require(len(head) == 8 and head[:4] == b'STF\x01' and head[7] == 0,
                'Invalid frame or EOF before DPD response')
        size, kind = int.from_bytes(head[4:6], 'big'), head[6]
        require(size <= 2048, 'Oversized frame before DPD response')
        data = stream.read(size)
        require(len(data) == size, 'Truncated frame before DPD response')
        if kind == 4:
            require(data == tag, 'Unmatched CSTP DPD response')
            print(f'CSTP DPD response {sequence} OK, preceding data/probe/keepalive frames '
                  f'{counts[0]}/{counts[3]}/{counts[7]}', flush=True)
            return
        require(kind in counts, f'Unexpected CSTP type {kind} before DPD response')
        counts[kind] += 1
        if kind == 3:
            tls.sendall(head[:6] + b'\x04\x00' + data)
    raise ProtocolError('Missing CSTP DPD response within frame limit')


def check_mobile(tls, response, sleep_fix, long_idle=False):
    # Check the real worker's headers on each build, including the two unpatched
    # 1.6.1 controls. A second custom header must not mask a conflicting first one.
    expected = {
        'X-CSTP-TCP-Keepalive': 'false' if sleep_fix else 'true',
        'X-CSTP-Keep': 'true',
        'X-CSTP-Keepalive': '30',
        'X-CSTP-DPD': '300',
        'X-CSTP-Idle-Timeout': 'none',
    }
    for name, value in expected.items():
        require(response.headers.get_all(name) == [value], 'Missing, duplicate or wrong ' + name)
    if sleep_fix:
        # A silent interval longer than one negotiated keepalive, then a CSTP
        # dead peer detection exchange over the same TLS socket. No reconnect.
        # No user payload. Model a responsive idle client, not the iOS scheduler.
        # Repeat at the advertised mobile DPD interval past the 15 minute mark.
        delays = (35, 300, 300, 300) if long_idle else (35,)
        for sequence, delay in enumerate(delays, 1):
            time.sleep(delay)
            # Continue from the buffered reader that parsed the CONNECT headers.
            probe_dpd(tls, response.fp, sequence)


def connect(tls, host, client, cookie, *, sleep_fix=None, long_idle=False):
    send(tls, host, client, 'CONNECT', '/CSCOSSLC/tunnel', cookie)
    with http.client.HTTPResponse(tls) as response:
        response.begin()
        require(response.status == 200 and response.reason == 'CONNECTED'
                and response.getheader('X-CSTP-Version') == '1', 'Missing CSTP confirmation')
        require(ipaddress.ip_address(response.getheader('X-CSTP-Address', '0.0.0.0'))
                in ipaddress.ip_network('10.20.30.0/24'), 'Unexpected tunnel address')
        if sleep_fix is not None:
            check_mobile(tls, response, sleep_fix, long_idle)
        # CSTP DISCONN with AC_BYE_USER_DISCONNECT releases the synthetic session.
        tls.sendall(b'STF\x01\x00\x01\x05\x00\xb0')


def main():
    number, cert = sys.argv[1:]
    require(number in {'1', '2', '3', '4', '5'}, 'Invalid relay')
    ns = subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip()
    require(re.fullmatch(r'five-[0-9]+-c' + number, ns), 'Not inside a lab client')
    address, host = f'192.0.2.{4 * int(number) + 1}', f'relay{number}.example.test'
    runpy.run_path('scripts/tunnel-hub.py')['wait_for_ingress'](address, 443, host, Path(cert))
    print(f'{host}: expected SNI certificate verified')
    context = ssl.create_default_context(cafile=cert)
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    version, patched = os.environ['LAB_VERSION'], os.environ['LAB_ONECONNECT'] == '1'
    sleep_fix = os.environ['LAB_SLEEP'] == '1' if version == '1.6.1' else None
    # Keep the original short User-Agent pre-auth check as a separate case.
    with socket.create_connection((address, 443), timeout=6) as conn:
        with context.wrap_socket(conn, server_hostname=host) as tls:
            send(tls, host, 'short', 'GET', '/')
            split = split_form(version, patched, 'short')
            expected = [('username', 'text')]
            if not split:
                expected.append(('password', 'password'))
            xml_reply(tls, split, expected)
    print(f'{host}: verified mobile HTTPS pre-auth username form')
    long_idle = os.environ.get('LAB_LONG_IDLE') == '1'
    require(not long_idle or sleep_fix, 'Invalid idle test mode')

    def check_account(client, password):
        require(re.fullmatch('[a-f0-9]{36}', password), 'Missing fixture')
        split = split_form(version, patched, client)
        form = 'username then password' if split else 'combined form'
        print(f'{host}: {client} XML fixture, expecting {form}', flush=True)
        with socket.create_connection((address, 443), timeout=6) as conn:
            with context.wrap_socket(conn, server_hostname=host) as tls:
                cookie = authenticate(tls, host, client, f'{client}{number}', password, split)
        # A fresh TLS stream must consume the returned cookie, independent of login state.
        with socket.create_connection((address, 443), timeout=6) as conn:
            with context.wrap_socket(conn, server_hostname=host) as tls:
                connect(tls, host, client, cookie, sleep_fix=sleep_fix, long_idle=long_idle)
        print(f'{host}: {client} verified {form}, cookie, CSTP 200 CONNECTED')
        if sleep_fix is not None:
            result = 'true (control)'
            if sleep_fix:
                result = 'false, 935s idle, 4 DPD OK' if long_idle else 'false, 35s idle, DPD OK'
            print(f'{host}: {client} mobile DPD=300, keepalive=30, TCP-Keepalive={result}')

    # Each account has its own password, cookie and TLS streams. Account limits
    # remain enabled. Surface any failure in either thread to the calling shell.
    with ThreadPoolExecutor(max_workers=2 if long_idle else 1) as pool:
        checks = [pool.submit(check_account, client, sys.stdin.readline().strip())
                  for client in ('clavister', 'cisco')]
        for check in checks:
            check.result()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc, ProtocolError) else type(exc).__name__) from None
