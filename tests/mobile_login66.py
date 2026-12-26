"""Synthetic XML/CSTP client for the five private Linux network namespaces only."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import ipaddress
import json
import os
import re
import runpy
import socket
import ssl
import struct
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


def platform_header(client, mobile):
    # Exercise the ordinary DPD setting when no platform hint is supplied.
    return not (mobile and client == 'clavister')


def send(tls, host, client, method, uri, cookie='', fields=None, *, mobile=False):
    headers = [f'{method} {uri} HTTP/1.1', f'Host: {host}', 'User-Agent: ' + AGENTS[client],
               'X-Aggregate-Auth: 1', 'X-Transcend-Version: 1']
    if platform_header(client, mobile):
        headers.append('X-AnyConnect-Identifier-Platform: apple-ios')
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


def authenticate(tls, host, client, user, password, split, *, mobile=False):
    send(tls, host, client, 'GET', '/', mobile=mobile)
    username = [('username', 'text')]
    secret = [('password', 'password')]
    xml_reply(tls, split, username if split else username + secret)
    if split:
        send(tls, host, client, 'POST', '/auth', fields={'username': user}, mobile=mobile)
        context = xml_reply(tls, split, secret)
        send(tls, host, client, 'POST', '/auth', context, {'password': password}, mobile=mobile)
    else:
        send(tls, host, client, 'POST', '/auth', fields={'username': user, 'password': password}, mobile=mobile)
    return xml_reply(tls, split, [])


def frames(tls, stream, label):
    deadline = time.monotonic() + 6
    for _ in range(128):
        require(time.monotonic() < deadline, label + ' timed out')
        head = stream.read(8)
        require(len(head) == 8 and head[:4] == b'STF\x01' and head[7] == 0,
                'Invalid frame or EOF before ' + label)
        size, kind = int.from_bytes(head[4:6], 'big'), head[6]
        require(size <= 2048, 'Oversized frame before ' + label)
        data = stream.read(size)
        require(len(data) == size, 'Truncated frame before ' + label)
        if kind == 3:
            tls.sendall(head[:6] + b'\x04\x00' + data)
        yield kind, data
    raise ProtocolError('Missing ' + label + ' within frame limit')


def probe_dpd(tls, stream, sequence):
    # Only accept a matching response, even with old buffered server probes.
    tag = sequence.to_bytes(4, 'big')
    tls.sendall(b'STF\x01\x00\x04\x03\x00' + tag)
    counts = {0: 0, 3: 0, 7: 0}
    for kind, data in frames(tls, stream, 'DPD response'):
        if kind == 4:
            require(data == tag, 'Unmatched CSTP DPD response')
            print(f'CSTP DPD response {sequence} OK, preceding data/probe/keepalive frames '
                  f'{counts[0]}/{counts[3]}/{counts[7]}', flush=True)
            return counts[3]
        require(kind in counts, f'Unexpected CSTP type {kind} before DPD response')
        counts[kind] += 1


def checksum(data):
    total = sum(word for word, in struct.iter_unpack('!H', data))
    while total >> 16:
        total = (total & 65535) + (total >> 16)
    return (65535 ^ total).to_bytes(2, 'big')


def probe_echo(tls, stream, address):
    # A fresh echo must travel through the worker's TUN device to the
    # isolated lab hub and back on the same connection.
    src, dst = socket.inet_aton(address), socket.inet_aton('198.18.1.1')
    icmp = b'\x08\x00\x00\x00' + os.urandom(36)
    icmp = icmp[:2] + checksum(icmp) + icmp[4:]
    ip = struct.pack('!BBHHHBBH4s4s', 0x45, 0, 20 + len(icmp), 0, 0x4000, 64, 1, 0, src, dst)
    packet = ip[:10] + checksum(ip) + ip[12:] + icmp
    tls.sendall(b'STF\x01' + len(packet).to_bytes(2, 'big') + b'\x00\x00' + packet)
    for kind, data in frames(tls, stream, 'tunnel echo'):
        require(kind in (0, 3, 7), 'Unexpected CSTP type before tunnel echo')
        if (kind == 0 and len(data) == len(packet) and data[0] == 0x45 and data[9] == 1
                and data[12:20] == dst + src and data[20:22] == b'\0\0'
                and data[24:] == icmp[4:] and checksum(data[20:]) == b'\0\0'):
            return


def drop_socket_replies(tls):
    # Only the already authenticated TCP socket in this disposable namespace.
    # There are two independent clients per relay. Never alter host rules.
    ns = subprocess.check_output(['ip', 'netns', 'identify'], text=True, timeout=5).strip()
    match = re.fullmatch(r'five-[0-9]+-c([1-5])', ns)
    require(match, 'Not inside a lab client')
    subnet = 4 * int(match[1])
    address, port = tls.getsockname()
    peer, dest = tls.getpeername()
    require(address == f'192.0.2.{subnet+2}' and (peer, dest) == (f'192.0.2.{subnet+1}', 443)
            and isinstance(port, int) and 1024 <= port <= 65535, 'Unexpected lab endpoint')
    table = f'lab_silence_{port}'
    rules = (f'create table ip {table}\n'
             f'add chain ip {table} silent {{ type filter hook output priority -5; policy accept; }}\n'
             f'add rule ip {table} silent ip saddr {address} ip daddr {peer} '
             f'tcp sport {port} tcp dport 443 counter drop\n')
    subprocess.run(['nft', '-f', '-'], input=rules, text=True, capture_output=True, check=True, timeout=5)
    try:
        time.sleep(320)
        counters = json.loads(subprocess.check_output(
            ['nft', '-j', 'list', 'chain', 'ip', table, 'silent'], timeout=5))
        drops = sum(expr['counter']['packets'] for item in counters['nftables'] if 'rule' in item
                    for expr in item['rule']['expr'] if 'counter' in expr)
        require(drops > 0, 'No TCP replies blocked during outage')
        return drops
    finally:
        subprocess.run(['nft', 'delete', 'table', 'ip', table], check=True, timeout=5)


def check_mobile(tls, response, sleep_fix, long_idle=False, *, mobile=False, dpd=300):
    # Check the real worker's headers on each build, including the two unpatched
    # 1.6.1 controls. A second custom header must not mask a conflicting first one.
    expected = {
        'X-CSTP-TCP-Keepalive': 'false' if sleep_fix else 'true',
        'X-CSTP-Keep': 'true',
        'X-CSTP-Keepalive': '30',
        'X-CSTP-DPD': str(dpd),
        'X-CSTP-Idle-Timeout': 'none',
    }
    for name, value in expected.items():
        require(response.headers.get_all(name) == [value], 'Missing, duplicate or wrong ' + name)
    if mobile:
        require(sleep_fix, 'Invalid mobile build')
        # No TLS reads, writes or DPD replies throughout. The long test also
        # suppresses even kernel ACKs during the first 320s, then allows TCP
        # retransmissions to recover without waking the simulated VPN app.
        delay = 955 if long_idle else 35
        start = time.monotonic()
        if long_idle:
            drops = drop_socket_replies(tls)
            print(f'320s TCP reply outage, blocked packets={drops}', flush=True)
        time.sleep(max(0, delay - (time.monotonic() - start)))
        require(time.monotonic() - start >= delay, 'Short CSTP silence')
        probes = probe_dpd(tls, response.fp, int.from_bytes(os.urandom(4), 'big'))
        require(not long_idle or probes > 0, 'No pending server probe after long silence')
        probe_echo(tls, response.fp, response.getheader('X-CSTP-Address'))
    elif sleep_fix:
        # A silent interval longer than one negotiated keepalive, then a CSTP
        # dead peer detection exchange over the same TLS socket. No reconnect.
        # No user payload. Model a responsive idle client, not the iOS scheduler.
        # Repeat at the advertised mobile DPD interval past the 15 minute mark.
        delays = (35, 300, 300, 300) if long_idle else (35,)
        for sequence, delay in enumerate(delays, 1):
            time.sleep(delay)
            # Continue from the buffered reader that parsed the CONNECT headers.
            probe_dpd(tls, response.fp, sequence)


def connect(tls, host, client, cookie, *, sleep_fix=None, long_idle=False, mobile=False):
    send(tls, host, client, 'CONNECT', '/CSCOSSLC/tunnel', cookie, mobile=mobile)
    with http.client.HTTPResponse(tls) as response:
        response.begin()
        require(response.status == 200 and response.reason == 'CONNECTED'
                and response.getheader('X-CSTP-Version') == '1', 'Missing CSTP confirmation')
        require(ipaddress.ip_address(response.getheader('X-CSTP-Address', '0.0.0.0'))
                in ipaddress.ip_network('10.20.30.0/24'), 'Unexpected tunnel address')
        if sleep_fix is not None:
            check_mobile(tls, response, sleep_fix, long_idle, mobile=mobile,
                         dpd=300 if platform_header(client, mobile) else 90)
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
    mobile = os.environ.get('LAB_MOBILE') == '1'
    require(not mobile or (patched and sleep_fix), 'Invalid mobile test mode')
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
                cookie = authenticate(tls, host, client, f'{client}{number}', password, split, mobile=mobile)
        # A fresh TLS stream must consume the returned cookie, independent of login state.
        with socket.create_connection((address, 443), timeout=6) as conn:
            with context.wrap_socket(conn, server_hostname=host) as tls:
                connect(tls, host, client, cookie, sleep_fix=sleep_fix, long_idle=long_idle, mobile=mobile)
        print(f'{host}: {client} verified {form}, cookie, CSTP 200 CONNECTED')
        if sleep_fix is not None:
            result = 'true (control)'
            if mobile:
                delay = 955 if long_idle else 35
                result = f'false, {delay}s CSTP silence, same TLS socket DPD and inner ICMP OK'
            elif sleep_fix:
                result = 'false, 935s idle, 4 DPD OK' if long_idle else 'false, 35s idle, DPD OK'
            dpd = 300 if platform_header(client, mobile) else 90
            print(f'{host}: {client} mobile DPD={dpd}, keepalive=30, TCP-Keepalive={result}')

    # Each account has its own password, cookie and TLS streams. Account limits
    # remain enabled. Surface any failure in either thread to the calling shell.
    with ThreadPoolExecutor(max_workers=2 if long_idle or mobile else 1) as pool:
        checks = [pool.submit(check_account, client, sys.stdin.readline().strip())
                  for client in ('clavister', 'cisco')]
        for check in checks:
            check.result()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc, ProtocolError) else type(exc).__name__) from None
