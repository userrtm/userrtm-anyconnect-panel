"""One real ocserv and Linux OpenConnect session in a disposable, offline QEMU guest.

OpenConnect advertises apple-ios to exercise the iOS worker policy. This is
not a phone emulator. The guest has no external NIC, DNS, or real users.
"""

import base64
import hashlib
import ipaddress
import json
import os
import re
import runpy
import secrets
import signal
import subprocess as sp
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path


def _guest():
    if (
        os.geteuid() != 0
        or not Path('/work/_entrypoint').is_file()
        or Path('/sys/class/dmi/id/sys_vendor').read_text().strip() != 'QEMU'
    ):
        raise RuntimeError('Only in the dedicated QEMU guest')


def _vpn_material(tmp, host):
    cert, key = tmp / 'cert.pem', tmp / 'key.pem'
    sp.run(
        [
            'openssl',
            'req',
            '-x509',
            '-nodes',
            '-newkey',
            'ec',
            '-pkeyopt',
            'ec_paramgen_curve:prime256v1',
            '-subj',
            f'/CN={host}',
            '-days',
            '1',
            '-addext',
            f'subjectAltName=DNS:{host}',
            '-keyout',
            key,
            '-out',
            cert,
        ],
        check=True,
        timeout=15,
        stdout=sp.DEVNULL,
        stderr=sp.PIPE,
    )
    key.chmod(0o600)
    pub = sp.check_output(['openssl', 'x509', '-in', cert, '-pubkey', '-noout'], timeout=5)
    der = sp.check_output(['openssl', 'pkey', '-pubin', '-outform', 'DER'], input=pub, timeout=5)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode('ascii')
    secret = (secrets.token_hex(18) + '\n').encode()
    sp.run(
        ['ocpasswd', '-c', tmp / 'accounts', '--', 'fixture'],
        input=secret * 2,
        check=True,
        timeout=15,
        stdout=sp.DEVNULL,
        stderr=sp.PIPE,
    )
    (tmp / 'accounts').chmod(0o600)
    config = f"""auth = "plain[passwd={tmp}/accounts]"
tcp-port = 443
udp-port = 443
run-as-user = nobody
run-as-group = nogroup
socket-file = {tmp}/vpn
use-occtl = true
occtl-socket-file = {tmp}/ctl
server-cert = {cert}
server-key = {key}
device = vpns
max-clients = 4
max-same-clients = 1
ipv4-network = 10.20.30.0/24
keepalive = 30
dpd = 90
mobile-dpd = 300
switch-to-tcp-timeout = 25
try-mtu-discovery = false
mtu = 1320
compression = false
route = default
"""
    if host.startswith('relay.'):
        hub = runpy.run_path('tunnel-hub.py')
        config = hub['vhost_config'](config, {host})
        config = config.replace(f'[vhost:{host}]', f'[vhost:{host}]\nlog-level = 3')
        config = config.replace(str(hub['lineage'](host) / 'fullchain.pem'), str(cert))
        config = config.replace(str(hub['lineage'](host) / 'privkey.pem'), str(key))
    (tmp / 'vpn.conf').write_text(config)
    hook = tmp / 'link.sh'
    hook.write_text("""#!/bin/sh
set -eu
case "$reason" in
  connect|reconnect)
    test "$TUNDEV" = phonevpn
    ip link set "$TUNDEV" mtu 1254 up
    ip addr replace "$INTERNAL_IP4_ADDRESS/32" dev "$TUNDEV"
    ip route replace 10.20.30.0/24 dev "$TUNDEV"
    ;;
esac
""")
    hook.chmod(0o700)
    return secret, pin


@contextmanager
def _process(tmp, role, args, data=None):
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith('_proxy')}
    env['LC_ALL'] = 'C'
    with (tmp / (role + '.log')).open('wb') as log:
        proc = sp.Popen(
            ['ip', 'netns', 'exec', role, *args],
            env=env,
            stdout=log,
            stderr=sp.STDOUT,
            stdin=sp.PIPE if data else sp.DEVNULL,
            start_new_session=True,
        )
        try:
            if data:
                proc.stdin.write(data)
                proc.stdin.close()
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except sp.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=4)


def _sessions(tmp):
    data = sp.check_output(
        ['ip', 'netns', 'exec', 'hub', 'occtl', '-s', tmp / 'ctl', '--json', 'show', 'users'],
        timeout=5,
        stderr=sp.PIPE,
    )
    return json.loads(data)


