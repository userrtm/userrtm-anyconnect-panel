#!/usr/bin/python3 -I
"""Status and explicit removal for legacy private DNS installations."""
import argparse
import ctypes
import fcntl
import hashlib
import http.client
import io
import ipaddress
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

BASE = Path('/usr/local/lib/userrtm-youtube')
CONF = Path('/etc/userrtm-youtube/agent.json')
PRIVATE = Path('/etc/userrtm-tiran-dns')
FILES = Path('/usr/local/lib/userrtm-tiran-dns')
AGENT = 'userrtm-youtube.service'
UNIT = Path('/etc/systemd/system/userrtm-tiran-dns.service')
STATUS = Path('/run/userrtm-tiran-dns.json')
STATE_ROOT = Path('/var/lib')
STATE_NAME = 'userrtm-tiran-agh'
SOURCE = Path('/run/userrtm-yt-source.json')
WG = {'source': 'uyt-source', 'exit': 'userrtm-yt-al'}
MODULE = {'source': 'yt_network.py', 'exit': 'yt_exit.py'}
ORIGINAL = {
    'exit': '610a5ee59c7e81e57d8bf2be7e5308a7eb4c958b480f81a5ed84f645d2c256b5',
    'source': '3f8069f0dd30dfeb778169e09ef975c52cd0bc399778ff89c682dfa01cae9c70',
}
HUB = '10.244.231.1'
DNS_PORT = 30553
WEB_PORT = 37777
VERSION = 'v1.0.3'
ARCHIVES = {
    'x86_64': ('amd64', 'a0c599480f511178abec1fe1c05a7a7656a9772611618f1968243bd62ccabd2e'),
    'aarch64': ('arm64', '87ccc0d235f4d6b1746ca173d4df9e6badda0a03ff91c499c4bf6d2df78cee45'),
}
FILTER_URL = 'https://adguardteam.github.io/HostlistsRegistry/assets/filter_1.txt'


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def run(*args, timeout=100):
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, check=True, timeout=timeout).stdout.strip()


def fetch(url, limit):
    return subprocess.run(['curl', '-q', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
                           '--retry', '2', '--max-time', '75', '--max-filesize', str(limit), url],
                          stdout=subprocess.PIPE, check=True, timeout=235).stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def binary():
    """Pinned binary fixture for isolated legacy service tests only."""
    require(platform.machine() in ARCHIVES, 'Bu kurulum amd64 ve arm64 destekliyor.')
    arch, checksum = ARCHIVES[platform.machine()]
    url = f'https://github.com/AdguardTeam/AdGuardHome/releases/download/{VERSION}/AdGuardHome_linux_{arch}.tar.gz'
    archive = fetch(url, 25000000)
    require(digest(archive) == checksum, 'AdGuard Home SHA-256 doğrulanamadı.')
    with tarfile.open(mode='r:gz', fileobj=io.BytesIO(archive)) as tar:
        entry = tar.getmember('./AdGuardHome/AdGuardHome')
        require(entry.isfile() and entry.size < 100000000, 'Beklenmeyen arşiv.')
        return tar.extractfile(entry).read()


def locked_password():
    # AGH treats an empty users list as anonymous administrator access.
    # Discard a fresh random password. There is no shared or published credential.
    return password_hash(secrets.token_hex(32))


def password_hash(password):
    require(isinstance(password, str) and len(password) >= 12 and len(password.encode()) <= 72
            and password == password.strip() and password.isprintable(), 'En az 12 karakter, en çok 72 bayt kullanın.')
    crypt = ctypes.CDLL('libcrypt.so.1').crypt
    crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    crypt.restype = ctypes.c_char_p
    salt = b'$2b$12$' + secrets.token_hex(11)[:21].encode() + b'.'
    value = crypt(password.encode(), salt)
    require(value and len(value) == 60 and value.startswith(salt), 'Sistem bcrypt desteği eksik.')
    return value.decode('ascii')


def settings(peer_ip):
    """Historical sandbox configuration for isolated compatibility tests."""
    return {
        'schema_version': 35,
        'log': {'enabled': True, 'verbose': False},
        'http': {'address': f'127.0.0.1:{WEB_PORT}'},
        'users': [{'name': 'local', 'password': locked_password()}],
        'dns': {'bind_hosts': [HUB], 'port': DNS_PORT, 'allowed_clients': [peer_ip, HUB],
                'upstream_dns': ['https://dns.adguard-dns.com/dns-query'],
                'bootstrap_dns': ['94.140.14.14', '94.140.15.15'],
                'hostsfile_enabled': False, 'use_private_ptr_resolvers': False,
                'ratelimit': 100, 'anonymize_client_ip': True},
        'querylog': {'enabled': False, 'file_enabled': False},
        'statistics': {'enabled': False},
        'clients': {'runtime_sources': {key: False for key in ('whois', 'arp', 'rdns', 'dhcp', 'hosts')}},
        'filters': [{'enabled': True, 'url': FILTER_URL, 'name': 'AdGuard DNS filter', 'id': 1}],
        'filtering': {'filtering_enabled': True, 'protection_enabled': True,
                      'blocking_mode': 'null_ip', 'filters_update_interval': 24},
        'user_rules': ['||check.tiran.test^$dnsrewrite=NOERROR;A;192.0.2.89', '||ads.tiran.test^'],
    }


