"""Private WireGuard egress for explicitly enrolled YouTube sources.

The service owns one interface. It never uses wg-quick, changes the host
default route, writes global sysctls or restarts an existing VPN service.
"""

import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile
import time


WG = 'userrtm-yt-al'
HUB = '10.244.231.1'
POOL = ipaddress.IPv4Network('10.244.231.0/24')
RUNTIME = Path('/run/userrtm-yt-exit.json')
PILOT = Path('/etc/userrtm-tiran-dns/pilot.json')
DNS_PORT = 30553
IPV4 = Path('/proc/sys/net/ipv4/conf')
IPV6 = Path('/proc/sys/net/ipv6/conf')
MARK = '0x41ca5199'
# No loopback, private, carrier, link-local, metadata, multicast or test ranges.
DENY = ('0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 168.63.129.16, '
        '169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.0.2.0/24, '
        '192.88.99.0/24, 192.168.0.0/16, 198.18.0.0/15, 198.51.100.0/24, '
        '203.0.113.0/24, 224.0.0.0/4, 240.0.0.0/4')


def run(*args, data=None, missing=False):
    result = subprocess.run(args, input=data, capture_output=True, text=True, timeout=8)
    if missing and result.returncode == 1:
        return None
    if result.returncode:
        # Never pass shell arguments, credentials or command output to the panel.
        raise RuntimeError(f'YouTube exit: {args[0]} failed ({result.returncode})')
    return result.stdout.strip()


def check(value, error='Invalid YouTube exit settings'):
    if not value:
        raise ValueError(error)


def valid_device(name):
    return (isinstance(name, str) and name not in (WG, 'all', 'default', 'lo')
            and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}', name))


def valid_port(value):
    return type(value) is int and 1024 <= value <= 65535


def tunnel_ip(value):
    ip = ipaddress.IPv4Address(value)
    return str(ip) == value and POOL[2] <= ip < POOL.broadcast_address


def dns_pilot(exit_id):
    """A broken or stale opt-in keeps the private listener guarded, with no remote access."""
    try:
        info = PILOT.lstat()
    except FileNotFoundError:
        return None
    try:
        check(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
              and not info.st_mode & 0o077 and info.st_size < 1024)
        value = json.loads(PILOT.read_bytes())
        check(isinstance(value, dict) and set(value) == {'ip', 'peer_key', 'exit_id'}
              and value['exit_id'] == exit_id and tunnel_ip(value['ip']))
        key = value['peer_key']
        check(isinstance(key, str) and re.fullmatch(r'[a-zA-Z0-9+/]{43}=', key))
        raw = base64.b64decode(key, validate=True)
        check(len(raw) == 32 and any(raw) and base64.b64encode(raw).decode() == key)
        return key, value['ip']
    except (ValueError, OSError, TypeError, RecursionError):
        return None, None


def settings(config):
    check(isinstance(config, dict) and config.get('role') == 'exit' and config.get('enabled') is True
          and config.get('ip') == HUB and valid_port(config.get('port'))
          and isinstance(config.get('exit_id'), str)
          and re.fullmatch('[a-f0-9]{24}', config['exit_id'])
          and isinstance(config.get('peers'), list) and len(config['peers']) <= 32)
    peers = {}
    assigned = set()
    for peer in config['peers']:
        check(isinstance(peer, dict) and all(isinstance(peer.get(k), str) for k in ('ip', 'endpoint', 'public_key')))
        ip = ipaddress.IPv4Address(peer['ip'])
        endpoint = ipaddress.IPv4Address(peer['endpoint'])
        key = peer['public_key']
        check(ip in POOL and ip not in (POOL.network_address, POOL.broadcast_address)
              and str(ip) != HUB and ip not in assigned and key not in peers
              and endpoint.is_global and not endpoint.is_multicast and not endpoint.is_reserved
              and str(endpoint) != '168.63.129.16' and re.fullmatch(r'[a-zA-Z0-9+/]{43}=', key))
        raw = base64.b64decode(key, validate=True)
        check(len(raw) == 32 and any(raw) and base64.b64encode(raw).decode() == key)
        assigned.add(ip)
        peers[key] = (str(ip), str(endpoint))
    return (config['exit_id'], config['port']), peers


def links():
    return {link['ifname']: link for link in json.loads(run('ip', '-j', '-d', 'link', 'show'))}


def verify_routes(wan, peers):
    for remote in sorted({endpoint for _, endpoint in peers.values()}):
        route, = json.loads(run('ip', '-j', '-4', 'route', 'get', remote))
        check(route.get('dev') == wan and route.get('type', 'unicast') == 'unicast',
              'Source has no matching WAN route')


