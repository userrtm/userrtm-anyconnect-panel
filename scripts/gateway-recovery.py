#!/usr/bin/python3 -I
"""One registered panel ingress only. Read-only unless an operator explicitly chooses trial or undo."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import ipaddress
import os
from pathlib import Path
import re
import runpy
import socket
import ssl
import subprocess
import sys
import time

HELPER = '/usr/local/sbin/ocserv-panel-helper'
HUB = '10.78.0.1'
WG = 'userrtm-hub'
DURATION = 600
LE = Path('/etc/letsencrypt/live')
VERSION = Path('/opt/ocserv-panel/VERSION')


def command(*args, check=True, data=None):
    return subprocess.run(args, check=check, input=data, text=True, capture_output=True, timeout=4)


def table_name(peer, port):
    if (not isinstance(peer, str) or ipaddress.IPv4Address(peer) not in ipaddress.IPv4Network('10.78.0.0/24')
            or not 2 <= ipaddress.IPv4Address(peer).packed[-1] <= 254
            or type(port) is not int or not 1 <= port <= 65535 or port in (80, 18080)):
        raise ValueError('invalid relay')
    return f'userrtm_trial_{peer.split(".")[-1]}_{port}'


def owned_table(peer, port):
    table = table_name(peer, port)
    existing = command('nft', '-n', 'list', 'table', 'ip', table, check=False)
    if existing.returncode:
        # Never interpret a permission denied or a parser failure as an absent table.
        if f'table ip {table}' in command('nft', 'list', 'tables').stdout.splitlines():
            raise ValueError('unreadable table')
        return False
    if f'comment "userrtm-trial-v1/{peer}/{port}"' not in existing.stdout:
        raise ValueError('foreign table')
    return True


def active_trial(peer, port):
    return owned_table(peer, port) and command(
        'nft', 'get', 'element', 'ip', table_name(peer, port), 'affected', '{', peer, '}', check=False).returncode == 0


def checked_apply(batch):
    command('nft', '-c', '-f', '-', data=batch)
    command('nft', '-f', '-', data=batch)


def remove_trial(peer, port):
    if owned_table(peer, port):
        checked_apply(f'delete table ip {table_name(peer, port)}\n')


def set_trial(peer, port, seconds):
    table = table_name(peer, port)
    if type(seconds) is not int or not 1 <= seconds <= DURATION:
        raise ValueError('invalid duration')
    replace = ''
    if owned_table(peer, port):
        if active_trial(peer, port):
            raise ValueError('trial already active')
        replace = f'delete table ip {table}\n'
    # No accept/drop rule. The timed set also guards the response direction.
    # An expired element cannot match, even if the SSH session disappears.
    syn = 'tcp flags & syn == syn tcp option maxseg size > 1160 tcp option maxseg size set 1160'
    checked_apply(f'''{replace}create table ip {table}
add set ip {table} affected {{ type ipv4_addr; flags timeout; }}
add element ip {table} affected {{ {peer} timeout {seconds}s }}
add chain ip {table} from_peer {{ type filter hook input priority -151; policy accept; }}
add chain ip {table} to_peer {{ type filter hook output priority -151; policy accept; }}
add rule ip {table} from_peer iifname "{WG}" ip saddr @affected ip daddr {HUB} tcp dport {port} {syn} comment "userrtm-trial-v1/{peer}/{port}"
add rule ip {table} to_peer oifname "{WG}" ip saddr {HUB} ip daddr @affected tcp sport {port} {syn}
''')


def registered(helper, domain):
    entries = helper['load_tunnels']()['gateways']
    matches = [(key, state) for key, state in entries.items()
               if (state.get('applied') or {}).get('domain') == domain]
    if len(matches) != 1 or not helper['verified_ingress'](entries, matches[0][0]):
        raise ValueError('unverified or ambiguous registration')
    return matches[0][1]


def local_tls_status(helper, domain, port):
    """Keep the same CA, SNI and leaf checks with a pre-1.8.46 hub."""
    lineage = LE / ('userrtm-ingress-' + hashlib.sha256(domain.encode()).hexdigest()[:20])
    try:
        leaf = (lineage / 'fullchain.pem').read_text().partition('-----END CERTIFICATE-----')
        expected = ssl.PEM_cert_to_DER_cert(leaf[0] + leaf[1])
        context = ssl.create_default_context()
    except (OSError, ValueError):
        return None
    connected = False
    try:
        with socket.create_connection((HUB, port), timeout=1.5) as conn:
            connected = True
            conn.settimeout(2)
            with context.wrap_socket(conn, server_hostname=domain) as tls:
                return 'ok' if tls.getpeercert(binary_form=True) == expected else 'cert'
    except ssl.SSLCertVerificationError:
        return 'cert'
    except TimeoutError:
        return 'tls_timeout' if connected else 'tcp_timeout'
    except OSError:
        return 'tls' if connected else 'tcp'


def maxseg_option():
    # Linux UAPI <linux/tcp.h>. Some Python builds omit the symbolic name.
    # Confirm the setting on the connected socket before counting a small probe.
    return getattr(socket, 'TCP_MAXSEG', 2 if sys.platform == 'linux' else None)


@contextmanager
def probe_socket(address, small):
    if not small:
        with socket.create_connection((address, 443), timeout=3) as conn:
            yield conn
        return
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conn:
        conn.settimeout(3)
        option = maxseg_option()
        if option is None:
            yield None
            return
        try:
            conn.setsockopt(socket.IPPROTO_TCP, option, 1160)
        except OSError:
            yield None
            return
        conn.connect((address, 443))
        try:
            size = conn.getsockopt(socket.IPPROTO_TCP, option)
        except OSError:
            size = 0
        yield conn if 0 < size <= 1160 else None


def attempt(helper, domain, address, small):
    # Isolate TCP size as the only variable. Use the same SNI and trust roots
    # for both attempts, with no ALPN change, automatic fallback or HTTP login.
    context = ssl.create_default_context()
    connected = False
    try:
        with probe_socket(address, small) as conn:
            if conn is None:
                return 'MSS_UNAVAILABLE'
            connected = True
            conn.settimeout(5)
            with context.wrap_socket(conn, server_hostname=domain):
                return 'OK'
    except ssl.SSLCertVerificationError:
        return 'CERT'
    except TimeoutError:
        return 'TLS_TIMEOUT' if connected else 'TCP_TIMEOUT'
    except OSError:
        return 'TLS_ERROR' if connected else 'TCP_ERROR'


def validate_path(helper, hub, domain, state, port):
    current = registered(helper, domain)
    if (current.get('applied') != current.get('desired') or not hub['same_forwarding'](state, current)
            or hub['vpn_ports'](helper)[0] != port):
        return 'GATEWAY_CHANGED'
    if helper['gateway_health'](current, int(time.time()))[2] is False:
        return 'WG_DOWN'
    if not hub['dns_matches'](domain, current['public_ip']):
        return 'DNS_MISMATCH'
    if hub['gateway_banned'](current['hub_address']):
        return 'PEER_BANNED'
    return 'OK'


def diagnose(helper, hub, domain, mode):
    if mode not in ('check', 'trial', 'undo'):
        raise ValueError('unknown action')
    state = registered(helper, domain)
    peer = state['hub_address']
    port = hub['vpn_ports'](helper)[0]
    table_name(peer, port)
    if mode == 'undo':
        remove_trial(peer, port)
        return 'UNDO_OK'
    address = helper['check_gateway_ip'](state['public_ip'], {})
    status = validate_path(helper, hub, domain, state, port)
    if status != 'OK':
        return status
    print('Kayıt ve DNS doğrulandı. Ana sunucunun TLS yanıtı kontrol ediliyor.', flush=True)
    local = hub.get('local_tls_status', local_tls_status)(helper, domain, port)
    if local in ('timeout', 'tcp_timeout', 'tls_timeout'):
        # Older hubs return a single code. Retry the same address and SNI
        # with this script's stage-aware probe before suggesting any action.
        local = local_tls_status(helper, domain, port)
    if local != 'ok':
        return 'LOCAL_' + (local or 'UNKNOWN').upper()
    if active_trial(peer, port):
        return 'TRIAL_ACTIVE'
    for number in (1, 2):
        normal = attempt(helper, domain, address, False)
        print(f'{number}. Normal TLS · {normal}', flush=True)
        if normal == 'OK':
            return 'NORMAL_OK' if number == 1 else 'INTERMITTENT'
        if normal != 'TLS_TIMEOUT':
            return normal
        reduced = attempt(helper, domain, address, True)
        print(f'{number}. Küçük TCP · {reduced}', flush=True)
        if reduced != 'OK':
            return 'REDUCED_' + reduced
    if mode != 'trial':
        return 'SIZE_SENSITIVE'
    status = validate_path(helper, hub, domain, state, port)
    if status != 'OK':
        return status
    # Block synchronizer/overlapping trial, not account logins. Any exception
    # or unverified outcome after the batch removes the temporary table.
    keep = False
    set_trial(peer, port, DURATION)
    try:
        if attempt(helper, domain, address, False) != 'OK':
            return 'RECHECK_FAILED'
        if validate_path(helper, hub, domain, state, port) != 'OK' or not active_trial(peer, port):
            return 'RECHECK_FAILED'
        keep = True
        return 'TRIAL_OK'
    finally:
        if not keep:
            remove_trial(peer, port)


MESSAGES = {
    'NORMAL_OK': 'Ana sunucudan dış TLS ilk denemede geçti. Telefonda Log ekranına bakın.',
    'INTERMITTENT': 'Normal bağlantı ikinci kontrolde geçti. Boyut sorunu doğrulanamadı.',
    'GATEWAY_CHANGED': 'Giriş kaydı değişti veya son bağlantı bildirimi güncel değil.',
    'WG_DOWN': 'WireGuard el sıkışması güncel değil. Giriş sunucusunu kontrol edin.',
    'DNS_MISMATCH': 'Alan adı yalnızca kayıtlı giriş IPv4 adresine çözülmüyor.',
    'PEER_BANNED': 'Giriş adresi geçici engel listesinde. Otomatik kaldırılmadı.',
    'SIZE_SENSITIVE': 'Normal TLS iki kez zaman aşımına uğradı. Küçük paketli iki deneme geçti.',
    'TRIAL_OK': 'Yeni TCP bağlantılarında geçici ayar çalıştı. Şimdi telefonda tekrar bağlanın. En geç 10 dakikada kendiliğinden sona erer.',
    'TRIAL_ACTIVE': 'Geçici deneme zaten etkin. Süre uzatılmadı.',
    'RECHECK_FAILED': 'Son kontrol başarısız oldu. Deneme geri alındı.',
    'UNDO_OK': 'Bu girişin geçici denemesi kapalı.',
    'REDUCED_MSS_UNAVAILABLE': 'Küçük TCP boyutu doğrulanamadı. Deneme uygulanmadı.',
    'LOCAL_UNKNOWN': 'Ana sunucuda kurulu giriş sertifikası okunamadı.',
    'LOCAL_CERT': 'Ana sunucunun sunduğu sertifika doğrulanamadı.',
    'LOCAL_TCP': 'Ana sunucuda VPN servisine TCP bağlantısı kurulamadı.',
    'LOCAL_TLS': 'Ana sunucuda TLS görüşmesi başarısız oldu.',
    'LOCAL_TCP_TIMEOUT': 'Ana sunucunun VPN portu yerel TCP bağlantısına yanıt vermedi.',
    'LOCAL_TLS_TIMEOUT': 'Yerel TCP bağlantısı açıldı ancak VPN servisinin TLS yanıtı gecikti.',
    'LOCAL_TIMEOUT': 'Ana sunucunun yerel bağlantısı zaman aşımına uğradı.',
}


def main():
    parser = argparse.ArgumentParser(description='Ana panelde tek bir yönetilen VPN girişini kontrol et.')
    parser.add_argument('domain')
    parser.add_argument('mode', choices=('check', 'trial', 'undo'), nargs='?', default='check')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Ana panelde sudo ile çalıştırın.')
    os.environ['PATH'] = '/usr/sbin:/usr/bin:/sbin:/bin'
    try:
        helper = runpy.run_path(HELPER)
        hub = runpy.run_path(str(helper['HUB_PROGRAM']))
        domain = helper['validate_endpoint_host'](args.domain)
        try:
            version = VERSION.read_text().strip()
        except OSError:
            version = ''
        label = version if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version) else '?'
        source = 'panel' if 'local_tls_status' in hub else 'araç'
        option = 'Python' if hasattr(socket, 'TCP_MAXSEG') else 'sistem'
        print(f'Panel {label} · TLS kontrolü {source} · MSS {option}', flush=True)
        if not all(name in helper for name in ('load_tunnels', 'verified_ingress', 'check_gateway_ip', 'gateway_health')) or not all(
                name in hub for name in ('LOCK', 'vpn_ports', 'same_forwarding', 'dns_matches', 'gateway_banned')):
            raise SystemExit('Ana sunucunun tünel denetimleri eksik. Ağ ayarları değiştirilmedi.')
        with hub['LOCK'].open('a') as lock:
            deadline = time.monotonic() + 16
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.25)
            result = diagnose(helper, hub, domain, args.mode)
    except FileNotFoundError as error:
        if error.filename == HELPER or error.filename == '/usr/local/sbin/userrtm-tunnel-hub':
            raise SystemExit('Ana panel veya tünel bileşeni bulunamadı. Ana panel VPS’inde çalıştırın.') from None
        raise SystemExit('Kontrol için gereken bir dosya veya komut bulunamadı.') from None
    except BlockingIOError:
        raise SystemExit('Panelde kontrol sürüyor. Biraz sonra tekrar deneyin.') from None
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
        raise SystemExit(f'Kontrol tamamlanamadı ({type(error).__name__}). Varsa geçici kural en geç 10 dakikada sona erer.') from None
    print(result, MESSAGES.get(result, 'Bağlantı doğrulanamadı.'))
    if result not in ('TRIAL_OK', 'TRIAL_ACTIVE', 'UNDO_OK', 'RECHECK_FAILED'):
        print('Ağ ayarları değiştirilmedi.')


if __name__ == '__main__':
    main()