def _check(tmp, host):
    rows = _sessions(tmp)
    if len(rows) != 1:
        return None
    (row,) = rows
    if row.get('State') != 'connected' or row.get('Username') != 'fixture':
        return None
    if str(row.get('DTLS cipher') or '').lower() in ('', '-', 'none', '(none)', '(no dtls)'):
        return None
    if host.startswith('relay.') and row.get('vhost') != host:
        raise RuntimeError('Unexpected relay virtual host')
    if not re.fullmatch(r'vpns[0-9]+', row['Device']):
        raise RuntimeError('Missing ocserv TUN')
    addresses = (row['P-t-P IPv4'], row['IPv4'])
    if len(set(addresses)) != 2 or not all(
        ipaddress.IPv4Address(a) in ipaddress.IPv4Network('10.20.30.0/24') for a in addresses
    ):
        raise RuntimeError('Unexpected VPN address pair')
    return row['Device'], *addresses, row['ID']


@contextmanager
def start_vpn(public_ip):
    """Yield (server TUN, server inner IPv4, client inner IPv4) in hub / phone."""
    _guest()
    host = {'198.51.100.1': 'node.example.test', '192.0.2.1': 'relay.example.test'}[public_ip]
    ids = {Path(p).stat().st_ino for p in ('/proc/self/ns/net', '/run/netns/hub', '/run/netns/phone')}
    if len(ids) != 3:
        raise RuntimeError('Dedicated hub and phone namespaces required')
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='ios-') as name, ExitStack() as stack:
        tmp = Path(name)
        secret, pin = _vpn_material(tmp, host)
        tmp.chmod(0o711)
        server = stack.enter_context(
            _process(tmp, 'hub', ['ocserv', '-f', '-d', '3', '-c', tmp / 'vpn.conf', '-p', tmp / 'vpn.pid'])
        )
        try:
            until = time.monotonic() + 10
            while not (tmp / 'ctl').is_socket():
                if server.poll() is not None or time.monotonic() > until:
                    raise RuntimeError('ocserv startup failed')
                time.sleep(0.1)
            args = [
                'openconnect',
                '--protocol=anyconnect',
                '--os=apple-ios',
                '--user=fixture',
                '--non-inter',
                '--passwd-on-stdin',
                '--no-proxy',
                '--interface=phonevpn',
                f'--script={tmp}/link.sh',
                f'--servercert=pin-sha256:{pin}',
                f'--resolve={host}:{public_ip}',
                f'https://{host}',
            ]
            phone = stack.enter_context(_process(tmp, 'phone', args, secret))
            until = time.monotonic() + 40
            while server.poll() is None and phone.poll() is None and time.monotonic() < until:
                time.sleep(0.2)
                if b'Established DTLS connection' not in (tmp / 'phone.log').read_bytes():
                    continue
                identity = _check(tmp, host)
                if identity is not None:
                    break
            else:
                raise RuntimeError('No connected DTLS worker')
            events = (tmp / 'hub.log').read_bytes()
            expected = host.startswith('relay.') and Path('case.txt').read_text().split()[0] == 'new'
            if (b'iOS relay bounded DPD retry active' in events) != expected:
                raise RuntimeError('Unexpected worker scope')
            if b"Platform: 'apple-ios'" not in events or b'iOS DTLS downlink checks active' not in events:
                raise RuntimeError('iOS worker policy not confirmed')
            (meta,) = json.loads(
                sp.check_output(['ip', '-n', 'hub', '-j', 'link', 'show', identity[0]], timeout=5)
            )
            print(f'{host} • Linux OpenConnect apple-ios • DTLS • server TUN MTU {meta["mtu"]}', flush=True)
            if meta['mtu'] != 1254:
                raise RuntimeError('Unexpected server MTU')
            yield identity[:3]
            if (
                server.poll() is not None
                or phone.poll() is not None
                or _check(tmp, host) != identity
                or (tmp / 'phone.log').read_bytes().count(b'CSTP connected') != 1
                or (tmp / 'phone.log').read_bytes().count(b'Established DTLS connection') != 1
            ):
                raise RuntimeError('VPN session changed during measurement')
        except Exception:
            for log in tmp.glob('*.log'):
                messages = [
                    x
                    for x in log.read_text(errors='replace').splitlines()
                    if re.search(
                        r'error|warn|could not|failed|cannot|no such|denied|invalid|unrecognized|not found|'
                        r'connection refused|unreachable|timed out|operation not permitted|platform:|iOS DTLS|'
                        r'connected|established|mtu|vhost',
                        x,
                        re.IGNORECASE,
                    )
                    and not re.search(
                        r'password|passwd|cookie|secret|token|key|auth:|[0-9a-f]{24,}', x, re.IGNORECASE
                    )
                ]
                for msg in messages[-12:]:
                    print(log.stem, msg[:200])
            raise
