#!/usr/bin/python3 -I
"""Provision the main VPN exit and reconcile authenticated WireGuard ingress peers."""
import argparse
import fcntl
import hashlib
import ipaddress
import json
import re
import runpy
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HELPER = Path('/usr/local/sbin/ocserv-panel-helper')
WG_FILE = Path('/etc/wireguard/userrtm-hub.conf')
WG = 'userrtm-hub'
HUB = '10.78.0.1'
ACME_PORT = 18080
WIREGUARD_PORT = 51821
LE = Path('/etc/letsencrypt/live')
BEGIN = '# BEGIN UserrTM ingress vhosts'
END = '# END UserrTM ingress vhosts'
LOCK = Path('/run/userrtm-hub.lock')
RETRIES = Path('/run/userrtm-hub-acme.json')

# Older ocserv releases require authentication and a VPN subnet in each vhost.
# Carry over vhost settings that affect authentication, connectivity and user policy.
VHOST_SETTINGS = {
    'auth', 'enable-auth', 'acct', 'ca-cert', 'crl', 'cert-user-oid', 'cert-group-oid',
    'config-per-user', 'config-per-group', 'default-user-config', 'default-group-config',
    'select-group', 'default-select-group', 'auto-select-group', 'max-same-clients',
    'ipv4-network', 'ipv4-netmask', 'ipv6-network', 'ipv6-prefix', 'ipv6-subnet-prefix',
    'dns', 'ipv4-dns', 'ipv6-dns', 'split-dns', 'default-domain', 'tunnel-all-dns',
    'route', 'no-route', 'append-routes', 'restrict-user-to-routes', 'restrict-user-to-ports',
    'cisco-client-compat', 'cisco-svc-client-compat', 'dtls-legacy', 'match-tls-dtls-ciphers',
    'tls-priorities', 'mtu', 'predictable-ips', 'keepalive', 'dpd', 'mobile-dpd',
    'switch-to-tcp-timeout', 'idle-timeout', 'mobile-idle-timeout', 'session-timeout',
    'cookie-timeout', 'persistent-cookies', 'deny-roaming', 'rekey-time', 'rekey-method',
    'rx-data-per-sec', 'tx-data-per-sec',
}


def command(*args, check=True, data=None, timeout=15):
    return subprocess.run(args, input=data, capture_output=True, text=True, check=check, timeout=timeout)


def vpn_ports(helper):
    settings = helper['get_settings']()
    tcp = helper['validate_endpoint_port'](settings['port'])
    text = helper['CONFIG'].read_text()
    global_lines, _ = helper['global_config_lines'](text)
    udp_setting = re.search(r'(?m)^\s*udp-port\s*=\s*(\d+)', ''.join(global_lines))
    udp = helper['validate_endpoint_port'](udp_setting[1]) if udp_setting else tcp
    if ACME_PORT in (tcp, udp) or 80 in (tcp, udp):
        raise ValueError('The VPN ports must differ from the ACME ports.')
    return tcp, udp


def initialize(helper, endpoint):
    value = helper['validate_endpoint_host'](endpoint or helper['VPN_DOMAIN'].read_text().strip())
    if ':' in value:
        raise ValueError('Use a public IPv4 address or DNS name for the main VPN server.')
    tcp, udp = vpn_ports(helper)
    helper['acme_email']()
    if not WG_FILE.is_file():
        private = command('wg', 'genkey').stdout.strip()
        helper['write_config_file'](WG_FILE, f'[Interface]\nPrivateKey = {private}\nAddress = {HUB}/24\nListenPort = {WIREGUARD_PORT}\n'.encode(), 0o600)
    command('systemctl', 'enable', '--now', f'wg-quick@{WG}.service')
    public = command('wg', 'show', WG, 'public-key').stdout.strip()
    if not helper['WIREGUARD_PUBLIC_KEY'].fullmatch(public):
        raise ValueError('Could not read the public hub WireGuard key.')
    config = {'endpoint': f'{value}:{WIREGUARD_PORT}', 'public_key': public, 'tcp_port': tcp, 'udp_port': udp}
    helper['write_config_file'](helper['HUB_CONFIG'], json.dumps(config).encode(), 0o600)


