#!/usr/bin/python3 -I
"""Manage a WireGuard ingress and forward the AnyConnect transport to one VPN exit."""
import argparse
import fcntl
import getpass
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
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
HUB_NET = ipaddress.IPv4Network('10.78.0.0/24')
TABLE = 'userrtm_relay'
INTERFACE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,14}')
WG_KEY = re.compile(r'[A-Za-z0-9+/]{43}=')
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
IDENTIFIER = re.compile(r'[a-f0-9]{24}')


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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
    if parsed.scheme != 'https' or parsed.path not in ('', '/') or parsed.query or parsed.fragment or parsed.username:
        raise ValueError('Enter the panel HTTPS origin, for example https://panel.example.com:8443.')
    return f'https://{host}' + (f':{parsed.port}' if parsed.port else '')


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


def setup_gateway(origin=None):
    if CONFIG.is_file() != WG_CONFIG.is_file():
        raise ValueError('An incomplete or existing WireGuard gateway configuration was found.')
    installed = CONFIG.is_file()
    private = gateway_private_key()
    public = command('wg', 'pubkey', text=private + '\n').stdout.strip()
    report = {'wireguard_key': public}
    if installed:
        config = read_json(CONFIG)
        try:
            response = fetch(config, report)
            if config.get('hub') and response.get('hub'):
                updated = gateway_wireguard(private, response['hub'])
                if updated != WG_CONFIG.read_text():
                    command('systemctl', 'stop', f'wg-quick@{WG}.service')
                    write(WG_CONFIG, updated)
            return
        except HTTPError as error:
            if error.code != 401:
                return
        except OSError:
            return
        print('The panel removed this gateway registration. Enter the new registration details.')
    origin = panel_url(origin or input('Panel HTTPS address: ').strip())
    token = getpass.getpass('Gateway enrollment key: ').strip()
    if not TOKEN.fullmatch(token):
        raise ValueError('Invalid gateway enrollment key.')
    config = {'panel': origin, 'key': token}
    details = fetch(config, report).get('hub')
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


def setup_exit(endpoint=None):
    if CONFIG.exists():
        raise ValueError('This VPS is configured as a gateway.')
    if endpoint is not None:
        endpoint = gateway_domain(endpoint)
    if WG_CONFIG.exists():
        return
    endpoint = endpoint or hostname(input('Public gateway hostname or IPv4: ').strip())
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


def gateway_checks():
    checks = {}
    def probe(key, fn):
        try:
            checks[key] = fn()
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    probe('forwarding', lambda: Path('/proc/sys/net/ipv4/ip_forward').read_text().strip() == '1')
    probe('wg_mtu', lambda: int(Path('/sys/class/net/' + WG + '/mtu').read_text()))
    probe('wg_handshake', lambda: any(0 <= time.time() - int(row.split()[-1]) <= 180 for row in command('wg', 'show', WG, 'latest-handshakes').stdout.splitlines() if row.split()))
    probe('relay_rules', exists)
    probe('public_route', lambda: interface_to('1.1.1.1') != WG)
    return checks


def fetch(config, report):
    request = Request(config['panel'] + '/api/tunnel/sync', json.dumps({**report, 'peer_config': True, 'checks': gateway_checks()}).encode(), {
        'Authorization': f"Bearer {config['key']}", 'Content-Type': 'application/json',
    })
    with build_opener(ProxyHandler({}), NoRedirects()).open(request, timeout=6) as response:
        data = response.read(2049)
    if len(data) > 2048:
        raise ValueError('Gateway synchronization response is too large.')
    return json.loads(data)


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
            return 0 < time.time() - int(timestamp) < 180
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


def hub_rules(public, hub):
    address = hub['address']
    flows = [('tcp', 443, hub['tcp_port']), ('udp', 443, hub['udp_port']), ('tcp', 80, HUB_ACME_PORT)]
    incoming = '\n        '.join(
        f'iifname "{public}" fib daddr type local {protocol} dport {port} dnat to {HUB}:{destination}'
        for protocol, port, destination in flows)
    forwarded = [
        f'iifname "{public}" oifname "{WG}" ip daddr {HUB} ct status dnat {protocol} dport {destination}'
        for protocol, _, destination in flows]
    translated = '\n        '.join(f'{match} accept' for match in forwarded)
    snat = '\n        '.join(f'{match} snat to {address}' for match in forwarded)
    return f"""table ip {TABLE} {{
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
        {translated}
        iifname "{public}" oifname "{WG}" drop
        iifname "{WG}" oifname "{public}" ct state established,related accept
        iifname "{WG}" oifname "{public}" drop
    }}
}}
"""


def sync_hub_gateway(config):
    public_key = command('wg', 'show', WG, 'public-key').stdout.strip()
    report = {'wireguard_key': public_key}
    current = read_json(ROUTE)
    if current.get('hub'):
        report['forwarding_ready'] = (exists() and has_recent_handshake(current['hub']['public_key']))
    try:
        response = fetch(config, report)
    except HTTPError as error:
        if error.code == 401:
            clear_route()
            return
        raise
    if not response.get('hub'):
        clear_route()
        desired = response.get('desired')
        if desired and desired['target'] == '':
            fetch(config, {**report, 'applied': desired['id']})
        return
    hub = hub_parameters(response['hub'])
    if current.get('hub') != hub or not exists():
        listeners = command('ss', '-H', '-ltn', 'sport = :80').stdout
        if listeners.strip():
            raise ValueError('TCP port 80 is already in use on the gateway.')
        public = interface_to('1.1.1.1')
        if public == WG or interface_to(HUB) != WG:
            raise ValueError('WireGuard hub route is unavailable.')
        batch = ('delete table ip ' + TABLE + '\n' if exists() else '') + hub_rules(public, hub)
        command('nft', '-f', '-', text=batch)
        write(ROUTE, json.dumps({'hub': hub}))


def synchronize():
    config = read_json(CONFIG)
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / 'sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
        except HTTPError as error:
            if error.code == 401:
                clear_route()
                raise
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


def reload_renewed_certificate():
    lineage = os.environ.get('RENEWED_LINEAGE', '')
    if lineage != '/etc/letsencrypt/live/userrtm-tunnel-cloudflare':
        return
    setting = f'server-cert = {lineage}/fullchain.pem'
    if setting in OCSERV.read_text().splitlines():
        command('systemctl', 'try-restart', 'ocserv.service', timeout=35)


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
        updated = enforce_mtu(config + original[end:])
        if updated == original and not restart:
            return
        with tempfile.NamedTemporaryFile(dir=OCSERV.parent, mode='w') as staged:
            staged.write(updated)
            staged.flush()
            command('ocserv', '-t', '-c', staged.name)
        write(OCSERV, updated, original_mode)
        try:
            command('systemctl', 'restart', 'ocserv.service', timeout=35)
            command('systemctl', 'is-active', '--quiet', 'ocserv.service')
        except (OSError, subprocess.SubprocessError):
            write(OCSERV, original, original_mode)
            command('systemctl', 'restart', 'ocserv.service', check=False, timeout=35)
            raise


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='operation', required=True)
    for name in ('sync', 'reload-renewed-certificate'):
        sub.add_parser(name)
    sub.add_parser('setup-gateway').add_argument('origin', nargs='?')
    sub.add_parser('setup-exit').add_argument('endpoint', nargs='?')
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
        setup_exit(args.endpoint)
    elif args.operation == 'setup-gateway':
        setup_gateway(args.origin)
    else:
        {'sync': synchronize,
         'reload-renewed-certificate': reload_renewed_certificate}[args.operation]()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit(f'VPN tunnel: {error}') from None