def read_exact(sock, n):
    result = sock.recv(n, socket.MSG_WAITALL)
    if len(result) != n:
        raise OSError('short DNS response')
    return result


def answers(host, port, name, tcp=False, interface=None):
    qname = b''.join(bytes([len(label)]) + label.encode() for label in name.split('.')) + b'\0'
    query = os.urandom(2) + bytes.fromhex('01000001000000000000') + qname + b'\0\1\0\1'
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM) as sock:
        sock.settimeout(2.5)
        if interface:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, interface.encode() + b'\0')
        sock.connect((host, port))
        if tcp:
            sock.sendall(len(query).to_bytes(2, 'big') + query)
            reply = read_exact(sock, int.from_bytes(read_exact(sock, 2), 'big'))
        else:
            sock.send(query)
            reply = sock.recv(4096)
    if (len(reply) < len(query) or reply[:2] != query[:2] or reply[2] & 0x82 != 0x80
            or reply[3] & 15 or reply[4:6] != b'\0\1' or reply[12:len(query)].lower() != query[12:]):
        return set()
    ips, pos = set(), len(query)
    for _ in range(int.from_bytes(reply[6:8], 'big')):
        while pos < len(reply) and 0 < reply[pos] < 64:
            pos += 1 + reply[pos]
        if pos >= len(reply):
            return set()
        pos += 2 if reply[pos] >= 192 else 1
        if pos + 10 > len(reply):
            return set()
        size = int.from_bytes(reply[pos+8:pos+10], 'big')
        if pos + 10 + size > len(reply):
            return set()
        if reply[pos:pos+4] == b'\0\1\0\1' and size == 4:
            ips.add(socket.inet_ntoa(reply[pos+10:pos+14]))
        pos += 10 + size
    return ips


def dns_check(host, port, interface=None):
    try:
        return (answers(host, port, 'check.tiran.test', interface=interface) == {'192.0.2.89'}
                and answers(host, port, 'ads.tiran.test', interface=interface) == {'0.0.0.0'}
                and any(ipaddress.IPv4Address(ip).is_global for ip in
                        answers(host, port, 'example.org', True, interface)))
    except OSError:
        return False


# Validate the installed DNS-only module. Never download or restore an older
# video-routing engine while changing an AdGuard Home binding.
ENGINES = {
    'exit': '8b40ff45e50373dde864d9238c3abfa0eda362f3a4f0e7b5acee8e3d1ad7a300',
    'source': '7473381fecd73c7b8f17c0c2f0e6e4f3bfc5f47e1ce89e2eaf4ada4584524837',
}


def persistent_unit():
    return unit(persistent=True)


def unit(*, persistent=False):
    # Both historical unit formats must match byte-for-byte for safe removal.
    kind = 'State' if persistent else 'Runtime'
    work = (STATE_ROOT if persistent else Path('/run')) / STATE_NAME
    credential = PRIVATE / ('panel.json' if persistent else 'initial.yaml')
    initial = '/usr/bin/cp %d/initial AdGuardHome.yaml'
    seed_list = f'/usr/bin/cp --preserve=timestamps {FILES}/1.txt data/filters/1.txt'
    if persistent:
        initial = f"/bin/sh -ec 'test -e AdGuardHome.yaml || {initial}'"
        seed_list = f"/bin/sh -ec 'test -e data/filters/1.txt || {seed_list}'"
    return f"""[Unit]
Description=UserrTM private Tiran AdGuard Home
After=network-online.target {AGENT}
Wants=network-online.target
ConditionPathExists={PRIVATE}/pilot.json
StartLimitIntervalSec=0

[Service]
DynamicUser=yes
{kind}Directory={STATE_NAME}
{kind}DirectoryMode=0700
WorkingDirectory={work}
LoadCredential=initial:{credential}
UMask=0077
NoNewPrivileges=yes
ProtectHome=yes
ProtectSystem=strict
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
PrivateDevices=yes
PrivateTmp=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
ExecStartPre={initial}
ExecStartPre=/usr/bin/mkdir -p -m 0700 data/filters
ExecStartPre={seed_list}
ExecStartPre=/usr/bin/test -s AdGuardHome.yaml
ExecStartPre={FILES}/AdGuardHome --no-check-update --web-addr 127.0.0.1:{WEB_PORT} -c {work}/AdGuardHome.yaml -w {work} --check-config
ExecStart=/bin/sh -ec 'until /usr/sbin/ip -4 -o addr show dev userrtm-yt-al 2>/dev/null | /usr/bin/grep -Fq "inet {HUB}/24 "; do sleep 5; done; exec {FILES}/AdGuardHome --no-check-update --web-addr 127.0.0.1:{WEB_PORT} -c {work}/AdGuardHome.yaml -w {work}'
Restart=on-failure
RestartSec=8
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
"""