def access_rules(tcp, udp):
    return f'''table ip userrtm_hub {{
    chain input {{
        type filter hook input priority -5; policy accept;
        iifname "{WG}" ip daddr {HUB} tcp dport {{ {tcp}, {ACME_PORT} }} accept
        iifname "{WG}" ip daddr {HUB} udp dport {udp} accept
        iifname "{WG}" drop
    }}
    chain forward {{
        type filter hook forward priority -5; policy accept;
        iifname "{WG}" drop
    }}
}}
'''


def peers(registry):
    return {entry['hub_key']: entry['hub_address'] for entry in registry['gateways'].values()
            if entry.get('hub_key') and not entry.get('removing')}


def reconcile_peers(expected):
    existing = {}
    for line in command('wg', 'show', WG, 'allowed-ips').stdout.splitlines():
        key, *addresses = line.split()
        existing[key] = addresses
    for key in existing.keys() - expected.keys():
        command('wg', 'set', WG, 'peer', key, 'remove')
    for key, address in expected.items():
        allowed = f'{address}/32'
        if existing.get(key) != [allowed]:
            command('wg', 'set', WG, 'peer', key, 'allowed-ips', allowed)


def lineage(domain):
    return LE / ('userrtm-ingress-' + hashlib.sha256(domain.encode()).hexdigest()[:20])


def valid_cert(domain):
    path = lineage(domain)
    cert = path / 'fullchain.pem'
    return cert.is_file() and (path / 'privkey.pem').is_file() and command(
        'openssl', 'verify', '-purpose', 'sslserver', '-verify_hostname', domain,
        '-untrusted', str(cert), str(cert), check=False).returncode == 0


def dns_matches(domain, expected):
    try:
        hosts = {record[4][0] for record in socket.getaddrinfo(domain, 80, type=socket.SOCK_STREAM)}
    except socket.gaierror:
        return False
    return hosts == {expected}


def cert_request(domain, email):
    command('certbot', 'certonly', '--standalone', '--preferred-challenges', 'http',
            '--http-01-address', HUB, '--http-01-port', str(ACME_PORT),
            '--cert-name', lineage(domain).name, '--keep-until-expiring', '--non-interactive',
            '--agree-tos', '--email', email, '-d', domain, timeout=120)


def vhost_config(original, domains):
    managed = re.compile(r'^' + re.escape(BEGIN) + r'\n.*?^' + re.escape(END) + r'\n?', re.M | re.S)
    stripped = managed.sub('', original).rstrip()
    if not domains:
        return stripped + '\n' if stripped != original.rstrip() else original
    own = set(re.findall(r'^\s*\[vhost:([^\]]+)\]', stripped, re.M | re.I))
    if own.intersection(domains):
        raise ValueError('An existing ocserv virtual host already uses this ingress domain.')
    global_config = re.split(r'(?m)^\s*\[', stripped, maxsplit=1)[0]
    settings = [line for line in global_config.splitlines()
                if line.partition('=')[0].strip() in VHOST_SETTINGS]
    sections = []
    for domain in sorted(domains):
        cert = lineage(domain)
        sections.append('\n'.join([
            f'[vhost:{domain}]', *settings,
            f'server-cert = {cert}/fullchain.pem', f'server-key = {cert}/privkey.pem',
        ]))
    return stripped + '\n\n' + BEGIN + '\n' + '\n\n'.join(sections) + '\n' + END + '\n'


