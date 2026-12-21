"""Private source-side WireGuard network for explicitly selected ocserv users.

Only standard DNS lookups made through the VPN can opt in a destination.
Use the normal route for IPv6, unknown addresses, and addresses also observed
outside the YouTube domain list. The service never changes the default table,
ocserv hooks, user profiles, global sysctls, or an existing WireGuard peer.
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
import subprocess
import tempfile
import time

CONFIG = Path('/etc/ocserv/ocserv.conf')
SMART = Path('/etc/ocserv-panel/dns-routing.json')
STATE = Path('/run/userrtm-yt-source.json')
IPV4 = Path('/proc/sys/net/ipv4')
IPV6 = Path('/proc/sys/net/ipv6')
WG = 'uyt-source'
TABLE = 'uyt_source'
SUBNET = ipaddress.IPv4Network('10.244.231.0/24')
EXIT = '10.244.231.1'
ROUTE, PRIO = '41986', 108
MARK, DNS_MARK = '0x41ca5198', '0x41ca5197'
PORT = 30680
YOUTUBE = (
    'youtube.com', 'youtu.be', 'googlevideo.com', 'ytimg.com', 'youtube-nocookie.com',
    'youtubei.googleapis.com', 'youtube.googleapis.com', 'yt3.ggpht.com',
    'yt3.googleusercontent.com', 'youtubeembeddedplayer.googleapis.com',
)
PRIVATE = ('0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 168.63.129.16, '
           '169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.0.2.0/24, '
           '192.88.99.0/24, 192.168.0.0/16, 198.18.0.0/15, 198.51.100.0/24, '
           '203.0.113.0/24, 224.0.0.0/4, 240.0.0.0/4')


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


def rules(ip, endpoint, servers, owner):
    # The DNS NAT hook precedes the existing Smart DNS redirect. Leases cover
    # standard DNS as well as HTTPS, so loss of the agent expires new redirects.
    dns = []
    for index, (host, port) in enumerate(servers):
        target = '' if port == 5353 else f'ip daddr {host} '
        for proto in ('tcp', 'udp'):
            dns.append(f'  meta iif . ip saddr @clients {target}{proto} dport 53 '
                       f'ct mark 0 ct mark set {DNS_MARK} dnat to {ip}:{PORT+index}')
    redirects = '\n'.join(dns)
    return f"""table ip {TABLE} {{
 chain owner_{owner} {{ }}
 set yt4 {{ type ipv4_addr; flags timeout; timeout 5m; size 16384; }}
 set other4 {{ type ipv4_addr; flags timeout; timeout 10m; size 65536; }}
 set clients {{ typeof meta iif . ip saddr; flags timeout; timeout 30s; }}
 set online4 {{ typeof meta iif . ip saddr; flags timeout; timeout 30s; }}
 chain dns_nat {{
  type nat hook prerouting priority -110; policy accept;
{redirects}
 }}
 chain input_guard {{
  type filter hook input priority -12; policy accept;
  iifname "{WG}" ip daddr {ip} ct direction reply ct state established,related accept
  iifname "{WG}" drop
  iifname "lo" ip daddr {ip} accept
  ip daddr {ip} ct mark {DNS_MARK} meta iif . ip saddr @clients accept
  ip daddr {ip} drop
 }}
 chain select_yt {{
  ip daddr {{ {PRIVATE} }} return
  ip daddr {endpoint} return
  ct mark {MARK} meta mark set {MARK} return
  ct mark != 0 return
  ct state != new return
  ip daddr @other4 return
  ip daddr @yt4 tcp dport {{ 80, 443 }} ct mark set {MARK} meta mark set {MARK}
  ip daddr @yt4 udp dport 443 ct mark set {MARK} meta mark set {MARK}
 }}
 chain route_yt {{
  type filter hook prerouting priority -125; policy accept;
  meta iif . ip saddr @online4 ct direction original meta mark 0 jump select_yt
 }}
 chain forward_guard {{
  type filter hook forward priority -12; policy accept;
  iifname "{WG}" meta oif . ip daddr @online4 ct direction reply ct state established,related ct mark {MARK} accept
  iifname "{WG}" drop
  oifname "{WG}" meta iif . ip saddr @online4 ct mark {MARK} meta mark {MARK} accept
  oifname "{WG}" drop
  iifname "vpns*" ct mark {MARK} drop
 }}
 chain measure {{
  type filter hook forward priority 100; policy accept;
  iifname "{WG}" ct mark {MARK} counter comment "rx"
  oifname "{WG}" ct mark {MARK} counter comment "tx"
 }}
 chain source_nat {{
  type nat hook postrouting priority 92; policy accept;
  oifname "{WG}" ct mark {MARK} snat to {ip}
 }}
}}
"""


def lease(members, ready):
    commands = []
    for name in ('clients', 'online4'):
        commands.append(f'flush set ip {TABLE} {name}')
        if members and (name == 'clients' or ready):
            elements = ', '.join(f'{index} . {ipaddress.IPv4Address(ip)}' for index, ip in members)
            commands.append(f'add element ip {TABLE} {name} {{ {elements} }}')
    run('nft', '-f', '-', data='\n'.join(commands)+'\n')


def counters():
    result = json.loads(run('nft', '-j', 'list', 'chain', 'ip', TABLE, 'measure').stdout)
    sample = {item['rule']['comment']: expr['counter']['bytes']
              for item in result['nftables'] if 'rule' in item
              for expr in item['rule']['expr'] if 'counter' in expr}
    return sample['rx'], sample['tx']


def dns_args(ip, port, upstream):
    # dnsmasq chooses the longest matching suffix. The catch-all set keeps
    # shared CDN IPs on the normal route once any non-YouTube lookup is observed.
    return ['dnsmasq', '--conf-file=/dev/null', '--keep-in-foreground', '--pid-file=',
            '--no-hosts', '--no-resolv', '--bind-interfaces', '--listen-address='+ip,
            '--port='+str(port), '--cache-size=0', '--server='+upstream[0]+'#'+str(upstream[1]),
            '--nftset=/'+'/'.join(YOUTUBE)+'/4#ip#'+TABLE+'#yt4',
            '--nftset=/#/4#ip#'+TABLE+'#other4']


def verify_dns(ip, count):
    # A running listener is insufficient if AppArmor or capabilities prevent nftset updates.
    packet = os.urandom(2) + bytes.fromhex('01000001000000000000') + b'\x03www\x07youtube\x03com\x00\x00\x01\x00\x01'
    for port in range(PORT, PORT+count):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(1.7)
                sock.connect((ip, port))
                sock.send(packet)
                reply = sock.recv(4096)
            if (len(reply) > 12 and reply[:2] == packet[:2] and reply[2] & 0x80
                    and reply[3] & 15 == 0 and int.from_bytes(reply[6:8], 'big')):
                data = json.loads(run('nft', '-j', 'list', 'set', 'ip', TABLE, 'yt4').stdout)
                if any(v.get('set', {}).get('elem') for v in data['nftables']):
                    return
        except OSError:
            continue
    raise RuntimeError('DNS classification unavailable')


def ping():
    try:
        probe = run('ping', '-n', '-4', '-I', WG, '-c', '1', '-W', '1', EXIT, timeout=2, check=False)
        found = re.search(r'time[<=]([\d.]+)\s*ms', probe.stdout)
        if not probe.returncode and found:
            return round(float(found[1]))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def https_ok():
    # Bound to the private policy table. A healthy main internet path cannot mask a failed exit.
    try:
        response = run('curl', '-q', '--noproxy', '*', '--interface', 'if!'+WG,
                       '-4', '-sS', '--connect-timeout', '2', '--max-time', '4',
                       '-o', '/dev/null', '-w', '%{http_code}', 'https://www.youtube.com/generate_204',
                       timeout=5, check=False)
        return not response.returncode and response.stdout.strip() == '204'
    except (OSError, subprocess.SubprocessError):
        return False


def health():
    value = ping()
    return value if value is not None and https_ok() else None


def permits(info):
    """Allow only packets already checked by the source-specific nft input/forward guards."""
    ip = info['ip']
    for proto in ('tcp', 'udp'):
        yield ('filter', 'INPUT', '-i', 'vpns+', '-d', ip, '-p', proto, '--dport',
               f"{PORT}:{PORT+info['count']-1}", '-m', 'connmark', '--mark', DNS_MARK, '-j', 'ACCEPT')
        if info['smart']:
            # The panel blocks 5353 from non-vpns interfaces. Permit only local forwarding.
            yield ('filter', 'INPUT', '-i', 'lo', '-s', '127.0.0.1', '-d', '127.0.0.1',
                   '-p', proto, '--dport', '5353', '-j', 'ACCEPT')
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


def policy_rules():
    return [('priority', str(PRIO), 'oif', WG, 'lookup', ROUTE),
            ('priority', str(PRIO+1), 'fwmark', MARK, 'lookup', ROUTE)]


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
    require((IPV4 / 'ip_forward').read_text().strip() == '1', 'IPv4 forwarding off')
    require(not Path('/sys/class/net', WG).exists(), 'Interface already exists')
    require('nftset' in run('dnsmasq', '--version').stdout.split(), 'dnsmasq nftset support required')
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
        require(str(row.get('table')) != ROUTE and row.get('priority') not in (PRIO, PRIO+1)
                and str(row.get('fwmark')) not in (MARK, str(int(MARK, 16))), 'Policy priority busy')
    route, = ipj('route', 'get', remote)
    require(route.get('type', 'unicast') == 'unicast' and route.get('dev') not in ('lo', WG, None),
            'Exit unreachable')
    for index, server in enumerate(servers):
        port = PORT+index
        require(not run('ss', '-H', '-lntu', f'sport = :{port}').stdout.strip(), 'DNS port busy')
        run(*dns_args(ip, port, server), '--test')
    run('nft', '-c', '-f', '-', data=rules(ip, remote, servers, owner))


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
        lease([], False)
    if owned_link:
        run('ip', 'link', 'set', 'dev', WG, 'down')
    iptables(info, '-D')
    # Exact selectors only; tolerate missing rules after an interrupted start.
    for rule in reversed(policy_rules()):
        run('ip', '-4', 'rule', 'del', *rule, check=False)
    if owned_link:
        # Removing the interface also removes its private route.
        run('ip', 'link', 'del', 'dev', WG)
    if table:
        run('nft', 'delete', 'table', 'ip', TABLE)
    forget(ip)
    forget(ip, dns=True)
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

    def start(self):
        require(not self.owned, 'Network already active')
        key = self.key.lstat()
        require(stat.S_ISREG(key.st_mode) and not key.st_mode & 0o077 and key.st_uid == os.geteuid(),
                'Insecure private key permissions')
        endpoint = self.cfg['endpoint']
        owner = secrets.token_hex(12)
        self.servers = resolvers()
        preflight(self.ip, endpoint, self.servers, owner)
        info = {'owner': owner, 'ip': self.ip, 'count': len(self.servers),
                'smart': self.servers[0][1] == 5353}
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
                'allowed-ips', '0.0.0.0/0', 'endpoint', f"{endpoint}:{self.cfg['port']}",
                'persistent-keepalive', '15')
            run('ip', '-4', 'addr', 'add', self.ip+'/32', 'dev', WG)
            run('ip', 'link', 'set', 'dev', WG, 'mtu', '1380')
            for name, value in (('rp_filter', 2), ('accept_redirects', 0), ('send_redirects', 0)):
                (IPV4 / 'conf' / WG / name).write_text(f'{value}\n')
            ipv6 = IPV6 / 'conf' / WG / 'disable_ipv6'
            if ipv6.exists():
                ipv6.write_text('1\n')
            run('nft', '-f', '-', data=rules(self.ip, endpoint, self.servers, owner))
            run('ip', 'link', 'set', 'dev', WG, 'up')
            run('ip', '-4', 'route', 'add', 'default', 'dev', WG, 'src', self.ip, 'table', ROUTE)
            for spec in policy_rules():
                run('ip', '-4', 'rule', 'add', *spec)
            iptables(info, '-I')
            for index, server in enumerate(self.servers):
                daemon = subprocess.Popen(dns_args(self.ip, PORT+index, server),
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL)
                self.processes.append(daemon)
            time.sleep(0.35)
            require(all(p.poll() is None for p in self.processes), 'DNS listener failed')
            verify_dns(self.ip, len(self.servers))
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
            delay = health()
            ready = delay is not None
            members = set(sessions(self.users))
            if not admit:
                # During a panel outage a recycled username must not authorize
                # a new tunnel, even within the short grace period.
                members.intersection_update(self.members)
            lease(sorted(members), ready)
            # A stale SNAT mapping must not trap a new UDP/QUIC flow after
            # a failure. Do not sweep the kernel table per account on mass logout.
            left = {client for _, client in self.members - members}
            lost_exit = self.ready and not ready
            if lost_exit or left and not members:
                forget(self.ip)
            if left and not members:
                forget(self.ip, dns=True)
            else:
                for client in sorted(left):
                    if not lost_exit:
                        forget(self.ip, client=client)
                    forget(self.ip, dns=True, client=client)
            self.members, self.ready = members, ready
            rx, tx = counters()
            state = 'fallback' if not ready else ('ready' if members else 'waiting')
            return {'state': state, 'ping_ms': delay, 'rx_bytes': rx, 'tx_bytes': tx,
                    'sessions': len(members) if ready else 0}
        except Exception:
            self.close()
            raise

    def close(self):
        if not self.owned:
            return
        try:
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
