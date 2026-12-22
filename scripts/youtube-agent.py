#!/usr/bin/python3 -I
"""Optional UserrTM AdGuard DNS service. No customer credentials are exchanged."""
import argparse
import base64
import datetime
import fcntl
import getpass
import ipaddress
import json
import os
import re
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path('/etc/userrtm-youtube')
CONFIG = ROOT / 'agent.json'
WG_KEY = ROOT / 'private'
WG_BIND = Path('/etc/wireguard/userrtm-youtube.key')
HERE = Path(__file__).resolve().parent
RUNTIME = Path('/run/userrtm-youtube')
INSTALLING = Path('/run/userrtm-youtube-installing')
MAX_RESPONSE = 256 * 1024
VERSION = '1.8.41'


def require(valid):
    if not valid:
        raise ValueError('Invalid AdGuard DNS settings.')


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            os.fchmod(out.fileno(), 0o600)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def save(path, value):
    write(path, json.dumps(value, separators=(',', ':'), allow_nan=False).encode())


def read(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_mode & 0o077:
        raise RuntimeError('Check root-only AdGuard DNS agent configuration permissions.')
    return json.loads(path.read_bytes())


def origin(value):
    require(isinstance(value, str) and value.isascii() and len(value) <= 280)
    require(not re.search(r'[\x00-\x20\x7f?#]', value))
    url = urlsplit(value)
    require(url.scheme == 'https' and url.hostname and url.path in ('', '/')
            and url.username is None and not url.netloc.endswith(':') and url.port != 0)
    host = url.hostname
    if ':' in host:
        host = f'[{ipaddress.IPv6Address(host)}]'
    else:
        require(len(host) <= 253 and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                                         for label in host.split('.')))
    return f'https://{host}' + (f':{url.port}' if url.port else '')


def public_key(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9+/]{43}=', value))
    decoded = base64.b64decode(value, validate=True)
    require(len(decoded) == 32 and any(decoded) and base64.b64encode(decoded).decode() == value)
    return value


def network_key():
    """Keep enrollment and rotation on the original file. Only wg set needs the alias."""
    if 'USERRTM_WG_KEY_BIND' not in os.environ:
        return WG_KEY
    require(os.environ['USERRTM_WG_KEY_BIND'] == '1')
    for path in (WG_KEY, WG_BIND):
        require(not path.is_symlink() and path.is_file() and path.stat().st_uid == os.geteuid()
                and not path.stat().st_mode & 0o077)
    require(WG_KEY.samefile(WG_BIND))
    return WG_BIND


def local_key(path):
    if not path.exists():
        private = subprocess.run(['wg', 'genkey'], check=True, timeout=5, capture_output=True).stdout
        write(path, private)
    require(path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077)
    result = subprocess.run(['wg', 'pubkey'], input=path.read_bytes(), check=True,
                            timeout=5, capture_output=True)
    return public_key(result.stdout.decode().strip())


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


TOKEN = re.compile(r'[a-f0-9]{24}\.[A-Za-z0-9_-]{43}')
ID = re.compile('[a-f0-9]{24}')
NET = ipaddress.IPv4Network('10.244.231.0/24')
ROLES = {'source': 'yt_network.py', 'exit': 'yt_exit.py'}
LEASE = 40
INTERVAL = 5


def request(panel, action, token, body):
    require(action in ('enroll', 'sync') and isinstance(token, str) and TOKEN.fullmatch(token))
    url = origin(panel) + '/api/youtube/' + action
    req = Request(url, json.dumps(body, separators=(',', ':'), allow_nan=False).encode(), {
        'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
        'Accept': 'application/json', 'Cache-Control': 'no-store',
    })
    # Never hand a credential to a redirect target or an inherited proxy.
    with build_opener(ProxyHandler({}), NoRedirects()).open(req, timeout=4) as response:
        require(response.status == 200 and response.geturl() == url)
        payload = response.read(MAX_RESPONSE + 1)
    require(len(payload) <= MAX_RESPONSE)
    reply = json.loads(payload)
    require(isinstance(reply, dict))
    return reply


