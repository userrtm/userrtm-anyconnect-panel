#!/usr/bin/python3 -I
"""Opt-in, single-account DNS pilot for an already enrolled UserrTM v1.8.40 pair."""
import argparse
import base64
import ctypes
import fcntl
import getpass
import hashlib
import http.client
import io
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import warnings

BASE = Path('/usr/local/lib/userrtm-youtube')
CONF = Path('/etc/userrtm-youtube/agent.json')
PRIVATE = Path('/etc/userrtm-tiran-dns')
FILES = Path('/usr/local/lib/userrtm-tiran-dns')
AGENT = 'userrtm-youtube.service'
UNIT = Path('/etc/systemd/system/userrtm-tiran-dns.service')
STATUS = Path('/run/userrtm-tiran-dns.json')
STATE_ROOT = Path('/var/lib')
STATE_NAME = 'userrtm-tiran-agh'
OLD_CONTROL = 'fc05e6f58db3d9e23cdf66307cbcb4794fc25ad62c53184ad2e0e8912ad66dc8'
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
REPO = 'https://raw.githubusercontent.com/userrtm/userrtm-anyconnect-panel'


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
    require(platform.machine() in ARCHIVES, 'Bu kurulum amd64 ve arm64 destekliyor.')
    arch, checksum = ARCHIVES[platform.machine()]
    url = f'https://github.com/AdguardTeam/AdGuardHome/releases/download/{VERSION}/AdGuardHome_linux_{arch}.tar.gz'
    archive = fetch(url, 25000000)
    require(digest(archive) == checksum, 'AdGuard Home SHA-256 doğrulanamadı.')
    with tarfile.open(mode='r:gz', fileobj=io.BytesIO(archive)) as tar:
        entry = tar.getmember('./AdGuardHome/AdGuardHome')
        require(entry.isfile() and entry.size < 100000000, 'Beklenmeyen arşiv.')
        return tar.extractfile(entry).read()


def seed():
    data = fetch(FILTER_URL, 32000000)
    require(b'Title: AdGuard DNS filter' in data[:2048] and data.count(b'\n||') > 10000,
            'AdGuard DNS filtre listesi alınamadı.')
    return data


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
                        answers(host, port, 'www.youtube.com', True, interface)))
    except OSError:
        return False


# A known revision and independent hashes keep the installer reproducible.
ENGINE_REF = '5d106cda4124e54ad1725afe9264a64bf1f4772d'
ENGINES = {
    'exit': 'c4caa3073513bbe26d909fbb289d52f8367ee76ad303c3e0774f9c027ded197e',
    'source': 'c0acb986ef83cffbf16df238075de8f84290c4e1133cb78ef917dcd7e93b67d3',
}


def persistent_unit():
    return unit(persistent=True)


def unit(*, persistent=False):
    # Keep the original pilot unit byte-for-byte compatible. Only the explicit
    # panel action provisions writable persistent state for the service UID.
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


