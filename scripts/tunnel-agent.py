#!/usr/bin/python3 -I
"""Manage a WireGuard ingress and forward the AnyConnect transport to one VPN exit."""
import argparse
import fcntl
import getpass
import http.client
import ipaddress
import json
import os
import platform
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path('/etc/userrtm-tunnel')
CONFIG = ROOT / 'gateway.json'
ROUTE = ROOT / 'applied.json'
STATE = Path('/run/userrtm-tunnel')
OCSERV = Path('/etc/ocserv/ocserv.conf')
PANEL_DOMAIN = Path('/etc/ocserv-panel/vpn-domain')
NODE_CONFIG = Path('/etc/ocserv-node/node.json')
PANEL_LOCK = Path('/run/ocserv-panel-update.lock')
WG = 'userrtm'
WG_CONFIG = Path(f'/etc/wireguard/{WG}.conf')
NETWORK = ipaddress.IPv4Network('10.77.0.0/24')
GATEWAY = '10.77.0.1'
HUB = '10.78.0.1'
HUB_ACME_PORT = 18080
SPEED_PORT = 5202
RELAY_RULES_VERSION = 2
HUB_NET = ipaddress.IPv4Network('10.78.0.0/24')
TABLE = 'userrtm_relay'
INTERFACE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,14}')
WG_KEY = re.compile(r'[A-Za-z0-9+/]{43}=')
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
IDENTIFIER = re.compile(r'[a-f0-9]{24}')


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GatewayKeyRejected(HTTPError):
    """The panel itself rejected the enrollment key."""


def command(*args, check=True, text=None, timeout=8):
    return subprocess.run(args, input=text, capture_output=True, text=True, timeout=timeout, check=check)


def write(path, content, mode=0o600):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def hostname(value):
    label = r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
    if not isinstance(value, str) or not 1 <= len(value) <= 253 or not re.fullmatch(rf'{label}(?:\.{label})*', value):
        raise ValueError('Enter a valid DNS hostname or IPv4 address.')
    return value.lower()


def gateway_domain(value):
    domain = hostname(value)
    if '.' not in domain or re.fullmatch(r'[0-9.]+', domain):
        raise ValueError('Enter the public gateway DNS name for the TLS certificate.')
    return domain


def exit_address(value):
    if not isinstance(value, str):
        raise ValueError('Enter the exit WireGuard IPv4 address.')
    address = ipaddress.IPv4Address(value)
    if address not in NETWORK or not 2 <= address.packed[-1] <= 254:
        raise ValueError('Use a WireGuard address between 10.77.0.2 and 10.77.0.254.')
    return str(address)


def panel_url(value):
    parsed = urlsplit(value)
    host = hostname(parsed.hostname)
    if (parsed.scheme != 'https' or parsed.path not in ('', '/') or parsed.query or parsed.fragment
            or parsed.username is not None or parsed.port == 0):
        raise ValueError('Enter the panel HTTPS origin, for example https://panel.example.com:8443.')
    return f'https://{host}' + (f':{parsed.port}' if parsed.port else '')


def panel_ipv4(value):
    address = ipaddress.IPv4Address(value)
    if address.is_unspecified or address.is_loopback or address.is_multicast or address.is_reserved:
        raise ValueError('Enter the main panel VPS IPv4 address.')
    return str(address)


def enroll_request(config, report, *, offer_direct):
    try:
        return fetch(config, report)
    except HTTPError as error:
        if error.code != 403 or config.get('panel_ip') or not offer_direct or not sys.stdin.isatty():
            raise
        print(str(error), file=sys.stderr)
        address = input('Main panel VPS IPv4 for a direct HTTPS connection (Enter to cancel): ').strip()
        if not address:
            raise
        config['panel_ip'] = panel_ipv4(address)
        return fetch(config, report)


def hub_parameters(details):
    host, _, port = details['endpoint'].rpartition(':')
    endpoint = f'{hostname(host)}:{int(port)}'
    addr = ipaddress.IPv4Address(details['address'])
    public_key = details['public_key']
    ports = (int(port), details['tcp_port'], details['udp_port'])
    if addr not in HUB_NET or not 2 <= addr.packed[-1] <= 254 or not WG_KEY.fullmatch(public_key):
        raise ValueError('Invalid WireGuard hub settings.')
    if any(type(number) is not int or not 1 <= number <= 65535 for number in ports):
        raise ValueError('Invalid WireGuard hub port.')
    return {**details, 'address': str(addr), 'endpoint': endpoint}


def gateway_hub(config, details):
    if details and config.get('panel_ip'):
        host, _, port = details['endpoint'].rpartition(':')
        if host.lower() == urlsplit(config['panel']).hostname:
            return {**details, 'endpoint': f"{panel_ipv4(config['panel_ip'])}:{port}"}
    return details


def gateway_private_key():
    if not WG_CONFIG.is_file():
        return command('wg', 'genkey').stdout.strip()
    match = re.search(r'(?m)^PrivateKey\s*=\s*([^\s]+)', WG_CONFIG.read_text())
    if not match or not WG_KEY.fullmatch(match[1]):
        raise ValueError('Could not read the existing gateway WireGuard key.')
    return match[1]


def gateway_wireguard(private, details):
    if not details:
        return f'[Interface]\nPrivateKey = {private}\nAddress = {GATEWAY}/24\nListenPort = 51820\n'
    hub = hub_parameters(details)
    return (f'[Interface]\nPrivateKey = {private}\nAddress = {hub["address"]}/32\n\n'
            f'[Peer]\nPublicKey = {hub["public_key"]}\nEndpoint = {hub["endpoint"]}\n'
            f'AllowedIPs = {HUB}/32\nPersistentKeepalive = 25\n')


def setup_gateway(origin=None, panel_ip=None):
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / 'sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        configure_gateway(origin, panel_ip)


