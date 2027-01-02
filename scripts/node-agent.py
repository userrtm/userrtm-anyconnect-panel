#!/usr/bin/python3 -I
"""Synchronize one managed ocserv VPN server with its administration panel."""
import argparse
import fcntl
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
import platform
import re
import runpy
import socket
import sqlite3
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, closing, contextmanager
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

CONFIG = Path('/etc/ocserv-node/node.json')
OCSERV = Path('/etc/ocserv/ocserv.conf')
RUNTIME = Path('/run/ocserv-node')
SNAPSHOT = RUNTIME / 'snapshot.json'
PASSWD = RUNTIME / 'ocpasswd'
LIMITS = RUNTIME / 'limits'
REVOCATIONS = RUNTIME / 'revocations.json'
TRAFFIC = '/usr/local/sbin/ocserv-panel-traffic'
CONNECTIVITY = '/usr/local/sbin/ocserv-node-connectivity'
LEASE_SECONDS = 600
MAX_REPLY = 8 * 1024 * 1024
KEY = re.compile(r'[a-f0-9]{24}\.[A-Za-z0-9_-]{43}')
USER = re.compile(r'[A-Za-z0-9_-]{1,32}')
NAME = re.compile(r'[A-Za-z0-9.-]{1,253}')
REVISION = re.compile(r'[a-f0-9]{64}')
UPDATE_ID = re.compile(r'[a-f0-9]{24}')
NODE_VERSION = Path('/usr/local/lib/userrtm-node/current/VERSION')
UPDATE_SERVICE = Path('/etc/systemd/system/userrtm-node-update.service')
VERSION = re.compile(r'(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})')


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def command(*args, check=True, timeout=15):
    # Match the UTC minute used by panel-traffic for legacy occtl inventories.
    env = {**os.environ, 'TZ': 'UTC'} if args == ('occtl', '--json', 'show', 'users') else None
    return subprocess.run(args, check=check, timeout=timeout, capture_output=True, text=True, env=env)