def public_ip(value):
    require(isinstance(value, str))
    ip = ipaddress.IPv4Address(value)
    require(ip.is_global and not ip.is_multicast and not ip.is_reserved
            and value != '168.63.129.16' and value == str(ip))
    return value


def private_ip(value):
    require(isinstance(value, str))
    ip = ipaddress.IPv4Address(value)
    require(ip in NET and 2 <= ip.packed[-1] <= 254 and value == str(ip))
    return value


def validate(config, identity):
    require(isinstance(config, dict) and config.get('role') in ROLES and config['role'] == identity['role'])
    exit_id = config.get('exit_id')
    require(isinstance(exit_id, str) and ID.fullmatch(exit_id)
            and exit_id == identity.get('exit_id', exit_id))
    base = {'enabled', 'role', 'exit_id'}
    require(type(config.get('enabled')) is bool)
    if not config['enabled']:
        require(set(config) == base)
        return config
    require(type(config.get('port')) is int and 1024 <= config['port'] <= 65535)
    base |= {'port', 'ip'}
    if config['role'] == 'source':
        require(set(config) == base | {'endpoint', 'peer_key', 'users'})
        private_ip(config['ip'])
        public_ip(config['endpoint'])
        require(public_key(config['peer_key']) != identity['public_key'])
        users = config['users']
        require(isinstance(users, list) and 1 <= len(users) <= 32 and
                all(isinstance(u, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,32}', u) for u in users)
                and len(set(users)) == len(users))
    else:
        require(set(config) == base | {'peers'} and config['ip'] == str(NET[1]))
        peers = config['peers']
        require(isinstance(peers, list) and len(peers) <= 32)
        addresses, keys = set(), {identity['public_key']}
        for peer in peers:
            require(isinstance(peer, dict) and set(peer) == {'ip', 'public_key', 'endpoint'})
            public_ip(peer['endpoint'])
            ip = private_ip(peer['ip'])
            key = public_key(peer['public_key'])
            require(key not in keys and ip not in addresses)
            keys.add(key)
            addresses.add(ip)
    return config


def stage(role, panel, directory, reenroll=False):
    """Prepare a separate candidate before replacing any installed software or secrets."""
    panel = origin(panel)
    require(role in ROLES)
    old = read(CONFIG) if CONFIG.exists() else None
    if old is not None:
        require(old['panel'] == panel and old['role'] == role)
        require(WG_KEY.is_file() and not WG_KEY.is_symlink() and not WG_KEY.stat().st_mode & 0o077)
        write(directory / 'private', WG_KEY.read_bytes())
    key = local_key(directory / 'private')
    if old:
        require(old['public_key'] == key)
        if not reenroll:
            require(TOKEN.fullmatch(old['key']))
            save(directory / 'agent.json', old)
            return
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        token = getpass.getpass('Paneldeki tek kullanımlık kayıt anahtarını yapıştırın: ').strip()
    identity = {'role': role, 'public_key': key}
    reply = request(panel, 'enroll', token, identity)
    require(isinstance(reply.get('key'), str) and TOKEN.fullmatch(reply['key']) and reply['key'] != token)
    save(directory / 'agent.json', {**identity, 'panel': panel, 'key': reply['key']})


def utc_date(timestamp):
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).date()