def pilot(identity, user):
    role = identity['role']
    require(role in WG and re.fullmatch('[0-9a-f]{24}', identity.get('exit_id', '')),
            'Önce panelde Tiran yönlendirmesini açın.')
    require(active(AGENT) and run('wg', 'show', WG[role], 'public-key') == identity['public_key'],
            'Panelde yönlendirme ve eşleştirmeyi kontrol edin.')
    rows = run('wg', 'show', WG[role], 'allowed-ips').splitlines()
    require(len(rows) == 1, 'İlk test için bu tünelde tek VPN sunucusu olmalı.')
    peer, allowed = rows[0].split()
    require(len(base64.b64decode(peer, validate=True)) == 32, 'Eş bilgisi geçersiz.')
    config = {'peer_key': peer, 'exit_id': identity['exit_id']}
    if role == 'exit':
        net = ipaddress.IPv4Network(allowed)
        pool = ipaddress.IPv4Network('10.244.231.0/24')
        require(net.prefixlen == 32 and pool[2] <= net[0] <= pool[254], 'Beklenmeyen kaynak adresi.')
        config['ip'] = str(net[0])
        for port in (DNS_PORT, WEB_PORT):
            require(not run('ss', '-H', '-lntu', f'sport = :{port}'), f'{port} kullanımda.')
    else:
        require(allowed == '0.0.0.0/0' and re.fullmatch('[A-Za-z0-9_-]{1,32}', user),
                'Tek test hesabı gerekiyor.')
        require(not private_json(SOURCE)['smart'], 'Akıllı DNS açık, mevcut kurallara dokunulmadı.')
        config['user'] = user
        require(dns_check(HUB, DNS_PORT, WG['source']),
                'Tiran DNS tünel üzerinden doğrulanamadı. Önce Tiran kurulumunu kontrol edin.')
    return config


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
                    print('ANYCONNECT DNS HAZIR • Test oturumu', data['sessions'], '• İstemci DNS paketi', packets)
                    return
        except (FileNotFoundError, KeyError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError('DNS testi başarısız. Panelde yalnız test hesabının seçili ve Tiran çıkışının hazır olduğunu kontrol edin.')
        time.sleep(2)


def prompt_hash():
    # No password on the command line, in a log, or in a pipe.
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            first = getpass.getpass('Yeni AdGuard parolası (en az 12 karakter): ')
            require(first == getpass.getpass('Aynı parolayı tekrar yazın: '), 'Parolalar eşleşmedi.')
        except (getpass.GetPassWarning, EOFError) as error:
            raise RuntimeError('Parola için etkileşimli bir SSH terminali kullanın.') from error
    return password_hash(first)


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


def enable_panel(identity):
    require(identity['role'] == 'exit', 'Bu komutu sadece Tiran çıkışında çalıştırın.')
    ctl = FILES / 'control'
    credential = PRIVATE / 'panel.json'
    require(not any(p.is_symlink() for p in (PRIVATE, FILES, UNIT, ctl, credential))
            and ctl.is_file() and UNIT.is_file() and active(UNIT.name), 'Önce Tiran DNS kurulumunu kontrol edin.')
    before = UNIT.read_text()
    if before == persistent_unit():
        require(credential.is_file() and login_required(), 'AdGuard panelini kontrol edin.')
        print('PANEL HAZIR • Kullanıcı local • Mevcut parola ve kurallar korundu.')
        return
    require(before == unit(), 'Hizmet özelleştirilmiş, işlem yapılmadı.')
    require(not credential.exists() and not any(os.path.lexists(d/STATE_NAME) for d in
            (STATE_ROOT, STATE_ROOT/'private')), 'Önceki panel verileri bulundu. Üzerine yazılmadı.')
    old_code = ctl.read_bytes()
    code = Path(__file__).read_bytes()
    require(digest(old_code) == OLD_CONTROL or old_code == code, 'Yönetim betiği farklı, işlem yapılmadı.')
    cfg = private_json(PRIVATE / 'initial.yaml')
    pilot_info = private_json(PRIVATE / 'pilot.json')
    require(identity.get('exit_id') == pilot_info['exit_id']
            and cfg['http']['address'] == f'127.0.0.1:{WEB_PORT}'
            and cfg['dns']['bind_hosts'] == [HUB] and cfg['dns']['port'] == DNS_PORT
            and cfg['dns']['allowed_clients'] == [pilot_info['ip'], HUB]
            and [u['name'] for u in cfg['users']] == ['local'], 'Beklenmeyen DNS veya kullanıcı ayarı.')
    status('exit', wait=5)
    cfg['users'][0]['password'] = prompt_hash()
    switched = False
    try:
        write(credential, json.dumps(cfg).encode())
        write(ctl, code, 0o700)
        switched = True
        write(UNIT, persistent_unit().encode(), 0o644)
        run('systemctl', 'daemon-reload')
        run('systemctl', 'restart', UNIT.name)
        status('exit', wait=32)
        require(login_required(), 'Panelin parola denetimi doğrulanamadı.')
    except BaseException:
        for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, signal.SIG_IGN)
        print('Panel açılamadı. Önceki AdGuard ayarları geri yükleniyor.', file=sys.stderr)
        if switched:
            try:
                run('systemctl', 'stop', UNIT.name)
                if UNIT.read_text() == persistent_unit():
                    subprocess.run(['systemctl', 'clean', '--what=state', UNIT.name], check=False, timeout=20)
            finally:
                write(UNIT, before.encode(), 0o644)
                run('systemctl', 'daemon-reload')
                run('systemctl', 'start', UNIT.name)
        write(ctl, old_code, 0o700)
        credential.unlink(missing_ok=True)
        raise
    print('PANEL HAZIR • Kullanıcı local • SSH üzerinden http://127.0.0.1:37777')


