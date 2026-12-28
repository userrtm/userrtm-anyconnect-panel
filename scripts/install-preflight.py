"""Read-only local checks used by the Ubuntu role installers before setup."""
import argparse
import ipaddress
import json
import re
import runpy
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


def check_dns(host, *, optional=False, ipv4=False):
    try:
        socket.getaddrinfo(host, None, socket.AF_INET if ipv4 else socket.AF_UNSPEC)
    except socket.gaierror as error:
        message = f'DNS could not resolve {host}. Check its address record before continuing.'
        if not optional:
            raise ValueError(message) from error
        print(f'Warning: {message}', file=sys.stderr)


def check_port(port, protocol, *, owner=None, optional=False):
    flag = '-t' if protocol == 'tcp' else '-u'
    status = subprocess.run(['ss', '-H', '-l', '-n', '-p', flag, f'sport = :{port}'],
                            check=True, capture_output=True, text=True)
    for line in status.stdout.splitlines():
        processes = re.findall(r'\("([^"]+)",pid=', line)
        if owner and processes and all(name == owner for name in processes):
            continue
        message = f'{port}/{protocol.upper()} already in use: {line.strip()}'
        if optional:
            print(f'Warning: {message}', file=sys.stderr)
        else:
            raise ValueError(message)


def check_vpn_ports(port, owner=None):
    for protocol in ('tcp', 'udp'):
        check_port(port, protocol, owner=owner)


def check_node(host, port):
    # A node can be provisioned before its public DNS and optional ACME certificate.
    check_dns(host, optional=True)
    check_vpn_ports(port)
    check_port(80, 'tcp', optional=True)


def check_node_acme(host):
    """Only request a certificate automatically for DNS answers bound to this VPS."""
    answers = {ipaddress.ip_address(row[4][0])
               for row in socket.getaddrinfo(host, 80, type=socket.SOCK_STREAM)}
    links = subprocess.run(['ip', '-j', 'address', 'show'], capture_output=True, text=True, check=True)
    addresses = {ipaddress.ip_address(entry['local']) for link in json.loads(links.stdout)
                 for entry in link.get('addr_info', []) if entry.get('local') and entry.get('scope') == 'global'}
    if (not answers or not answers <= addresses
            or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in answers)):
        raise ValueError(f'Check that all public DNS addresses for {host} point to this VPS.')
    check_port(80, 'tcp')


def check_gateway(args):
    agent = runpy.run_path(str(Path(__file__).with_name('tunnel-agent.py')))
    config, wg = agent['CONFIG'], agent['WG_CONFIG']
    if config.is_file() != wg.is_file():
        raise ValueError('Incomplete or conflicting WireGuard gateway configuration.')
    existing = json.loads(config.read_text()) if config.is_file() else {}
    origin = agent['panel_url'](args.origin or existing.get('panel', ''))
    direct = existing.get('panel_ip') if args.panel_ip is None else args.panel_ip
    if direct:
        agent['panel_ipv4'](direct)
    else:
        check_dns(urlsplit(origin).hostname)
    check_vpn_ports(443)
    if existing.get('hub') is not False:
        check_port(80, 'tcp', optional=not existing)


def main():
    parser = argparse.ArgumentParser()
    roles = parser.add_subparsers(dest='role', required=True)
    roles.add_parser('node-acme')
    panel = roles.add_parser('panel')
    panel.add_argument('domain')
    panel.add_argument('profile')
    panel.add_argument('--acme', action='store_true')
    gateway = roles.add_parser('gateway')
    gateway.add_argument('origin', nargs='?')
    route = gateway.add_mutually_exclusive_group()
    route.add_argument('--panel-ip')
    route.add_argument('--panel-dns', action='store_const', const='', dest='panel_ip')
    hub = roles.add_parser('hub')
    hub.add_argument('host', nargs='?')
    exit_role = roles.add_parser('exit')
    exit_role.add_argument('host')
    exit_role.add_argument('--certificate', action='store_true')
    args = parser.parse_args()
    if args.role == 'node-acme':
        check_node_acme(json.loads(Path('/etc/ocserv-node/node.json').read_bytes())['host'])
    elif args.role == 'panel':
        for host in dict.fromkeys((args.domain, args.profile)):
            check_dns(host)
        check_vpn_ports(443, owner='ocserv')
        check_port(8443, 'tcp')
        if args.acme:
            check_port(80, 'tcp')
    elif args.role == 'gateway':
        check_gateway(args)
    elif args.role == 'hub':
        config = Path('/etc/ocserv-panel/tunnel-hub.json')
        saved = json.loads(config.read_text()) if config.is_file() else {}
        host = args.host or saved.get('endpoint', '').rpartition(':')[0] or Path('/etc/ocserv-panel/vpn-domain').read_text().strip()
        check_dns(host, ipv4=True)
        wg = Path('/sys/class/net/userrtm-hub')
        if not wg.exists() or not Path('/etc/wireguard/userrtm-hub.conf').is_file():
            check_port(51821, 'udp')
    elif args.role == 'exit':
        agent = runpy.run_path(str(Path(__file__).with_name('tunnel-agent.py')))
        host = agent['gateway_domain' if args.certificate else 'hostname'](args.host)
        check_dns(host, ipv4=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f'Installation preflight: {error}')