class Meter:
    """Track actual DNS bytes, once, on this machine. Store UTC totals per exit."""
    def __init__(self, path):
        self.path = path
        self.totals = read(path) if path.exists() else {}
        if self.totals:
            require(set(self.totals) == {'date', 'day_bytes', 'month_bytes'})
            datetime.date.fromisoformat(self.totals['date'])
            require(all(type(self.totals[k]) is int and self.totals[k] >= 0
                        for k in ('day_bytes', 'month_bytes')))
            require(self.totals['day_bytes'] <= self.totals['month_bytes'])
        self.restart()

    def restart(self):
        # Both engines use counters scoped to one Network lifetime, starting at zero.
        self.rx = self.tx = 0
        self.previous = None
        self.previous_wall = None

    def sample(self, rx, tx, wall=None, mono=None):
        require(all(type(x) is int and x >= 0 for x in (rx, tx)))
        now = time.time() if wall is None else wall
        tick = time.monotonic() if mono is None else mono
        date = utc_date(now).isoformat()
        last_date = self.totals.get('date', '')
        delta_rx = rx - self.rx if rx >= self.rx else rx
        delta_tx = tx - self.tx if tx >= self.tx else tx
        delta = delta_rx + delta_tx
        # Apportion the sampling interval at a UTC boundary, including the first of a month.
        today = delta
        if self.previous_wall is not None and now > self.previous_wall and date != last_date:
            today = min(delta, int(delta * (now % 86400) / (now - self.previous_wall)))
        total = {
            'date': date,
            'day_bytes': self.totals['day_bytes'] + delta if date == last_date else today,
            'month_bytes': self.totals['month_bytes'] + delta if date[:7] == last_date[:7] else today,
        }
        if total != self.totals:
            save(self.path, total)
            self.totals = total
        elapsed = tick - self.previous if self.previous is not None else 0
        self.rx, self.tx = rx, tx
        self.previous, self.previous_wall = tick, now
        return {'day_bytes': total['day_bytes'], 'month_bytes': total['month_bytes'],
                'rx_bps': int(delta_rx * 8 / elapsed) if elapsed > 0 else 0,
                'tx_bps': int(delta_tx * 8 / elapsed) if elapsed > 0 else 0}


def empty_report(state):
    return {'state': state, 'ping_ms': None, 'sessions': 0, 'rx_bps': 0,
            'tx_bps': 0, 'day_bytes': 0, 'month_bytes': 0}


def boot_time():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Service:
    def __init__(self, identity, module):
        self.identity = identity
        self.module = module
        self.current = self.net = self.meter = None
        self.last_sync = None
        self.report = empty_report('waiting')
        self.ready = False
        self.negotiating = True
        self.fault = None
        self.module['cleanup']()
        if 'exit_id' in identity:
            self.open_meter(identity['exit_id'])

    def open_meter(self, exit_id):
        require(ID.fullmatch(exit_id))
        self.meter = Meter(ROOT / f'traffic-dns-{exit_id}.json')
        self.report.update(self.meter.sample(0, 0))

    def stop(self, *, sample=True):
        if self.net is not None:
            try:
                # A normal disable, reboot or exit change must also include bytes
                # forwarded since the last poll. Never refresh a source lease here.
                if sample and self.current:
                    if self.current['role'] == 'source':
                        rx, tx = self.module['counters']()
                    else:
                        end = self.net.tick()
                        rx, tx = end['rx_bytes'], end['tx_bytes']
                    self.report.update(self.meter.sample(rx, tx))
            except Exception:
                self.log('last counter sample unavailable')
            finally:
                self.net.close()
                self.net = self.current = None
                self.meter.restart()

    def set_config(self, config):
        if self.meter is None:
            self.open_meter(config['exit_id'])
            self.identity = {**self.identity, 'exit_id': config['exit_id']}
            save(CONFIG, self.identity)
        if not config['enabled']:
            self.stop()
            self.report['state'] = 'off'
            return
        if self.current == config:
            return
        members = 'peers' if config['role'] == 'exit' else 'users'
        if self.current and all(self.current[k] == v for k, v in config.items() if k != members):
            self.net.reconfigure(config)
        else:
            self.stop()
            self.net = self.module['Network'](config, network_key())
            self.net.start()
        self.current = config

    def observe(self, *, grace=False):
        if self.net is None:
            self.report = {**empty_report('off'), **self.meter.sample(0, 0)}
            return
        if grace and self.current['role'] == 'source':
            sample = self.net.tick(admit=False)
        else:
            sample = self.net.tick()
        require(sample['state'] in ('ready', 'waiting', 'fallback', 'error', 'off'))
        ping, sessions = sample['ping_ms'], sample['sessions']
        require((ping is None or type(ping) is int and 0 <= ping <= 60000) and
                type(sessions) is int and 0 <= sessions <= 100000)
        self.report = {'state': sample['state'], 'sessions': sessions, 'ping_ms': ping,
                       **self.meter.sample(sample['rx_bytes'], sample['tx_bytes'])}

    def log(self, fault):
        if fault != self.fault:
            print(f'AdGuard DNS: {fault or "synchronized"}', file=sys.stderr, flush=True)
            self.fault = fault

    def fail(self, reason):
        self.log(reason)
        self.stop(sample=False)
        self.last_sync = None
        self.report.update(state='error', sessions=0, ping_ms=None, rx_bps=0, tx_bps=0)

    def cycle(self):
        cfg = self.identity
        report = {'role': cfg['role'], 'public_key': cfg['public_key'], 'version': VERSION,
                  'dns_only': True, **self.report}
        # Pairing is deliberately two-phase. The old token is still valid during
        # validation. Confirm the new one only after the installer has committed.
        if self.negotiating or (report['state'] == 'off' and INSTALLING.exists()):
            report['state'] = 'waiting'
        try:
            reply = request(cfg['panel'], 'sync', cfg['key'], report)
        except (OSError, HTTPError) as exc:
            revoked = isinstance(exc, HTTPError) and exc.code in (401, 403, 410)
            if revoked or self.last_sync is None or boot_time() - self.last_sync >= LEASE:
                self.fail('registration rejected' if revoked else 'panel lease expired')
                return
            self.log('panel unreachable, temporary lease')
            self.observe(grace=True)
            return
        config = validate(reply.get('config'), cfg)
        self.negotiating = False
        self.set_config(config)
        self.last_sync = boot_time()
        self.observe()
        self.log(None)
        self.ready = True