def restore(role):
    # Replace only our own version. Never downgrade a later agent update.
    target = BASE / MODULE[role]
    before = (PRIVATE/'original').read_bytes()
    require(digest(before) == ORIGINAL[role], 'Yedek doğrulanamadı.')
    require(target.is_file() and not target.is_symlink(), 'Ajan dosyası değişmiş.')
    if role == 'exit' and UNIT.exists():
        require(not UNIT.is_symlink() and UNIT.read_text() in (unit(), persistent_unit()),
                'Hizmet dosyası değişmiş.')
        run('systemctl', 'stop', UNIT.name)
        if UNIT.read_text() == persistent_unit():
            run('systemctl', 'clean', '--what=state', UNIT.name)
        run('systemctl', 'disable', UNIT.name)
        UNIT.unlink()
        run('systemctl', 'daemon-reload')
    was_active = active(AGENT)
    run('systemctl', 'stop', AGENT)
    (PRIVATE/'pilot.json').unlink(missing_ok=True)
    if digest(target.read_bytes()) == ENGINES[role]:
        write(target, before, 0o700)
    if was_active or (PRIVATE/'installing').exists():
        subprocess.run(['systemctl', 'reset-failed', AGENT], check=False, timeout=10)
        run('systemctl', 'start', AGENT, timeout=110)
    shutil.rmtree(FILES)
    shutil.rmtree(PRIVATE)
    print('DNS testi kaldırıldı. Önceki YouTube hizmeti korundu.')


def install(identity, user):
    role = identity['role']
    config = pilot(identity, user)
    target = BASE / MODULE[role]
    require((BASE/'.managed').is_file() and not target.is_symlink()
            and digest(target.read_bytes()) == ORIGINAL[role],
            'Ajan sürümü farklı. Yerel değişiklikler korunuyor.')
    require(all(not p.exists() and not p.is_symlink() for p in (PRIVATE, FILES, UNIT)),
            'Önceki kurulum var. Durum komutunu kullanın.')
    print('Kurulum dosyaları doğrulanıyor…', flush=True)
    engine = fetch(f'{REPO}/{ENGINE_REF}/scripts/{MODULE[role]}', 150000)
    require(digest(engine) == ENGINES[role], 'Ağ modülü SHA-256 doğrulaması başarısız.')
    compile(engine, MODULE[role], 'exec')
    if role == 'exit':
        exe, blocklist, cfg = binary(), seed(), settings(config['ip'])
    changed = created = False
    PRIVATE.mkdir(mode=0o700)
    try:
        FILES.mkdir(mode=0o700)
        created = True
        write(PRIVATE/'original', target.read_bytes())
        write(PRIVATE/'installing', b'1')
        write(FILES/'control', Path(__file__).read_bytes(), 0o700)
        if role == 'exit':
            write(PRIVATE/'initial.yaml', json.dumps(cfg).encode())
            write(FILES/'1.txt', blocklist, 0o644)
            write(FILES/'AdGuardHome', exe, 0o755)
            FILES.chmod(0o755)
        # Downloads may take a while. Ensure the same tunnel is still assigned.
        require(pilot(identity, user) == config and digest(target.read_bytes()) == ORIGINAL[role],
                'Tünel değişti, işlem iptal edildi.')
        changed = True
        run('systemctl', 'stop', AGENT)
        write(PRIVATE/'pilot.json', json.dumps(config).encode())
        write(target, engine, 0o700)
        if role == 'exit':
            write(UNIT, unit().encode(), 0o644)
            run('systemctl', 'daemon-reload')
        run('systemctl', 'start', AGENT, timeout=110)
        if role == 'exit':
            run('systemctl', 'enable', '--now', UNIT.name)
        status(role, wait=38)
        (PRIVATE/'installing').unlink()
    except BaseException:
        for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, signal.SIG_IGN)
        if changed:
            print('Kurulum tamamlanamadı. Önceki ayarlar geri yükleniyor.', file=sys.stderr)
            restore(role)
        else:
            if created:
                shutil.rmtree(FILES)
            shutil.rmtree(PRIVATE)
        raise


def cancel(*_):
    raise RuntimeError('Kurulum iptal edildi.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('install', 'status', 'remove', 'panel'))
    parser.add_argument('user', nargs='?', default='')
    args = parser.parse_args()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin', LC_ALL='C')
    os.umask(0o077)
    require(os.geteuid() == 0 and Path('/run/systemd/system').is_dir(), 'Ubuntu ve sudo gerekli.')
    with open('/run/userrtm-youtube-install.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identity = private_json(CONF)
        role = identity['role']
        require(role in MODULE, 'YouTube ajan rolü tanınmadı.')
        if args.action == 'panel':
            require(not args.user, 'Parolayı komut satırına yazmayın.')
            for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
                signal.signal(signum, cancel)
            enable_panel(identity)
        elif args.action == 'install' and not (PRIVATE/'pilot.json').exists():
            for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
                signal.signal(signum, cancel)
            install(identity, args.user)
        else:
            require((FILES/'control').is_file() and not FILES.is_symlink()
                    and not PRIVATE.is_symlink(), 'DNS testi kurulu değil.')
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