def preflight(port, peers):
    interfaces = links()
    check(WG not in interfaces, 'Exit interface already exists')
    check(not run('ss', '-H', '-aun', f'sport = :{port}'), 'Exit UDP port is in use')
    for route in json.loads(run('ip', '-j', '-4', 'route', 'show', 'table', 'all')):
        dst = route.get('dst', 'default')
        if dst not in ('default', '0.0.0.0/0'):
            check(not ipaddress.IPv4Network(dst, strict=False).overlaps(POOL), 'Exit subnet in use')
    for link in json.loads(run('ip', '-j', '-4', 'addr', 'show')):
        for addr in link.get('addr_info', []):
            network = ipaddress.IPv4Network((addr['local'], addr['prefixlen']), strict=False)
            check(not network.overlaps(POOL), 'Exit subnet in use')
    defaults = json.loads(run('ip', '-j', '-4', 'route', 'show', 'default'))
    check(defaults and len({r.get('dev') for r in defaults}) == 1, 'Expected one IPv4 WAN')
    wan = defaults[0].get('dev')
    check(valid_device(wan) and wan in interfaces, 'Unknown WAN device')
    verify_routes(wan, peers)
    forwarding = (IPV4 / wan / 'forwarding').read_text().strip()
    check(forwarding in ('0', '1'), 'Unknown WAN forwarding state')
    table = 'userrtm_yt_al_' + secrets.token_hex(8)
    check(staging_name(table) not in interfaces, 'Exit staging interface already exists')
    return {'table': table, 'port': port, 'wan': wan,
            'ifindex': interfaces[wan]['ifindex'], 'guard': forwarding == '0'}


def journal(state):
    # A tag in the interface alias, firewall table and iptables comments ties
    # every operation to this instance. Never infer ownership from a name alone.
    with tempfile.NamedTemporaryFile(dir=RUNTIME.parent) as temp:
        temp.write(json.dumps(state).encode())
        temp.flush()
        os.link(temp.name, RUNTIME)


def valid_journal(state):
    check(isinstance(state, dict) and valid_device(state.get('wan')) and valid_port(state.get('port'))
          and type(state.get('ifindex')) is int and state['ifindex'] > 0
          and isinstance(state.get('table'), str) and re.fullmatch('userrtm_yt_al_[a-f0-9]{16}', state['table'])
          and type(state.get('guard')) is bool
          and (state.get('dns_ip') is None or tunnel_ip(state['dns_ip'])), 'Invalid exit recovery record')


def elements(table, peers, pilot=None):
    lines = []
    for name, pos in (('sources4', 1), ('tunnels4', 0)):
        values = sorted({entry[pos] for entry in peers.values()})
        lines.append(f'flush set inet {table} {name}')
        if values:
            lines.append(f'add element inet {table} {name} {{ {", ".join(values)} }}')
    if pilot is not None:
        key, ip = pilot
        lines.append(f'flush set inet {table} dns4')
        if key in peers and peers[key][0] == ip:
            lines.append(f'add element inet {table} dns4 {{ {ip} }}')
    return '\n'.join(lines) + '\n'


def firewall(state, peers, pilot=None):
    valid_journal(state)
    table, wan, port = state['table'], state['wan'], state['port']
    dns_set = dns_rules = ''
    if pilot is not None:
        check(state['dns_ip'] == pilot[1])
        dns_set = ' set dns4 { type ipv4_addr; }\n'
        for proto in ('udp', 'tcp'):
            match = f'ip daddr {HUB} {proto} dport {DNS_PORT}'
            dns_rules += (f'  iifname "{WG}" ip saddr @dns4 {match} meta mark set {MARK} accept\n'
                          f'  iifname != "lo" {match} drop\n')
    # Preserve the old forwarding policy on every path other than this tunnel.
    guard = f'meta nfproto ipv4 iifname "{wan}" oifname != "{WG}" drop' if state['guard'] else ''
    return f'''table inet {table} {{
 set sources4 {{ type ipv4_addr; }}
 set tunnels4 {{ type ipv4_addr; }}
{dns_set} counter from_de {{ }}
 counter to_de {{ }}
 chain restrict_input {{
  type filter hook input priority -10; policy accept;
{dns_rules}  iifname "{WG}" ip saddr @tunnels4 ip daddr {HUB} icmp type echo-request limit rate 50/second meta mark set {MARK} accept
  iifname "{WG}" drop
  iifname "{wan}" ip saddr @sources4 udp dport {port} meta mark set {MARK} accept
  udp dport {port} drop
 }}
 chain web_only {{
  type filter hook forward priority -10; policy accept;
  {guard}
  iifname "{WG}" ip daddr {{ {DENY} }} drop
  iifname "{WG}" ip daddr @sources4 drop
  iifname "{WG}" ct status dnat drop
  iifname "{WG}" oifname "{wan}" ip saddr @tunnels4 ct state new,established tcp dport {{ 80, 443 }} counter name "from_de" meta mark set {MARK} accept
  iifname "{WG}" oifname "{wan}" ip saddr @tunnels4 ct state new,established udp dport 443 counter name "from_de" meta mark set {MARK} accept
  iifname "{WG}" drop
  iifname "{wan}" oifname "{WG}" ip daddr @tunnels4 ct state established,related ct direction reply counter name "to_de" meta mark set {MARK} accept
  oifname "{WG}" drop
 }}
 chain translate {{
  type nat hook postrouting priority 90; policy accept;
  oifname "{wan}" ip saddr @tunnels4 meta mark {MARK} masquerade
 }}
}}
''' + elements(table, peers, pilot)