def configure_gateway(origin, panel_ip):
    if CONFIG.is_file() != WG_CONFIG.is_file():
        raise ValueError('An incomplete or existing WireGuard gateway configuration was found.')
    if panel_ip:
        panel_ip = panel_ipv4(panel_ip)
    if origin is not None:
        origin = panel_url(origin)
    installed = CONFIG.is_file()
    existing = read_json(CONFIG) if installed else {}
    if existing and origin and origin != existing['panel'] and panel_ip is not None:
        raise ValueError('Use the registered panel HTTPS address when changing the gateway connection method.')
    private = gateway_private_key()
    public = command('wg', 'pubkey', text=private + '\n').stdout.strip()
    report = {'wireguard_key': public}
    config = dict(existing)
    if panel_ip:
        config['panel_ip'] = panel_ip
    elif panel_ip == '':
        config.pop('panel_ip', None)
    if installed:
        try:
            response = enroll_request(config, report, offer_direct=panel_ip is None)
            if config.get('hub'):
                hub = hub_parameters(gateway_hub(config, response['hub']))
                registration = config if config != existing else None
                if Path('/sys/class/net', WG).exists():
                    current = read_json(ROUTE)
                    ready = bool(current.get('hub') and has_recent_handshake(current['hub']['public_key']))
                    reconcile_hub_gateway(current, hub, ready=ready, registration=registration)
                else:
                    # The installer can start a stopped gateway later. Do not
                    # claim a running route until the next live sync succeeds.
                    original = WG_CONFIG.read_text()
                    updated, _ = hub_config_update(original, hub)
                    with ExitStack() as rollback:
                        save_hub_files(rollback, original, updated, registration)
                        rollback.pop_all()
                return
            if config != existing:
                write(CONFIG, json.dumps(config))
            return
        except GatewayKeyRejected:
            if panel_ip is not None:
                raise
        print('The panel removed this gateway registration. Enter the new registration details.')
    origin = origin or existing.get('panel') or panel_url(input('Panel HTTPS address: ').strip())
    token = getpass.getpass('Gateway enrollment key: ').strip()
    if not TOKEN.fullmatch(token):
        raise ValueError('Invalid gateway enrollment key.')
    new_config = {'panel': origin, 'key': token}
    if config.get('panel_ip') and (not existing or origin == existing['panel']):
        new_config['panel_ip'] = config['panel_ip']
    config = new_config
    details = gateway_hub(config, enroll_request(config, report, offer_direct=panel_ip is None).get('hub'))
    settings = gateway_wireguard(private, details)
    config['hub'] = bool(details)
    if installed:
        clear_route()
        if settings != WG_CONFIG.read_text():
            command('systemctl', 'stop', f'wg-quick@{WG}.service')
            write(WG_CONFIG, settings)
        write(CONFIG, json.dumps(config))
        return
    write(WG_CONFIG, settings)
    try:
        write(CONFIG, json.dumps(config))
    except OSError:
        WG_CONFIG.unlink(missing_ok=True)
        raise


def setup_exit(endpoint=None, peer_host=None):
    if CONFIG.exists():
        raise ValueError('This VPS is configured as a gateway.')
    if endpoint is not None:
        endpoint = gateway_domain(endpoint)
    if WG_CONFIG.exists():
        return
    endpoint = endpoint or hostname(peer_host or input('Public gateway hostname or IPv4: ').strip())
    peer = input('Gateway WireGuard public key: ').strip()
    if not WG_KEY.fullmatch(peer):
        raise ValueError('Invalid WireGuard public key.')
    address = exit_address(input('Exit WireGuard IPv4 (10.77.0.2–10.77.0.254): ').strip())
    private = command('wg', 'genkey').stdout.strip()
    write(WG_CONFIG, f'[Interface]\nPrivateKey = {private}\nAddress = {address}/32\n\n'
          f'[Peer]\nPublicKey = {peer}\nEndpoint = {endpoint}:51820\nAllowedIPs = {GATEWAY}/32\nPersistentKeepalive = 25\n')