def atomic_write(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def write_json(path, value):
    atomic_write(path, json.dumps(value).encode())


def read_json(path, fallback):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return fallback


def panel_origin(value):
    parsed = urlsplit(value)
    host = parsed.hostname or ''
    if (parsed.scheme != 'https' or not host or parsed.username or parsed.password
            or parsed.path not in ('', '/', '/login') or parsed.query):
        raise ValueError('Enter the panel HTTPS address without a path.')
    if ':' in host:
        host = f'[{ipaddress.IPv6Address(host)}]'
    elif not NAME.fullmatch(host):
        raise ValueError('Invalid panel hostname.')
    return f'https://{host}' + (f':{parsed.port}' if parsed.port else '')


def fetch(config, report, *, action='sync'):
    url = config['panel'] + '/api/nodes/' + action
    request = Request(url, json.dumps(report, ensure_ascii=False, separators=(',', ':')).encode(), {
        'Authorization': f"Bearer {config['key']}", 'Content-Type': 'application/json',
    })
    with build_opener(ProxyHandler({}), NoRedirects()).open(request, timeout=3 if action == 'admission' else 6) as response:
        data = response.read(MAX_REPLY + 1)
    if len(data) > MAX_REPLY:
        raise ValueError('Node sync response is too large.')
    return json.loads(data)


def request_admission(event):
    """Only negotiated nodes use the online gate, legacy panels retain their local policy."""
    if event['event'] == 'connect':
        # No new worker can pass the last zero-session check of a transition.
        # This never disconnects a worker, nor delays disconnect accounting.
        try:
            with (SNAPSHOT.parent / 'engine-admission.lock').open('a') as gate:
                fcntl.flock(gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
                return _request_admission(event)
        except BlockingIOError:
            return False
    return _request_admission(event)


def _request_admission(event):
    config = read_json(CONFIG, {})
    group = ''
    if event['event'] == 'connect':
        supplied = event.get('device_group', '')
        reported = os.environ.get('GROUPNAME', '')
        if not isinstance(supplied, str) or (supplied and reported and supplied != reported):
            return False
        if supplied or reported.startswith('ac98-'):
            group = supplied or reported
            if not re.fullmatch(r'ac98-[a-f0-9]{40}', group) or config.get('admission') is not True:
                return False
            event = {**event, 'device_group': group}
    if not config.get('admission'):
        return True
    if event['event'] == 'connect':
        snapshot = read_json(SNAPSHOT, {})
        account = snapshot.get('accounts', {}).get(event['username'])
        if group and (snapshot.get('device_gateway') != 'ready' or group not in snapshot.get('device_groups', [])):
            return False
        if (not account or snapshot.get('deadline', 0) <= boot_seconds()
                or (account[1] and account[1] <= int(time.time()))
                or event['username'] in read_json(REVOCATIONS, [])):
            return False
        generation = snapshot.get('usage_resets', {}).get(event['username'], '')
        material = f"{snapshot.get('usage_epoch', '')}\0{generation}\0{account[0]}"
        event = {**event, 'proof': hashlib.sha256(material.encode()).hexdigest()}
    response = fetch(config, event, action='admission')
    # An older panel can validate the account proof but knows nothing about
    # revoked devices. Never interpret its ordinary allowance as a device grant.
    return (isinstance(response, dict) and response.get('allowed') is True
            and (not group or response.get('device_allowed') is True))


def has_admission_hooks():
    if not OCSERV.is_file():
        return False
    header = re.split(r'(?m)^[ \t]*\[', OCSERV.read_text(), maxsplit=1)[0]
    return all(re.findall(rf'(?m)^[ \t]*{key}[ \t]*=[ \t]*([^#\s]+)', header) == [TRAFFIC]
               for key in ('connect-script', 'disconnect-script'))


def enrollment_request(config, report, *, one_time):
    """Never replay an exchange, even when its reply is lost."""
    try:
        return fetch(config, report, action='enroll') if one_time else fetch(config, report)
    except HTTPError as error:
        if error.code != 401:
            raise
        with error:
            if not node_key_rejected(error):
                raise ValueError('HTTP 401: Check the panel address and its access settings.') from None
        if one_time:
            raise ValueError('HTTP 401: Setup code rejected. It may have expired, been cancelled or already used. '
                             'Check this node in the panel. Do not cancel a syncing or ready replacement. '
                             'For a new attempt use a fresh N1- code from this same node.') from None
        raise ValueError('HTTP 401: Registration key rejected. For a replacement, use the new N1- code '
                         'from the same node in the panel.') from None


@contextmanager
def enrollment_lock(current):
    # Do not keep the timer waiting for terminal input. Serialize the exchange
    # with a running sync and with any other installer, in engine lock order.
    CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ExitStack() as stack:
        if RUNTIME.is_dir():
            sync = stack.enter_context((RUNTIME / 'sync.lock').open('a'))
            fcntl.flock(sync, fcntl.LOCK_EX)
        lock = stack.enter_context(CONFIG.with_suffix('.lock').open('a'))
        fcntl.flock(lock, fcntl.LOCK_EX)
        if read_json(CONFIG, {}) != current:
            raise ValueError('Node registration changed. Check its current status before retrying.')
        yield


def enrollment(preflight=False, origin=None):
    current = read_json(CONFIG, {})
    guided = bool(origin) and not current
    if current and origin and panel_origin(origin) != current.get('panel'):
        raise ValueError('This VPS is already linked to a different panel.')
    if (origin and not preflight and current.get('staged') and not current.get('reenroll')
            and OCSERV.is_file() and RUNTIME.is_dir()):
        # A cancelled replacement may be retried before the next timer tick.
        # Only an explicit rejection of this credential can unlock enrollment.
        try:
            synchronize()
        except HTTPError as error:
            if error.code != 401 or read_json(CONFIG, {}) != {**current, 'reenroll': True}:
                raise
            current = {**current, 'reenroll': True}
    retry = origin and current.get('staged') and current.get('reenroll')
    if current and not retry:
        if origin:
            raise ValueError('This VPS is already registered. Use the panel to update it. '
                             'Use --node without a panel URL to resume an interrupted installation.')
        print(f"Registered node: {current['host']}:{current['port']}")
        return
    origin = panel_origin(origin or input('Main panel HTTPS address: ').strip())
    secret = getpass.getpass('One-time setup code or node registration key: ').strip()
    one_time = secret.startswith('N1-')
    config = {'panel': origin, 'key': secret.removeprefix('N1-')}
    if not KEY.fullmatch(config['key']):
        raise ValueError('Invalid node enrollment key.')
    if retry and (not one_time or config['key'].partition('.')[0] != current['key'].partition('.')[0]):
        raise ValueError('Use a new replacement code for this same node.')
    reply = enrollment_request(config, {'preflight': True} if one_time else {}, one_time=one_time)
    host, port = reply['host'], reply['port']
    if not isinstance(host, str) or not NAME.fullmatch(host) or '.' not in host:
        raise ValueError('Invalid VPN hostname in the enrollment response.')
    if type(port) is not int or not 1 <= port <= 65535 or port == 80:
        raise ValueError('Invalid VPN port in the enrollment response.')
    if retry and (host, port) != (current['host'], current['port']):
        raise ValueError('Use the same replacement hostname and port, or a fresh VPS.')
    if preflight and not retry:
        checks = runpy.run_path(str(Path(__file__).with_name('install-preflight.py')))
        checks['check_node'](host, port)
    with enrollment_lock(current):
        if one_time:
            exchange = enrollment_request(config, {}, one_time=True)
            key = exchange.get('key')
            if (not isinstance(key, str) or not KEY.fullmatch(key)
                    or key.partition('.')[0] != config['key'].partition('.')[0]
                    or (host, port) != (exchange.get('host'), exchange.get('port'))):
                raise ValueError('Invalid node enrollment response.')
            config['key'] = key
            if guided:
                config['guided'] = True
            # A cancelled first install or replacement may be retried on this
            # same unactivated VPS when its credential is explicitly rejected.
            config['staged'] = True
        config.update(host=host, port=port)
        write_json(CONFIG, config)
    print(f'Registered node: {host}:{port}.')
    if one_time and exchange.get('staged') is True:
        print('Replacement registered. Do not enroll again. Confirm the switch when this node is ready in the panel.')


def prepare_runtime():
    RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
    LIMITS.mkdir(exist_ok=True, mode=0o700)
    try:
        os.close(os.open(PASSWD, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass


@lru_cache(maxsize=1)
def connectivity_tools():
    # Each sync is a one-shot process. Load the shared MTU, engine and UFW
    # helpers once, even if a release is installed during this heartbeat.
    return runpy.run_path(CONNECTIVITY)


def listener_status(port, protocol, pid=None):
    """True only if every listener has a confirmed owner. Never transmit PIDs."""
    flags = '-Hlnup' if protocol == 'udp' else '-Hlntp'
    try:
        result = command('ss', flags, f'sport = :{port}', check=False, timeout=1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if result.returncode:
        return None
    rows = [line.split(maxsplit=5) for line in result.stdout.splitlines() if line.strip()]
    if not rows:
        return False
    expected = 'UNCONN' if protocol == 'udp' else 'LISTEN'
    if any(len(row) != 6 or row[0] != expected or (pid and not row[3].endswith(f':{port}')) for row in rows):
        return None
    # A worker may inherit the same socket. Each distinct socket, including
    # a separate IPv6 bind, must still belong to the service's main process.
    owners = [re.findall(r'\("([^"]+)",pid=([1-9][0-9]*),', row[5]) for row in rows]
    if not all(owners):
        return None
    return all(any(name in ('ocserv', 'ocserv-main') and (pid is None or owner == pid)
                   for name, owner in group) for group in owners)


def vpn_listeners(port, *, observed=None):
    try:
        unit = command('systemctl', 'show', '-p', 'ActiveState', '-p', 'MainPID',
                       'ocserv.service', check=False, timeout=2)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None
    lines = unit.stdout.splitlines()
    fields = dict(line.split('=', 1) for line in lines if '=' in line)
    if unit.returncode or len(lines) != 2 or fields.get('ActiveState') != 'active':
        return None, None
    pid = fields.get('MainPID', '')
    if not re.fullmatch(r'[1-9][0-9]{0,9}', pid) or pid == '1':
        return None, None
    if observed is not None:
        # Keep this evidence local. A daemon can restart while the node's
        # account lease remains valid. PID reuse must invalidate it too.
        try:
            start = (Path('/proc') / pid / 'stat').read_bytes().rsplit(b') ', 1)[1].split()[19]
            if start.isdigit():
                observed['_device_process'] = pid + ':' + start.decode('ascii')
        except (OSError, IndexError):
            pass
    return listener_status(port, 'tcp', pid), listener_status(port, 'udp', pid)


def local_health(config):
    fingerprint = ''
    connected = False
    try:
        context = ssl.create_default_context()
        # A certificate change must work on mobile clients which require a DNS
        # SAN. The regular heartbeat retains the existing admission policy.
        expected = config.get('_expected_leaf')
        if expected is not None:
            context.hostname_checks_common_name = False
        with socket.create_connection(('127.0.0.1', config['port']), timeout=2) as conn:
            connected = True
            with context.wrap_socket(conn, server_hostname=config['host']) as tls:
                expires = int(ssl.cert_time_to_seconds(tls.getpeercert()['notAfter']))
                fingerprint = hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
                if expected is not None and fingerprint != expected:
                    # The prior certificate can still be valid for this name
                    # while the daemon is processing the reload.
                    expires = 0
    except (OSError, ValueError):
        expires = 0
    nat = command('/usr/local/sbin/ocserv-nat', '--check', check=False, timeout=6)
    observed = {'_device_process': None}
    tcp, udp = vpn_listeners(config['port'], observed=observed)
    config_text = OCSERV.read_text()
    routes = re.findall(r'(?m)^\s*route\s*=\s*([^#\s]+)', config_text)
    network_checks = {'forwarding': Path('/proc/sys/net/ipv4/ip_forward').read_text().strip() == '1',
                      'routing': not routes or 'default' in routes or '0.0.0.0/0' in routes,
                      'nat': nat.returncode == 0, 'tcp': connected and tcp, 'udp': udp}
    recovery_checks = runpy.run_path(TRAFFIC)['recovery_checks'](config_text)
    return {**observed, 'certificate_expires': expires,
            'setup': {'host': config.get('next_host', config['host']), 'fingerprint': fingerprint},
            'vpn_ready': bool(expires) and all(network_checks.values()),
            'checks': {'listener_probe': True, **network_checks, **recovery_checks,
                       **node_capacity_checks(config_text),
                       **connectivity_tools()['mtu_diagnostics'](config_text)}}


def node_capacity_checks(text):
    """Bound a managed, single IPv4 pool. Send counts, never configuration or addresses."""
    facts = {'pool_checked': True}
    settings = {}
    section = False
    custom = False
    for line in text.splitlines():
        line = line.partition('#')[0].partition(';')[0].strip()
        if line.startswith('['):
            section = True
        key, sep, value = line.partition('=')
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if (key in ('explicit-ipv4', 'config-per-group', 'default-user-config', 'default-group-config',
                    'supplemental-config') or (key == 'config-per-user' and value.rstrip('/') != str(LIMITS))
                or (key == 'ping-leases' and value.lower() not in ('no', 'false', '0'))):
            custom = True
        if key in ('ipv4-network', 'ipv4-netmask') and section:
            custom = True
        if not section and key in ('max-clients', 'ipv4-network', 'ipv4-netmask'):
            settings.setdefault(key, []).append(value)
    limits = settings.get('max-clients', [])
    if len(limits) != 1 or not re.fullmatch(r'[0-9]{1,10}', limits[0]) or not 1 <= int(limits[0]) <= 10**7:
        return facts
    facts['client_limit'] = int(limits[0])
    if custom:
        return facts
    try:
        network, = settings.get('ipv4-network', [])
        masks = settings.get('ipv4-netmask', [])
        if '/' not in network:
            mask, = masks
            network += '/' + mask
        elif masks:
            return facts
        pool = ipaddress.IPv4Network(network)
        # Reject host masks and point-to-point variants with version-dependent rules.
        if (not 1 <= pool.prefixlen <= 30 or pool.is_loopback or pool.is_multicast or pool.is_reserved
                or pool.is_link_local or pool.network_address.is_unspecified
                or network.split('/')[1] not in (str(pool.prefixlen), str(pool.netmask))):
            return facts
    except ValueError:
        return facts
    slots = pool.num_addresses - 3  # network, server endpoint, broadcast
    facts.update(pool_slots=slots, session_limit=min(slots, facts['client_limit']),
                 pool_id=hashlib.sha256(str(pool).encode()).hexdigest()[:16])
    return facts


def report_checks(config, health):
    """Augment a sync report without changing certificate or readiness decisions."""
    checks = dict(health.get('checks', {}))
    if not checks:
        return checks
    # A successful ocserv-nat --check includes explicit bidirectional UDP
    # forwarding rules. Failure may instead be an unrelated TCP MSS rule.
    if checks.get('nat') is True:
        checks['udp_forwarding'] = True
    port = config['port']
    if checks.get('listener_probe') is not True and checks.get('udp') is True:
        # Older health snapshots only checked for a bound socket.
        checks['udp'] = listener_status(port, 'udp')
    for key in ('tcp', 'udp'):
        if type(checks.get(key)) is not bool:
            checks.pop(key, None)
    try:
        tools = connectivity_tools()
    except (OSError, ValueError, ImportError, SyntaxError):
        return checks
    # Optional fields are absent on older releases or unsupported hosts.
    # Current health already includes capacity from the same config read.
    # A legacy snapshot may only carry the configured limit.
    if 'pool_checked' not in checks and 'vpn_config_limits' in tools:
        try:
            checks.update(node_capacity_checks(OCSERV.read_text()))
        except (OSError, UnicodeError):
            limit = tools['vpn_config_limits']().get('ocserv_max_clients')
            if type(limit) is int and 0 < limit <= 10**7:
                checks['session_limit'] = limit
    try:
        allowed = tools['ufw_udp_status'](port, timeout=1)
        if type(allowed) is bool:
            checks['udp_firewall'] = allowed
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        pass
    try:
        single = False
        if 'node_login_report' in tools:
            raw, legacy, single = tools['node_login_report']()
        else:
            raw, legacy = (tools['node_engine_report']() if 'node_engine_report' in tools
                           else (tools['running_ocserv_engine'](), False))
        engine = tools['checked_engine'](raw)
        if engine is not None:
            checks['engine'] = engine
            if legacy is True:
                checks['legacy_prompt'] = True
            elif single is True:
                checks['single_prompt'] = True
            if engine['build'] == 'mobile-adaptive' and engine['digest']:
                marker = Path('/var/lib/userrtm-node-engine/video-origin')
                if marker.is_file() and re.fullmatch(rb'[a-f0-9]{64} ' + engine['digest'].encode() + b'\n',
                                                     marker.read_bytes()):
                    checks['video_return'] = True
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        pass
    return checks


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


def telemetry_config(text):
    """Add missing global hooks only for managed nodes. Preserve custom hooks and virtual hosts."""
    header = re.search(r'(?m)^[ \t]*\[', text)
    boundary = header.start() if header else len(text)
    global_config = text[:boundary]
    if f'auth = "plain[passwd={PASSWD}]"' not in global_config:
        return text
    for hook in ('connect-script', 'disconnect-script'):
        if not re.search(rf'(?m)^[ \t]*{hook}[ \t]*=', global_config):
            global_config = global_config.rstrip('\n') + f'\n{hook} = {TRAFFIC}\n'
    return global_config + text[boundary:]


def repair_transport(*, if_needed=False):
    with CONFIG.with_suffix('.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if if_needed else 0))
        except BlockingIOError:
            # A certificate request can take several minutes. Its lock must
            # not block the sync timer or renewals of the account lease.
            if if_needed:
                return
            raise
        original = OCSERV.read_bytes()
        transport = runpy.run_path(TRAFFIC)['recovery_config']
        candidate = telemetry_config(transport(original.decode(), preserve_mtu=True)).encode()
        changed = candidate != original
        if if_needed and not changed:
            return
        if changed:
            with tempfile.NamedTemporaryFile(dir=OCSERV.parent) as staged:
                staged.write(candidate)
                staged.flush()
                command('ocserv', '-t', '-c', staged.name)
        mode = OCSERV.stat().st_mode & 0o777
        active = command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode == 0
        command('/usr/local/sbin/ocserv-nat', timeout=25)
        if changed:
            atomic_write(OCSERV, candidate, mode)
            if active:
                try:
                    command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service', timeout=10)
                    command('systemctl', 'is-active', '--quiet', 'ocserv.service')
                except (OSError, subprocess.SubprocessError):
                    atomic_write(OCSERV, original, mode)
                    command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service', check=False)
                    raise


def collect_node_report():
    try:
        return json.loads(command(TRAFFIC, '--node-report', timeout=9).stdout) or {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def add_move_evidence(usage):
    """Only newer panels with pending transfers request optional stop evidence."""
    try:
        traffic = runpy.run_path(TRAFFIC)
        traffic['watch_move_stops']()
        now = int(time.time())
        users = usage['users']
        sampled = usage['sampled_at']
        # A previous device may have closed while others are still active.
        # The panel independently requires a fresh, empty inventory to move.
        names = [name for name, row in users.items() if type(row.get('disconnected_at')) is int
                 and now - 900 <= row['disconnected_at'] <= sampled]
        for name, event in traffic['move_stops'](names, now).items():
            if event['at'] == users[name]['disconnected_at']:
                users[name]['move_stop'] = event
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError):
        # A partial upgrade or missing optional telemetry must not stop sync.
        pass


def connectivity_checks(data):
    # Smart DNS has no direct probe. No cached field may override a current
    # listener or routing check when the two reports are merged.
    if (isinstance(data, dict) and type(data.get('https')) is bool
            and 'dns' in data and (type(data['dns']) is bool or data['dns'] is None)):
        return {'dns': data['dns'], 'https': data['https']}
    return {}


def collect_connectivity():
    path = RUNTIME / 'connectivity.json'
    now = boot_seconds()
    try:
        cached = read_json(path, {})
    except (OSError, ValueError, RecursionError):
        cached = {}
    stamp = cached.get('at') if isinstance(cached, dict) else None
    if type(stamp) in (int, float) and now - 60 < stamp <= now:
        checks = connectivity_checks(cached.get('checks'))
        if checks:
            return checks
    try:
        data = json.loads(command(CONNECTIVITY, '--vpn-connectivity', timeout=10).stdout)
        checks = connectivity_checks(data)
        if checks:
            write_json(path, {'at': now, 'checks': checks})
        return checks
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        return {}


def heartbeat_health(config):
    # The independent DNS/HTTPS probe can take 10 seconds. Overlap it with
    # read-only VPN checks, then join before sampling workers or applying tasks.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            probe = pool.submit(collect_connectivity)
        except (OSError, RuntimeError):
            probe = None  # Resource pressure must not prevent account renewal.
        try:
            health = local_health(config)
        except (OSError, ValueError, subprocess.SubprocessError):
            health = {'certificate_expires': 0, 'vpn_ready': False}
        checks = report_checks(config, health)
        if probe is not None:
            checks.update(probe.result())
    return health, checks


def enable_telemetry():
    if not OCSERV.is_file():
        return
    with CONFIG.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = OCSERV.read_bytes()
        config = telemetry_config(original.decode())
        if config.encode() == original:
            return
        with tempfile.NamedTemporaryFile(dir=OCSERV.parent) as staged:
            staged.write(config.encode())
            staged.flush()
            command('ocserv', '-t', '-c', staged.name)
        atomic_write(OCSERV, config.encode())
        try:
            if command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode == 0:
                command('systemctl', 'reload', 'ocserv.service')
        except (OSError, subprocess.SubprocessError):
            atomic_write(OCSERV, original)
            raise


def validate_accounts(accounts, revision):
    if not isinstance(accounts, dict):
        raise ValueError('Invalid VPN account snapshot.')
    for user, record in accounts.items():
        if not USER.fullmatch(user) or not isinstance(record, list) or len(record) != 3:
            raise ValueError('Invalid VPN account record.')
        line, expires, limit = record
        fields = line.split(':') if isinstance(line, str) else []
        if (len(fields) != 3 or fields[0] != user
                or not re.fullmatch(r'[A-Za-z0-9_.,* @/-]{0,256}', fields[1])
                or not re.fullmatch(r'[A-Za-z0-9./$+_=,-]{13,512}', fields[2])
                or type(expires) is not int or expires < 0 or type(limit) is not int or not 1 <= limit <= 10):
            raise ValueError('Invalid VPN account credentials or limits.')
    if hashlib.sha256(json.dumps(accounts, sort_keys=True).encode()).hexdigest() != revision:
        raise ValueError('VPN account snapshot revision does not match its contents.')


# A fresh login can be refused by ocserv before our connect hook runs.
# Let the daemon probe a silent peer itself. Neither zero payload traffic
# nor a TLS-only connection proves that a phone has gone away.
ANDROID_DPD = b'dpd = 60\nmobile-dpd = 60\n'


def android_openconnect(device):
    if not isinstance(device, dict):
        return False
    platform, agent = device.get('platform'), device.get('agent')
    return (isinstance(platform, str) and isinstance(agent, str)
            and bool(re.fullmatch(r'android(?:[ /_-][0-9.]+)?', platform, re.I))
            and bool(re.match(r'^OpenConnect VPN Agent \(Java\)(?:\s|/|$)', agent, re.I)))


def android_dpd_targets(usage, accounts):
    """Local timing hint only. Never use client-reported identity to admit or revoke."""
    if not isinstance(usage, dict) or usage.get('available') is not True:
        return set()
    users = usage.get('users')
    if not isinstance(users, dict):
        return set()
    # Do not override administrator timing, mixed policies or other backends.
    try:
        config = OCSERV.read_text()
    except (OSError, UnicodeError):
        return set()
    settings = {}
    for line in config.splitlines():
        line = line.partition('#')[0].partition(';')[0].strip()
        key, sep, value = line.partition('=')
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if key in ('config-per-group', 'default-user-config', 'default-group-config', 'supplemental-config'):
            return set()
        if key in ('dpd', 'mobile-dpd', 'config-per-user'):
            settings.setdefault(key, []).append(value.rstrip('/') if key == 'config-per-user' else value)
    if settings != {'dpd': ['90'], 'mobile-dpd': ['300'], 'config-per-user': [str(LIMITS)]}:
        return set()

    targets = set()
    now = int(time.time())
    for name, row in users.items():
        if name not in accounts or accounts[name][2] != 1 or not isinstance(row, dict):
            continue
        # A per-user file is read before the next login. Exclude unknown,
        # mixed (including iOS), and multi-device histories. Limit decisions
        # never depend on activity counters, the remote IP or the model.
        devices = row.get('devices', [])
        history = row.get('device_history', [])
        # Node reports intentionally cap the list at 30, including repeated
        # sessions of the same Java client. Check all 30 when it is full.
        if (not isinstance(devices, list) or not isinstance(history, list)
                or not history or len(history) > 30 or len(devices) != row.get('sessions')
                or len(devices) > 1 or not android_openconnect(row.get('last_device'))
                or not all(map(android_openconnect, devices + history))):
            continue
        if any(type(d.get('last_seen')) is int and now - 30 * 86400 <= d['last_seen'] <= now
               for d in history):
            targets.add(name)
    return targets


def apply_accounts(accounts, *, reset_users=(), android_dpd=None):
    now = int(time.time())
    current = {name: line for name, (line, expires, limit) in accounts.items() if not expires or expires > now}
    previous = {line.split(':', 1)[0]: line for line in PASSWD.read_text().splitlines()}
    revoked = set(read_json(REVOCATIONS, [])) | set(reset_users)
    changed = {name for name, line in previous.items() if current.get(name) != line}
    revoked.update(changed)
    if revoked:
        write_json(REVOCATIONS, sorted(revoked))
    for name in current:
        path = LIMITS / name
        value = f'max-same-clients = {accounts[name][2]}\n'.encode()
        existing = path.read_bytes() if path.exists() else None
        # The pre-heartbeat lease check must not undo the last decision
        # between syncs. Never inherit a hint across a credential change.
        use_dpd = existing == value + ANDROID_DPD if android_dpd is None else name in android_dpd
        if use_dpd and accounts[name][2] == 1 and name not in revoked:
            value += ANDROID_DPD
        if existing != value:
            atomic_write(path, value)
    if previous != current:
        atomic_write(PASSWD, ''.join(line + '\n' for line in current.values()).encode())
    for path in LIMITS.iterdir():
        if path.name not in current:
            path.unlink()
    if revoked and command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode == 0:
        revoke = runpy.run_path(TRAFFIC)['revoke_accounts']
        pending = revoke(revoked, lambda args, timeout: command(*args, timeout=timeout, check=False),
                         invalidate=changed, budget=4)
        if pending:
            write_json(REVOCATIONS, sorted(pending))
            if pending.intersection(reset_users):
                raise RuntimeError('Waiting for revoked node sessions to close before resetting traffic.')
            return
    REVOCATIONS.unlink(missing_ok=True)


def backup_before_traffic_restore(database):
    """Keep the last pre-restore node ledger separate from the reporting database."""
    # The caller holds BEGIN IMMEDIATE. Use a separate reader so SQLite can
    # include committed WAL pages without backing up its own write transaction.
    with tempfile.TemporaryDirectory(dir=database.parent, prefix='.usage-') as folder:
        copy = Path(folder) / 'traffic.db'
        with closing(sqlite3.connect(database, timeout=5)) as source, closing(sqlite3.connect(copy)) as target:
            source.backup(target)
            target.execute('PRAGMA journal_mode=DELETE')
            if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Node traffic safety copy failed integrity verification.')
        os.chmod(copy, 0o600)
        os.replace(copy, database.with_name('traffic-before-restore.db'))


def reconcile_usage(reply, accounts, deadline):
    """Fence old sessions before new credentials, committing the generation with the counters."""
    epoch, resets = reply.get('usage_epoch', ''), reply.get('usage_resets', {})
    if not epoch and not resets:
        return False
    valid = lambda key: isinstance(key, str) and re.fullmatch(r'[0-9a-f]{32}', key)
    if ((epoch != '' and not valid(epoch)) or not isinstance(resets, dict)
            or not all(USER.fullmatch(name) and valid(key) for name, key in resets.items())):
        raise ValueError('Invalid node traffic generation.')
    traffic = runpy.run_path(TRAFFIC)
    # Keep these markers with the node SQLite file, not in /run. A reboot or
    # failed usage upload must not reset traffic a second time.
    database = CONFIG.parent / 'traffic.db'
    tables = ('usage', 'client_history', 'device_history', 'parallel_history', 'active_devices')
    with closing(sqlite3.connect(database, timeout=5)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS node_usage_scope (id INTEGER PRIMARY KEY, epoch TEXT, resets TEXT)')
        saved = db.execute('SELECT epoch, resets FROM node_usage_scope WHERE id=1').fetchone()
        old_epoch, previous = (saved[0], json.loads(saved[1])) if saved else ('', {})
        affected = {name for name, key in resets.items() if key != previous.get(name)}
        if epoch != old_epoch:
            affected.update(accounts)
            affected.update(line.split(':', 1)[0] for line in PASSWD.read_text().splitlines())
            traffic['ensure_tables'](db)
            for table in tables:
                affected.update(name for name, in db.execute(f'SELECT DISTINCT username FROM {table}'))
        elif not affected and resets == previous:
            return False
    if affected:
        # Keep unaffected accounts usable if disconnection or SQLite fails and
        # retry next sync. Never hold a SQLite write lock across occtl calls.
        safe = {name: record for name, record in accounts.items() if name not in affected}
        write_json(SNAPSHOT, {'revision': '', 'accounts': safe, 'deadline': deadline})
        apply_accounts(safe, reset_users=affected)
    with closing(sqlite3.connect(database, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if epoch != old_epoch and any(db.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone() for table in tables):
            backup_before_traffic_restore(database)
        traffic['ensure_tables'](db)
        for name in affected:
            traffic['reset_customer_usage'](db, name)
        db.execute('INSERT OR REPLACE INTO node_usage_scope VALUES (1, ?, ?)', (epoch, json.dumps(resets)))
    return bool(affected)


def boot_seconds():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def tunnel_sample(interfaces, root=Path('/sys/class/net')):
    """TUN counters only. A recycled interface must start a fresh measurement."""
    current = {}
    for index, name in interfaces:
        if not re.fullmatch(r'vpns[0-9]{1,10}', name):
            continue
        dev = root / name
        try:
            if int((dev / 'ifindex').read_text()) != index or not (dev / 'tun_flags').is_file():
                continue
            down = int((dev / 'statistics/tx_bytes').read_text())
            up = int((dev / 'statistics/rx_bytes').read_text())
            if min(down, up) >= 0 and int((dev / 'ifindex').read_text()) == index:
                current[index] = (down, up)
        except (OSError, ValueError):
            continue
    return current


class VideoWindow:
    """Detect abrupt delivery gaps, not app identity, loss or player state."""
    def __init__(self):
        self.last = None
        self.series = {}
        self.history = []

    def advance(self, now, counters):
        elapsed = now - self.last if self.last is not None else 0
        self.last = now
        if not .75 <= elapsed <= 1.5:
            self.series = {}
            self.history = []
        current = {}
        events = active = 0
        for index, (down, up) in counters.items():
            previous = self.series.get(index)
            fast = gap = 0
            if previous and down >= previous[0] and up >= previous[1]:
                rate = (down - previous[0]) / elapsed
                # Two seconds of inbound demand after two busy seconds.
                # Ignore quiet players, counter resets and short bursts.
                if rate >= 65536:
                    fast = min(2, previous[2] + 1)
                elif rate < 4096 and up > previous[1] and (previous[2] == 2 or previous[3]):
                    gap = previous[3] + 1
                    if gap >= 2:
                        active += 1
                        events += int(gap == 2)
            current[index] = down, up, fast, gap
        self.series = current
        self.history = [(at, n) for at, n in self.history if 0 <= now - at <= 60]
        self.history.append((now, events))
        return {'at': now, 'seconds': int(now - self.history[0][0]),
                'events': sum(n for _, n in self.history), 'active': active, 'links': len(current)}


def observe_video():
    # A short lease tied to successful node sync. No persistent service,
    # customer identifiers, addresses, payload inspection or per-user history.
    folder = RUNTIME / 'video'
    window = VideoWindow()
    started = boot_seconds()
    while 0 <= (now := boot_seconds()) - started < 900:
        deadline = read_json(folder / 'lease', 0)
        if not 0 < deadline - now <= 60:
            break
        sample = window.advance(now, tunnel_sample(socket.if_nameindex()))
        write_json(folder / 'window', sample)
        time.sleep(max(.1, 1 - (boot_seconds() - now)))


def video_report(checks, summary):
    """Report only the most recent validated aggregate. Never gate admission."""
    if (checks.get('engine') or {}).get('build') != 'mobile-adaptive' or not isinstance(summary, dict):
        return
    folder = RUNTIME / 'video'
    try:
        now = boot_seconds()
        if type(summary.get('sessions')) is not int or summary['sessions'] < 1:
            (folder / 'lease').unlink(missing_ok=True)
            return
        folder.mkdir(exist_ok=True, mode=0o700)
        write_json(folder / 'lease', now + 55)
        sample = read_json(folder / 'window', {})
        if isinstance(sample, dict) and 0 <= now - sample.get('at', -10) <= 4:
            if sample['seconds'] >= 4 and sample['links'] > 0:
                checks['video'] = {key: sample[key] for key in ('seconds', 'events', 'active', 'links')}
            return
        command('systemd-run', '--quiet', '--collect', '--no-block', '--unit=userrtm-video-window',
                '-p', 'RuntimeMaxSec=920', '-p', 'Nice=10', '-p', 'NoNewPrivileges=yes',
                '-p', 'CapabilityBoundingSet=', '-p', 'ProtectSystem=strict', '-p', 'ProtectHome=yes',
                '-p', 'ReadWritePaths=/run/ocserv-node/video', '-p', 'RestrictAddressFamilies=AF_UNIX AF_NETLINK',
                '/usr/bin/python3', '-I', '/usr/local/sbin/any-node', 'observe-video', timeout=2)
    except (OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError):
        pass


def report_update():
    if not NODE_VERSION.is_file() or not UPDATE_SERVICE.is_file():
        return {}
    version = NODE_VERSION.read_text().strip()
    if not VERSION.fullmatch(version):
        return {}
    try:
        state = read_json(CONFIG.parent / 'update-status.json', {})
    except (OSError, ValueError):
        state = {}
    return {'version': version, 'update_status': state if isinstance(state, dict) else {}}


def accept_update(job, report):
    if not isinstance(job, dict) or not report:
        return
    version, run_id = job.get('version'), job.get('id')
    if not isinstance(version, str) or not VERSION.fullmatch(version) or not isinstance(run_id, str) or not UPDATE_ID.fullmatch(run_id):
        return
    if tuple(map(int, version.split('.'))) <= tuple(map(int, report['version'].split('.'))):
        return
    state = report['update_status']
    if state.get('id') == run_id and state.get('phase') in ('failed', 'installed'):
        return
    request = CONFIG.parent / 'update-request.json'
    if read_json(request, {}) != job:
        write_json(request, {'id': run_id, 'version': version})
    command('systemctl', 'start', '--no-block', 'userrtm-node-update.service', timeout=5)


ENGINE_BUILDS = ('stock', 'oneconnect', 'sleep', 'mobile', 'mobile-recovery', 'mobile-adaptive')
UBUNTU_TARGETS = {'22.04': 'ubuntu22', '24.04': 'ubuntu24', '26.04': 'ubuntu26'}
# Ubuntu 26.04 packages are validated in the lab only. Do not fetch or
# activate them on a managed node, even if a local build already exists.
CUSTOM_ENGINE_TARGETS = ('ubuntu22', 'ubuntu24')
ENGINE_LOCK = Path('/run/userrtm-node-install.lock')
ENGINE_FILES = {'VERSION', 'scripts/node-engine.py', 'scripts/node-bundle.py', 'scripts/prepare-ocserv-161.sh'}


def engine_state():
    try:
        state = read_json(CONFIG.parent / 'engine-status.json', {})
        if isinstance(state, dict) and state.get('id'):
            return {'engine_status': {'id': state['id'], 'phase': state.get('phase')}}
    except (OSError, ValueError):
        pass
    return {}


def engine_progress(run_id, phase):
    write_json(CONFIG.parent / 'engine-status.json', {'id': run_id, 'phase': phase})


def accept_engine(job, config):
    if (not isinstance(job, dict) or set(job) != {'id', 'build', 'deadline'}
            or not isinstance(job['id'], str) or not UPDATE_ID.fullmatch(job['id'])
            or job['build'] not in ENGINE_BUILDS or type(job['deadline']) is not int
            or not 0 < job['deadline'] - time.time() <= 180 or config.get('admission') is not True
            or config.get('next_host') or config.get('staged') or not has_admission_hooks()
            or NODE_VERSION.read_text().strip() != '1.8.107'):
        return
    run_id = job['id']
    if engine_state().get('engine_status', {}).get('id') == run_id:
        return
    if engine_platform() not in CUSTOM_ENGINE_TARGETS:
        engine_progress(run_id, 'platform')
        return
    engine_progress(run_id, 'running')
    try:
        # Only a fixed executable from this installation. The management
        # channel cannot supply a path, URL, environment or shell fragment.
        command('systemd-run', '--quiet', '--collect', '--no-block', '--unit=userrtm-node-engine',
                '-p', 'UMask=0077', '-p', 'Nice=10', '-p', 'RuntimeMaxSec=1680',
                '/usr/bin/python3', '-I', '/usr/local/sbin/any-node',
                'align-engine', run_id, job['build'], str(job['deadline']), timeout=6)
    except (OSError, subprocess.SubprocessError):
        engine_progress(run_id, 'launch')
        raise


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if parsed.scheme != 'https' or parsed.netloc != 'release-assets.githubusercontent.com':
            raise ValueError('Unexpected engine asset host.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def host_platform():
    # Keep arbitrary os-release contents and device identifiers out of heartbeats.
    try:
        release = platform.freedesktop_os_release()
    except (OSError, ValueError, AttributeError):
        release = {}
    series = release.get('VERSION_ID', '')
    return {'os': 'ubuntu' if release.get('ID') == 'ubuntu' else 'other',
            'release': series if isinstance(series, str) and re.fullmatch(r'[0-9]{2}\.[0-9]{2}', series) else '',
            'arch': {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(platform.machine(), 'other')}


def engine_platform(host=None):
    if host is None:
        host = host_platform()
    if host['os'] == 'ubuntu' and host['arch'] == 'amd64':
        return UBUNTU_TARGETS.get(host['release'], 'unsupported')
    return 'unsupported'


def download_engines(updater, version, revision, archive, target):
    if target not in CUSTOM_ENGINE_TARGETS:
        raise ValueError('Unsupported node platform.')
    release = updater['api_json']('releases/latest')
    name = f'ocserv-1.6.1-{target}-amd64-{revision}.tar.gz'
    base = f"https://github.com/{updater['REPO']}/releases/download/v{version}/"
    url = base + name
    asset, = [a for a in release['assets'] if a.get('name') == name]
    size = asset.get('size')
    digest = asset.get('digest')
    if (release.get('tag_name') != 'v' + version or release.get('target_commitish') != revision
            or release.get('draft') is not False or release.get('prerelease') is not False
            or asset.get('state') != 'uploaded' or asset.get('browser_download_url') != url
            or type(size) is not int or not 0 < size <= 64 * 1024 * 1024
            or not isinstance(digest, str) or not re.fullmatch('sha256:[a-f0-9]{64}', digest)):
        raise ValueError('Engine archive metadata mismatch.')
    with build_opener(ProxyHandler({}), ReleaseRedirect()).open(url, timeout=60) as response:
        payload = response.read(size + 1)
    if len(payload) != size or digest != 'sha256:' + hashlib.sha256(payload).hexdigest():
        raise ValueError('Engine archive integrity check failed.')
    atomic_write(archive, payload)


def prepare_and_align(build, directory, deadline):
    # Use the same immutable GitHub revision, published tag and completed
    # workflow checks as normal updates. Never execute a panel-supplied file.
    target = engine_platform()
    if target not in CUSTOM_ENGINE_TARGETS:
        return 'platform'
    step = 'release'
    try:
        updater = runpy.run_path(str(NODE_VERSION.with_name('update_panel.py')))
        version, revision = updater['update_candidate']()
        if version != '1.8.107' or NODE_VERSION.read_text().strip() != version:
            raise ValueError('Node release changed.')
        updater['fetch_release'](version, revision, directory, files=ENGINE_FILES)
        scripts = directory / 'scripts'
        switch = runpy.run_path(str(scripts / 'node-engine.py'))
        prefix = switch['prefix'](build)
        if not os.path.lexists(prefix):
            archive = directory / 'engines.tar.gz'
            step = 'download'
            download_engines(updater, version, revision, archive, target)
            step = 'stage'
            runpy.run_path(str(scripts / 'node-bundle.py'))['stage'](build, archive)
        step = 'verify'
        # Verify the on-disk executable and dependencies even on a busy node.
        # This command never selects a binary for the live service.
        flags = [] if build == 'stock' else ['--' + build]
        command('/bin/bash', str(scripts / 'prepare-ocserv-161.sh'), *flags, '--verify', timeout=35)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f'Engine preparation failed at {step} ({type(error).__name__})', file=sys.stderr)
        return step
    try:
        switch['idle']()
    except switch['Busy']:
        return 'busy'
    if not 0 < deadline - time.time() <= 180:
        return 'expired'
    return switch['activate'](build)


def align_engine(run_id, build, deadline):
    if (not UPDATE_ID.fullmatch(run_id) or build not in ENGINE_BUILDS or
            engine_state().get('engine_status') != {'id': run_id, 'phase': 'running'}):
        raise ValueError('Unknown engine operation.')
    result = 'failed'
    try:
        with ENGINE_LOCK.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                result = 'busy'
                return
            if not 0 < deadline - time.time() <= 180:
                result = 'expired'
                return
            with tempfile.TemporaryDirectory(prefix='node-engine-') as name:
                result = prepare_and_align(build, Path(name), deadline)
    finally:
        engine_progress(run_id, result)


def node_key_rejected(error):
    """Only the panel's explicit rejection revokes an unexpired lease."""
    if error.code != 401:
        return False
    try:
        data = error.read(1025)
        return len(data) <= 1024 and json.loads(data) == {'error': 'Invalid node credentials.'}
    except (OSError, ValueError, TypeError, RecursionError, http.client.HTTPException):
        return False


def discard_snapshot():
    SNAPSHOT.unlink(missing_ok=True)
    apply_accounts({})


@contextmanager
def sync_lock(*, defer_activation=False):
    with (RUNTIME / 'sync.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # A slow restart or rollback can outlast the timer's 40s watchdog.
            # Only the ordinary timer may skip a tick; admission still checks
            # the unmodified lease and a new sync follows in 15 seconds.
            attempt = device_attempt() if defer_activation else {}
            if attempt.get('phase') == 'running' and attempt.get('retry_after', 0) > boot_seconds():
                yield False
                return
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield True
        except Exception:
            # Include deadlines crossed during a request or validation failure.
            cached = read_json(SNAPSHOT, {})
            if cached and cached.get('deadline', 0) <= boot_seconds():
                discard_snapshot()
            raise


def sync_report(config, report):
    """Retry a transient first heartbeat once, never a code, usage or login."""
    if not config.get('staged') or config.get('reenroll') or report.get('revision'):
        return fetch(config, report)
    try:
        return fetch(config, report)
    except HTTPError as error:
        if error.code not in (502, 503, 504):
            raise
        error.close()
    except URLError as error:
        if not isinstance(error.reason, (ConnectionError, TimeoutError)):
            raise
    except (ConnectionError, TimeoutError, http.client.IncompleteRead):
        pass
    time.sleep(0.5)
    return fetch(config, report)


@lru_cache(maxsize=1)
def device_gateway_module():
    # Older updaters install a fixed set of node files. The helper shipped
    # with that same release contains the matching gateway implementation.
    module = Path(__file__).resolve().with_name('device-gateway.py')
    if module.is_file():
        return runpy.run_path(str(module))
    helper = module.with_name('ocserv-node-connectivity')
    return runpy.run_path(str(helper))['device_gateway_module']()


def device_enabled():
    return OCSERV.is_file() and str(OCSERV.parent / 'userrtm-devices/device-ca.pem') in OCSERV.read_text()



BOOT_ID = Path('/proc/sys/kernel/random/boot_id')


def device_material(config, process):
    # The public digest must match the exact, bounded CA bytes installed by
    # the gateway. The private binding must never be part of a heartbeat.
    if process is None or read_json(CONFIG, {}) != config:
        raise ValueError('Unverified device process or node registration.')
    module = device_gateway_module()
    directory = OCSERV.parent / 'userrtm-devices'
    ca = directory / 'device-ca.pem'
    if not device_private(directory, folder=True) or not device_private(ca):
        raise ValueError('Untrusted device CA file.')
    with ca.open('rb') as stream:
        data = stream.read(module['MAX_PEM_BYTES'] + 1)
    if not 0 < len(data) <= module['MAX_PEM_BYTES']:
        raise ValueError('Invalid device CA size.')
    digest = hashlib.sha256(data).hexdigest()
    binding = [process, BOOT_ID.read_text().strip(), digest,
               hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
               hashlib.sha256(OCSERV.read_bytes()).hexdigest()]
    return digest, hashlib.sha256(json.dumps(binding).encode()).hexdigest()


def applied_device_digest(config, snapshot, process):
    if (not snapshot.get('device_groups') or snapshot.get('device_gateway') != 'ready'
            or snapshot.get('deadline', 0) <= boot_seconds() or config.get('admission') is not True
            or any(config.get(k) for k in ('staged', 'reenroll', 'next_host', 'previous_pair'))):
        return None
    try:
        digest, binding = device_material(config, process)
    except (OSError, TypeError, ValueError, KeyError, ImportError, RuntimeError):
        return None
    if digest == snapshot.get('device_trust_digest') and binding == snapshot.get('device_trust_binding'):
        return digest
    return None


def apply_device_trust(config, bundle, *, manual=False, gateway_command=None, confirmed=None,
                       proven=None, process=''):
    """The sync lock is held. Do not wait behind ACME or a domain change."""
    if confirmed is not None and (not manual or gateway_command is None or bundle is None):
        raise ValueError('A busy transition requires a confirmed activation job.')
    with CONFIG.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not manual and not device_enabled():
            return {}
        if config != read_json(CONFIG, {}):
            raise RuntimeError('Node registration changed during device update.')
        if gateway_command is not None and not re.search(
                r'(?m)^[ \t]*auth[ \t]*=[ \t]*"plain\[passwd=/run/ocserv-node/ocpasswd\]"[ \t]*(?:#.*)?$',
                OCSERV.read_text()):
            # The shared gateway accepts both roles. Never opt a panel or a
            # custom password store into a detached node transition.
            raise ValueError('Device login requires the managed node password store.')
        admission = config.get('admission') is True and has_admission_hooks()
        if bundle is not None and (not admission or config.get('staged') or config.get('reenroll')
                                   or config.get('next_host')
                                   or 'DEVICE_ADMISSION = 1' not in Path(TRAFFIC).read_text().splitlines()):
            raise ValueError('Device login requires a stable node and online account checks.')
        module = device_gateway_module()

        applied = False

        def healthy():
            nonlocal applied, process
            if gateway_command is None:
                health = local_health(config)
                process = health.get('_device_process', '')
                applied = health.get('vpn_ready') is True
                return applied
            # A newly started service can be active just before its sockets
            # listen. Retry quick failures only on the detached path.
            stop = time.monotonic() + 3
            for delay in (0, 0.4, 0.8):
                if delay:
                    if time.monotonic() + delay >= stop:
                        break
                    time.sleep(delay)
                try:
                    if local_health(config).get('vpn_ready') is True:
                        return True
                except (OSError, subprocess.SubprocessError):
                    pass
            return False

        state = module['apply_gateway'](
            bundle, config_path=OCSERV, directory=OCSERV.parent / 'userrtm-devices',
            command=gateway_command or command,
            admission=admission, allow_restart=manual, gate=RUNTIME / 'engine-admission.lock',
            health=healthy, **({'confirmed': confirmed} if confirmed is not None else {}))
        if state != 'ready':
            return {}
        groups = sorted(module['validated_groups'](bundle))
        devices = {'device_gateway': 'ready', 'device_groups': groups}
        if groups:
            expected = hashlib.sha256(bundle['ca'].encode('ascii')).hexdigest()
            # A matching file alone may be left behind by a killed worker
            # between the atomic write and the HUP. Re-validate and reload
            # it once on missing proof, never restart an active gateway.
            if not applied and proven != expected:
                if process is None:
                    raise RuntimeError('Unconfirmed device service.')
                command('ocserv', '-t', '-c', str(OCSERV), timeout=8)
                command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service', timeout=5)
                command('systemctl', 'is-active', '--quiet', 'ocserv.service', timeout=3)
                if not healthy():
                    raise RuntimeError('Device gateway reload not confirmed.')
            digest, binding = device_material(config, process)
            if digest != expected:
                raise RuntimeError('Device CA file differs from the accepted bundle.')
            devices.update(device_trust_digest=digest, device_trust_binding=binding)
        return devices


def disable_device_login():
    """Withdrawal is local and remains available if the panel is unavailable."""
    with sync_lock():
        (RUNTIME / 'device-idle.json').unlink(missing_ok=True)
        if not device_enabled():
            return
        snapshot = read_json(SNAPSHOT, {})
        if snapshot:
            snapshot.pop('device_groups', None)
            snapshot.pop('device_gateway', None)
            snapshot.pop('device_trust_digest', None)
            snapshot.pop('device_trust_binding', None)
            write_json(SNAPSHOT, snapshot)
        apply_device_trust(read_json(CONFIG, {}), None, manual=True)


def valid_device_order(order, config):
    """Only an authenticated heartbeat for this exact, established endpoint."""
    if not isinstance(order, dict):
        return False
    fields = {'id', 'expires', 'host', 'port'}
    lifetime = 86400
    if 'confirmed' in order:
        # A manual restart applies only to the exact non-empty set reviewed
        # by the administrator. It cannot turn into a delayed idle request.
        fields.add('confirmed')
        lifetime = 90
        confirmed = order['confirmed']
        if not (isinstance(confirmed, dict) and set(confirmed) == {'count', 'stamp'}
                and type(confirmed['count']) is int and 1 <= confirmed['count'] <= 1_000_000
                and isinstance(confirmed['stamp'], str) and re.fullmatch('[a-f0-9]{64}', confirmed['stamp'])):
            return False
    now = time.time()
    return (set(order) == fields
            and isinstance(order['id'], str) and re.fullmatch('[a-f0-9]{32}', order['id'])
            and type(order['expires']) is int and now < order['expires'] <= now + lifetime
            and isinstance(order['host'], str) and NAME.fullmatch(order['host']) and '.' in order['host']
            and type(order['port']) is int and 1 <= order['port'] <= 65535
            and (order['host'], order['port']) == (config.get('host'), config.get('port'))
            and config.get('admission') is True and not any(
                config.get(key) for key in ('staged', 'reenroll', 'next_host', 'previous_pair'))
            and KEY.fullmatch(config.get('key', '')) and panel_origin(config['panel']) == config['panel'])


def device_idle_binding(config, *, staged=False):
    # Bind the short-lived order to the credentials, exact sync, software and
    # VPN settings without copying the node key or customer data to the job.
    if read_json(CONFIG, {}) != config:
        raise ValueError('Node registration changed.')
    paths = (CONFIG, SNAPSHOT, NODE_VERSION, BOOT_ID)
    if not staged:
        paths += (OCSERV,)
    return [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]


def device_private(path, *, folder=False):
    info = path.lstat()
    return (info.st_uid == os.geteuid() and not info.st_mode & 0o077
            and (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1))


def report_device_inventory(report):
    """Only send a count and opaque identity. A failed probe must not block password sync."""
    report['checks'].pop('device_inventory', None)
    sample = report.get('telemetry')
    sessions = sample.get('sessions') if isinstance(sample, dict) else None
    if type(sessions) is not int or sessions < 0:
        return
    try:
        result = command('occtl', '--json', 'show', 'users', timeout=1)
        if result.returncode == 0:
            inventory = device_gateway_module()['activation_inventory'](json.loads(result.stdout))
            if inventory['count'] == sessions:
                report['checks']['device_inventory'] = inventory
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError, subprocess.SubprocessError):
        pass


def device_sessions_match(confirmed, result=None):
    if result is None:
        result = command('occtl', '--json', 'show', 'users', timeout=3)
    if result.returncode:
        return False
    rows = json.loads(result.stdout)
    if confirmed is None:
        return rows == []
    return device_gateway_module()['activation_inventory'](rows) == confirmed


def device_attempt():
    path = RUNTIME / 'device-attempt.json'
    try:
        if device_private(path) and path.stat().st_size <= 4096:
            attempt = read_json(path, {})
            if (isinstance(attempt, dict) and attempt.get('phase') in ('running', 'failed', 'done')
                    and isinstance(attempt.get('order'), dict)
                    and isinstance(attempt['order'].get('id'), str)
                    and re.fullmatch('[a-f0-9]{32}', attempt['order']['id'])
                    and type(attempt.get('retry_after')) in (int, float)
                    and 0 <= attempt['retry_after'] < float('inf')):
                return attempt
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        pass
    # A damaged attempt record is not a license to retry a restart. Never
    # let it break ordinary account synchronization or admission, either.
    return {'phase': 'invalid'}


def device_attempt_blocked(order):
    prior = device_attempt()
    return (prior.get('phase') == 'invalid' or prior.get('order', {}).get('id') == order['id']
            or boot_seconds() < prior.get('retry_after', 0))


def save_device_attempt(order, phase):
    write_json(RUNTIME / 'device-attempt.json', {
        'order': order, 'phase': phase, 'retry_after': boot_seconds() + 300,
        'registration': hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
    })


def report_device_failure(config, checks):
    # A worker killed mid-transition can only be observed here once the sync
    # lock is released. Report just the order ID, never credentials or logs.
    attempt = device_attempt()
    try:
        if (attempt.get('phase') in ('running', 'failed') and valid_device_order(attempt['order'], config)
                and hashlib.sha256(CONFIG.read_bytes()).hexdigest() == attempt['registration']):
            checks['device_activation_failed'] = attempt['order']['id']
    except (OSError, ValueError, TypeError, KeyError):
        pass


def take_idle_ticket():
    # Always invalidate a previous ticket before doing any work. A failed
    # sync cannot leave it installed. Explicit orders retain cancel-on-sync.
    path = RUNTIME / 'device-idle.json'
    try:
        if device_private(path) and path.stat().st_size <= 4096:
            item = read_json(path, {})
            if (isinstance(item, dict) and set(item) == {'order', 'at', 'binding'}
                    and isinstance(item['order'], dict) and 'confirmed' not in item['order']
                    and type(item['at']) in (int, float)):
                return item
    except (OSError, ValueError, RecursionError):
        pass
    finally:
        path.unlink(missing_ok=True)
    return None


def queue_idle_device(config, report, reply, snapshot, refreshed, prior=None):
    """Run only at the end of an ordinary, stable sync, under its lock."""
    order = reply.get('device_activation')
    holding = 'device_activation_hold' in reply
    if holding:
        if (order or not prior or not reply['device_activation_hold']
                or prior['order'].get('id') != reply['device_activation_hold']):
            return
        order = prior['order']
    sessions = (report.get('telemetry') or {}).get('sessions')
    if (not valid_device_order(order, config) or not device_private(RUNTIME, folder=True)
            or report.get('vpn_ready') is not True or report['checks'].get('admission') is not True
            or type(sessions) is not int or reply.get('admission') is not True
            or reply.get('accounts') is not None or any(reply.get(key) for key in (
                'staged', 'pending_host', 'disconnect_sessions', 'node_update', 'engine_job', 'move_evidence'))
            or not all(snapshot.get(key) == refreshed[key] for key in ('revision', 'usage_epoch', 'usage_resets'))
            or snapshot.get('deadline', 0) <= boot_seconds() or device_enabled()
            or not has_admission_hooks() or read_json(REVOCATIONS, [])):
        return
    confirmed = order.get('confirmed')
    if (sessions != (confirmed['count'] if confirmed is not None else 0)
            or (confirmed is not None and report['checks'].get('device_inventory') != confirmed)
            or device_attempt_blocked(order)):
        return
    if not device_sessions_match(confirmed) or not valid_device_order(order, config):
        return
    # Require the normal panel authorization, even though the first start
    # trusts no device. Real issuers arrive on the next authenticated sync.
    device_gateway_module()['validated_groups'](reply['device_trust'])
    ticket = RUNTIME / 'device-idle.json'
    binding = device_idle_binding(config)
    if holding:
        # Only the lease in the snapshot may advance. Compare the original
        # snapshot before sync and require the remaining files to still match.
        now = boot_seconds()
        previous = prior['binding']
        if (now - 45 < prior['at'] <= now and previous[:1] + previous[2:] == binding[:1] + binding[2:]):
            write_json(ticket, dict(prior, binding=binding))
        return  # never spawn another worker or extend either expiry
    write_json(ticket, {'order': order, 'at': boot_seconds(), 'binding': binding})
    try:
        command('systemd-run', '--quiet', '--collect', '--no-block', '--unit=userrtm-device-node',
                '--property=UMask=0077', '--property=RuntimeMaxSec=300', '--property=Restart=no',
                '/usr/bin/python3', '-I', '/usr/local/sbin/any-node', 'activate-idle-device', timeout=3)
    except (OSError, subprocess.SubprocessError):
        ticket.unlink(missing_ok=True)
        save_device_attempt(order, 'failed')
        raise


class DeviceDeferred(Exception):
    """The gateway can restore its staged files without restarting."""


def activate_idle_device():
    """Separate from sync's watchdog. No account, network or update actions."""
    ticket = RUNTIME / 'device-idle.json'
    if not device_private(RUNTIME, folder=True):
        return
    with ENGINE_LOCK.open('a') as install, (RUNTIME / 'sync.lock').open('a') as lock:
        fcntl.flock(install, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # systemd-run is asynchronous. Let the scheduling heartbeat exit.
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not ticket.exists() or not device_private(ticket) or ticket.stat().st_size > 4096:
            return
        try:
            job = read_json(ticket, {})
        except (ValueError, RecursionError):
            return
        finally:
            ticket.unlink(missing_ok=True)
        if (not isinstance(job, dict) or set(job) != {'order', 'at', 'binding'}
                or type(job['at']) not in (int, float)):
            return
        config = read_json(CONFIG, {})
        order = job.get('order')

        def fresh():
            now = boot_seconds()
            deadline = read_json(SNAPSHOT, {}).get('deadline', 0)
            return (valid_device_order(order, config) and now - 45 < job['at'] <= now
                    and type(deadline) in (float, int) and now + 330 <= deadline <= now + LEASE_SECONDS)

        if not fresh() or device_attempt_blocked(order):
            return
        confirmed = order.get('confirmed')
        if (job['binding'] != device_idle_binding(config) or device_enabled() or not device_sessions_match(confirmed)
                or local_health(config).get('vpn_ready') is not True or read_json(REVOCATIONS, [])
                or not fresh()):
            return
        fenced = False

        def guarded(*args, **kwargs):
            nonlocal fenced
            fenced = True
            result = command(*args, **kwargs)
            # Recheck under both configuration and admission locks, after
            # potentially slow health checks and before writing the policy.
            if args[0] == 'occtl' and (not device_sessions_match(confirmed, result) or not fresh()
                                      or job['binding'] != device_idle_binding(config)
                                      or read_json(REVOCATIONS, [])):
                raise DeviceDeferred
            # Last staged test under the admission fence. A refusal here
            # rolls back the files, before the gateway attempts a restart.
            if args == ('ocserv', '-t', '-c', str(OCSERV)) and (
                    not device_sessions_match(confirmed) or not fresh() or read_json(REVOCATIONS, [])
                    or job['binding'][:-1] != device_idle_binding(config, staged=True)):
                raise DeviceDeferred
            return result

        # A failed restart/rollback must never loop on subsequent heartbeats.
        # The gateway locks admission and checks the session set twice.
        save_device_attempt(order, 'running')
        try:
            apply_device_trust(config, {'ca': '', 'count': 0}, manual=True,
                               gateway_command=guarded, confirmed=confirmed)
        except (BlockingIOError, DeviceDeferred) as error:
            if fenced and isinstance(error, BlockingIOError):
                save_device_attempt(order, 'failed')
                raise
            (RUNTIME / 'device-attempt.json').unlink(missing_ok=True)
            return
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError,
                subprocess.SubprocessError):
            save_device_attempt(order, 'failed')
            raise
        save_device_attempt(order, 'done')


def synchronize(*, enable_devices=False):
    with sync_lock(defer_activation=not enable_devices) as acquired:
        if not acquired:
            return
        previous_ticket = take_idle_ticket()
        if OCSERV.is_file():
            try:
                repair_transport(if_needed=True)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(f'VPN recovery settings could not be applied: {error}', file=sys.stderr)
        config = read_json(CONFIG, {})
        registration = config.copy()
        if previous_ticket:
            try:
                if previous_ticket['binding'] != device_idle_binding(config):
                    previous_ticket = None
            except (ValueError, OSError):
                previous_ticket = None
        snapshot = read_json(SNAPSHOT, {})
        guarded_refresh = False
        if snapshot.get('deadline', 0) <= boot_seconds():
            # The online gate refuses every new login against an expired
            # snapshot. Only there can we refresh before disconnecting users.
            if snapshot.get('accounts') and config.get('admission') is True and has_admission_hooks():
                # If this process is killed, the next sync must revoke first.
                write_json(SNAPSHOT, {'deadline': 0})
                guarded_refresh = True
            else:
                discard_snapshot()
            snapshot = {}  # Never renew from a cached revision after expiry.
        else:
            apply_accounts(snapshot.get('accounts', {}))
        health, checks = heartbeat_health(config)
        process = health.pop('_device_process', '')
        update = report_update()
        host = host_platform()
        sample = collect_node_report()
        report = {'revision': snapshot.get('revision', ''), **health, **update, **engine_state(), 'telemetry': sample.get('summary'),
                  'checks': {**checks, 'host_platform': host, 'engine_platform': engine_platform(host),
                             'admission': has_admission_hooks()}}
        # If the detached worker died between staging and restart, a file on
        # disk is not evidence that the daemon accepted the new auth policy.
        # Keep password synchronization active and require an idle withdrawal
        # before opting in again, without automatically restarting anything.
        enabled = device_enabled()
        interrupted = enabled and device_attempt().get('phase') in ('running', 'failed', 'invalid')
        device_status = 'off'
        if enable_devices:
            if interrupted:
                raise RuntimeError('Inspect the interrupted activation and disable device login before retrying.')
            device_status = 'pending'
        elif enabled:
            device_status = 'ready' if not interrupted and snapshot.get('device_gateway') == 'ready' else 'error'
        report['checks']['device_trust_capable'] = True
        report['checks'].pop('device_trust_digest', None)
        proven = None
        if device_status == 'ready' and snapshot.get('device_groups'):
            proven = applied_device_digest(config, snapshot, process)
            if not proven:
                device_status = 'error'
        report['checks']['device_gateway'] = device_status
        if device_status == 'off' and report['checks']['admission'] and config.get('admission') is True:
            report_device_inventory(report)
        if device_status == 'off' or interrupted:
            report_device_failure(config, report['checks'])
        listeners = [report['checks'].get(key) for key in ('tcp', 'udp')]
        if False in listeners or (report['checks'].get('listener_probe') is True and not all(listeners)):
            report['vpn_ready'] = False
        video_report(report['checks'], report['telemetry'])
        if report['checks']['admission'] and not config.get('admission'):
            # Seed sessions already active when upgrading before enabling new
            # admission checks. A partial inventory is retried on the next sync.
            inventory = sample.get('usage', {})
            workers = {}
            for name, row in inventory.get('users', {}).items():
                ids = {key.partition(':')[0] for key in row.get('session_keys', [])}
                # A complete PID inventory is sufficient to reserve existing slots,
                # just as on the panel. Never use these bare IDs to close sessions.
                ids.update(row.get('untimed_workers', []))
                if len(ids) != row.get('sessions', 0):
                    report['checks']['admission'] = False
                    break
                if ids:
                    workers[name] = sorted(ids)
            if not inventory.get('available'):
                report['checks']['admission'] = False
            elif report['checks']['admission']:
                report['checks']['initial_workers'] = workers
        if proven and report.get('vpn_ready') is True and report['checks']['admission'] is True:
            report['checks']['device_trust_digest'] = proven
        started = boot_seconds()
        try:
            reply = sync_report(config, report)
        except HTTPError as exc:
            with exc:
                rejected = node_key_rejected(exc)
            if rejected:
                discard_snapshot()
                if config.get('staged') and not config.get('reenroll'):
                    write_json(CONFIG, {**config, 'reenroll': True})
            raise
        if not isinstance(reply, dict) or (guarded_refresh and reply.get('admission') is not True):
            raise ValueError('Invalid node sync response.')
        if (reply['host'], reply['port']) != (config['host'], config['port']):
            if reply['host'] != config.get('next_host') or reply['port'] != config['port']:
                raise ValueError('The panel node address changed. Re-enroll this server.')
            config['host'] = config.pop('next_host')
            config.pop('previous_pair', None)
            write_json(CONFIG, config)
        revision, accounts = reply['revision'], reply['accounts']
        if not isinstance(revision, str) or not REVISION.fullmatch(revision):
            raise ValueError('Invalid VPN account snapshot revision.')
        if accounts is None:
            if revision != snapshot.get('revision'):
                raise ValueError('The panel did not send the requested VPN account snapshot.')
            accounts = snapshot['accounts']
        else:
            validate_accounts(accounts, revision)
        if reconcile_usage(reply, accounts, 0 if guarded_refresh else started + LEASE_SECONDS):
            sample = {}  # Collected before this reset. Wait for the next clean sample.
        if config.get('staged') and reply.get('staged') is not True:
            config.pop('staged')
            config.pop('reenroll', None)
            write_json(CONFIG, config)
        # A panel can still remember an earlier enrollment after local recovery.
        # Only enable the gate after sending a complete bootstrap inventory.
        if reply.get('admission') is True and report['checks']['admission'] and not config.get('admission'):
            config['admission'] = True
            write_json(CONFIG, config)
        elif 'admission' not in reply and config.get('admission'):
            # A successfully authenticated rollback to a legacy panel. A
            # transport failure never reaches this point or disables the gate.
            config.pop('admission')
            write_json(CONFIG, config)
        android_dpd = android_dpd_targets(sample.get('usage'), accounts)
        if guarded_refresh:
            # Keep the gate closed until old credentials and limits are replaced.
            apply_accounts(accounts, android_dpd=android_dpd)
        refreshed = {'revision': revision, 'accounts': accounts, 'deadline': started + LEASE_SECONDS,
                     'usage_epoch': reply.get('usage_epoch', ''), 'usage_resets': reply.get('usage_resets', {})}
        # Keep the existing snapshot visible during a routine, unchanged
        # refresh. The online proof and its original deadline still apply.
        # Changed account revisions are fenced before any trust work.
        stable = (device_status == 'ready' and snapshot.get('revision') == revision
                  and reply.get('admission') is True and not guarded_refresh
                  and snapshot.get('usage_epoch') == refreshed['usage_epoch']
                  and snapshot.get('usage_resets') == refreshed['usage_resets'])
        if not stable:
            write_json(SNAPSHOT, refreshed)
        if not guarded_refresh:
            apply_accounts(accounts, android_dpd=android_dpd)
        if device_status != 'off' and not interrupted:
            # A missing manifest (including panel rollback) withdraws all
            # device grants. Publish fresh grants only after ocserv validation.
            # A failed device update must never prevent revocations, password
            # sync or traffic accounting for all of the other customers.
            bundle = reply.get('device_trust') if reply.get('admission') is True else None
            try:
                if enable_devices and bundle is None:
                    raise ValueError('The panel did not authorize device login on this node.')
                devices = apply_device_trust(config, bundle, manual=enable_devices, proven=proven,
                                             process=process)
                if not devices and enable_devices:
                    raise RuntimeError('Device login is not active.')
                if enable_devices and not enabled:
                    (RUNTIME / 'device-attempt.json').unlink(missing_ok=True)
            except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError,
                    subprocess.SubprocessError) as error:
                devices = {}
                if enable_devices:
                    raise RuntimeError('Device login activation failed. Verify the panel, idle sessions, '
                                       'VPN configuration and service health.') from error
                print(f'Device login unavailable ({type(error).__name__}). Password sync retained.', file=sys.stderr)
            if devices or stable:
                write_json(SNAPSHOT, {**refreshed, **devices})
        requested = reply.get('disconnect_sessions')
        if isinstance(requested, dict) and requested and all(isinstance(keys, list) for keys in requested.values()):
            try:
                disconnect = runpy.run_path(TRAFFIC)['disconnect_sessions']
                disconnect(requested)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                print(f'Session reset could not be completed: {error}', file=sys.stderr)
        if reply.get('customer_usage') and sample.get('usage'):
            try:
                usage = dict(sample['usage'])
                if reply.get('usage_ticket'):
                    usage['usage_ticket'] = reply['usage_ticket']
                if reply.get('move_evidence') is True:
                    add_move_evidence(usage)
                fetch(config, usage, action='usage')
            except (OSError, ValueError, http.client.HTTPException) as error:
                # The heartbeat was accepted. An interrupted usage reply may
                # already have consumed its single-use ticket, so never replay.
                print(f'Customer usage report failed: {type(error).__name__}', file=sys.stderr)
        try:
            if reply.get('node_update'):
                accept_update(reply['node_update'], update)
            elif reply.get('engine_job'):
                accept_engine(reply['engine_job'], config)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f'Node update service could not be started: {error}', file=sys.stderr)
        if (config.get('next_host') and 'pending_host' in reply
                and reply['pending_host'] != config['next_host']):
            try:
                rollback_domain(config)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                print(f'Could not restore the previous node certificate: {error}', file=sys.stderr)
        if ((reply.get('device_activation') or reply.get('device_activation_hold'))
                and device_status == 'off' and not guarded_refresh
                and config == registration):
            try:
                queue_idle_device(config, report, reply, snapshot, refreshed, previous_ticket)
            except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError,
                    subprocess.SubprocessError) as error:
                print(f'Device login deferred ({type(error).__name__}).', file=sys.stderr)


def initial_certificate_config(cert, key, port):
    text = f"""auth = "plain[passwd={PASSWD}]"
tcp-port = {port}
udp-port = {port}
run-as-user = nobody
run-as-group = nogroup
socket-file = /run/ocserv-socket
server-cert = {cert}
server-key = {key}
device = vpns
max-clients = 1024
max-same-clients = 1
config-per-user = {LIMITS}/
ipv4-network = 10.20.30.0/24
keepalive = 30
switch-to-tcp-timeout = 25
try-mtu-discovery = false
compression = false
dns = 1.1.1.1
dns = 8.8.8.8
route = default
tunnel-all-dns = true
use-occtl = true
connect-script = {TRAFFIC}
disconnect-script = {TRAFFIC}
"""
    return runpy.run_path(TRAFFIC)['recovery_config'](text)


def certificate_config(original, cert, key, port, active):
    # The Ubuntu package supplies an inactive sample ocserv.conf on first install.
    # An enrolled node already using our accounts or hooks must keep its settings.
    section = re.search(r'(?m)^[ \t]*\[', original)
    end = section.start() if section else len(original)
    header = original[:end]
    managed = any(marker in line for line in header.splitlines()
                  if not line.lstrip().startswith(('#', ';'))
                  for marker in (f'passwd={PASSWD}', str(LIMITS), str(TRAFFIC)))
    if not managed:
        if active:
            raise ValueError('Refusing to overwrite an active unmanaged ocserv configuration.')
        return initial_certificate_config(cert, key, port), False
    for name, path in (('server-cert', cert), ('server-key', key)):
        header, count = re.subn(rf'(?mi)^[ \t]*{name}[ \t]*=[^\n]*', f'{name} = {path}', header)
        if count != 1:
            raise ValueError('This VPN configuration needs a single global certificate and key.')
    return header + original[end:], True


def certificate_service_active():
    status = command('systemctl', 'is-active', '--quiet', 'ocserv.service', check=False).returncode
    if status == 0:
        return True
    if status == 3 and command('systemctl', 'show', '-p', 'ActiveState', '--value',
                               'ocserv.service').stdout.strip() in ('inactive', 'failed'):
        return False
    raise RuntimeError('Cannot determine the VPN service state. Certificate change cancelled.')


def certificate_boot_state():
    state = command('systemctl', 'show', '-p', 'UnitFileState', '--value', 'ocserv.service').stdout.strip()
    if state not in ('enabled', 'disabled'):
        raise RuntimeError('Cannot safely restore the VPN boot state. Certificate change cancelled.')
    return state


def restore_certificate_service(original, mode, boot, start_attempted):
    # Restore the profile before reloading. An error in one rollback step
    # must not suppress the other independent steps on a stopped node.
    errors = []
    try:
        if original is None:
            OCSERV.unlink(missing_ok=True)
        else:
            atomic_write(OCSERV, original, mode)
    except OSError:
        errors.append('configuration')
    if boot is None:  # Running before the change. Never restart live workers.
        if not errors:
            try:
                if certificate_service_active():
                    command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')
                else:
                    command('systemctl', 'start', 'ocserv.service', timeout=35)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                errors.append('reload')
    else:
        for action, needed in [('stop', start_attempted), ('disable', boot == 'disabled')]:
            if needed:
                try:
                    command('systemctl', action, 'ocserv.service', timeout=35)
                except (OSError, subprocess.SubprocessError):
                    errors.append(action)
    try:
        if certificate_service_active() != (boot is None) or (boot is not None and certificate_boot_state() != boot):
            errors.append('state')
    except (OSError, RuntimeError, subprocess.SubprocessError):
        errors.append('state')
    if errors:
        raise RuntimeError('VPN certificate rollback incomplete. Check ' + ', '.join(errors) + '.')


def certificate(config, files, *, also_cover=None, single=False, rollback=False, check_intent=None):
    host, port = config['host'], config['port']
    if single and (files or also_cover or config.get('next_host')):
        raise ValueError('Wait for the panel to confirm the new hostname before retiring the old one.')
    if files is None:
        # Run in the terminal so a first-time email prompt can read stdin.
        email = subprocess.check_output((CONNECTIVITY, '--acme-email'), text=True).strip()
        options = ['--force-renewal'] if single else ['--keep-until-expiring']
        if also_cover:
            options = ['--expand', '-d', also_cover]
        command('certbot', 'certonly', '--standalone', '--non-interactive', '--agree-tos', *options,
                '--email', email, '--cert-name', host, '-d', host, timeout=180)
        lineage = Path('/etc/letsencrypt/live') / host
        files = [lineage / 'fullchain.pem', lineage / 'privkey.pem']
    cert, key = map(lambda path: str(Path(path).absolute()), files)
    if any(not re.fullmatch(r'/[A-Za-z0-9_./-]+', path) for path in (cert, key)):
        raise ValueError('Use certificate and key paths without spaces or special characters.')
    validator = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    validator.load_cert_chain(cert, key, password=lambda: '')
    leaf, end, _ = Path(cert).read_text().partition('-----END CERTIFICATE-----')
    expected = hashlib.sha256(ssl.PEM_cert_to_DER_cert(leaf + end)).hexdigest()
    command('openssl', 'verify', '-purpose', 'sslserver', '-verify_hostname', host, '-untrusted', cert, cert)
    if also_cover:
        command('openssl', 'verify', '-purpose', 'sslserver', '-verify_hostname', also_cover, '-untrusted', cert, cert)
    if check_intent:
        # A long ACME request may outlive the pending operation.
        check_intent()
    original = OCSERV.read_bytes() if OCSERV.exists() else None
    active = certificate_service_active()
    text, managed = certificate_config((original or b'').decode(), cert, key, port, active)
    if rollback and not (active and managed):
        raise ValueError('The node service was stopped or replaced. Check its certificate manually.')
    # The running branch never changes enablement, including disabled-but-running nodes.
    boot = None if active else certificate_boot_state()
    original_mode = OCSERV.stat().st_mode & 0o777 if original is not None else 0o600
    prepare_runtime()
    with tempfile.NamedTemporaryFile(dir=OCSERV.parent) as stream:
        stream.write(text.encode())
        stream.flush()
        command('ocserv', '-t', '-c', stream.name)
    atomic_write(OCSERV, text.encode(), original_mode if managed else 0o600)
    # A routine manual renewal must be as gentle as a domain change. Reload
    # only the main process. Do not disconnect workers even on rollback.
    start_attempted = False
    try:
        if active:
            command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')
        else:
            if boot == 'disabled':
                command('systemctl', 'enable', 'ocserv.service')
            start_attempted = True
            command('systemctl', 'start', 'ocserv.service', timeout=35)
        deadline = time.monotonic() + 12
        while not local_health({**config, '_expected_leaf': expected})['vpn_ready']:
            if time.monotonic() >= deadline:
                raise RuntimeError('VPN health check failed. Check the served certificate, DNS SAN, chain, ports and ocserv logs.')
            time.sleep(1)
    except (Exception, KeyboardInterrupt):
        restore_certificate_service(original, original_mode, boot, start_attempted)
        raise
    print(f'SSL certificate configured for {host}. Check the node status in the main panel.')


def primary_certificate_pair():
    header = re.split(r'(?m)^[ \t]*\[', OCSERV.read_text(), maxsplit=1)[0]
    pair = []
    for field in ('server-cert', 'server-key'):
        values = re.findall(rf'(?mi)^[ \t]*{field}[ \t]*=[ \t]*"?(/[A-Za-z0-9_./-]+)"?[ \t]*$', header)
        if len(values) != 1:
            raise ValueError('Check the single active global TLS certificate and key before changing domain.')
        pair.append(values[0])
    return pair


def rollback_domain(config):
    """Only restore the managed pair we staged, never overwrite a later manual edit."""
    with CONFIG.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = read_json(CONFIG, {})
        if current.get('next_host') != config['next_host'] or not current.get('previous_pair'):
            return
        lineage = f"/etc/letsencrypt/live/{current['next_host']}"
        if primary_certificate_pair() == [lineage + '/fullchain.pem', lineage + '/privkey.pem']:
            certificate(current, current['previous_pair'], rollback=True)
        current.pop('next_host')
        current.pop('previous_pair')
        write_json(CONFIG, current)


def verify_domain_intent(current, host, change_id):
    intent = fetch(current, {}, action='intent')
    if (intent.get('pending') is not True or intent.get('host') != host or intent.get('current') != current['host']
            or not isinstance(intent.get('id'), str) or not UPDATE_ID.fullmatch(intent['id'])
            or change_id is not None and change_id != intent['id']):
        raise ValueError('This domain request is stale or belongs to another node. Copy the current panel command.')
    return intent['id']


def add_domain(host, change_id=None):
    host = host.strip().lower()
    current = read_json(CONFIG, {})
    if (len(host) > 253 or '.' not in host or re.fullmatch(r'[0-9.]+', host)
            or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                   for label in host.split('.')) or host == current['host'] or current.get('staged')
            or current.get('next_host')):
        raise ValueError('Enter the new node domain staged in the panel.')
    # Keep a certificate valid for the published hostname throughout the
    # transition. Only an authenticated sync may change the local primary name.
    intent = verify_domain_intent(current, host, change_id)
    old_pair = primary_certificate_pair()
    certificate({**current, 'host': host}, None, also_cover=current['host'],
                check_intent=lambda: verify_domain_intent(current, host, intent))
    current = read_json(CONFIG, {})
    current['next_host'] = host
    current['previous_pair'] = old_pair
    write_json(CONFIG, current)
    print('Confirm the verified address in the panel. Keep both DNS names until the next successful sync.')


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)
    enroll = sub.add_parser('enroll')
    enroll.add_argument('--preflight', action='store_true')
    enroll.add_argument('origin', nargs='?')
    for action in ('prepare', 'sync', 'enable-telemetry', 'repair-transport', 'observe-video',
                   'activate-idle-device'):
        sub.add_parser(action)
    devices = sub.add_parser('device-login', help='Opt in or out of device login. Requires zero VPN sessions.')
    mode = devices.add_mutually_exclusive_group(required=True)
    mode.add_argument('--enable', action='store_true')
    mode.add_argument('--disable', action='store_true')
    align = sub.add_parser('align-engine')
    align.add_argument('run_id')
    align.add_argument('build', choices=ENGINE_BUILDS)
    align.add_argument('deadline', type=int)
    cert = sub.add_parser('certificate')
    cert.add_argument('--files', nargs=2, metavar=('FULLCHAIN', 'KEY'))
    cert.add_argument('--single', action='store_true', help='Renew only the approved primary name after a domain change.')
    domain = sub.add_parser('add-domain')
    domain.add_argument('host')
    domain.add_argument('--change-id', help='Pending domain request ID shown by the panel.')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise ValueError('Run this command as root.')
    if args.action == 'enroll':
        enrollment(args.preflight, args.origin)
    elif args.action == 'prepare':
        prepare_runtime()
    elif args.action == 'sync':
        prepare_runtime()
        synchronize()
        if sys.stdout.isatty():
            print('Node sync succeeded. Check the node status in the panel.')
    elif args.action == 'activate-idle-device':
        activate_idle_device()
    elif args.action == 'device-login':
        prepare_runtime()
        if args.enable:
            synchronize(enable_devices=True)
            print('Device login configured. Verify a client connection before expanding deployment.')
        else:
            disable_device_login()
            print('Device login disabled.')
    elif args.action == 'observe-video':
        observe_video()
    elif args.action == 'align-engine':
        align_engine(args.run_id, args.build, args.deadline)
    elif args.action == 'repair-transport':
        repair_transport()
    elif args.action == 'enable-telemetry':
        enable_telemetry()
    else:
        with CONFIG.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.action == 'add-domain':
                add_domain(args.host, args.change_id)
            else:
                certificate(read_json(CONFIG, {}), args.files, single=args.single)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        print(error.stderr.strip() or f'{error.cmd[0]} failed.', file=sys.stderr)
        sys.exit(1)
    except (HTTPError, OSError, RuntimeError, ValueError, KeyError, sqlite3.Error, subprocess.TimeoutExpired) as error:
        print(f'Node operation failed: {error}', file=sys.stderr)
        sys.exit(1)