def private_json(path):
    meta = path.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid() and not meta.st_mode & 0o077,
            'Güvenli dosya izinleri gerekli.')
    return json.loads(path.read_bytes())


def write(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), mode)
            os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def active(name):
    return subprocess.run(['systemctl', 'is-active', '--quiet', name], timeout=10).returncode == 0


def status(role, wait=0):
    deadline = time.monotonic() + wait
    while True:
        try:
            if role == 'exit':
                exit_state = private_json(Path('/run/userrtm-yt-exit.json'))
                if (exit_state.get('dns_ip') == private_json(PRIVATE/'pilot.json')['ip']
                        and active(UNIT.name) and dns_check(HUB, DNS_PORT)):
                    print('TİRAN DNS HAZIR • Özel DNS, TCP/UDP ve test filtresi çalışıyor.')
                    return
            else:
                src = private_json(SOURCE)
                data = private_json(STATUS)
                if (src.get('pilot') and src['owner'] == data['owner'] and data['active'] is True
                        and data['port'] == 30680 + src['count']
                        and dns_check(src['ip'], data['port'])):
                    counters = json.loads(run('nft', '-j', 'list', 'counter', 'ip', 'uyt_source', 'filtered_dns'))
                    packets = next(r['counter']['packets'] for r in counters['nftables'] if 'counter' in r)
                    print('ANYCONNECT DNS HAZIR • Seçili oturum', data['sessions'], '• İstemci DNS paketi', packets)
                    return
        except (FileNotFoundError, KeyError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError('Eski özel DNS bağlantısı etkin değil veya sağlık kontrolü başarısız oldu.')
        time.sleep(2)


def login_required():
    # Never submit the user's password in an automatic readiness check.
    conn = http.client.HTTPConnection('127.0.0.1', WEB_PORT, timeout=3)
    try:
        conn.request('GET', '/control/profile')
        response = conn.getresponse()
        return (response.status in (401, 403) or
                response.status in (301, 302, 303, 307, 308)
                and response.getheader('Location', '').split('?')[0].endswith('/login.html'))
    finally:
        conn.close()


def restore(role):
    # Explicit removal only. Validate the existing binding before touching any service.
    target = BASE / MODULE[role]
    before = (PRIVATE/'original').read_bytes()
    require(digest(before) in (ORIGINAL[role], ENGINES[role]), 'Yedek doğrulanamadı.')
    require(target.is_file() and not target.is_symlink(), 'Ajan dosyası değişmiş.')
    if role == 'exit' and UNIT.exists():
        require(not UNIT.is_symlink() and UNIT.read_text() in (unit(), persistent_unit()),
                'Hizmet dosyası değişmiş.')
        run('systemctl', 'stop', UNIT.name)
        # Never purge persisted custom rules, credentials or filter lists.
        run('systemctl', 'disable', UNIT.name)
        UNIT.unlink()
        run('systemctl', 'daemon-reload')
    was_active = active(AGENT)
    run('systemctl', 'stop', AGENT)
    (PRIVATE/'pilot.json').unlink(missing_ok=True)
    if was_active or (PRIVATE/'installing').exists():
        subprocess.run(['systemctl', 'reset-failed', AGENT], check=False, timeout=10)
        run('systemctl', 'start', AGENT, timeout=110)
    shutil.rmtree(FILES)
    shutil.rmtree(PRIVATE)
    print('DNS testi kaldırıldı. Tünel ajanı korundu.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'remove'))
    parser.add_argument('user', nargs='?', default='')
    args = parser.parse_args()
    if args.action == 'remove' and args.user:
        parser.error('remove ek parametre kabul etmez.')
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin', LC_ALL='C')
    os.umask(0o077)
    require(os.geteuid() == 0 and Path('/run/systemd/system').is_dir(), 'Ubuntu ve sudo gerekli.')
    with open('/run/userrtm-youtube-install.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identity = private_json(CONF)
        role = identity['role']
        require(role in MODULE, 'Özel DNS ajan rolü tanınmadı.')
        require((FILES/'control').is_file() and not FILES.is_symlink()
                and not PRIVATE.is_symlink(), 'Eski özel DNS bağlantısı kurulu değil.')
        if args.action == 'remove':
            restore(role)
        else:
            if role == 'source' and args.user:
                require(private_json(PRIVATE/'pilot.json')['user'] == args.user, 'Başka hesap kayıtlı.')
            status(role, wait=5)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, http.client.HTTPException, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(f'HATA • {error}')