def notify(message):
    where = os.environ.get('NOTIFY_SOCKET')
    if where:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect('\0' + where[1:] if where.startswith('@') else where)
            sock.send(message.encode('ascii'))


def run_service(info, module):
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    service = Service(info, module)
    announced = False
    try:
        while not stop.is_set():
            started = boot_time()
            try:
                service.cycle()
            except Exception:
                # The engine is transactional. Do not retain an invalid authorization
                # or pass an untrusted reply to journald, even on a failed cleanup.
                service.fail('could not verify or apply settings')
            if not announced:
                if service.ready:
                    notify('READY=1')
                    announced = True
                elif INSTALLING.exists():
                    raise RuntimeError('First synchronization failed.')
            if announced:
                notify('WATCHDOG=1')
            stop.wait(max(0.5, INTERVAL - (boot_time() - started)))
    finally:
        service.stop()


def main():
    os.umask(0o077)
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin', LC_ALL='C')
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest='action', required=True)
    for name in ('check', 'stage'):
        add = actions.add_parser(name)
        add.add_argument('role', choices=ROLES)
        add.add_argument('panel')
        if name == 'stage':
            add.add_argument('directory', type=Path)
            add.add_argument('--reenroll', action='store_true')
    actions.add_parser('serve')
    actions.add_parser('cleanup')
    args = parser.parse_args()
    require(os.geteuid() == 0)
    if args.action == 'check':
        panel = origin(args.panel)
        if CONFIG.exists():
            old = read(CONFIG)
            require(old['role'] == args.role and old['panel'] == panel)
        module = runpy.run_path(str(HERE / ROLES[args.role]))
        require('cleanup' in module and 'Network' in module)
        return
    if args.action == 'stage':
        stage(args.role, args.panel, args.directory, args.reenroll)
        return
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    with (RUNTIME / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = read(CONFIG)
        module = runpy.run_path(str(HERE / ROLES[info['role']]))
        if args.action == 'cleanup':
            module['cleanup']()
            return
        require(WG_KEY.is_file() and local_key(WG_KEY) == info['public_key'])
        # Check the service mount even on a disabled pilot so a bad unit
        # fails before READY and the installer rolls back the previous files.
        network_key()
        require(TOKEN.fullmatch(info['key']) and origin(info['panel']) == info['panel'])
        run_service(info, module)


if __name__ == '__main__':
    try:
        main()
    except HTTPError as exc:
        sys.exit(f'Panel HTTPS {exc.code}. Adresi ve kayıt anahtarını kontrol edin.')
    except Exception as exc:
        sys.exit(f'AdGuard DNS hizmeti başlatılamadı ({type(exc).__name__}). Panel adresini, rolü ve yerel ayarları kontrol edin.')