def add_peer(address, key):
    if not CONFIG.exists() or not WG_KEY.fullmatch(key):
        raise ValueError('A configured gateway and a valid WireGuard public key are required.')
    address = exit_address(address) + '/32'
    with (ROOT / 'peers.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = command('wg', 'show', WG, 'allowed-ips').stdout.splitlines()
        for line in current:
            peer, *addresses = line.split()
            if peer == key and addresses == [address]:
                command('wg-quick', 'save', WG)
                return
            if peer == key or address in addresses:
                raise ValueError('This WireGuard key or exit address already has a different assignment.')
        command('wg', 'set', WG, 'peer', key, 'allowed-ips', address)
        try:
            command('wg-quick', 'save', WG)
        except (OSError, subprocess.SubprocessError):
            command('wg', 'set', WG, 'peer', key, 'remove', check=False)
            raise


def cpu_sample():
    ticks = [int(value) for value in Path('/proc/stat').read_text().splitlines()[0].split()[1:9]]
    previous = read_json(STATE / 'cpu.json')
    total, idle = sum(ticks), sum(ticks[3:5])
    write(STATE / 'cpu.json', json.dumps({'total': total, 'idle': idle}))
    delta = total - previous.get('total', total)
    if delta > 0:
        return round(max(0, min(100, 100 * (1 - (idle - previous['idle']) / delta))), 1)
    return None


def memory_usage():
    fields = dict(re.findall(r'(?m)^(MemTotal|MemAvailable):\s+(\d+)', Path('/proc/meminfo').read_text()))
    return round(100 * (1 - int(fields['MemAvailable']) / int(fields['MemTotal'])), 1)


def host_platform():
    """Report only fixed labels, never arbitrary os-release data."""
    try:
        release = platform.freedesktop_os_release()
    except (OSError, ValueError, AttributeError):
        release = {}
    series = release.get('VERSION_ID', '')
    return {'os': 'ubuntu' if release.get('ID') == 'ubuntu' else 'other',
            'release': series if isinstance(series, str) and re.fullmatch(r'[0-9]{2}\.[0-9]{2}', series) else '',
            'arch': {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(platform.machine(), 'other')}


def gateway_checks():
    checks = {}
    def probe(key, fn):
        try:
            value = fn()
            if value is not None:
                checks[key] = value
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
    probe('host_platform', host_platform)
    probe('forwarding', lambda: Path('/proc/sys/net/ipv4/ip_forward').read_text().strip() == '1')
    probe('wg_mtu', lambda: int(Path('/sys/class/net/' + WG + '/mtu').read_text()))
    hub = read_json(ROUTE).get('hub', {})
    key = hub.get('public_key')
    try:
        handshakes = dict(row.split() for row in command('wg', 'show', WG, 'latest-handshakes').stdout.splitlines())
        stamp = int(handshakes.get(key, 0) if key else max(handshakes.values(), key=int, default='0'))
        checks.update(wg_handshake_at=stamp, wg_handshake=bool(stamp and 0 <= time.time() - stamp <= 180))
        transfers = {row[0]: row[1:] for row in (line.split() for line in
                     command('wg', 'show', WG, 'transfer').stdout.splitlines()) if len(row) == 3}
        if key in transfers:
            checks['wg_rx'], checks['wg_tx'] = map(int, transfers[key])
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    probe('relay_rules', exists)
    probe('public_route', lambda: interface_to('1.1.1.1') != WG)
    if not hub:
        return checks
    checks['speed_ready'] = bool(shutil.which('iperf3') and shutil.which('ping'))
    probe('cpu_pct', cpu_sample)
    probe('ram_pct', memory_usage)
    probe('rp_filter', lambda: int(Path('/proc/sys/net/ipv4/conf/' + WG + '/rp_filter').read_text()))
    try:
        public = interface_to('1.1.1.1')
        for field in ('rx_errors', 'rx_dropped', 'tx_errors', 'tx_dropped'):
            probe(field, lambda: int(Path('/sys/class/net', public, 'statistics', field).read_text()))
        counters = json.loads(command('nft', '-j', 'list', 'table', 'ip', TABLE).stdout)['nftables']
        for entry in counters:
            counter = entry.get('counter', {})
            if counter.get('name') in ('tcp_rx', 'tcp_tx', 'udp_rx', 'udp_tx'):
                checks[counter['name']] = counter['bytes']
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    return checks


def request_panel(config, path, payload, headers, *, timeout=6):
    address = config.get('panel_ip')
    url = config['panel'] + path
    if not address:
        request = Request(url, payload, headers)
        with build_opener(ProxyHandler({}), NoRedirects()).open(request, timeout=timeout) as response:
            return response.read(2049)
    origin = urlsplit(panel_url(config['panel']))
    port = origin.port or 443
    connection = http.client.HTTPSConnection(origin.hostname, port, timeout=timeout)
    try:
        context = ssl.create_default_context()
        with socket.create_connection((panel_ipv4(address), port), timeout=timeout) as transport:
            connection.sock = context.wrap_socket(transport, server_hostname=origin.hostname)
            connection.request('POST', path, body=payload, headers=headers)
            with connection.getresponse() as response:
                data = response.read(2049)
                if response.status != 200:
                    raise HTTPError(url, response.status, response.reason, response.headers, BytesIO(data))
                return data
    finally:
        connection.close()


def fetch(config, report):
    checks = gateway_checks()
    body = {**report, 'peer_config': True, 'checks': checks}
    payload = json.dumps(body, separators=(',', ':')).encode()
    # Keep older panels' 4 KiB limit even with large speed test reports.
    if len(payload) > 4096 and checks.pop('host_platform', None):
        payload = json.dumps(body, separators=(',', ':')).encode()
    try:
        data = request_panel(config, '/api/tunnel/sync', payload,
                             {'Authorization': f"Bearer {config['key']}", 'Content-Type': 'application/json'})
    except HTTPError as error:
        with error:
            if error.code == 401:
                try:
                    credentials_invalid = json.loads(error.read(2049)) == {'error': 'Invalid gateway credentials.'}
                except (ValueError, TypeError):
                    credentials_invalid = False
                if credentials_invalid:
                    raise GatewayKeyRejected(error.url, 401, 'The panel rejected the gateway enrollment key.',
                                             error.headers, None) from None
            elif error.code == 403:
                mode = 'direct HTTPS' if config.get('panel_ip') else 'panel hostname'
                ray = (error.headers or {}).get('CF-Ray', '')
                ray_details = f' (Cloudflare Ray: {ray})' if re.fullmatch(r'[A-Za-z0-9-]{1,64}', ray) else ''
                raise HTTPError(error.url, 403, f'Request blocked via {mode}{ray_details}. '
                                'Check panel access rules or use --panel-ip with the main VPS IPv4.',
                                error.headers, None) from None
        raise
    if len(data) > 2048:
        raise ValueError('Gateway synchronization response is too large.')
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError('The gateway received an invalid response from the panel.')
    return result


def checked_route(desired):
    if not isinstance(desired, dict) or not isinstance(desired.get('id'), str) or not IDENTIFIER.fullmatch(desired['id']):
        raise ValueError('Invalid gateway route revision.')
    domain = hostname(desired.get('domain'))
    target = desired.get('target')
    if not isinstance(target, str) or (target not in ('', 'local') and not IDENTIFIER.fullmatch(target)):
        raise ValueError('Invalid VPN exit.')
    route = {'id': desired['id'], 'domain': domain, 'target': target}
    if target:
        port = desired.get('port')
        if type(port) is not int or not 1 <= port <= 65535 or port == 80:
            raise ValueError('Invalid VPN exit port.')
        route.update(address=exit_address(desired.get('address')), port=port)
        if 'public_key' in desired:
            key = desired['public_key']
            if not isinstance(key, str) or not WG_KEY.fullmatch(key):
                raise ValueError('Invalid WireGuard public key.')
            route['public_key'] = key
    return route


def interface_to(address):
    route = json.loads(command('ip', '-j', '-4', 'route', 'get', address).stdout)[0]
    interface = route.get('dev', '')
    if not INTERFACE.fullmatch(interface):
        raise ValueError('IPv4 route interface could not be determined.')
    return interface


def rules(public, address, port):
    def entries(proto):
        return f'iifname "{public}" fib daddr type local {proto} dport 443 dnat to {address}:{port}'
    return f'''table ip {TABLE} {{
    chain prerouting {{
        type nat hook prerouting priority dstnat; policy accept;
        {entries('tcp')}
        {entries('udp')}
    }}
    chain postrouting {{
        type nat hook postrouting priority srcnat; policy accept;
        iifname "{public}" oifname "{WG}" ip daddr {address} ct status dnat tcp dport {port} snat to {GATEWAY}
        iifname "{public}" oifname "{WG}" ip daddr {address} ct status dnat udp dport {port} snat to {GATEWAY}
    }}
    chain forward {{
        type filter hook forward priority -5; policy accept;
        iifname "{public}" oifname "{WG}" ip daddr {address} ct status dnat tcp dport {port} accept
        iifname "{public}" oifname "{WG}" ip daddr {address} ct status dnat udp dport {port} accept
        iifname "{public}" oifname "{WG}" drop
        iifname "{WG}" oifname "{public}" ct state established,related accept
        iifname "{WG}" oifname "{public}" drop
    }}
}}
'''


def exists():
    return command('nft', 'list', 'table', 'ip', TABLE, check=False).returncode == 0


def apply(route):
    batch = f'delete table ip {TABLE}\n' if exists() else ''
    if route['target']:
        public = interface_to('1.1.1.1')
        if public == WG:
            raise ValueError('The gateway default route is using the relay WireGuard interface.')
        batch += rules(public, route['address'], route['port'])
    if batch:
        command('nft', '-f', '-', text=batch)


def clear_route():
    apply({'target': ''})
    ROUTE.unlink(missing_ok=True)
    (STATE / 'status.json').unlink(missing_ok=True)


def wireguard_peer(address):
    for line in command('wg', 'show', WG, 'allowed-ips').stdout.splitlines():
        peer, *networks = line.replace(',', ' ').split()
        if f'{address}/32' in networks:
            return peer
    return None


def has_recent_handshake(peer):
    for line in command('wg', 'show', WG, 'latest-handshakes').stdout.splitlines():
        key, timestamp = line.split()
        if key == peer:
            return int(timestamp) > 0 and 0 <= time.time() - int(timestamp) < 180
    return False


def verify_route(route):
    if interface_to(route['address']) != WG:
        return 'route'
    peer = wireguard_peer(route['address'])
    if not peer:
        return 'peer'
    if route.get('public_key') and peer != route['public_key']:
        return 'peer_config'
    try:
        with socket.create_connection((route['address'], route['port']), timeout=3) as sock:
            with ssl.create_default_context().wrap_socket(sock, server_hostname=route['domain']):
                pass
    except ssl.SSLError:
        return 'tls'
    except OSError:
        return 'route' if has_recent_handshake(peer) else 'wireguard'
    return None


def activate(route):
    attempt = {'attempt': route['id']}
    if route.get('public_key'):
        try:
            if wireguard_peer(route['address']) != route['public_key']:
                add_peer(route['address'], route['public_key'])
        except (OSError, ValueError, subprocess.SubprocessError):
            return {**attempt, 'error': 'peer_config'}
    try:
        error = verify_route(route) if route['target'] else None
        if error:
            return {**attempt, 'error': error}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {**attempt, 'error': 'route'}
    try:
        apply(route)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {**attempt, 'error': 'firewall'}
    write(ROUTE, json.dumps(route))
    return {**attempt, 'applied': route['id']}


def hub_rules(public, hub, mtu=1420):
    address = hub['address']
    flows = [('tcp', 443, hub['tcp_port']), ('udp', 443, hub['udp_port']), ('tcp', 80, HUB_ACME_PORT)]
    incoming = '\n        '.join(
        f'iifname "{public}" fib daddr type local {protocol} dport {port} dnat to {HUB}:{destination}'
        for protocol, port, destination in flows)
    forwarded = [
        f'iifname "{public}" oifname "{WG}" ip daddr {HUB} ct status dnat {protocol} dport {destination}'
        for protocol, _, destination in flows]
    translated = '\n        '.join(f'{match} counter name "{protocol}_rx" accept' if port == 443 else f'{match} accept'
                                   for match, (protocol, port, _) in zip(forwarded, flows))
    replies = '\n        '.join(
        f'iifname "{WG}" oifname "{public}" ip saddr {HUB} ct status dnat {protocol} sport {destination} counter name "{protocol}_tx" accept'
        for protocol, port, destination in flows if port == 443)
    mss = min(1360, mtu - 40)
    snat = '\n        '.join(f'{match} snat to {address}' for match in forwarded)
    return f"""table ip {TABLE} {{
    counter tcp_rx {{}}
    counter tcp_tx {{}}
    counter udp_rx {{}}
    counter udp_tx {{}}
    chain prerouting {{
        type nat hook prerouting priority dstnat; policy accept;
        {incoming}
    }}
    chain postrouting {{
        type nat hook postrouting priority srcnat; policy accept;
        {snat}
    }}
    chain forward {{
        type filter hook forward priority -5; policy accept;
        iifname "{public}" oifname "{WG}" ip daddr {HUB} ct status dnat tcp dport {hub['tcp_port']} tcp flags & syn == syn tcp option maxseg size > {mss} tcp option maxseg size set {mss}
        iifname "{WG}" oifname "{public}" ip saddr {HUB} ct status dnat tcp sport {hub['tcp_port']} tcp flags & syn == syn tcp option maxseg size > {mss} tcp option maxseg size set {mss}
        {translated}
        iifname "{public}" oifname "{WG}" drop
        {replies}
        iifname "{WG}" oifname "{public}" ct state established,related accept
        iifname "{WG}" oifname "{public}" drop
    }}
}}
"""


def measure_ping():
    ping = command('env', 'LC_ALL=C', 'ping', '-n', '-4', '-I', WG, '-c', '4', '-i', '0.5', '-W', '1', '-w', '4', HUB,
                   check=False, timeout=5)
    result = {}
    loss = re.search(r'([\d.]+)% packet loss', ping.stdout)
    latency = re.search(r'=\s*[\d.]+/([\d.]+)/', ping.stdout)
    if loss:
        result['loss_pct'] = float(loss[1])
    if latency:
        result['latency_ms'] = float(latency[1])
    if not result:
        result['error'] = (ping.stderr or 'No ping result.').strip()[:180]
    return result


def measure_iperf(address, *, udp=False, reverse=False):
    args = ['iperf3', '-c', HUB, '-B', address, '-p', str(SPEED_PORT),
            '-J', '-t', '5', '-b', '35M' if udp else '75M', '--connect-timeout', '2500']
    if udp:
        args.extend(('-u', '-l', '1200'))
    if reverse:
        args.append('-R')
    result = command(*args, check=False, timeout=11)
    try:
        report = json.loads(result.stdout)
    except ValueError as error:
        raise ValueError(result.stderr.strip() or 'iperf3 did not return a measurement.') from error
    if result.returncode or report.get('error'):
        raise ValueError(report.get('error') or result.stderr.strip() or 'iperf3 did not complete.')
    end = report['end']
    receiver = (end.get('sum_received') or end.get('sum')) if udp else end.get('sum_received')
    measurements = {'mbps': round(receiver['bits_per_second'] / 1e6, 3)}
    if udp:
        measurements.update(loss_pct=round(receiver['lost_percent'], 2), jitter_ms=round(receiver['jitter_ms'], 3))
    else:
        retransmits = end.get('sum_sent', {}).get('retransmits')
        if retransmits is not None:
            measurements['retransmits'] = retransmits
    return measurements


def collect_measurement(action):
    try:
        return action()
    except (KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError) as error:
        return {'error': str(error)[:180]}


def gateway_speed(job_id):
    if not IDENTIFIER.fullmatch(job_id):
        raise ValueError('Invalid speed test identifier.')
    config = read_json(CONFIG)
    hub = hub_parameters(read_json(ROUTE)['hub'])
    results = {'idle_ping': collect_measurement(measure_ping)}
    with ThreadPoolExecutor(max_workers=1) as pool:
        loaded = pool.submit(collect_measurement, measure_ping)
        results['tcp_down'] = collect_measurement(lambda: measure_iperf(hub['address'], reverse=True))
        results['loaded_ping'] = loaded.result()
    for name, udp, reverse in (('tcp_up', False, False), ('udp_up', True, False), ('udp_down', True, True)):
        results[name] = collect_measurement(lambda: measure_iperf(hub['address'], udp=udp, reverse=reverse))
    report = {'wireguard_key': command('wg', 'show', WG, 'public-key').stdout.strip(),
              'speed_result': {'id': job_id, 'results': results}}
    for attempt in range(2):
        try:
            fetch(config, report)
            return
        except OSError:
            if attempt:
                raise
            time.sleep(1)


def launch_speed(job):
    if not isinstance(job, dict) or not IDENTIFIER.fullmatch(str(job.get('id', ''))):
        return
    if type(job.get('expires_at')) is not int or not 0 < job['expires_at'] - time.time() <= 95:
        return
    record = STATE / 'speed.json'
    if read_json(record).get('id') == job['id']:
        return
    command('systemd-run', '--quiet', '--collect', '--unit=userrtm-gateway-speed',
            '--property=RuntimeMaxSec=70s', '/usr/bin/python3', '-I',
            '/usr/local/sbin/userrtm-tunnel', 'speed', job['id'])
    write(record, json.dumps({'id': job['id']}))


def hub_config_update(original, hub):
    """Edit only the managed fields of a single-peer wg-quick file."""
    if re.findall(r'(?m)^[ \t]*\[([^\]]+)\]', original) != ['Interface', 'Peer']:
        raise ValueError('Invalid WireGuard hub settings.')
    old = {}
    for field, value in (('Address', hub['address'] + '/32'), ('PublicKey', hub['public_key']),
                         ('Endpoint', hub['endpoint']), ('AllowedIPs', HUB + '/32')):
        pattern = rf'(?m)^([ \t]*{field}[ \t]*=[ \t]*)([^#\n]+?)(?=[ \t]*(?:#|$))'
        matches = list(re.finditer(pattern, original))
        if len(matches) != 1:
            raise ValueError('Invalid WireGuard hub settings.')
        match = matches[0]
        old[field] = match[2]
        original = original[:match.start(2)] + value + original[match.end(2):]
    return original, old


def hub_peer_endpoint(hub):
    allowed = command('wg', 'show', WG, 'allowed-ips').stdout.splitlines()
    if len(allowed) > 1:
        # syncconf must never remove an unrelated peer.
        raise ValueError('Invalid WireGuard hub settings.')
    if not allowed or allowed[0].split() != [hub['public_key'], HUB + '/32']:
        return ''
    endpoints = command('wg', 'show', WG, 'endpoints').stdout.split()
    if len(endpoints) != 2 or endpoints[0] != hub['public_key']:
        return ''
    return endpoints[1]


def hub_endpoint(hub, prior, live, ready):
    host, _, port = hub['endpoint'].rpartition(':')
    if re.fullmatch(r'[0-9.]+', host):
        return hub['endpoint']
    # Keep a working endpoint without adding a resolver lookup to each poll.
    # For new names, verify the numeric address, not just the unchanged port.
    if ready and prior == hub['endpoint'] and live.endswith(':' + port):
        return live
    records = command('getent', 'ahosts', host, timeout=3).stdout.splitlines()
    endpoints = []
    for row in records:
        fields = row.split()
        if len(fields) >= 2 and fields[1] == 'DGRAM':
            address = ipaddress.ip_address(fields[0])
            endpoints.append(f'[{address}]:{port}' if address.version == 6 else f'{address}:{port}')
    if not endpoints:
        raise ValueError('WireGuard hub route is unavailable.')
    return live if live in endpoints else endpoints[0]


def hub_addresses():
    devices = json.loads(command('ip', '-j', '-4', 'addr', 'show', 'dev', WG).stdout)
    return {entry['local'] + '/32' for device in devices for entry in device['addr_info']
            if entry['family'] == 'inet' and entry['prefixlen'] == 32}


def change_hub_address(rollback, operation, address):
    undo = 'del' if operation == 'add' else 'add'
    try:
        command('ip', '-4', 'addr', operation, address, 'dev', WG)
    except subprocess.TimeoutExpired:
        if (address in hub_addresses()) == (operation == 'add'):
            command('ip', '-4', 'addr', undo, address, 'dev', WG)
        raise
    rollback.callback(command, 'ip', '-4', 'addr', undo, address, 'dev', WG)


def save_hub_files(rollback, original, updated, registration):
    if updated != original:
        write(WG_CONFIG, updated)
        rollback.callback(write, WG_CONFIG, original)
    if registration is not None:
        old = CONFIG.read_text()
        write(CONFIG, json.dumps(registration))
        rollback.callback(write, CONFIG, old)


def reconcile_hub_gateway(current, hub, *, offline=False, ready=False, registration=None):
    public = interface_to('1.1.1.1')
    mtu = int(Path('/sys/class/net', WG, 'mtu').read_text())
    settings = {'hub': hub, 'version': RELAY_RULES_VERSION, 'public': public, 'mtu': mtu}
    present = exists()
    previous = current.get('hub') or {}
    # Peer/key updates alone do not change NAT. Preserve live counters and rules.
    rules_changed = (not present or any(current.get(k) != settings[k] for k in ('version', 'public', 'mtu'))
                     or any(previous.get(k) != hub[k] for k in ('address', 'tcp_port', 'udp_port')))
    change_peer = add_address = remove_address = save_peer = False
    if not offline:
        original = WG_CONFIG.read_text()
        updated, old = hub_config_update(original, hub)
        save_peer = updated != original
        live_endpoint = hub_peer_endpoint(hub)
        endpoint = hub_endpoint(hub, old['Endpoint'], live_endpoint, ready)
        change_peer = live_endpoint != endpoint
        addresses = hub_addresses()
        address = hub['address'] + '/32'
        old_address = ipaddress.IPv4Interface(old['Address'])
        if (old_address.network.prefixlen != 32 or old_address.ip not in HUB_NET
                or not 2 <= old_address.ip.packed[-1] <= 254):
            raise ValueError('Invalid WireGuard hub settings.')
        add_address = address not in addresses
        remove_address = old['Address'] != address and old['Address'] in addresses
    if not (rules_changed or save_peer or change_peer or add_address or remove_address
            or current != settings or registration is not None):
        return
    if public == WG or interface_to(HUB) != WG:
        raise ValueError('WireGuard hub route is unavailable.')
    delete = 'delete table ip ' + TABLE + '\n'
    if rules_changed:
        if command('ss', '-H', '-ltn', 'sport = :80').stdout.strip():
            raise ValueError('TCP port 80 is already in use on the gateway.')
        backup = command('nft', '-n', 'list', 'table', 'ip', TABLE).stdout if present else ''
        batch = (delete if present else '') + hub_rules(public, hub, mtu)
        command('nft', '-c', '-f', '-', text=batch)

    with ExitStack() as rollback:
        if add_address:
            change_hub_address(rollback, 'add', address)
        if change_peer:
            live = command('wg', 'showconf', WG).stdout
            if not live.startswith('[Interface]') or live.count('[Peer]') > 1:
                raise ValueError('Invalid WireGuard hub settings.')
            # Keep the running interface and use only the managed peer section.
            # Never put private key material in command arguments or new files.
            numeric, _ = hub_config_update(original, {**hub, 'endpoint': endpoint})
            candidate = live.partition('[Peer]')[0] + '[Peer]' + numeric.partition('[Peer]')[2]
            sync = ('wg', 'syncconf', WG, '/dev/stdin')
            rollback.callback(command, *sync, text=live)
            command(*sync, text=candidate)
            if hub_peer_endpoint(hub) != endpoint:
                raise RuntimeError('WireGuard hub route is unavailable.')
        if change_peer or add_address or remove_address:
            # A handshake timestamp can still refer to the previous endpoint.
            command('ping', '-n', '-4', '-I', hub['address'], '-c', '1', '-w', '3', HUB, timeout=4)
        if rules_changed:
            try:
                command('nft', '-f', '-', text=batch)
            except subprocess.TimeoutExpired:
                # The kernel may have accepted the atomic batch before the timeout.
                if exists():
                    command('nft', '-f', '-', text=delete + backup)
                raise
            rollback.callback(command, 'nft', '-f', '-', text=delete + backup)
        if remove_address:
            change_hub_address(rollback, 'del', old['Address'])
        if not offline:
            save_hub_files(rollback, original, updated, registration)
        if current != settings:
            write(ROUTE, json.dumps(settings))
        rollback.pop_all()


def sync_hub_gateway(config):
    public_key = command('wg', 'show', WG, 'public-key').stdout.strip()
    report = {'wireguard_key': public_key}
    current = read_json(ROUTE)
    if current.get('hub'):
        report['forwarding_ready'] = (exists() and has_recent_handshake(current['hub']['public_key']))
    offline = False
    try:
        response = fetch(config, report)
    except GatewayKeyRejected:
        clear_route()
        return
    except OSError as error:
        # After reboot nftables may be empty while the panel is temporarily
        # offline. Only reuse the last verified hub over its established peer.
        if (isinstance(error, HTTPError) and error.code < 500
                or isinstance(getattr(error, 'reason', error), ssl.SSLError)
                or not current.get('hub') or exists()):
            raise
        cached = hub_parameters(current['hub'])
        if wireguard_peer(HUB) != cached['public_key'] or not has_recent_handshake(cached['public_key']):
            raise
        print('Panel unavailable. Recovering forwarding for the known WireGuard hub.', file=sys.stderr)
        response = {'hub': cached}
        offline = True
    if not response.get('hub'):
        # A partial response must not be interpreted as a removal order.
        desired = checked_route(response.get('desired'))
        if desired['target'] != '':
            raise ValueError('The gateway received an invalid response from the panel.')
        clear_route()
        fetch(config, {**report, 'applied': desired['id']})
        return
    hub = hub_parameters(gateway_hub(config, response['hub']))
    reconcile_hub_gateway(current, hub, offline=offline, ready=report.get('forwarding_ready'))
    launch_speed(response.get('speed_job'))


def synchronize():
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / 'sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = read_json(CONFIG)
        if config.get('hub'):
            sync_hub_gateway(config)
            return
        current = read_json(ROUTE)
        present = exists()
        same = bool(current) and bool(current['target']) == present
        report = read_json(STATE / 'status.json')
        if same:
            report['applied'] = current['id']
        else:
            report.pop('applied', None)
        try:
            desired = fetch(config, report).get('desired')
        except GatewayKeyRejected:
            clear_route()
            raise
        except HTTPError as error:
            print(f'Panel sync returned HTTP {error.code}; will retry.', file=sys.stderr)
            desired = None
        except (OSError, ValueError) as error:
            print(f'Panel sync failed ({type(error).__name__}); will retry.', file=sys.stderr)
            desired = None
        if desired:
            route = checked_route(desired)
        elif current and not same:
            route = checked_route(current)
        else:
            return
        if route == current and same:
            result = {'applied': current['id']}
            if route['target']:
                try:
                    error = verify_route(route)
                    if error == 'peer' and route.get('public_key'):
                        add_peer(route['address'], route['public_key'])
                        error = verify_route(route)
                except (OSError, ValueError, subprocess.SubprocessError):
                    error = 'route'
                if error:
                    result.update(attempt=route['id'], error=error)
        else:
            result = activate(route)
            if 'error' in result and current and not same and current != route:
                restored = activate(checked_route(current))
                if 'applied' in restored:
                    result['applied'] = restored['applied']
        write(STATE / 'status.json', json.dumps(result))
        report_fields = ('applied', 'attempt', 'error')
        if desired and any(result.get(key) != report.get(key) for key in report_fields):
            try:
                fetch(config, result)
            except (OSError, ValueError) as error:
                print(f'Tunnel result delivery failed ({type(error).__name__}); queued for next sync.', file=sys.stderr)


def exit_hostname():
    local = read_json(NODE_CONFIG)['host'] if NODE_CONFIG.is_file() else PANEL_DOMAIN.read_text().strip()
    return hostname(local)


def certbot_installation(domain, credentials=None):
    ingress = gateway_domain(domain)
    exit_domain = exit_hostname()
    domains = list(dict.fromkeys((exit_domain, ingress)))
    name = 'userrtm-tunnel'
    dns_options = ['--manual', '--preferred-challenges', 'dns']
    if credentials:
        path = Path(credentials).expanduser().resolve(strict=True)
        if not path.is_file() or path.stat().st_uid != 0 or path.stat().st_mode & 0o077:
            raise ValueError('Use a root-owned Cloudflare credentials file with mode 0600.')
        name += '-cloudflare'
        dns_options = ['--dns-cloudflare', '--dns-cloudflare-credentials', str(path),
                       '--dns-cloudflare-propagation-seconds', '30', '--non-interactive']
        panel_hook = Path('/etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services')
        if not panel_hook.is_file():
            dns_options.extend(('--deploy-hook', '/usr/local/sbin/userrtm-tunnel reload-renewed-certificate'))
    helper = '/usr/local/sbin/ocserv-node-connectivity' if NODE_CONFIG.is_file() else '/usr/local/sbin/ocserv-panel-helper'
    email = subprocess.check_output((helper, '--acme-email'), text=True).strip()
    lineage = Path('/etc/letsencrypt/live') / name
    cert, key = lineage / 'fullchain.pem', lineage / 'privkey.pem'
    previous = cert.read_bytes() if cert.is_file() else None
    args = ['certbot', 'certonly', '--cert-name', name, '--keep-until-expiring', '--agree-tos', '--email', email, *dns_options]
    for host in domains:
        args.extend(('-d', host))
    print(f'TLS sertifikası: {", ".join(domains)}', flush=True)
    if not credentials:
        print('Certbot isterse gösterdiği TXT kayıtlarını DNS paneline ekle. Kayıtlar DNS’te görününce Enter’a bas.', flush=True)
    subprocess.run(args, check=True)
    attach_certificate(ingress, cert, key, restart=previous is not None and cert.read_bytes() != previous)
    print(f'VPN sertifikası uygulandı: {", ".join(domains)}')


def reload_vpn():
    command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')
    command('systemctl', 'is-active', '--quiet', 'ocserv.service')


def verify_loaded_certificate(text, domain, cert):
    config = re.split(r'(?m)^\s*\[', text, maxsplit=1)[0]
    port = re.search(r'(?m)^\s*tcp-port\s*=\s*(\d+)', config)
    host = re.search(r'(?m)^\s*listen-host\s*=\s*([^#\s]+)', config)
    address = host[1].strip('"') if host else '127.0.0.1'
    if address in ('0.0.0.0', '::', '*'):
        address = '::1' if address == '::' else '127.0.0.1'
    leaf = Path(cert).read_text().partition('-----END CERTIFICATE-----')
    expected = ssl.PEM_cert_to_DER_cert(leaf[0] + leaf[1])
    context = ssl.create_default_context(cafile=str(cert))
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((address, int(port[1]) if port else 443), timeout=1) as conn:
                with context.wrap_socket(conn, server_hostname=domain) as tls:
                    if tls.getpeercert(binary_form=True) == expected:
                        return
        except OSError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f'Certificate reload did not take effect for {domain}. Check the active ocserv configuration.')


def reload_renewed_certificate():
    lineage = os.environ.get('RENEWED_LINEAGE', '')
    if lineage != '/etc/letsencrypt/live/userrtm-tunnel-cloudflare':
        return
    lock_path = NODE_CONFIG.with_suffix('.lock') if NODE_CONFIG.is_file() else PANEL_LOCK
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config = OCSERV.read_text()
        cert = f'{lineage}/fullchain.pem'
        if f'server-cert = {cert}' not in config.splitlines():
            return
        if command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode:
            return
        command('ocserv', '-t', '-c', str(OCSERV))
        reload_vpn()
        verify_loaded_certificate(config, exit_hostname(), cert)


def enforce_mtu(text):
    """Normalize MTU in global and virtual-host sections, preserving other settings."""
    parts = re.split(r"(?m)(^[ \t]*\[[^\n]+\][^\n]*\n)", text)
    for index in range(0, len(parts), 2):
        part = parts[index]
        pattern = r"(?m)^[ \t]*#?[ \t]*mtu[ \t]*=[^\n]*(?:\n|$)"
        matches = list(re.finditer(pattern, part))
        if matches:
            first = matches[0]
            part = part[:first.start()] + "mtu = 1320\n" + re.sub(pattern, "", part[first.end():])
        elif index == 0:
            part = part.rstrip("\n") + "\nmtu = 1320\n"
        parts[index] = part
    return "".join(parts)


def attach_certificate(domain, fullchain, private_key, *, restart=False):
    domain = hostname(domain)
    cert, key = str(Path(fullchain).absolute()), str(Path(private_key).absolute())
    if any(not re.fullmatch(r'/[A-Za-z0-9_./-]+', name) for name in (cert, key)):
        raise ValueError('Use certificate paths without spaces or special characters.')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key, password=lambda: '')
    node = NODE_CONFIG.is_file()
    original_domain = exit_hostname()
    for name in {domain, original_domain}:
        command('openssl', 'verify', '-purpose', 'sslserver', '-verify_hostname', name, '-untrusted', cert, cert)
    lock_path = NODE_CONFIG.with_suffix('.lock') if node else PANEL_LOCK
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = OCSERV.read_text()
        original_mode = OCSERV.stat().st_mode & 0o777
        split = re.search(r'(?m)^\s*\[', original)
        end = split.start() if split else len(original)
        config = original[:end]
        for name, path in (('server-cert', cert), ('server-key', key)):
            config, count = re.subn(rf'(?m)^[ \t]*{name}[ \t]*=[^\n]*', f'{name} = {path}', config)
            if count != 1:
                raise ValueError('This VPN configuration needs a single global certificate and key.')
        updated = config + original[end:]
        if updated == original and not restart:
            return
        with tempfile.NamedTemporaryFile(dir=OCSERV.parent, mode='w') as staged:
            staged.write(updated)
            staged.flush()
            command('ocserv', '-t', '-c', staged.name)
        # The historical 'restart' argument requests a refresh even when the
        # certificate path has not changed. Never terminate active VPN sessions.
        active = command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode == 0
        if active:
            # Older sec-mod processes retain the key when its path changes on
            # HUP. A successful ocserv -t alone cannot detect this mismatch.
            previous = re.search(r'(?m)^[ \t]*server-key[ \t]*=[ \t]*"?([^"#;\s]+)', original[:end])
            if not previous or previous[1] != key:
                try:
                    if not previous:
                        raise ValueError('Missing active key path.')
                    context.load_cert_chain(cert, previous[1], password=lambda: '')
                except (OSError, ValueError) as error:
                    raise RuntimeError('Cannot safely switch the active ocserv private key using SIGHUP. '
                                       'Use a certificate for the existing key or stop ocserv during maintenance, '
                                       'repeat the certificate command and start ocserv. Configuration unchanged.') from error
        write(OCSERV, updated, original_mode)
        if not active:
            return
        try:
            reload_vpn()
            verify_loaded_certificate(updated, domain, cert)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            write(OCSERV, original, original_mode)
            reload_vpn()
            raise


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='operation', required=True)
    for name in ('sync', 'reload-renewed-certificate'):
        sub.add_parser(name)
    gateway = sub.add_parser('setup-gateway')
    gateway.add_argument('origin', nargs='?')
    target = gateway.add_mutually_exclusive_group()
    target.add_argument('--panel-ip', type=panel_ipv4, metavar='IPV4')
    target.add_argument('--panel-dns', action='store_const', const='', dest='panel_ip')
    exit_role = sub.add_parser('setup-exit')
    target = exit_role.add_mutually_exclusive_group()
    target.add_argument('endpoint', nargs='?')
    target.add_argument('--peer-host', type=hostname)
    issue = sub.add_parser('issue-certificate')
    issue.add_argument('domain')
    issue.add_argument('--cloudflare-credentials')
    peer = sub.add_parser('add-peer')
    peer.add_argument('address')
    peer.add_argument('key')
    certificate = sub.add_parser('certificate')
    certificate.add_argument('domain')
    certificate.add_argument('fullchain')
    certificate.add_argument('private_key')
    sub.add_parser('speed').add_argument('job_id')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Run as root.')
    if args.operation == 'add-peer':
        add_peer(args.address, args.key)
    elif args.operation == 'certificate':
        attach_certificate(args.domain, args.fullchain, args.private_key)
    elif args.operation == 'issue-certificate':
        certbot_installation(args.domain, args.cloudflare_credentials)
    elif args.operation == 'setup-exit':
        setup_exit(args.endpoint, args.peer_host)
    elif args.operation == 'setup-gateway':
        setup_gateway(args.origin, args.panel_ip)
    elif args.operation == 'speed':
        gateway_speed(args.job_id)
    else:
        {'sync': synchronize,
         'reload-renewed-certificate': reload_renewed_certificate}[args.operation]()


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, EOFError, http.client.HTTPException, subprocess.SubprocessError) as error:
        raise SystemExit(f'VPN tunnel: {error}') from None