def nft(batch):
    run('nft', '-c', '-f', '-', data=batch)
    run('nft', '-f', '-', data=batch)


def access(state, action):
    # An nft 'accept' cannot override FORWARD=DROP. Permit only packets that
    # have already passed our allowlist, including on hosts using UFW.
    wan = state['wan']
    permits = [
        ('INPUT', '-i', wan, '-p', 'udp', '--dport', str(state['port'])),
        ('INPUT', '-i', WG, '-p', 'icmp', '--icmp-type', 'echo-request', '-d', HUB),
        ('FORWARD', '-i', WG, '-o', wan, '-s', str(POOL)),
        ('FORWARD', '-i', wan, '-o', WG, '-d', str(POOL), '-m', 'conntrack', '--ctstate', 'ESTABLISHED,RELATED'),
    ]
    if state.get('dns_ip'):
        for proto in ('udp', 'tcp'):
            permits.append(('INPUT', '-i', WG, '-s', state['dns_ip'], '-d', HUB,
                            '-p', proto, '--dport', str(DNS_PORT)))
    for chain, *rule in permits:
        args = (chain, *rule, '-m', 'mark', '--mark', MARK, '-m', 'comment',
                '--comment', state['table'], '-j', 'ACCEPT')
        if action == '-D' and run('iptables', '-w', '3', '-C', *args, missing=True) is None:
            continue
        run('iptables', '-w', '3', action, *args)


def peer_ips():
    result = {}
    for line in run('wg', 'show', WG, 'allowed-ips').splitlines():
        key, *ranges = line.split()
        result[key] = ranges
    return result


def sync_peers(peers):
    current = peer_ips()
    desired = {key: [ip + '/32'] for key, (ip, _) in peers.items()}
    args = []
    for key in current.keys() - desired.keys():
        args.extend(('peer', key, 'remove'))
    for key, ranges in desired.items():
        if current.get(key) != ranges:
            args.extend(('peer', key, 'allowed-ips', ranges[0]))
    if args:
        run('wg', 'set', WG, *args)
        check(peer_ips() == desired, 'WireGuard peer reconciliation failed')


def staging_name(table):
    # Recover even a crash between RTM_NEWLINK and RTM_SETLINK. Linux 6.8
    # accepts an alias at link creation but applies it only on a link update.
    return 'uya' + table[-12:]


def owned(link, state):
    return link.get('ifalias') == state['table'] and link.get('linkinfo', {}).get('info_kind') == 'wireguard'


def cleanup():
    """Recover a previous agent crash or remove this instance's exact resources."""
    try:
        info = RUNTIME.lstat()
    except FileNotFoundError:
        return
    check(RUNTIME.is_file() and not RUNTIME.is_symlink() and info.st_uid == os.geteuid()
          and not info.st_mode & 0o077, 'Unsafe exit recovery file')
    state = json.loads(RUNTIME.read_bytes())
    valid_journal(state)
    interfaces = links()
    if WG in interfaces and owned(interfaces[WG], state):
        run('ip', 'link', 'del', 'dev', WG)
    staged = staging_name(state['table'])
    pending = interfaces.get(staged, {})
    if pending.get('linkinfo', {}).get('info_kind') == 'wireguard' and pending.get('ifalias') in (None, '', state['table']):
        run('ip', 'link', 'del', 'dev', staged)
    wan = state['wan']
    if state['guard'] and interfaces.get(wan, {}).get('ifindex') == state['ifindex']:
        # Leave the guard in place if restoration is not possible. The journal
        # allows a later clean-up attempt without opening unrelated WAN paths.
        path = IPV4 / wan / 'forwarding'
        if path.read_text().strip() != '0':
            path.write_text('0\n')
            check(path.read_text().strip() == '0', 'Cannot restore WAN forwarding')
    access(state, '-D')
    table = state['table']
    if f'table inet {table}' in run('nft', 'list', 'tables').splitlines():
        run('nft', 'delete', 'table', 'inet', table)
    RUNTIME.unlink()


