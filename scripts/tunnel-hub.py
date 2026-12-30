#!/usr/bin/python3 -I
"""Provision the main VPN exit and reconcile authenticated WireGuard ingress peers."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from contextlib import ExitStack
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import runpy
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from time import monotonic

PANEL_ROOT = Path('/opt/ocserv-panel')
PANEL_PROC = Path('/proc')
PANEL_UNIT = Path('/etc/systemd/system/ocserv-panel.service')
PANEL_UPDATE_STATUS = Path('/etc/ocserv-panel/update-status.json')
HELPER = Path('/usr/local/sbin/ocserv-panel-helper')
WG_FILE = Path('/etc/wireguard/userrtm-hub.conf')
WG = 'userrtm-hub'
HUB = '10.78.0.1'
ACME_PORT = 18080
WIREGUARD_PORT = 51821
SPEED_PORT = 5202
FIREWALL_LOCK = Path('/run/userrtm-hub-firewall.lock')
LE = Path('/etc/letsencrypt/live')
BEGIN = '# BEGIN UserrTM ingress vhosts'
END = '# END UserrTM ingress vhosts'
NETWORK_DEFAULTS = '# UserrTM ingress network defaults '
# Never copy authentication, certificate, listener or security policy from an old vhost.
NETWORK_OVERRIDES = {'mtu', 'dns', 'ipv4-dns', 'ipv6-dns', 'nbns', 'split-dns', 'default-domain', 'route', 'no-route'}
RETIRED_BEGIN = '# BEGIN UserrTM retired ingress vhosts'
RETIRED_END = '# END UserrTM retired ingress vhosts'
LOCK = Path('/run/userrtm-hub.lock')
RETRIES = Path('/run/userrtm-hub-acme.json')
PROBE_INTERVAL = 45  # seconds between automatic checks of unchanged, published entries
TIMER_INTERVAL = 15  # match OnUnitInactiveSec while a oneshot is still busy
RECOVERY_OPTIONS = {
    'keepalive', 'dpd', 'mobile-dpd', 'switch-to-tcp-timeout', 'idle-timeout',
    'mobile-idle-timeout', 'session-timeout', 'cookie-timeout', 'persistent-cookies', 'deny-roaming',
}

# Older ocserv releases require authentication and a VPN subnet in each vhost.
# On 1.6.1 an explicit auth requires its complete enable-auth and acct policy.
# Multi-value options also replace the whole inherited list, including group labels.
VHOST_SETTINGS = {
    'auth', 'enable-auth', 'acct', 'ca-cert', 'crl', 'cert-user-oid', 'cert-group-oid',
    'config-per-user', 'config-per-group', 'default-user-config', 'default-group-config',
    'select-group', 'default-select-group', 'auto-select-group', 'max-same-clients',
    'ipv4-network', 'ipv4-netmask', 'ipv6-network', 'ipv6-prefix', 'ipv6-subnet-prefix',
    'tunnel-all-dns', 'append-routes', 'restrict-user-to-routes', 'restrict-user-to-ports',
    'cisco-client-compat', 'cisco-svc-client-compat', 'dtls-legacy', 'match-tls-dtls-ciphers',
    'tls-priorities', 'predictable-ips', 'rekey-time', 'rekey-method',
    'rx-data-per-sec', 'tx-data-per-sec',
} | RECOVERY_OPTIONS | NETWORK_OVERRIDES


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
    installed = helper['read_tunnel_hub']() or {}
    configured_host = installed.get('endpoint', '').rpartition(':')[0]
    value = helper['validate_endpoint_host'](endpoint or configured_host or helper['VPN_DOMAIN'].read_text().strip())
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


# Only replies to pings initiated by the hub on the private WireGuard device.
HEALTH_REPLY = (f'iifname "{WG}" ip saddr @registered_peers ip daddr {HUB} '
                'icmp type echo-reply ct state established accept comment "userrtm-health-reply-v1"')


def access_rules(tcp, udp):
    return f'''table ip userrtm_hub {{
    set registered_peers {{ type ipv4_addr; }}
    set speed_peer {{ type ipv4_addr; flags timeout; }}
    chain input {{
        type filter hook input priority -5; policy accept;
        iifname "{WG}" ip daddr {HUB} tcp dport {{ {tcp}, {ACME_PORT} }} accept
        iifname "{WG}" ip daddr {HUB} udp dport {udp} accept
        iifname "{WG}" ip saddr @registered_peers ip daddr {HUB} icmp type echo-request limit rate 10/second accept
        {HEALTH_REPLY}
        iifname "{WG}" ip saddr @registered_peers ip daddr {HUB} icmp type destination-unreachable icmp code 4 ct state related accept
        iifname "{WG}" ip saddr @registered_peers ip saddr @speed_peer ip daddr {HUB} tcp dport {SPEED_PORT} accept
        iifname "{WG}" ip saddr @registered_peers ip saddr @speed_peer ip daddr {HUB} udp dport {SPEED_PORT} accept
        iifname "{WG}" drop comment "userrtm-hub-v2/{tcp}/{udp}"
        ip daddr {HUB} tcp dport {SPEED_PORT} drop
        ip daddr {HUB} udp dport {SPEED_PORT} drop
    }}
    chain forward {{
        type filter hook forward priority -5; policy accept;
        iifname "{WG}" drop
    }}
}}
'''


def reconcile_firewall(tcp, udp, addresses, network=None):
    with ExitStack() as local:
        # A concurrent speed lease must not be overwritten on rollback.
        network = network or local
        lock = network.enter_context(FIREWALL_LOCK.open('a'))
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = command('nft', '-n', 'list', 'table', 'ip', 'userrtm_hub', check=False)
        marker = f'comment "userrtm-hub-v2/{tcp}/{udp}"'
        replaced = bool(current.returncode or marker not in current.stdout)
        if replaced:
            rules = ('delete table ip userrtm_hub\n' if current.returncode == 0 else '') + access_rules(tcp, udp)
        else:
            rules = 'flush set ip userrtm_hub registered_peers\n'
            # Upgrade the input chain in place, retaining active speed-test leases.
            if 'comment "userrtm-health-reply-v1"' not in current.stdout:
                rules += f'insert rule ip userrtm_hub input {HEALTH_REPLY}\n'
        if addresses:
            entries = ', '.join(sorted({str(ipaddress.IPv4Address(address)) for address in addresses}))
            rules += f'add element ip userrtm_hub registered_peers {{ {entries} }}\n'
        command('nft', '-c', '-f', '-', data=rules)

        def restore(error_type, error, traceback):
            # Keep the new protection on a cold boot with no prior table.
            if error_type and (applied or isinstance(error, subprocess.TimeoutExpired)):
                command('nft', '-f', '-', data='delete table ip userrtm_hub\n' + current.stdout)

        applied = False
        if not current.returncode and current.stdout.strip():
            network.push(restore)
        command('nft', '-f', '-', data=rules)
        applied = True
        return replaced


def speed_lease(address, *, open_port):
    with FIREWALL_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if open_port:
            command('nft', '-f', '-', data=f'add element ip userrtm_hub speed_peer {{ {address} timeout 85s }}\n')
        else:
            command('nft', '-f', '-', check=False,
                    data=f'delete element ip userrtm_hub speed_peer {{ {address} }}\n')


def speed_job(helper, domain, job_id):
    def job(phase=None, error=None):
        with helper['CUSTOMER_LOCK'].open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            registry = helper['load_tunnels']()
            state = registry['gateways'].get(domain, {})
            saved = state.get('speed_test') or {}
            if saved.get('id') != job_id or state.get('removing'):
                return {}, None
            if phase and saved['phase'] in ('queued', 'running'):
                saved['phase'] = phase
                if error:
                    saved.update(error=error, finished_at=int(time.time()))
                helper['save_tunnels'](registry)
            return saved, state.get('hub_address')

    saved, address = job()
    if not address or saved['phase'] != 'queued' or saved['expires_at'] <= time.time():
        return
    address = str(ipaddress.IPv4Address(address))
    listener = None
    granted = False
    try:
        tcp, udp = vpn_ports(helper)
        if SPEED_PORT in (tcp, udp):
            raise ValueError('The VPN port conflicts with the private speed-test port.')
        registry = helper['load_tunnels']()
        reconcile_firewall(tcp, udp, peers(registry).values())
        route = command('ip', '-4', '-j', 'route', 'get', address)
        if json.loads(route.stdout)[0].get('dev') != WG:
            raise ValueError('The gateway address does not route over userrtm-hub.')
        listener = subprocess.Popen(
            ['iperf3', '-s', '-B', HUB, '-p', str(SPEED_PORT), '--server-bitrate-limit', '80M'],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, user='nobody', group='nogroup')
        time.sleep(0.25)
        if listener.poll() is not None:
            raise ValueError((listener.stderr.read() or 'Could not start iperf3.').strip()[:240])
        speed_lease(address, open_port=True)
        granted = True
        current, _ = job('running')
        while current.get('phase') == 'running' and time.time() < current['expires_at']:
            if listener.poll() is not None:
                raise ValueError('The private iperf3 listener stopped unexpectedly.')
            time.sleep(1)
            current, _ = job()
        if current.get('phase') == 'running':
            job('failed', 'The gateway did not finish the test before the deadline.')
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        message = error.stderr if isinstance(error, subprocess.CalledProcessError) else str(error)
        job('failed', (message or 'The private speed test could not start.').strip()[:240])
    finally:
        if listener is not None:
            if listener.poll() is None:
                listener.kill()
            listener.wait()
            listener.stderr.close()
        if granted:
            speed_lease(address, open_port=False)


def peers(registry):
    return {entry['hub_key']: entry['hub_address'] for entry in registry['gateways'].values()
            if entry.get('hub_key') and not entry.get('removing')}


def peer_routes():
    existing = {}
    for line in command('wg', 'show', WG, 'allowed-ips').stdout.splitlines():
        key, *addresses = line.split()
        existing[key] = () if addresses == ['(none)'] else tuple(sorted(addresses))
    return existing


def reconcile_peers(expected, network=None):
    existing = peer_routes()
    wanted = {key: (f'{address}/32',) for key, address in expected.items()}
    if existing == wanted:
        return False
    if len(set(wanted.values())) != len(wanted):
        raise ValueError('Duplicate WireGuard gateway address.')
    # Revocation is independent: never reinstate a deleted registration on rollback.
    for key in existing.keys() - wanted.keys():
        command('wg', 'set', WG, 'peer', key, 'remove')
    prior = {key: ips for key, ips in existing.items() if key in wanted}
    changed = [key for key, ips in wanted.items() if prior.get(key) != ips]

    def restore(error_type, error, traceback):
        if not error_type:
            return
        # A timeout may follow a successful write. Reassigning an IP can also
        # have removed it from another peer before its own update ran.
        for key in reversed(changed):
            args = ('allowed-ips', ','.join(prior[key])) if key in prior else ('remove',)
            try:
                command('wg', 'set', WG, 'peer', key, *args)
            except (OSError, subprocess.SubprocessError):
                pass  # Attempt all remaining repairs, then verify the complete set.
        if peer_routes() != prior:
            raise RuntimeError('Could not restore the registered WireGuard peers.')

    with ExitStack() as local:
        (network or local).push(restore)
        for key in changed:
            command('wg', 'set', WG, 'peer', key, 'allowed-ips', wanted[key][0])
        if peer_routes() != wanted:
            raise RuntimeError('WireGuard peer verification failed.')
    return True


def lineage(domain):
    return LE / ('userrtm-ingress-' + hashlib.sha256(domain.encode()).hexdigest()[:20])


def valid_cert(domain):
    path = lineage(domain)
    cert = path / 'fullchain.pem'
    return cert.is_file() and (path / 'privkey.pem').is_file() and command(
        'openssl', 'verify', '-purpose', 'sslserver', '-verify_hostname', domain,
        '-untrusted', str(cert), str(cert), check=False).returncode == 0


def certificate_files(domain):
    """Identify both targets of the renewal symlinks for just one sync pass."""
    directory = lineage(domain)
    try:
        files = [(directory / name).stat() for name in ('fullchain.pem', 'privkey.pem')]
        return tuple((f.st_dev, f.st_ino, f.st_ctime_ns, f.st_size) for f in files)
    except OSError:
        return None


def dns_matches(domain, expected, measurement=None):
    """Classify the same resolver response that gates provisioning and TLS."""
    if measurement is not None:
        measurement.pop('dns_reason', None)
    try:
        hosts = {record[4][0] for record in socket.getaddrinfo(domain, 80, type=socket.SOCK_STREAM)}
    except socket.gaierror as exc:
        if exc.errno == socket.EAI_NONAME:
            reason = 'not_found'
        elif exc.errno == socket.EAI_AGAIN:
            reason = 'temporary'
        elif exc.errno is not None and exc.errno == getattr(socket, 'EAI_NODATA', None):
            reason = 'empty'
        else:
            reason = 'resolver'
    except TimeoutError:
        reason = 'temporary'
    except OSError:
        reason = 'resolver'
    else:
        if hosts == {expected}:
            return True
        if not hosts:
            reason = 'empty'
        elif any(':' in host for host in hosts):
            reason = 'ipv6'
        elif len(hosts) > 1:
            reason = 'multiple'
        else:
            reason = 'ipv4_mismatch'
    # Never retain resolver text or addresses in health history.
    if measurement is not None:
        measurement['dns_reason'] = reason
    return False


def cert_request(domain, email):
    command('certbot', 'certonly', '--standalone', '--preferred-challenges', 'http',
            '--http-01-address', HUB, '--http-01-port', str(ACME_PORT),
            '--cert-name', lineage(domain).name, '--keep-until-expiring', '--non-interactive',
            '--agree-tos', '--email', email, '-d', domain, timeout=120)


def legacy_vhost_udp(binary=None):
    try:
        version = command(binary or 'ocserv', '--version', check=False, timeout=5)
        if version.returncode:
            if binary:
                raise RuntimeError('Could not read the active ocserv version.')
            return True
        match = re.search(r'(?im)^[ \t]*(?:OpenConnect VPN Server|ocserv)[ \t]+v?(\d+)\.(\d+)\.(\d+)',
                          version.stdout + '\n' + version.stderr)
    except (OSError, subprocess.SubprocessError) as error:
        if binary:
            raise RuntimeError('Could not read the active ocserv version.') from error
        return True
    if binary and not match:
        raise RuntimeError('Unknown active ocserv version.')
    # 1.4.1 fixes vhost DTLS (#612); 1.4.2 rejects global-only vhost directives.
    # Unknown versions use the conservative legacy compatibility path.
    return match is None or tuple(map(int, match.groups())) < (1, 4, 1)


def remove_vhost_udp_ports(text):
    """Drop only copies of the global UDP listener. Refuse ambiguous migrations."""
    output = []
    global_ports = set()
    scope = 'global'
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith('['):
            scope = 'vhost' if line.lstrip().lower().startswith('[vhost:') else 'other'
        if re.match(r'^[ \t]*udp-port[ \t]*=', line, re.I):
            value = re.fullmatch(r'("?)0*([0-9]{1,5})\1\s*(?:[#;].*)?', line.partition('=')[2].strip())
            port = int(value[2]) if value and int(value[2]) <= 65535 else None
            if scope == 'global':
                global_ports.add(port)
            elif scope == 'vhost':
                if port is None or global_ports != {port}:
                    raise ValueError('Cannot migrate a vhost udp-port that differs from the global listener.')
                continue
        output.append(line)
    return ''.join(output)


def managed_names(text):
    section = text.partition(BEGIN + '\n')[2].partition(END)[0]
    active, _, retired = section.partition(RETIRED_BEGIN)
    names = lambda block: set(re.findall(r'(?im)^\s*\[vhost:([^\]]+)\]', block))
    return names(active), names(retired)


def primary_certificate_lines(text):
    global_config = re.split(r'(?m)^\s*\[', text, maxsplit=1)[0]
    return [line for line in global_config.splitlines()
            if line.partition('=')[0].strip() in ('server-cert', 'server-key')]


def network_lines(lines):
    grouped = {}
    for line in lines:
        name, sep, _ = line.partition('=')
        if sep and name.strip() in NETWORK_OVERRIDES:
            grouped.setdefault(name.strip(), []).append(line)
    return grouped


def network_digest(lines):
    return hashlib.sha256('\n'.join(lines).encode()).hexdigest()[:20]


def ingress_network_settings(section, settings):
    """Distinguish a local edit from a copy of the previous global defaults."""
    defaults = network_lines(settings)
    current = {name: network_digest(lines) for name, lines in defaults.items()}
    blocks = re.split(r'(?im)^[ \t]*\[vhost:([^\]\n]+)\][^\n]*$', section)
    previous = {}
    for line in blocks[0].splitlines():
        if line.startswith(NETWORK_DEFAULTS):
            previous = dict(re.findall(r'([a-z0-9-]+):([a-f0-9]{20})', line))
    overrides = {}
    for domain, body in zip(blocks[1::2], blocks[2::2]):
        # A legacy block has no baseline. Keep explicit values differing from
        # today's defaults. Removing an override restores inheritance.
        local = network_lines(body.splitlines())
        overrides[domain] = {name: lines for name, lines in local.items()
                             if lines != defaults.get(name) and network_digest(lines) != previous.get(name)}
    marker = NETWORK_DEFAULTS + ' '.join(f'{name}:{current[name]}' for name in sorted(current))
    return marker.rstrip(), overrides


def vhost_settings(settings, overrides):
    if not overrides:
        return settings
    result = []
    remaining = overrides.copy()
    for line in settings:
        name = line.partition('=')[0].strip()
        if name in overrides:
            result.extend(remaining.pop(name, []))
        else:
            result.append(line)
    # A domain can also supply a setting that has no global counterpart.
    for lines in remaining.values():
        result.extend(lines)
    # Keep recovery directives immediately before server-cert, as panel-traffic does.
    result.sort(key=lambda line: line.partition('=')[0].strip() in RECOVERY_OPTIONS)
    return result


def vhost_config(original, domains, *, copy_legacy_udp=False, retired=frozenset()):
    managed = re.compile(r'^' + re.escape(BEGIN) + r'\n.*?^' + re.escape(END) + r'\n?', re.M | re.S)
    if not copy_legacy_udp:
        original = remove_vhost_udp_ports(original)
    stripped = managed.sub('', original).rstrip()
    if not domains and not retired:
        return stripped + '\n' if stripped != original.rstrip() else original
    own = set(re.findall(r'^\s*\[vhost:([^\]]+)\]', stripped, re.M | re.I))
    if own.intersection(domains | retired):
        raise ValueError('An existing ocserv virtual host already uses this ingress domain.')
    global_config = re.split(r'(?m)^\s*\[', stripped, maxsplit=1)[0]
    allowed_settings = VHOST_SETTINGS | {'udp-port'} if copy_legacy_udp else VHOST_SETTINGS
    settings = [line for line in global_config.splitlines()
                if line.partition('=')[0].strip() in allowed_settings]
    recovery_defaults = {'keepalive': 30, 'dpd': 90, 'mobile-dpd': 300, 'switch-to-tcp-timeout': 25}
    defined = {line.partition('=')[0].strip() for line in settings}
    settings.extend(f'{name} = {value}' for name, value in recovery_defaults.items() if name not in defined)
    settings.sort(key=lambda line: line.partition('=')[0].strip() in RECOVERY_OPTIONS)
    block = managed.search(original)
    marker, overrides = ingress_network_settings(block[0] if block else '', settings)

    def section(domain):
        cert = lineage(domain)
        return '\n'.join([
            f'[vhost:{domain}]', *vhost_settings(settings, overrides.get(domain)),
            f'server-cert = {cert}/fullchain.pem', f'server-key = {cert}/privkey.pem',
        ])

    sections = [section(domain) for domain in sorted(domains)]
    if retired:
        # Legacy ocserv retains the vhost name and private key across HUP.
        # Removing the block can terminate sec-mod. Switching its key path can
        # break TLS on every listener. Unpublish it from profiles now, retain
        # the matching pair for live clients, and prune only at normal startup.
        placeholders = [section(domain) for domain in sorted(retired)]
        sections.append(RETIRED_BEGIN + '\n' + '\n\n'.join(placeholders) + '\n' + RETIRED_END)
    return stripped + '\n\n' + BEGIN + '\n' + marker + '\n' + '\n\n'.join(sections) + '\n' + END + '\n'


def reloadable_vhost_change(original, updated):
    names = '|'.join(sorted(RECOVERY_OPTIONS | {'dns', 'mtu', 'no-route'}))
    pattern = rf'(?m)^[ \t]*(?:{names})[ \t]*=[^\n]*\n'
    return re.sub(pattern, '', original) == re.sub(pattern, '', updated)


def wait_for_ingress(host, port, domain, cert, *, timeout=8):
    """Pin the served SNI leaf to the staged certificate, including during local HUP checks."""
    leaf = cert.read_text().partition('-----END CERTIFICATE-----')
    expected = ssl.PEM_cert_to_DER_cert(leaf[0] + leaf[1])
    context = ssl.create_default_context(cafile=str(cert))
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    deadline = time.monotonic() + timeout
    last_error = 'TLS probe timed out'
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1) as conn:
                with context.wrap_socket(conn, server_hostname=domain) as tls:
                    if tls.getpeercert(binary_form=True) == expected:
                        return
                    last_error = 'unexpected TLS leaf'
        except OSError as exc:
            last_error = getattr(exc, 'verify_message', None) or getattr(exc, 'reason', None) or exc.strerror or type(exc).__name__
        time.sleep(0.25)
    raise RuntimeError(f'ocserv did not serve the expected certificate for {domain} after SIGHUP ({last_error}). '
                       'Check ocserv logs and virtual host reload support before retrying.')


def reload_vhosts():
    # Sending HUP to a process group also signals active workers. Target the main PID only.
    command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service', timeout=10)
    command('systemctl', 'is-active', '--quiet', 'ocserv.service')


def vhost_daemon(helper):
    # Standalone configs are validated with their own PATH. The system service
    # may bind a different executable over the distribution package (Jammy).
    if helper['CONFIG'] != Path('/etc/ocserv/ocserv.conf'):
        return None
    try:
        return helper['active_config_daemon']()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise RuntimeError('Cannot identify the active ocserv daemon. Ingress change deferred.') from error


def reconcile_vhosts(helper, domains):
    config = helper['CONFIG']
    with helper['CONFIG_LOCK'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode:
            raise RuntimeError('VPN service is stopped. Ingress change deferred.')
        original = config.read_text()
        active, retired = managed_names(original)
        installed = active | retired
        daemon = vhost_daemon(helper)
        compatible = legacy_vhost_udp(daemon[0]) if daemon else legacy_vhost_udp()
        check_args = {'binary': daemon[0]} if daemon else {}
        updated = vhost_config(original, domains, copy_legacy_udp=compatible, retired=installed - domains)
        if updated == original:
            return False
        with tempfile.NamedTemporaryFile(dir=config.parent, mode='w') as staged:
            staged.write(updated)
            staged.flush()
            helper['config_check'](Path(staged.name), **check_args)
        # A pre-upgrade file can fail validation on the new binary. Keep its
        # exact bytes in the backup, but never HUP a rejected udp-port back in.
        previous = original if compatible else remove_vhost_udp_ports(original)
        rollback_text = previous
        if domains - installed:
            rollback_text = vhost_config(original, active, copy_legacy_udp=compatible, retired=(installed | domains) - active)
        if rollback_text not in (original, updated):
            with tempfile.NamedTemporaryFile(dir=config.parent, mode='w') as staged:
                staged.write(rollback_text)
                staged.flush()
                helper['config_check'](Path(staged.name), **check_args)
        # Reclassifying already-loaded names changes comments and ordering
        # only. There is no runtime configuration change to signal in this case.
        normalized = vhost_config(original, active, copy_legacy_udp=compatible, retired=retired)
        # Neither metadata nor removal of a redundant global-only listener
        # changes runtime state. No HUP is needed for either migration.
        baseline = re.compile(r'(?m)^' + re.escape(NETWORK_DEFAULTS.rstrip()) + r'[^\n]*\n')
        signal_required = bool(domains - installed) or baseline.sub('', previous) != baseline.sub('', normalized)
        if daemon != vhost_daemon(helper):
            raise RuntimeError('Active ocserv changed during validation. Ingress change deferred.')
        owner = config.stat()
        write_config = helper['write_config_file']
        write_config(config.with_name(config.name + '.userrtm-previous'), original.encode(), 0o600)
        write_config(config, updated.encode(), owner.st_mode & 0o777, (owner.st_uid, owner.st_gid))
        try:
            if signal_required:
                reload_vhosts()
            if not reloadable_vhost_change(baseline.sub('', previous), baseline.sub('', updated)):
                port = vpn_ports(helper)[0]
                for domain in sorted(domains - active):
                    wait_for_ingress(HUB, port, domain, lineage(domain) / 'fullchain.pem')
                # A new SNI must never replace the primary VPN listener's TLS identity.
                primary = helper['get_settings']().get('domain')
                certs = [line.partition('=')[2].strip().strip('"') for line in primary_certificate_lines(original)
                         if line.partition('=')[0].strip() == 'server-cert']
                if primary and len(certs) == 1:
                    wait_for_ingress(HUB, port, primary, Path(certs[0]))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as failure:
            write_config(config, rollback_text.encode(), owner.st_mode & 0o777, (owner.st_uid, owner.st_gid))
            try:
                if signal_required:
                    reload_vhosts()
            except (OSError, subprocess.SubprocessError) as rollback:
                raise RuntimeError('Prior VPN configuration restored on disk. Check ocserv service and '
                                   'SIGHUP support before applying another domain change.') from rollback
            raise RuntimeError(f'Prior VPN configuration restored. {failure}') from failure
        return True


def gateway_banned(address):
    """Only a positive match in the active ban list can explain a failed handshake."""
    try:
        peer = ipaddress.IPv4Address(address)
        result = command('occtl', 'show', 'ip', 'bans', timeout=1, check=False)
        if result.returncode:
            return False
        for line in result.stdout.splitlines():
            fields = line.split()
            if fields and fields[0] in (str(peer), '::ffff:' + str(peer)):
                return True
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False


def public_probe_error(helper, state, *, measurement=None):
    domain = state['desired']['domain']
    try:
        # dns_matches established an exact match. A second resolver call here
        # could select a different endpoint during a DNS change.
        # A standalone --tunnel-hub upgrade can precede the panel update.
        options = {'verified_ipv4': state['public_ip']} if 'gateway_tls_check' in helper else {}
        if measurement is not None:
            options['measure'] = True
        checks = helper['public_endpoint_checks'](domain, 443, ipv4_only=True, **options)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 'public'
    if measurement is not None:
        # Only the public TCP/TLS exchange, including retries. In particular,
        # don't charge the gateway for the separate local timeout check.
        measurement.update(ms=checks.get('gateway_probe_ms'), attempts=checks.get('gateway_probe_attempts'),
                           expires=checks.get('gateway_cert_expires'))
    if checks.get('endpoint_dns') is False:
        return 'dns'
    if checks.get('endpoint_tcp') is False:
        return 'public_tcp'
    if checks.get('endpoint_tls'):
        return None
    error = checks.get('endpoint_error', 'public_tls')
    if error in ('public_timeout', 'public_handshake') and gateway_banned(state['hub_address']):
        return 'public_banned'
    return error


def local_tls_status(helper, domain, port, *, address=HUB, handshake_timeout=2):
    """Compare the local SNI listener to the installed leaf. Diagnostic only."""
    try:
        leaf = (lineage(domain) / 'fullchain.pem').read_text().partition('-----END CERTIFICATE-----')
        expected = ssl.PEM_cert_to_DER_cert(leaf[0] + leaf[1])
        context = ssl.create_default_context()
        if port is None:
            port = vpn_ports(helper)[0]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    connected = False
    try:
        with socket.create_connection((address, port), timeout=1.5) as conn:
            connected = True
            conn.settimeout(handshake_timeout)
            with context.wrap_socket(conn, server_hostname=domain) as tls:
                return 'ok' if tls.getpeercert(binary_form=True) == expected else 'cert'
    except ssl.SSLCertVerificationError:
        return 'cert'
    except TimeoutError:
        return 'tls_timeout' if connected else 'tcp_timeout'
    except OSError:
        return 'tls' if connected else 'tcp'


def probe_gateway(helper, state, port=None, *, measurement=None):
    error = public_probe_error(helper, state, measurement=measurement)
    detail = None
    if error == 'public_timeout' and state.get('applied') == state['desired']:
        detail = local_tls_status(helper, state['desired']['domain'], port)
    return error, detail


def forwarding_since(state):
    seen = state.get('last_seen')
    if type(seen) is int and 0 <= time.time() - seen < 65:
        return (state.get('progress') or {}).get('gateway_applied_at')
    return None


def same_forwarding(before, current):
    return bool(current and not current.get('removing') and current.get('error') != 'wireguard'
                and forwarding_since(current) and before.get('desired') == current.get('desired')
                and all(before['progress'].get(k) == current['progress'].get(k)
                        for k in ('gateway_applied_at', 'forwarding_id'))
                and all(before.get(k) == current.get(k)
                        for k in ('key_hash', 'public_ip', 'hub_address', 'hub_key')))


def refresh_renewed_certificate(helper, state, port, retries):
    """Recover a missed renewal hook only when ocserv itself serves an invalid identity."""
    domain = state['desired']['domain']
    cert = lineage(domain) / 'fullchain.pem'
    if (state.get('applied') != state['desired'] or not cert.is_file()
            or time.time() < retries.get('@reload', 0)):
        return False
    try:
        with helper['CONFIG_LOCK'].open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            text = helper['CONFIG'].read_text()
            if domain not in managed_names(text)[0] or not valid_cert(domain):
                return False
            section = text.split(f'[vhost:{domain}]', 1)[-1].split('\n[', 1)[0].splitlines()
            if f'server-cert = {cert}' not in section or f'server-key = {cert.parent / "privkey.pem"}' not in section:
                return False
            context = ssl.create_default_context()
            try:
                with socket.create_connection((HUB, port), timeout=1.5) as conn:
                    with context.wrap_socket(conn, server_hostname=domain):
                        return False
            except ssl.SSLCertVerificationError as exc:
                if getattr(exc, 'verify_code', None) not in (10, 62):
                    return False
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
                str(cert), str(cert.parent / 'privkey.pem'), password=b'')
            helper['config_check']()
            current = helper['load_tunnels']()['gateways'].get(state['domain'])
            if not same_forwarding(state, current):
                return False
            retries['@reload'] = int(time.time()) + 600
            helper['write_config_file'](RETRIES, json.dumps(retries).encode(), 0o600)
            reload_vhosts()
            wait_for_ingress(HUB, port, domain, cert, timeout=4)
            return True
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print(f'Could not verify the renewed ingress certificate for {domain}.', file=sys.stderr)
        return False


def update_results(helper, results, *, observed=None, details=None):
    with helper['CUSTOMER_LOCK'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        registry = helper['load_tunnels']()
        changed = False
        for domain, (expected, error) in results.items():
            state = registry['gateways'].get(domain)
            # The gateway may have lost forwarding while we were waiting for DNS/TLS.
            if not state or state.get('removing') or state.get('desired') != expected:
                continue
            since = forwarding_since(state)
            if not since or state.get('error') == 'wireguard':
                continue
            if observed is not None and not same_forwarding(observed[domain], state):
                continue
            detail = (details or {}).get(domain) if error == 'public_timeout' and state.get('applied') == expected else None
            changed |= state.get('tls_local') != detail
            if detail:
                state['tls_local'] = detail
            else:
                state.pop('tls_local', None)
            # Flag the first miss only for an already verified name. Keep the
            # underlying error immediately, so no new assignments are admitted.
            retry = (error in ('dns', 'public_tcp', 'public_tls', 'public_timeout', 'public_handshake')
                     and not state.get('error') and state.get('applied') == expected)
            changed |= (state.get('error') != error or bool(state.get('probe_retry')) != retry
                        or (not error and state.get('applied') != expected))
            if retry:
                state['probe_retry'] = True
            else:
                state.pop('probe_retry', None)
            state['error'] = error
            if not error:
                state['applied'] = expected
        if changed:
            helper['save_tunnels'](registry)


def recheck_gateway(helper, req):
    """Revalidate only the selected, previously published entry. No routes, keys or service changes."""
    key = req.get('gateway')
    if not isinstance(key, str) or not key or set(req) != {'op', 'gateway', 'revision'}:
        raise ValueError('tunnel_invalid')
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # A timer or another operator is probing. The saved policy is
            # useful to render, but is not the result of a new manual check.
            return {**helper['locked_action']({'op': 'tunnel_policy'}), 'recheck_status': 'busy'}
        with helper['CUSTOMER_LOCK'].open('a') as customers:
            fcntl.flock(customers, fcntl.LOCK_EX)
            registry = helper['load_tunnels']()
            policy = helper['tunnel_policy_view'](helper['load_meta'](), registry['gateways'])
            if req['revision'] != policy['revision']:
                raise ValueError('tunnel_changed')
            item = next((row for row in policy['gateways'] if row['id'] == key and row['managed']), None)
            if not item:
                raise ValueError('tunnel_invalid')
            if not item.get('recheck'):
                return policy
            state = registry['gateways'][key]
            now = int(time.time())
            if not forwarding_since(state):
                return policy
            if 0 <= now - state['progress'].get('manual_check_at', 0) < 5:
                return {**policy, 'recheck_status': 'cooldown'}
            state['progress']['manual_check_at'] = now
            helper['save_tunnels'](registry)
        domain = state['applied']['domain']
        detail = None
        try:
            if not dns_matches(domain, state['public_ip']):
                error = 'dns'
            elif not valid_cert(domain):
                error = 'hub_cert'
            else:
                error, detail = probe_gateway(helper, state)
        except (OSError, ValueError, subprocess.SubprocessError):
            error = 'public'
        update_results(helper, {key: (state['desired'], error)}, observed={key: state}, details={key: detail})
        return helper['locked_action']({'op': 'tunnel_policy'})


def active_vpn_service():
    try:
        result = command('systemctl', 'show', '-p', 'ActiveState', '-p', 'MainPID',
                         '-p', 'InvocationID', '-p', 'ActiveEnterTimestamp', 'ocserv.service', timeout=2)
        fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    except (OSError, subprocess.SubprocessError):
        return {}
    if (fields.get('ActiveState') != 'active' or not re.fullmatch(r'[1-9]\d*', fields.get('MainPID', ''))
            or not re.fullmatch(r'[0-9a-f]{32}', fields.get('InvocationID', ''))):
        return {}
    return fields


def recovery_target(helper, req):
    """Called under CUSTOMER_LOCK. Do not recover from the first missed probe."""
    key = req['gateway']
    gateways = helper['load_tunnels']()['gateways']
    # A pending removal changes eligibility. It can never authorize a restart.
    if gateways.get(key, {}).get('removing'):
        return None
    policy = helper['tunnel_policy_view'](helper['load_meta'](), gateways)
    if req['revision'] != policy['revision']:
        raise ValueError('tunnel_changed')
    item = next((row for row in policy['gateways'] if row['id'] == key and row['managed']), None)
    if not item:
        raise ValueError('tunnel_invalid')
    state = gateways.get(key)
    if (item.get('recheck') and not item.get('probe_retry') and item.get('error') == 'public_timeout'
            and item.get('tls_local') in ('timeout', 'tcp_timeout', 'tls_timeout')
            and forwarding_since(state) and helper['gateway_health'](state, int(time.time()))[2] is True):
        return state
    return None


def recover_gateway(helper, req):
    """Operator-only, serialized recovery of a previously working local listener."""
    if (set(req) != {'op', 'gateway', 'revision', 'confirm'} or req['op'] != 'tunnel_recover'
            or req['confirm'] != 'restart_ocserv' or not isinstance(req['gateway'], str) or not req['gateway']):
        raise ValueError('tunnel_invalid')
    try:
        with LOCK.open('a') as hub, helper['CONFIG_LOCK'].open('a') as config:
            for lock in (hub, config):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return recover_locked(helper, req)
    except BlockingIOError:
        return {'recovery_status': 'busy'}
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return {'recovery_status': 'unsafe'}


def automatic_targets(helper, gateways, policy, now):
    """The entire registered fleet must be on its original, verified path."""
    items = {item['id']: item for item in policy['gateways']}
    if len(items) < 2 or set(items) != set(gateways):
        return False
    for key, row in items.items():
        state = gateways[key]
        if (not row['managed'] or not row.get('recheck') or row.get('probe_retry')
                or row.get('error') != 'public_timeout' or row.get('tls_local') != 'tls_timeout'
                or not forwarding_since(state) or not state['progress'].get('forwarding_id')
                or not state.get('hub_key') or helper['gateway_health'](state, now)[2] is not True):
            return False
    return True


def automatic_evidence(db, state, gateways, now):
    """No historical restart on opt-in, a missed heartbeat or a previous incident."""
    metrics = state.get('metrics', {})
    if (state.get('auto_enabled') is not True or state.get('auto_latched')
            or now - state.get('auto_attempt', 0) < 3600
            or not 0 <= now - state.get('last_sample', 0) < 45
            or metrics.get('service') is not True or metrics.get('sessions') != 0 or metrics.get('other') != 0):
        return False
    for live in gateways.values():
        domain = live['applied']['domain']
        since = max(state['auto_since'], live['progress']['gateway_applied_at'],
                    live['progress'].get('manual_check_at', 0))
        rows = db.execute('SELECT at,error,local FROM samples WHERE domain=? AND at>? ORDER BY at DESC LIMIT 3',
                          (domain, since)).fetchall()
        if (len(rows) != 3 or not 0 <= now - rows[0]['at'] <= 85
                or any(row['error'] != 'public_timeout' or row['local'] != 'tls_timeout' for row in rows)
                or any(not 10 <= a['at'] - b['at'] <= 100 for a, b in zip(rows, rows[1:]))):
            return False
    return True


def automatic_claim(helper, before, revision):
    """Called with hub/config/admission locks, immediately before the systemd job."""
    gateways = helper['load_tunnels']()['gateways']
    policy = helper['tunnel_policy_view'](helper['load_meta'](), gateways)
    if (policy['revision'] != revision or set(before) != set(gateways)
            or not all(same_forwarding(before[key], gateways[key]) for key in before)
            or not automatic_targets(helper, gateways, policy, int(time.time()))):
        return False
    # Count authenticating/unknown workers too. A missing or unreadable
    # inventory is not proof of an idle server.
    if helper['read_tunnel_sessions'](timeout=0.8) != []:
        return False
    with helper['health_database']() as (db, state):
        now = int(time.time())
        if not automatic_evidence(db, state, gateways, now):
            return False
        # Commit before the job, so crash recovery cannot cause a restart loop.
        state.update(auto_latched=True, auto_attempt=now, auto_at=now, auto_status='pending')
    return True


def automatic_recovery(helper):
    """Only invoked by the timer on new, corroborated local timeout evidence."""
    try:
        with LOCK.open('a') as hub, helper['CONFIG_LOCK'].open('a') as config:
            for lock in (hub, config):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with helper['CUSTOMER_LOCK'].open('a') as customers:
                fcntl.flock(customers, fcntl.LOCK_SH | fcntl.LOCK_NB)
                gateways = helper['load_tunnels']()['gateways']
                policy = helper['tunnel_policy_view'](helper['load_meta'](), gateways)
            if not automatic_targets(helper, gateways, policy, int(time.time())):
                return
            with helper['health_database']() as (db, state):
                if not automatic_evidence(db, state, gateways, int(time.time())):
                    return
            req = {'gateway': min(gateways), 'revision': policy['revision']}
            result = recover_locked(helper, req, automatic=gateways)['recovery_status']
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        result = 'blocked'
    with helper['health_database']() as (db, state):
        if result in ('restarted', 'pending', 'failed'):
            state.update(auto_at=int(time.time()), auto_status=result)
        elif not state.get('auto_latched') and state.get('auto_enabled') is True:
            state.update(auto_at=int(time.time()), auto_status='blocked')


def recover_locked(helper, req, *, automatic=None):
    with helper['CUSTOMER_LOCK'].open('a') as customers:
        fcntl.flock(customers, fcntl.LOCK_SH | fcntl.LOCK_NB)
        state = recovery_target(helper, req)
    unsafe = {'recovery_status': 'unsafe'}
    if not state:
        return unsafe
    # One service for all gateways. Keep the guard across helper processes.
    stamp = LOCK.with_suffix('.recovery')
    if stamp.exists():
        last = stamp.read_text().strip()
        if not last.isdecimal() or time.monotonic_ns() - int(last) < 300_000_000_000:
            return {'recovery_status': 'cooldown'}
    deadline = time.monotonic() + 16
    domain = state['applied']['domain']
    port = vpn_ports(helper)[0]
    installed = helper['CONFIG'].read_text()
    service = active_vpn_service()
    identity = certificate_files(domain)
    if (not service or not identity or domain not in managed_names(installed)[0]
            or not dns_matches(domain, state['public_ip']) or not valid_cert(domain)
            or gateway_banned(state['hub_address']) or gateway_banned(HUB)):
        return unsafe
    # Check the same SNI against two independent local destinations. A
    # healthy loopback listener or a certificate error rules out this repair.
    with ThreadPoolExecutor(max_workers=2) as pool:
        probes = [pool.submit(local_tls_status, helper, domain, port, address=address, handshake_timeout=4)
                  for address in (HUB, '127.0.0.1')]
        local, loopback = (probe.result() for probe in probes)
    if local == 'ok':
        return {'recovery_status': 'healthy', 'tls_local': local}
    if not all(status in ('tcp_timeout', 'tls_timeout') for status in (local, loopback)):
        return {**unsafe, 'tls_local': local}
    helper['config_check'](timeout=4)
    if (active_vpn_service() != service or identity != certificate_files(domain)
            or installed != helper['CONFIG'].read_text() or time.monotonic() >= deadline):
        return unsafe
    # Close the race with a changed enrollment or a concurrent membership
    # edit. Only enqueue the systemd job here, never wait on disconnect hooks.
    with helper['CUSTOMER_LOCK'].open('a') as customers:
        mode = fcntl.LOCK_EX if automatic is not None else fcntl.LOCK_SH
        fcntl.flock(customers, mode | fcntl.LOCK_NB)
        current = recovery_target(helper, req)
        if not same_forwarding(state, current):
            return unsafe
        if automatic is not None and not automatic_claim(helper, automatic, req['revision']):
            return unsafe
        helper['write_config_file'](stamp, str(time.monotonic_ns()).encode(), 0o600)
        try:
            command('systemctl', '--no-block', 'try-restart', 'ocserv.service', timeout=1)
        except subprocess.TimeoutExpired:
            return {'recovery_status': 'pending'}
        except (OSError, subprocess.SubprocessError):
            return {'recovery_status': 'failed'}
    # A queued job and a previously active process are not proof of recovery.
    # A normal public recheck must still succeed before enabling assignments.
    for delay in (0.25, 0.5, 1, 1.5):
        time.sleep(delay)
        after = active_vpn_service()
        if after and after['InvocationID'] != service['InvocationID']:
            local = local_tls_status(helper, domain, port)
            return {'recovery_status': 'restarted' if local == 'ok' else 'pending', 'tls_local': local,
                    'service_since': after.get('ActiveEnterTimestamp', '')}
        if time.monotonic() > deadline + 3:
            break
    return {'recovery_status': 'pending'}


def probe_identities(helper, hub, ready, current, verified_files, errors):
    """Only defer attempts on a known, unchanged forwarding path. Never cache a verdict."""
    candidates = {}
    now = int(time.time())
    for key, state in ready.items():
        live = current.get(key)
        desired = state['desired']
        progress = state.get('progress') or {}
        identity = verified_files.get(desired['domain'])
        if (key in errors or not identity or not state.get('key_hash') or state.get('applied') != desired
                or not progress.get('forwarding_id') or not same_forwarding(state, live)
                or live.get('applied') != desired or not helper['verified_ingress'](current, key)
                or live.get('error') != state.get('error')
                or live.get('error') not in (None, 'public_timeout', 'public_banned')
                or helper['gateway_health'](live, now)[2] is not True
                or identity != certificate_files(desired['domain'])):
            continue
        candidates[key] = (key, desired, identity, live['key_hash'], live['public_ip'],
                           live['hub_address'], live['hub_key'], progress['gateway_applied_at'],
                           progress['forwarding_id'], progress.get('manual_check_at'),
                           live.get('error'), live.get('tls_local'))
    if not candidates:
        return {}
    fields = active_vpn_service()
    if not fields:
        return {}
    try:
        config = helper['CONFIG'].stat()
    except OSError:
        return {}
    service = (fields, config.st_dev, config.st_ino, config.st_ctime_ns, config.st_size, hub)
    return {key: hashlib.sha256(json.dumps((service, path), sort_keys=True).encode()).hexdigest()
            for key, path in candidates.items()}


def read_probe_times(path):
    try:
        times = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return times if isinstance(times, dict) else {}


def synchronize_hub(helper, *, observations=None):
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # A manual verification can briefly own the hub lock.
            return
        hub = helper['read_tunnel_hub']()
        if not hub:
            return
        tcp, udp = vpn_ports(helper)
        with helper['CUSTOMER_LOCK'].open('a') as customers:
            # Freeze peer registrations while applying them. Local read-only
            # admissions can continue even if nft or wg responds slowly.
            fcntl.flock(customers, fcntl.LOCK_SH)
            registry = helper['load_tunnels']()
            expected = peers(registry)
            with ExitStack() as network:
                replaced = reconcile_firewall(tcp, udp, expected.values(), network)
                peers_changed = reconcile_peers(expected, network)
                if (tcp, udp) != (hub['tcp_port'], hub['udp_port']):
                    hub.update(tcp_port=tcp, udp_port=udp)
                    helper['write_config_file'](helper['HUB_CONFIG'], json.dumps(hub).encode(), 0o600)

        gateways = {domain: state for domain, state in registry['gateways'].items()
                    if state.get('hub_key') and not state.get('removing')}
        ready = {domain: state for domain, state in gateways.items() if forwarding_since(state)}
        retries = json.loads(RETRIES.read_text()) if RETRIES.is_file() else {}
        errors, measurements = {}, {}
        verified_files = {}
        attempted = False

        def resolve(state):
            metrics = {}
            return dns_matches(state['desired']['domain'], state['public_ip'], metrics), metrics

        # Keep the existing registration order for the single ACME attempt.
        # Do not keep CUSTOMER_LOCK while waiting on the system resolver.
        with ThreadPoolExecutor(max_workers=4) as resolver:
            resolved = dict(zip(ready, resolver.map(resolve, ready.values())))
        for registration, state in ready.items():
            domain = state['desired']['domain']
            matched, metrics = resolved[registration]
            if not matched:
                errors[registration] = 'dns'
                measurements[registration] = metrics
                continue
            identity = certificate_files(domain)
            if valid_cert(domain):
                verified_files[domain] = identity
                continue
            errors[registration] = 'hub_cert'
            if attempted or time.time() < retries.get(domain, 0):
                continue
            if not same_forwarding(state, helper['load_tunnels']()['gateways'].get(registration)):
                continue
            attempted = True
            try:
                email = helper['acme_email']()
                cert_request(domain, email)
                errors.pop(registration)
            except (OSError, ValueError, EOFError, subprocess.SubprocessError):
                print(f'ACME issuance failed for {domain}. Check public TCP port 80 and the Certbot log.', file=sys.stderr)
            retries[domain] = int(time.time()) + 900
            helper['write_config_file'](RETRIES, json.dumps(retries).encode(), 0o600)

        current = helper['load_tunnels']()['gateways']
        # An error, stale result or offline gateway must not drop a working TLS vhost.
        # Keep the verified name while installing and probing a replacement.
        valid = set()
        for registration, state in current.items():
            if not state.get('hub_key') or state.get('removing'):
                continue
            live = (state.get('applied') or {}).get('domain')
            # A transient validation failure must not retire an already
            # published domain. Staging validates the complete configuration.
            if live:
                valid.add(live)
            expected = (ready.get(registration) or {}).get('desired')
            # A late ACME result belongs to the forwarding epoch that requested
            # it. Do not stage a new vhost after a disconnect or a re-enrollment.
            if expected and registration not in errors and same_forwarding(ready[registration], state):
                domain = expected['domain']
                identity = verified_files.get(domain)
                if (identity and identity == certificate_files(domain)) or valid_cert(domain):
                    valid.add(domain)
                else:
                    errors[registration] = 'hub_cert'
        published = {(state.get('applied') or {}).get('domain') for state in current.values()}
        changed = None
        try:
            changed = reconcile_vhosts(helper, valid)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f'Could not apply the ingress certificates to ocserv: {error}', file=sys.stderr)
            # A rejected new name must not mark all previously installed
            # gateways as failed. Each unchanged one still has to pass its own probe.
            candidates = valid - published
            for registration, state in ready.items():
                if candidates and state.get('applied') == state['desired']:
                    continue
                errors.setdefault(registration, 'hub_install')
        results = {key: (ready[key]['desired'], error) for key, error in errors.items()}
        # A systemd timer starts a new process every pass. Only store monotonic
        # start times in /run, pruning on DNS/certificate errors and route changes.
        schedule = LOCK.with_suffix('.probes.json')
        previous = read_probe_times(schedule)
        upcoming = {}
        identities = {}
        if not replaced and not peers_changed and changed is False:
            identities = probe_identities(helper, hub, ready, current, verified_files, errors)
        started = time.monotonic_ns()
        # Independent slow gateways should not cumulatively age out other
        # heartbeats. Keep the pool small and all I/O outside CUSTOMER_LOCK.
        details = {}

        def measure(key):
            # Each worker owns a separate dictionary. Certificate recovery's
            # second public verification supersedes the first result.
            if observations is not None:
                measurements[key] = {}
                return measurements[key]

        with ThreadPoolExecutor(max_workers=4) as pool:
            probes = {}
            for key, state in ready.items():
                if key in errors or state['desired']['domain'] not in valid:
                    continue
                identity = identities.get(key)
                last = previous.get(identity)
                if (identity and not state.get('probe_retry') and type(last) is int
                        and 0 <= started - last < PROBE_INTERVAL * 1_000_000_000):
                    upcoming[identity] = last
                    continue
                # All public entries forward to the same TLS listener. Avoid a
                # burst at each timer tick without serializing slow handshakes.
                if probes:
                    time.sleep(0.15)
                probes[pool.submit(probe_gateway, helper, state, tcp, measurement=measure(key))] = key
            for probe in as_completed(probes):
                key = probes[probe]
                state = ready[key]
                error, details[key] = probe.result()
                # Changes (including first miss and recovery) always get a
                # confirmation next pass. A repeated timeout stays blocked.
                if key in identities and error == state.get('error'):
                    upcoming[identities[key]] = started
                result = state['desired'], error
                if (not result[1] and state.get('error') == 'public_timeout'
                        and state.get('applied') == state['desired']):
                    # A different slow gateway must not keep this verified
                    # route blocked. Still check identity and forwarding epoch.
                    update_results(helper, {key: result}, observed=ready)
                    if observations is not None:
                        observations[key] = (state, None, None, measurements[key])
                else:
                    results[key] = result
        for key, (desired, error) in list(results.items()):
            if (error in ('public_expired', 'public_name')
                    and refresh_renewed_certificate(helper, ready[key], tcp, retries)):
                # Local verification alone never makes a public gateway available.
                error, details[key] = probe_gateway(helper, ready[key], tcp, measurement=measure(key))
                results[key] = desired, error
        if changed is True:
            # A failed public probe must not leave an unverified extra hostname
            # installed. Keep all previously published names and successful peers.
            failed = {expected['domain'] for expected, error in results.values() if error} - published
            if failed.intersection(valid):
                try:
                    reconcile_vhosts(helper, valid - failed)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    print(f'Could not remove the unverified ingress: {error}', file=sys.stderr)
                    for name, (expected, _) in list(results.items()):
                        if expected['domain'] in failed:
                            results[name] = expected, 'hub_install'
        if results:
            update_results(helper, results, observed=ready, details=details)
            if observations is not None:
                for key, (_, error) in results.items():
                    observations[key] = (ready[key], error, details.get(key), measurements.get(key, {}))
        if upcoming != previous:
            try:
                helper['write_config_file'](schedule, json.dumps(upcoming).encode(), 0o600)
            except OSError:
                # The next pass may probe more often. Do not lose actual results.
                print('Could not save the automatic TLS check schedule.', file=sys.stderr)


def timer_samples(helper, observations):
    """Discard late observations if the verified forwarding path has since changed."""
    samples = []
    now = int(time.time())
    for key, live in helper['load_tunnels']()['gateways'].items():
        if not live.get('hub_key') or live.get('removing') or not live.get('desired'):
            continue
        local, metrics = None, {}
        seen = live.get('last_seen')
        if live.get('applied') and (type(seen) is not int or not 0 <= now - seen < 65):
            error = 'stale'
        elif live.get('error') == 'wireguard':
            error = 'wireguard'
        elif key in observations:
            before, error, local, metrics = observations[key]
            if not same_forwarding(before, live) or live.get('error') != error:
                continue
        else:
            # A quiet tick between probes is not evidence of recovery.
            continue
        sample = {'gateway': key, 'domain': live['desired']['domain'], 'error': error, 'local': local,
                  'ms': metrics.get('ms'), 'attempts': metrics.get('attempts'), 'expires': metrics.get('expires')}
        if error == 'dns' and 'dns_reason' in metrics:
            sample['dns_reason'] = metrics['dns_reason']
        samples.append(sample)
    return samples


def panel_target(helper):
    # Only the standard, dedicated Gunicorn unit can be monitored. Read no
    # network target, cert location or executable path from a gateway report.
    unit = PANEL_UNIT.read_text()
    starts = re.findall(r'(?m)^ExecStart=(.+)$', unit)
    if len(starts) != 1:
        raise ValueError('panel_unit')
    argv = starts[0].split()
    if (len(argv) != 10 or argv[:4] != [str(PANEL_ROOT / '.venv/bin/gunicorn'), '--workers', '2', '--bind']
            or argv[5:] != ['--certfile', '/etc/ocserv-panel/tls/fullchain.pem',
                            '--keyfile', '/etc/ocserv-panel/tls/privkey.pem', 'app:app']):
        raise ValueError('panel_unit')
    bind = re.fullmatch(r'(?:0\.0\.0\.0|127\.0\.0\.1):(\d{1,5})', argv[4])
    if not bind or not 1024 <= int(bind[1]) <= 65535:
        raise ValueError('panel_port')
    name = helper['VPN_DOMAIN'].read_text().strip()
    version = (PANEL_ROOT / 'VERSION').read_text().strip()
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', name) or not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('panel_name')
    cert = helper['PANEL_CERTIFICATE'].read_text()
    identity = hashlib.sha256('\0'.join([unit, name, version, cert]).encode()).hexdigest()
    return identity, argv, int(bind[1]), name, version, cert


def panel_probe(target):
    """Bounded, hostname-checked, pinned HTTPS on loopback. Never follow redirects."""
    _, _, port, name, version, cert = target
    response = b''
    try:
        pem, end, _ = cert.partition('-----END CERTIFICATE-----')
        leaf = ssl.PEM_cert_to_DER_cert(pem + end)
        context = ssl.create_default_context(cadata=cert)
        context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        deadline = time.monotonic() + 4
        with socket.create_connection(('127.0.0.1', port), timeout=1) as tcp:
            tcp.settimeout(3)
            with context.wrap_socket(tcp, server_hostname=name) as sock:
                if sock.getpeercert(binary_form=True) != leaf:
                    return 'tls'
                sock.sendall(b'GET /_local_health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n')
                while len(response) < 4096:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return 'http' if response else 'timeout'
                    sock.settimeout(remaining)
                    data = sock.recv(4096 - len(response))
                    if not data:
                        break
                    response += data
                headers, _, body = response.partition(b'\r\n\r\n')
                if headers.startswith((b'HTTP/1.1 200 ', b'HTTP/1.0 200 ')):
                    try:
                        if json.loads(body) == {'version': version}:
                            return 'ok'
                    except (ValueError, RecursionError):
                        pass
                return 'http'
    except TimeoutError:
        return 'http' if response else 'timeout'
    except ConnectionRefusedError:
        return 'refused'
    except (ssl.SSLError, ValueError):
        return 'tls'
    except OSError:
        return 'unknown'


def panel_master(helper, target):
    """Fail closed on maintenance, a changed service, or an unrecognised master."""
    for path in (helper['BACKUP_STATUS'], helper['RESTORE_STATUS'], PANEL_UPDATE_STATUS):
        if path.exists() and json.loads(path.read_text()).get('phase') in ('queued', 'running', 'verifying'):
            return None
    if any(path.exists() for path in (Path('/etc/nologin'), Path('/run/nologin'))):
        return None
    jobs = command('systemctl', 'list-units', '--no-legend', '--no-pager', '--plain',
                   '--state=active,activating,deactivating,reloading', 'ocserv-panel-update.service',
                   'userrtm-panel-backup.service', 'userrtm-panel-manual-backup-*.service',
                   'userrtm-panel-restore-*.service', 'userrtm-panel-rollback-*.service', timeout=2)
    if jobs.stdout.strip():
        return None
    result = command('systemctl', 'show', 'ocserv-panel.service',
                     '--property=ActiveState,SubState,MainPID,FragmentPath,User,Job,ExecMainStartTimestampMonotonic',
                     timeout=2)
    service = dict(row.split('=', 1) for row in result.stdout.splitlines() if '=' in row)
    if (service.get('ActiveState') != 'active' or service.get('SubState') != 'running'
            or service.get('User') != 'ocserv-panel' or service.get('Job')
            or service.get('FragmentPath') != str(PANEL_UNIT)):
        return None
    pid = int(service['MainPID'])
    started = int(service['ExecMainStartTimestampMonotonic']) / 1e6
    proc = PANEL_PROC / str(pid)
    if pid <= 1 or started <= 0 or time.monotonic() - started < 180 or (proc / 'cwd').resolve() != PANEL_ROOT:
        return None
    argv = (proc / 'cmdline').read_bytes().decode().rstrip('\0').split('\0')
    if (argv[1:] != target[1] or argv[0] not in (str(PANEL_ROOT / '.venv/bin/python'),
                                                str(PANEL_ROOT / '.venv/bin/python3'))
            or not (proc / 'exe').samefile(argv[0])):
        return None
    return pid


def panel_reload(helper, target, epoch, at):
    # Pin the PID before checking it again. A PID reused by another service
    # must never receive the signal. No pidfd support means no automatic HUP.
    pid = panel_master(helper, target)
    if not pid or not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        return 'deferred'
    fd = os.pidfd_open(pid)
    try:
        if panel_master(helper, target) != pid or panel_target(helper) != target:
            return 'deferred'
        with ExitStack() as locks:
            for path in (helper['CONFIG_LOCK'], helper['CUSTOMER_LOCK'].with_suffix('.restore.lock'),
                         helper['TELEGRAM_BACKUP'].with_suffix('.send.lock'), helper['CUSTOMER_LOCK']):
                lockfd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
                locks.callback(os.close, lockfd)
                fcntl.flock(lockfd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            with helper['health_database']() as (_, state):
                watch = state['panel_watch']
                now = int(time.time())
                if (state.get('panel_watch_enabled') is not True or state.get('panel_watch_epoch', 0) != epoch
                        or watch.get('at') != at or not 0 <= now - at <= 20 or watch.get('count') != 3
                        or watch.get('latched') or now - watch.get('attempt', 0) < 3600):
                    return 'deferred'
                # Commit the latch before HUP. A crash cannot cause a retry loop.
                watch.update(latched=True, attempt=now, action='deferred', action_at=now)
            try:
                signal.pidfd_send_signal(fd, signal.SIGHUP)
            except OSError:
                return 'failed'
            return 'reloaded'
    finally:
        os.close(fd)


def monitor_panel(helper):
    """Independent of all VPN, gateway, and public reachability signals."""
    if not PANEL_UNIT.is_file():
        return
    with helper['health_database']() as (_, state):
        epoch = state.get('panel_watch_epoch', 0)
        enabled = state.get('panel_watch_enabled') is True
    try:
        target = panel_target(helper)
        identity, status = target[0], panel_probe(target)
    except (OSError, ValueError):
        identity, status = '', 'unknown'
    now = int(time.time())
    with helper['health_database']() as (_, state):
        watch = state.setdefault('panel_watch', {})
        if state.get('panel_watch_epoch', 0) != epoch or now <= watch.get('at', 0):
            return
        same = watch.get('identity') == identity and watch.get('epoch') == epoch
        consecutive = same and 12 <= now - watch.get('at', 0) <= 90
        successes = 0
        if status == 'ok':
            successes = 1 + (watch.get('ok_count', 0) if consecutive else 0)
            watch['last_ok'] = now
            if successes >= 2:
                watch['latched'] = False
        elif not same or status != 'timeout':
            watch['last_ok'] = 0
        count = 0
        if (enabled and state.get('panel_watch_enabled') is True and status == 'timeout'
                and not watch.get('latched') and now - watch.get('attempt', 0) >= 3600
                and 0 < now - watch.get('last_ok', 0) < 600):
            count = min(3, 1 + (watch.get('count', 0) if consecutive else 0))
        watch.update(at=now, epoch=epoch, identity=identity, status=status, count=count, ok_count=min(2, successes))
        watch.setdefault('action', None)
        watch.setdefault('action_at', None)
    if count != 3:
        return
    confirmation = panel_probe(target)
    result = 'deferred'
    if confirmation == 'timeout':
        try:
            result = panel_reload(helper, target, epoch, now)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
    with helper['health_database']() as (_, state):
        watch = state['panel_watch']
        if watch.get('at') == now and state.get('panel_watch_epoch', 0) == epoch:
            if confirmation != 'timeout':
                watch['last_ok'] = now if confirmation == 'ok' else 0
            watch.update(status=confirmation, count=0, action=result, action_at=int(time.time()))


def timer_round(helper):
    """Report only after releasing synchronization locks, even on a quiet tick."""
    if 'fast_expiry_sweep' in helper:
        try:
            helper['fast_expiry_sweep']()
        except Exception:
            print('Expiry check unavailable, retrying on the next tick.', file=sys.stderr)
    observations = {}
    completed = False
    try:
        synchronize_hub(helper, observations=observations)
        completed = True
    finally:
        try:
            if helper['read_tunnel_hub']():
                if helper['record_vpn_health'](timer_samples(helper, observations)) is True and completed:
                    automatic_recovery(helper)
        except Exception:
            # Neither a monitor failure nor private error details belong in
            # the path that controls forwarding or in the service journal.
            print('Could not record VPN health.', file=sys.stderr)


def timer_sync(helper):
    if 'record_vpn_health' not in helper:
        return synchronize_hub(helper)
    # One owner across overlapping invocations. The regular hub lock is also
    # used by manual checks and must be released before recording VPN health.
    guard = helper.get('CONFIG_LOCK', LOCK).with_suffix('.hub-timer.lock')
    with guard.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # systemd starts its next 15 s countdown only when this oneshot exits.
        # Keep taking fresh observations during DNS, certificate and probe waits.
        # Never replay a missed tick, or submit the same VPN result twice.
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = None
            while True:
                started = monotonic()
                if 'try_server_moves' in helper:
                    try:
                        helper['try_server_moves']()
                    except Exception:
                        print('Pending server moves unavailable.', file=sys.stderr)
                if task is None:
                    task = pool.submit(timer_round, helper)
                try:
                    if 'health_database' in helper and helper['read_tunnel_hub']():
                        monitor_panel(helper)
                except Exception:
                    print('Panel health check unavailable.', file=sys.stderr)
                delay = TIMER_INTERVAL - (monotonic() - started)
                if delay <= 0:
                    delay = TIMER_INTERVAL
                if wait([task], timeout=delay).done:
                    return task.result()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('init', 'sync', 'speed'))
    parser.add_argument('endpoint', nargs='?')
    parser.add_argument('job_id', nargs='?')
    options = parser.parse_args()
    helper = runpy.run_path(str(HELPER))
    if options.action == 'init':
        initialize(helper, options.endpoint)
    elif options.action == 'speed':
        speed_job(helper, options.endpoint, options.job_id)
    else:
        timer_sync(helper)


if __name__ == '__main__':
    main()