def reconcile_vhosts(helper, domains):
    config = helper['CONFIG']
    with Path('/run/ocserv-panel-update.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = config.read_text()
        updated = helper['enforce_mtu'](vhost_config(helper['enforce_mtu'](original), domains))
        if updated == original:
            return
        with tempfile.NamedTemporaryFile(dir=config.parent, mode='w') as staged:
            staged.write(updated)
            staged.flush()
            helper['config_check'](Path(staged.name))
        owner = config.stat()
        write_config = helper['write_config_file']
        write_config(config, updated.encode(), owner.st_mode & 0o777, (owner.st_uid, owner.st_gid))
        try:
            command('systemctl', 'restart', 'ocserv.service', timeout=35)
            command('systemctl', 'is-active', '--quiet', 'ocserv.service')
        except (OSError, subprocess.SubprocessError):
            write_config(config, original.encode(), owner.st_mode & 0o777, (owner.st_uid, owner.st_gid))
            command('systemctl', 'restart', 'ocserv.service', check=False, timeout=35)
            raise


def update_results(helper, results):
    with helper['CUSTOMER_LOCK'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        registry = helper['load_tunnels']()
        changed = False
        for domain, (expected, error) in results.items():
            state = registry['gateways'].get(domain)
            if not state or state.get('removing') or state.get('desired') != expected:
                continue
            changed |= state.get('error') != error or (not error and state.get('applied') != expected)
            state['error'] = error
            if not error:
                state['applied'] = expected
        if changed:
            helper['save_tunnels'](registry)


def synchronize_hub(helper):
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        hub = helper['read_tunnel_hub']()
        if not hub:
            return
        tcp, udp = vpn_ports(helper)
        present = command('nft', 'list', 'table', 'ip', 'userrtm_hub', check=False).returncode == 0
        rules = ('delete table ip userrtm_hub\n' if present else '') + access_rules(tcp, udp)
        command('nft', '-f', '-', data=rules)
        with helper['CUSTOMER_LOCK'].open('a') as customers:
            fcntl.flock(customers, fcntl.LOCK_EX)
            registry = helper['load_tunnels']()
            reconcile_peers(peers(registry))
            if (tcp, udp) != (hub['tcp_port'], hub['udp_port']):
                hub.update(tcp_port=tcp, udp_port=udp)
                helper['write_config_file'](helper['HUB_CONFIG'], json.dumps(hub).encode(), 0o600)

        gateways = {domain: state for domain, state in registry['gateways'].items()
                    if state.get('hub_key') and not state.get('removing')}
        ready = {domain: state for domain, state in gateways.items()
                 if state['progress'].get('gateway_applied_at') and time.time() - state['last_seen'] < 65}
        retries = json.loads(RETRIES.read_text()) if RETRIES.is_file() else {}
        errors = {}
        for domain, state in ready.items():
            if not dns_matches(domain, state['public_ip']):
                errors[domain] = 'dns'
                continue
            if valid_cert(domain):
                continue
            errors[domain] = 'hub_cert'
            if time.time() < retries.get(domain, 0):
                continue
            try:
                email = helper['acme_email']()
                cert_request(domain, email)
                errors.pop(domain)
            except (OSError, ValueError, EOFError, subprocess.SubprocessError):
                print(f'ACME issuance failed for {domain}. Check public TCP port 80 and the Certbot log.', file=sys.stderr)
            retries[domain] = int(time.time()) + 900
            helper['write_config_file'](RETRIES, json.dumps(retries).encode(), 0o600)
            break

        current = helper['load_tunnels']()['gateways']
        valid = {domain for domain, state in gateways.items()
                 if domain in current and not current[domain].get('removing')
                 and current[domain].get('desired') == state['desired'] and valid_cert(domain)
                 and (domain in ready or state.get('applied'))}
        try:
            reconcile_vhosts(helper, valid)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f'Could not apply the ingress certificates to ocserv: {error}', file=sys.stderr)
            for domain in valid:
                errors.setdefault(domain, 'hub_install')
        results = {}
        for domain, state in ready.items():
            error = errors.get(domain)
            if domain in valid and not error:
                checks = helper['public_endpoint_checks'](domain, 443, ipv4_only=True)
                error = None if checks['endpoint_tls'] else 'public_tls'
            elif not error:
                continue
            results[domain] = state['desired'], error
        update_results(helper, results)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('init', 'sync'))
    parser.add_argument('endpoint', nargs='?')
    options = parser.parse_args()
    helper = runpy.run_path(str(HELPER))
    if options.action == 'init':
        initialize(helper, options.endpoint)
    else:
        synchronize_hub(helper)


if __name__ == '__main__':
    main()