class Network:
    def __init__(self, config, key_path):
        self.identity, self.peers = settings(config)
        self.key_path = Path(key_path)
        self.state = None

    def start(self):
        check(self.state is None, 'Exit already started')
        check(self.key_path.is_file() and not self.key_path.is_symlink()
              and self.key_path.stat().st_uid == os.geteuid() and not self.key_path.stat().st_mode & 0o077,
              'Protected local key required')
        state = preflight(self.identity[1], self.peers)
        self.pilot = dns_pilot(self.identity[0])
        if self.pilot is not None:
            state['dns_ip'] = self.pilot[1]
        rules = firewall(state, self.peers, self.pilot)
        check(f'table inet {state["table"]}' not in run('nft', 'list', 'tables').splitlines(),
              'Exit table already exists')
        journal(state)
        self.state = state
        try:
            staged = staging_name(state['table'])
            run('ip', 'link', 'add', 'dev', staged, 'type', 'wireguard')
            run('ip', 'link', 'set', 'dev', staged, 'alias', state['table'])
            run('ip', 'link', 'set', 'dev', staged, 'name', WG)
            check(owned(links().get(WG, {}), state), 'Missing exit owner marker')
            run('ip', 'link', 'set', 'dev', WG, 'mtu', '1380')
            run('wg', 'set', WG, 'private-key', str(self.key_path), 'listen-port', str(state['port']))
            v6 = IPV6 / WG / 'disable_ipv6'
            if v6.exists():
                v6.write_text('1\n')
            (IPV4 / WG / 'send_redirects').write_text('0\n')
            (IPV4 / WG / 'accept_redirects').write_text('0\n')
            nft(rules)
            # A long-lived DNS process may already be bound when the agent restarts.
            # Guard the listener before its address becomes local.
            run('ip', '-4', 'addr', 'add', HUB + '/24', 'dev', WG)
            access(state, '-I')
            if state['guard']:
                (IPV4 / state['wan'] / 'forwarding').write_text('1\n')
            (IPV4 / WG / 'forwarding').write_text('1\n')
            sync_peers(self.peers)
            run('ip', 'link', 'set', 'dev', WG, 'up')
        except BaseException:
            self.close()
            raise

    def reconfigure(self, config):
        identity, peers = settings(config)
        check(self.state is not None and identity == self.identity, 'Exit restart required')
        if self.peers == peers:
            return
        verify_routes(self.state['wan'], peers)
        check(owned(links().get(WG, {}), self.state), 'Exit interface changed')
        table = self.state['table']
        # Never let a newly assigned key reuse an old peer's DNS access, even
        # in the interval between the WireGuard update and the nft transaction.
        if self.pilot is not None:
            nft(f'flush set inet {table} dns4\n')
        try:
            sync_peers(peers)
            # Update all ACLs in one kernel transaction; unaffected WireGuard
            # peers retain their endpoints, sessions and byte counters.
            nft(elements(table, peers, self.pilot))
        except BaseException:
            try:
                sync_peers(self.peers)
                nft(elements(table, self.peers, self.pilot))
            except BaseException:
                self.close()
                raise
            raise
        self.peers = peers

    def tick(self):
        check(self.state is not None, 'Exit not started')
        try:
            link = links().get(WG, {})
            check(owned(link, self.state) and 'UP' in link.get('flags', []), 'Exit interface changed')
            table = self.state['table']
            records = json.loads(run('nft', '-j', 'list', 'table', 'inet', table))['nftables']
            counters = {r['counter']['name']: r['counter']['bytes'] for r in records if 'counter' in r}
            handshakes = run('wg', 'show', WG, 'latest-handshakes').splitlines()
            now = time.time()
            sessions = sum(key in self.peers and 0 <= now - int(at) < 180
                           for key, at in (line.split() for line in handshakes))
            return {'state': 'ready' if sessions else 'waiting', 'ping_ms': None,
                    'rx_bytes': counters['from_de'], 'tx_bytes': counters['to_de'], 'sessions': sessions}
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.state is not None:
            cleanup()
            self.state = None
