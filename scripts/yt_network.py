"""A private DNS transport for explicitly selected ocserv users.

Only VPN DNS requests can be redirected. No domain tracking, packet routing
or forwarding takes place over this interface. The old service and interface
names are retained for in-place upgrades and cleanup after interrupted starts.
"""
import base64
import collections
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import struct
import subprocess
import tempfile
import time

CONFIG = Path('/etc/ocserv/ocserv.conf')
SMART = Path('/etc/ocserv-panel/dns-routing.json')
STATE = Path('/run/userrtm-yt-source.json')
PILOT = Path('/etc/userrtm-tiran-dns/pilot.json')
PILOT_STATUS = Path('/run/userrtm-tiran-dns.json')
ADGUARD_PORT = 30553
IPV4 = Path('/proc/sys/net/ipv4')
IPV6 = Path('/proc/sys/net/ipv6')
WG = 'uyt-source'
TABLE = 'uyt_source'
SUBNET = ipaddress.IPv4Network('10.244.231.0/24')
EXIT = '10.244.231.1'
ROUTE, PRIO = '41986', 108
MARK, DNS_MARK = '0x41ca5198', '0x41ca5197'
PORT = 30680


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def run(*argv, data=None, timeout=5, check=True):
    proc = subprocess.run(argv, capture_output=True, input=data, text=True, timeout=timeout,
                          env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C'})
    if check and proc.returncode:
        # Never pass usernames, DNS packets, or key data to a status report.
        error = f'{argv[0]} failed ({proc.returncode})'
        if argv[0] == 'nft' and data and proc.stderr:
            # Local diagnostics for rule syntax/version failures. The agent reports
            # only a generic failure and never relays command output to the panel.
            error += ' ' + proc.stderr.splitlines()[0][:160]
        raise RuntimeError(error)
    return proc


def ipj(*args):
    return json.loads(run('ip', '-j', '-4', *args).stdout)


def occtl():
    return json.loads(run('occtl', '--json', 'show', 'users', timeout=3).stdout)


def sessions(usernames):
    """Match both the real P2P interface index and virtual /32. Never use row['IP']."""
    rows = [r for r in occtl() if r.get('State') == 'connected']
    selected = [r for r in rows if r.get('Username') in usernames]
    if not selected:
        return []
    unique = {key: collections.Counter(str(r.get(key)) for r in rows)
              for key in ('Device', 'ID', 'IPv4')}
    # Two netlink dumps per refresh, independent of the number of users.
    links = {a['ifname']: a for a in ipj('addr', 'show')}
    routes = {(r.get('dev'), r.get('dst', '').split('/')[0], r.get('prefsrc'))
              for r in ipj('route', 'show', 'table', 'main')
              if r.get('type', 'unicast') == 'unicast' and not r.get('gateway') and not r.get('via')
              and ('/' not in r.get('dst', '') or r['dst'].endswith('/32'))}
    result = []
    for row in selected:
        dev = row.get('Device', '')
        if (not isinstance(dev, str) or not re.fullmatch(r'vpns[0-9]{1,10}', dev)
                or not re.fullmatch(r'[1-9][0-9]{0,9}', str(row.get('ID')))
                or any(count[str(row.get(k))] != 1 for k, count in unique.items())):
            continue
        link = links.get(dev, {})
        idx = link.get('ifindex')
        client, local = row.get('IPv4'), row.get('P-t-P IPv4')
        if (type(idx) is not int or idx < 1 or not {'UP', 'POINTOPOINT'}.issubset(link.get('flags', []))
                or not isinstance(client, str) or not isinstance(local, str) or client == local
                or len(link.get('addr_info', [])) != 1 or (dev, client, local) not in routes):
            continue
        addr = link['addr_info'][0]
        if (addr.get('family') == 'inet' and addr.get('local') == local
                and addr.get('address', addr.get('peer', '')).split('/')[0] == client
                and str(ipaddress.IPv4Address(client)) == client):
            result.append((idx, client))
    return sorted(result)


def resolvers():
    """Use one listener per configured DNS IPv4 so the chosen resolver is retained."""
    if SMART.exists() and json.loads(SMART.read_text()).get('enabled') is True:
        # Keep all per-domain rules, HTTPS upstreams and fallback in the panel's own router.
        return [('127.0.0.1', 5353)]
    result = []
    for host in re.findall(r'(?m)^\s*dns\s*=\s*([^#\s]+)', CONFIG.read_text()):
        ip = ipaddress.ip_address(host.strip('"\''))
        if ip.version == 4 and (str(ip), 53) not in result:
            result.append((str(ip), 53))
    require(0 < len(result) <= 16, 'Unsupported VPN resolver configuration')
    return result


def source_ip(value):
    ip = ipaddress.IPv4Address(value)
    require(str(ip) == value and SUBNET.network_address + 2 <= ip < SUBNET.broadcast_address,
            'Invalid tunnel address')
    return str(ip)


def validate(cfg):
    require(cfg.get('role') == 'source' and cfg.get('enabled') is True, 'Not enabled for this role')
    require(isinstance(cfg.get('exit_id'), str) and re.fullmatch('[a-f0-9]{24}', cfg['exit_id']),
            'Invalid exit identifier')
    source_ip(cfg['ip'])
    endpoint = ipaddress.IPv4Address(cfg['endpoint'])
    require(str(endpoint) == cfg['endpoint'] and endpoint.is_global and not endpoint.is_multicast
            and not endpoint.is_reserved and cfg['endpoint'] != '168.63.129.16', 'Invalid endpoint')
    require(type(cfg['port']) is int and 1024 <= cfg['port'] <= 65535, 'Invalid endpoint port')
    key = base64.b64decode(cfg['peer_key'], validate=True)
    require(len(key) == 32 and any(key) and base64.b64encode(key).decode() == cfg['peer_key'],
            'Invalid WireGuard public key')
    users = cfg['users']
    require(isinstance(users, list) and 1 <= len(users) <= 32
            and all(isinstance(u, str) and re.fullmatch('[a-zA-Z0-9_-]{1,32}', u) for u in users)
            and len(set(users)) == len(users), 'Select individual accounts')


def pilot_user(cfg):
    """Bind the initial opt-in to a specific exit/key. The panel now owns the user selection."""
    try:
        fd = os.open(PILOT, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            meta = os.fstat(f.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                    or meta.st_mode & 0o077 or meta.st_size > 4096):
                return None
            settings = json.loads(f.read(4097))
        if isinstance(settings, dict):
            user = settings.get('user')
            if (isinstance(user, str) and re.fullmatch('[a-zA-Z0-9_-]{1,32}', user)
                    and settings == {'user': user, 'exit_id': cfg['exit_id'], 'peer_key': cfg['peer_key']}):
                return user
    except (OSError, ValueError, RecursionError):
        pass
    return None


def rules(ip, servers, owner, *, pilot=False):
    dns = []
    guard = reply = ''
    if pilot:
        # Keep each original resolver as a local fallback. Its narrowly marked
        # translations can also be withdrawn on recovery, even when a client
        # reuses the same UDP source port. Never override Smart DNS rules.
        require(all(port == 53 for _, port in servers), 'Private DNS requires ordinary VPN DNS')
        local = PORT + len(servers)
        guard = f'''  ip daddr {ip} meta l4proto {{ tcp, udp }} th dport {local} ct mark {DNS_MARK} meta iif . ip saddr @filtered4 counter name "filtered_dns" accept
  ip daddr {ip} meta l4proto {{ tcp, udp }} th dport {local} drop
  ip daddr {ip} ct mark {DNS_MARK} meta iif . ip saddr @clients accept
'''
        reply = f'''  ip saddr {ip} meta l4proto {{ tcp, udp }} th sport {local} ct mark {DNS_MARK} meta oif . ip daddr @filtered4 counter name "filtered_reply"
'''
        for index, (host, _) in enumerate(servers):
            for proto in ('tcp', 'udp'):
                for members, port in (('filtered4', local), ('clients', PORT + index)):
                    dns.append(f'  meta iif . ip saddr @{members} ip daddr {host} {proto} dport 53 '
                               f'ct mark 0 ct mark set {DNS_MARK} dnat to {ip}:{port}')
    redirects = '\n'.join(dns)
    return f"""table ip {TABLE} {{
 chain owner_{owner} {{ }}
 set clients {{ typeof meta iif . ip saddr; flags timeout; timeout 30s; }}
 set filtered4 {{ typeof meta iif . ip saddr; flags timeout; timeout 30s; }}
 counter filtered_dns {{ }}
 counter filtered_reply {{ }}
 chain dns_nat {{
  type nat hook prerouting priority -110; policy accept;
{redirects}
 }}
 chain input_guard {{
  type filter hook input priority -12; policy accept;
  iifname "{WG}" ip saddr {EXIT} ip daddr {ip} ct direction reply ct state established,related accept
  iifname "{WG}" drop
  iifname "lo" ip daddr {ip} accept
{guard}  ip daddr {ip} drop
 }}
 chain guard_dns_output {{
  type filter hook output priority -10; policy accept;
  oifname != "{WG}" ip daddr {EXIT} meta l4proto {{ tcp, udp }} th dport {ADGUARD_PORT} drop
  oifname "{WG}" ip daddr {EXIT} meta l4proto {{ tcp, udp }} th dport {ADGUARD_PORT} accept
  oifname "{WG}" ip daddr {EXIT} icmp type echo-request accept
  oifname "{WG}" drop
{reply} }}
 chain forward_guard {{
  type filter hook forward priority -12; policy accept;
  iifname "{WG}" drop
  oifname "{WG}" drop
 }}
}}
"""


def lease(members, filtered):
    commands = []
    for name, enabled in (('clients', True), ('filtered4', filtered)):
        commands.append(f'flush set ip {TABLE} {name}')
        if members and enabled:
            elements = ', '.join(f'{index} . {ipaddress.IPv4Address(ip)}' for index, ip in members)
            commands.append(f'add element ip {TABLE} {name} {{ {elements} }}')
    run('nft', '-f', '-', data='\n'.join(commands)+'\n')


def counters():
    result = json.loads(run('nft', '-j', 'list', 'table', 'ip', TABLE).stdout)
    sample = {item['counter']['name']: item['counter']['bytes']
              for item in result['nftables'] if 'counter' in item}
    return sample['filtered_reply'], sample['filtered_dns']


def dns_args(ip, port, upstream):
    return ['dnsmasq', '--conf-file=/dev/null', '--keep-in-foreground', '--pid-file=',
            '--no-hosts', '--no-resolv', '--bind-interfaces', '--listen-address='+ip,
            '--port='+str(port), '--cache-size=0', '--server='+upstream[0]+'#'+str(upstream[1])]


def pilot_args(ip, port):
    # @interface constrains the DNS upstream to the private route.
    return dns_args(ip, port, (EXIT, f'{ADGUARD_PORT}@{WG}'))


def probe_answers(reply, query):
    """Read IPv4 answers for the fixed, single-question probes; never follow pointers."""
    _, flags, questions, count = struct.unpack_from('!HHHH', reply)
    if (reply[:2] != query[:2] or flags & 0xfa0f != 0x8000 or questions != 1
            or reply[12:len(query)].lower() != query[12:]):
        return set()
    offset = len(query)
    result = set()
    for _ in range(count):
        while reply[offset]:
            size = reply[offset]
            if size >= 192:
                offset += 1
                break
            if size > 63:
                return set()
            offset += size + 1
        kind, cls, _, length = struct.unpack_from('!HHIH', reply, offset + 1)
        offset += 11
        if offset + length > len(reply):
            return set()
        if kind == cls == 1 and length == 4:
            result.add(ipaddress.IPv4Address(reply[offset:offset+4]))
        offset += length
    return result


def pilot_query(ip, port, name, kind):
    question = b''.join(bytes([len(label)]) + label.encode('ascii') for label in name.split('.'))
    query = os.urandom(2) + bytes.fromhex('01000001000000000000') + question + bytes.fromhex('0000010001')
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.settimeout(1.7)
        sock.connect((ip, port))
        if kind == socket.SOCK_DGRAM:
            sock.sendall(query)
            data = sock.recv(4096)
        else:
            sock.sendall(struct.pack('!H', len(query)) + query)
            with sock.makefile('rb') as stream:
                size, = struct.unpack('!H', stream.read(2))
                if size > 4096:
                    return set()
                data = stream.read(size)
                if len(data) != size:
                    return set()
    return probe_answers(data, query)


def pilot_health(ip, port):
    try:
        sentinel = pilot_query(ip, port, 'check.tiran.test', socket.SOCK_DGRAM)
        if sentinel != {ipaddress.IPv4Address('192.0.2.89')}:
            return False
        answers = pilot_query(ip, port, 'example.org', socket.SOCK_STREAM)
        return bool(answers) and all(a.is_global and not a.is_multicast and not a.is_reserved for a in answers)
    except (OSError, struct.error, ValueError, IndexError):
        return False


def report_pilot(owner, port, active, count):
    """Boot-scoped diagnostics, with neither names nor queries."""
    state = {'owner': owner, 'port': port, 'active': active, 'sessions': count}
    try:
        with tempfile.NamedTemporaryFile(dir=PILOT_STATUS.parent, delete=False) as out:
            path = Path(out.name)
            try:
                out.write(json.dumps(state).encode())
                out.flush()
                os.replace(path, PILOT_STATUS)
            finally:
                path.unlink(missing_ok=True)
    except OSError:
        # Diagnostics must never take down customer DNS.
        return False
    return True


def ping():
    try:
        probe = run('ping', '-n', '-4', '-I', WG, '-c', '1', '-W', '1', EXIT, timeout=2, check=False)
        found = re.search(r'time[<=]([\d.]+)\s*ms', probe.stdout)
        if not probe.returncode and found:
            return round(float(found[1]))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def permits(info):
    """Use old forwarding specifications only to recover a v1.8.40 journal."""
    if info.get('dns_only') and not info.get('pilot'):
        return
    ip = info['ip']
    last = PORT + info['count'] - 1 + int(info.get('pilot', False))
    for proto in ('tcp', 'udp'):
        yield ('filter', 'INPUT', '-i', 'vpns+', '-d', ip, '-p', proto, '--dport',
               f'{PORT}:{last}', '-m', 'connmark', '--mark', DNS_MARK, '-j', 'ACCEPT')
        if info['smart']:
            # The panel blocks 5353 from non-vpns interfaces. Permit only local forwarding.
            yield ('filter', 'INPUT', '-i', 'lo', '-s', '127.0.0.1', '-d', '127.0.0.1',
                   '-p', proto, '--dport', '5353', '-j', 'ACCEPT')
    if info.get('dns_only'):
        return
    for src, dst in (('vpns+', WG), (WG, 'vpns+')):
        match = ('-i', src, '-o', dst, '-m', 'connmark', '--mark', MARK)
        yield ('filter', 'FORWARD', *match, '-j', 'ACCEPT')
        yield ('mangle', 'FORWARD', *match, '-p', 'tcp', '--tcp-flags', 'SYN,RST', 'SYN',
               '-j', 'TCPMSS', '--clamp-mss-to-pmtu')


def iptables(info, action):
    for table, chain, *rule in permits(info):
        prefix = ('iptables', '-w', '2', '-t', table)
        args = (chain, '-m', 'comment', '--comment', 'uyts-'+info['owner'], *rule)
        if action == '-D' and run(*prefix, '-C', *args, check=False).returncode == 1:
            continue
        run(*prefix, action, *args)


def policy_rules(*, legacy=False):
    yield ('priority', str(PRIO), 'oif', WG, 'lookup', ROUTE)
    if legacy:
        yield ('priority', str(PRIO+1), 'fwmark', MARK, 'lookup', ROUTE)


def forget(ip, *, dns=False, client=None):
    """Delete only the translations installed here, never a global conntrack flush."""
    selector = ('--reply-src', ip, '--mark', DNS_MARK) if dns else ('--reply-dst', ip, '--mark', MARK)
    if client:
        selector += ('--orig-src', client)
    result = run('conntrack', '-D', '-f', 'ipv4', *selector, check=False)
    # conntrack also reports exit status 1 when no entry matched.
    require(result.returncode == 0 or result.returncode == 1 and '0 flow entries' in result.stderr,
            'Cannot expire routing translations')


def preflight(ip, remote, servers, owner):
    require(not STATE.exists(), 'Source already installed')
    require(not Path('/sys/class/net', WG).exists(), 'Interface already exists')
    tables = run('nft', 'list', 'tables').stdout.splitlines()
    require(f'table ip {TABLE}' not in tables, 'Routing table already exists')
    run('conntrack', '-V')
    for link in ipj('addr', 'show'):
        for entry in link.get('addr_info', []):
            net = ipaddress.IPv4Network((entry['local'], entry['prefixlen']), strict=False)
            require(not SUBNET.overlaps(net), 'Overlapping interface address')
    for row in ipj('-N', 'route', 'show', 'table', 'all'):
        dst = row.get('dst', 'default')
        require(str(row.get('table')) != ROUTE, 'Policy table busy')
        if dst not in ('default', '0.0.0.0/0'):
            require(not ipaddress.ip_network(dst, strict=False).overlaps(SUBNET), 'Overlapping subnet')
    for row in ipj('-N', 'rule', 'show'):
        require(str(row.get('table')) != ROUTE and row.get('priority') != PRIO, 'Policy priority busy')
    route, = ipj('route', 'get', remote)
    require(route.get('type', 'unicast') == 'unicast' and route.get('dev') not in ('lo', WG, None),
            'Exit unreachable')
    run('nft', '-c', '-f', '-', data=rules(ip, servers, owner))


def cleanup():
    """Called at service startup as well as orderly stop. Trust no arbitrary argv in a journal."""
    try:
        meta = STATE.lstat()
    except FileNotFoundError:
        return
    require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid()
            and not meta.st_mode & 0o077, 'Unsafe source journal')
    info = json.loads(STATE.read_text())
    owner = info['owner']
    ip = source_ip(info['ip'])
    require(re.fullmatch(r'[0-9a-f]{24}', owner) and type(info['count']) is int
            and type(info.get('dns_only', False)) is bool and type(info.get('pilot', False)) is bool
            and 1 <= info['count'] <= 16 and type(info['smart']) is bool, 'Invalid source journal')
    links = {item['ifname']: item for item in json.loads(run('ip', '-j', '-d', 'link', 'show').stdout)}
    temp = 'uyt'+owner[:12]
    if temp in links and links[temp].get('linkinfo', {}).get('info_kind') == 'wireguard':
        require(links[temp].get('ifalias', '') in ('', 'uyts-'+owner), 'Staging owner changed')
        run('ip', 'link', 'del', 'dev', temp)
    link = links.get(WG, {})
    owned_link = link.get('ifalias') == 'uyts-'+owner and link.get('linkinfo', {}).get('info_kind') == 'wireguard'
    require(not link or owned_link, 'Interface owner changed')
    table = run('nft', 'list', 'chain', 'ip', TABLE, 'owner_'+owner, check=False).returncode == 0
    if table:
        if info.get('dns_only'):
            lease([], False)
        else:
            # The old table always had online4/clients. Removing it below
            # also retires stale web classifications and forwarding hooks.
            run('nft', '-f', '-', data=f'flush set ip {TABLE} online4\nflush set ip {TABLE} clients\n')
    if owned_link:
        run('ip', 'link', 'set', 'dev', WG, 'down')
    iptables(info, '-D')
    # Exact selectors only; tolerate missing rules after an interrupted start.
    for rule in reversed(list(policy_rules(legacy=not info.get('dns_only')))):
        run('ip', '-4', 'rule', 'del', *rule, check=False)
    if owned_link:
        # Removing the interface also removes its private route.
        run('ip', 'link', 'del', 'dev', WG)
    if table:
        run('nft', 'delete', 'table', 'ip', TABLE)
    if not info.get('dns_only'):
        forget(ip)
    forget(ip, dns=True)
    if info.get('pilot'):
        try:
            PILOT_STATUS.unlink(missing_ok=True)
        except OSError:
            pass
    STATE.unlink(missing_ok=True)


class Network:
    def __init__(self, config, key_path):
        validate(config)
        self.cfg = dict(config)
        self.ip = config['ip']
        self.users = frozenset(config['users'])
        self.key = Path(key_path)
        self.members = set()
        self.processes = []
        self.ready = False
        self.owned = False
        self.filter_port = None
        self.filter_process = None
        self.filter_active = False
        self.filter_report = None

    def prepare_pilot(self, info):
        if info['smart'] or not pilot_user(self.cfg):
            return
        port = PORT + info['count']
        try:
            if run('ss', '-H', '-lntu', f'sport = :{port}').stdout.strip():
                return
            for index, server in enumerate(self.servers):
                fallback = PORT + index
                if run('ss', '-H', '-lntu', f'sport = :{fallback}').stdout.strip():
                    return
                run(*dns_args(self.ip, fallback, server), '--test')
            run(*pilot_args(self.ip, port), '--test')
            run('nft', '-c', '-f', '-', data=rules(self.ip, self.servers,
                                                  info['owner'], pilot=True))
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return
        self.filter_port = port
        info['pilot'] = True

    def check_pilot(self):
        if self.filter_process is None or self.filter_process.poll() is not None:
            try:
                self.filter_process = subprocess.Popen(pilot_args(self.ip, self.filter_port),
                                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                       stderr=subprocess.DEVNULL)
                time.sleep(0.2)
            except OSError:
                return False
        return (self.filter_process.poll() is None and pilot_health(self.ip, self.filter_port)
                and self.filter_process.poll() is None)

    def start(self):
        require(not self.owned, 'Network already active')
        key = self.key.lstat()
        require(stat.S_ISREG(key.st_mode) and not key.st_mode & 0o077 and key.st_uid == os.geteuid(),
                'Insecure private key permissions')
        endpoint = self.cfg['endpoint']
        owner = secrets.token_hex(12)
        self.owner = owner
        self.servers = resolvers()
        preflight(self.ip, endpoint, self.servers, owner)
        info = {'dns_only': True, 'owner': owner, 'ip': self.ip, 'count': len(self.servers),
                'smart': self.servers[0][1] == 5353}
        self.prepare_pilot(info)
        # /run is boot-scoped, matching the lifetime of the kernel resources.
        with tempfile.NamedTemporaryFile(dir=STATE.parent) as out:
            out.write(json.dumps(info).encode())
            out.flush()
            os.link(out.name, STATE)
        self.owned = True
        try:
            # New links do not consistently honour IFLA_IFALIAS on older kernels.
            temp = 'uyt'+owner[:12]
            run('ip', 'link', 'add', 'dev', temp, 'type', 'wireguard')
            run('ip', 'link', 'set', 'dev', temp, 'alias', 'uyts-'+owner)
            run('ip', 'link', 'set', 'dev', temp, 'name', WG)
            run('wg', 'set', WG, 'private-key', str(self.key), 'peer', self.cfg['peer_key'],
                'allowed-ips', EXIT + '/32', 'endpoint', f"{endpoint}:{self.cfg['port']}",
                'persistent-keepalive', '15')
            run('ip', '-4', 'addr', 'add', self.ip+'/32', 'dev', WG)
            run('ip', 'link', 'set', 'dev', WG, 'mtu', '1380')
            for name, value in (('rp_filter', 2), ('accept_redirects', 0), ('send_redirects', 0)):
                (IPV4 / 'conf' / WG / name).write_text(f'{value}\n')
            ipv6 = IPV6 / 'conf' / WG / 'disable_ipv6'
            if ipv6.exists():
                ipv6.write_text('1\n')
            run('nft', '-f', '-', data=rules(self.ip, self.servers, owner,
                                            pilot=self.filter_port is not None))
            run('ip', 'link', 'set', 'dev', WG, 'up')
            run('ip', '-4', 'route', 'add', EXIT + '/32', 'dev', WG, 'src', self.ip, 'table', ROUTE)
            for spec in policy_rules():
                run('ip', '-4', 'rule', 'add', *spec)
            if self.filter_port is None:
                return  # Pairing works before AdGuard Home is installed.
            iptables(info, '-I')
            for index, server in enumerate(self.servers):
                daemon = subprocess.Popen(dns_args(self.ip, PORT+index, server),
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL)
                self.processes.append(daemon)
            time.sleep(0.35)
            require(all(p.poll() is None for p in self.processes), 'DNS listener failed')
        except BaseException:
            self.close()
            raise

    def reconfigure(self, config):
        validate(config)
        require(self.owned and all(self.cfg[k] == config[k] for k in self.cfg if k != 'users'),
                'Source restart required')
        self.users = frozenset(config['users'])
        self.cfg = dict(config)

    def tick(self, *, admit=True):
        require(self.owned, 'Network not started')
        try:
            require(all(p.poll() is None for p in self.processes), 'DNS listener unavailable')
            require(resolvers() == self.servers, 'DNS settings changed')
            delay = ping()
            binding = self.filter_port is not None and pilot_user(self.cfg) is not None
            filtering = binding and delay is not None and self.check_pilot()
            members = set(sessions(self.users)) if binding else set()
            if not admit:
                # A panel outage cannot authorize a recycled username.
                members.intersection_update(self.members)
            lease(sorted(members), filtering)
            left = {client for _, client in self.members - members}
            if self.filter_active != filtering or left and not members:
                forget(self.ip, dns=True)
            else:
                for client in sorted(left):
                    forget(self.ip, dns=True, client=client)
            self.filter_active = filtering
            if self.filter_port is not None:
                report = (filtering, len(members) if filtering else 0)
                if report != self.filter_report and report_pilot(self.owner, self.filter_port, *report):
                    self.filter_report = report
            self.members, self.ready = members, filtering
            rx, tx = counters()
            state = 'fallback' if not filtering else ('ready' if members else 'waiting')
            return {'state': state, 'ping_ms': delay, 'rx_bytes': rx, 'tx_bytes': tx,
                    'sessions': len(members) if filtering else 0}
        except Exception:
            self.close()
            raise

    def close(self):
        if not self.owned:
            return
        try:
            # Stop the optional forwarder while its egress guard is still active.
            if self.filter_process is not None and self.filter_process.poll() is None:
                self.filter_process.terminate()
                try:
                    self.filter_process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.filter_process.kill()
                    self.filter_process.wait()
            self.filter_process = self.filter_port = self.filter_report = None
            self.filter_active = False
            cleanup()
            self.owned = False
        finally:
            for proc in self.processes:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            self.processes.clear()
