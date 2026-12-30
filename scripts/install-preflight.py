"""Read-only local checks used by the Ubuntu role installers before setup."""
import argparse
import ipaddress
import json
import os
import re
import runpy
import socket
import sqlite3
import ssl
import stat
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


PANEL_STAGES = ('packages', 'certificate', 'configuration', 'application',
                'units', 'admin', 'network', 'services')


def check_hostname(host):
    if len(host) > 253 or not all(
        re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
        for label in host.split('.')
    ):
        raise ValueError('Enter a valid DNS hostname.')


def check_panel_state(path, version):
    """Only trust a private, regular checkpoint outside the service account's home."""
    meta = path.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
            or stat.S_IMODE(meta.st_mode) != 0o600 or meta.st_nlink != 1 or meta.st_size > 1024):
        raise ValueError('Unsafe panel installation checkpoint. No files were changed.')
    stage, release, domain, profile = path.read_text().splitlines()
    if stage not in PANEL_STAGES or release != version:
        raise ValueError('Unknown installation stage or different release. Retry with the original installer.')
    check_hostname(domain)
    check_hostname(profile)
    return stage, domain, profile


def admin_status(path):
    """An interrupted bootstrap can have committed before the installer advanced."""
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('Unsafe panel database path.')
    if not path.exists():
        return 'missing'
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        rows = db.execute('SELECT username, password_hash FROM admins LIMIT 1').fetchone()
        if rows is None:
            return 'missing'
        if not all(rows):
            raise ValueError('Administrator record is incomplete. Check the panel database.')
        return 'saved'


def check_panel_tls(domain, profile, acme):
    lineage = Path('/etc/letsencrypt/live') / domain
    if not lineage.exists() and not lineage.is_symlink() and acme:
        return
    cert, key = lineage / 'fullchain.pem', lineage / 'privkey.pem'
    if not cert.is_file() or not key.is_file():
        raise ValueError(f'Incomplete certificate or key. Repair {lineage} before setup.')
    # Fail before touching packages or requesting a replacement for a broken pair.
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key, password='')
    if acme:
        result = subprocess.run(['openssl', 'x509', '-in', str(cert), '-noout', '-ext', 'subjectAltName'],
                                check=True, capture_output=True, text=True)
        names = set(re.findall(r'DNS:([^,\s]+)', result.stdout))
        if not names or not names <= {domain, profile}:
            raise ValueError('The existing certificate covers other names. Update its lineage manually.')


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


def check_panel_source(root):
    # The bootstrap already verified the revision. Reject writable or linked
    # inputs before installing helper programs and copying the application.
    def trusted(path, directory):
        st = path.lstat()
        valid_type = stat.S_ISDIR if directory else stat.S_ISREG
        if (st.st_uid != os.geteuid() or st.st_mode & 0o7022 or not valid_type(st.st_mode)
                or (not directory and st.st_nlink != 1)):
            raise ValueError(f'Unsafe installation source: {path.name}')

    trusted(root, True)
    for name in ('VERSION', 'app.py', 'update_panel.py', 'requirements.txt'):
        trusted(root / name, False)
    for name in ('scripts', 'helper', 'templates', 'static'):
        folder = root / name
        trusted(folder, True)
        for path in folder.rglob('*'):
            trusted(path, path.is_dir())
    if not re.fullmatch(r'[0-9]{1,4}(?:[.][0-9]{1,4}){2}', (root / 'VERSION').read_text().strip()):
        raise ValueError('Invalid installer VERSION.')


def require_idle_vpn():
    status = subprocess.run(['systemctl', 'is-active', '--quiet', 'ocserv.service'], timeout=5)
    if status.returncode == 3:  # inactive
        return
    status.check_returncode()
    sessions = subprocess.run(['occtl', '--json', 'show', 'users'], check=True, timeout=5,
                              capture_output=True)
    if json.loads(sessions.stdout) != []:
        raise ValueError('Active VPN sessions.')


def check_panel_ready(version):
    domain = Path('/etc/ocserv-panel/vpn-domain').read_text().strip()
    check_hostname(domain)
    check_panel_tls(domain, None, False)
    lineage = Path('/etc/letsencrypt/live') / domain
    for name in ('fullchain.pem', 'privkey.pem'):
        installed = Path('/etc/ocserv-panel/tls') / name
        info = installed.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1
                or info.st_mode & (0o7037 if name == 'privkey.pem' else 0o7022)
                or installed.read_bytes() != (lineage / name).read_bytes()):
            raise ValueError(f'Check the panel TLS copy and permissions: {name}')
    # Use the same leaf-pinned loopback HTTPS and read-only admin/DB probe
    # as an upgrade. Require the actual fresh-install bind and certificate.
    unit = Path('/etc/systemd/system/ocserv-panel.service').read_text()
    if ('--bind 0.0.0.0:8443 ' not in unit
            or '--certfile /etc/ocserv-panel/tls/fullchain.pem ' not in unit):
        raise ValueError('Unexpected HTTPS configuration.')
    updater = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'update_panel.py'))
    updater['wait_for_panel'](version, listener=8443)
    for service in ('ocserv-nat.service', 'ocserv.service', 'ocserv-panel.service',
                    'ocserv-panel-expire.timer'):
        subprocess.run(['systemctl', 'is-active', '--quiet', service], check=True, timeout=5)
    subprocess.run(['/usr/local/sbin/ocserv-nat', '--check'], check=True, timeout=30)
    pid = subprocess.run(['systemctl', 'show', '-p', 'MainPID', '--value', 'ocserv.service'],
                         check=True, capture_output=True, text=True, timeout=5).stdout.strip()
    if not pid.isdecimal() or int(pid) <= 1:
        raise ValueError('No ocserv process.')
    for flag in ('-t', '-u'):
        sockets = subprocess.run(['ss', '-H', '-l', '-n', '-p', flag, 'sport = :443'],
                                 check=True, capture_output=True, text=True, timeout=5)
        rows = sockets.stdout.splitlines()
        if not rows or any(pid not in re.findall(r'pid=([0-9]+),', row) for row in rows):
            raise ValueError('Missing or foreign VPN listener on port 443.')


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
    state = roles.add_parser('panel-state')
    state.add_argument('path', type=Path)
    state.add_argument('version')
    roles.add_parser('panel-admin')
    roles.add_parser('panel-source')
    roles.add_parser('panel-idle')
    roles.add_parser('panel-ready').add_argument('version')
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
    if args.role == 'panel-state':
        print(*check_panel_state(args.path, args.version))
    elif args.role == 'panel-source':
        check_panel_source(Path(__file__).resolve().parents[1])
    elif args.role == 'panel-idle':
        require_idle_vpn()
    elif args.role == 'panel-ready':
        check_panel_ready(args.version)
    elif args.role == 'panel-admin':
        print(admin_status(Path('/var/lib/ocserv-panel/panel.db')))
    elif args.role == 'node-acme':
        check_node_acme(json.loads(Path('/etc/ocserv-node/node.json').read_bytes())['host'])
    elif args.role == 'panel':
        for host in dict.fromkeys((args.domain, args.profile)):
            check_hostname(host)
            check_dns(host)
        check_panel_tls(args.domain, args.profile, args.acme)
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
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as error:
        sys.exit(f'Installation preflight: {error}')
