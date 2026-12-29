#!/usr/bin/python3 -I
"""Change one managed VPS between an automatic ingress and an independent VPN node.

The old registration stays on disk until both sides agree on commit. The journal
is private and durable. Re-running the same installer after a lost SSH or HTTPS
connection resolves the transaction with the original panel before any cleanup.
"""
import argparse
from contextlib import ExitStack
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import warnings
from urllib.error import HTTPError

SCRIPTS = Path(__file__).resolve().parent
NODE = runpy.run_path(str(SCRIPTS / 'node-agent.py'))
GATE = runpy.run_path(str(SCRIPTS / 'tunnel-agent.py'))
PRE = runpy.run_path(str(SCRIPTS / 'install-preflight.py'))
ENGINE = runpy.run_path(str(SCRIPTS / 'node-engine.py'))
ROOT = Path('/var/lib/userrtm-roles')
ACTIVE = ROOT / 'active.json'
UNITS = Path('/etc/systemd/system')
SBIN = Path('/usr/local/sbin')
NODE_AGENT = SBIN / 'any-node'
TUNNEL_AGENT = SBIN / 'userrtm-tunnel'
WG = 'wg-quick@userrtm.service'
NAT = 'ocserv-nat.service'
VPN = 'ocserv.service'
TIMER = {'node': 'userrtm-node-sync.timer', 'gateway': 'userrtm-tunnel.timer'}
SERVICE = {'node': VPN, 'gateway': WG}
REGISTER = {'node': NODE['CONFIG'], 'gateway': GATE['CONFIG']}
RUNTIME = {'node': NODE['RUNTIME'], 'gateway': GATE['STATE']}
TOOLS = ('any-node', 'ocserv-nat', 'ocserv-panel-traffic', 'ocserv-node-connectivity')
CURRENT = Path('/usr/local/lib/userrtm-node/current')
FILES = {
    'node': [NODE['OCSERV'], UNITS / 'ocserv.service.d/userrtm-node.conf', UNITS / NAT,
             UNITS / 'userrtm-node-update.service', Path('/etc/sysctl.d/99-ocserv-node.conf'),
             Path('/etc/letsencrypt/renewal-hooks/deploy/userrtm-ocserv-node'),
             *(SBIN / name for name in TOOLS), CURRENT],
    'gateway': [GATE['WG_CONFIG'], TUNNEL_AGENT, Path('/etc/sysctl.d/99-userrtm-tunnel.conf')],
}
EXCLUDE = ('/opt/ocserv-panel', '/etc/ocserv-panel/tunnel-hub.json', '/etc/ocserv-panel/nodes.json',
           '/etc/systemd/system/ocserv-panel.service', '/etc/systemd/system/userrtm-tunnel-hub.timer',
           '/etc/wireguard/userrtm-hub.conf', '/sys/class/net/userrtm-hub', '/var/lib/userrtm-panel-install.state')
CODE = re.compile(r'R1-[A-Za-z0-9_-]{43}')
NODE_DROP = UNITS / 'ocserv.service.d/96-userrtm-node-engine.conf'


class Refused(Exception):
    pass


def require(condition, message='Sunucu yapılandırması doğrulanamadı.'):
    if not condition:
        raise Refused(message)


def run(*args, timeout=30, data=None):
    return subprocess.run(args, input=data, capture_output=True, check=True, text=True,
                          timeout=timeout).stdout.strip()


def unit(*args):
    return run('systemctl', *args, timeout=60)


def running(name):
    result = unit('show', '-p', 'ActiveState', '--value', name)
    require(result in ('active', 'failed', 'inactive'), 'Servis işlem halinde. Daha sonra tekrar deneyin.')
    return result == 'active'


def save(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    NODE['write_json'](path, value)
    descriptor = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def private(path, limit=8192):
    ENGINE['trusted'](path)
    attrs = path.stat()
    require(attrs.st_nlink == 1 and not attrs.st_mode & 0o077 and attrs.st_size <= limit)
    return json.loads(path.read_bytes())


def lock(stack, path, *, wait=0):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    ENGINE['trusted'](path.parent, directory=True)
    require(not path.is_symlink())
    handle = stack.enter_context(path.open('a'))
    until = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= until:
                raise
            time.sleep(.25)


def paths(role):
    timer = TIMER[role]
    return [*FILES[role], UNITS / timer, UNITS / timer.replace('.timer', '.service'),
            REGISTER[role].parent]


def source_config(role, origin):
    config = private(REGISTER[role])
    registered = GATE['panel_url'](config['panel'])
    require(registered == config['panel'] and (not origin or GATE['panel_url'](origin) == registered),
            'Bu VPS başka bir panele kayıtlı. Kayıtlı HTTPS adresini kullanın.')
    pattern = NODE['KEY'] if role == 'node' else GATE['TOKEN']
    require(pattern.fullmatch(config['key']))
    if role == 'node':
        require(config.get('admission') is True and not any(
            config.get(k) for k in ('staged', 'reenroll', 'next_host')) and config['port'] == 443,
            'Yalnızca kurulumu tamamlanmış, erişim denetimi etkin 443 portlu node dönüştürülebilir.')
        GATE['gateway_domain'](config['host'])
    else:
        require(config.get('hub') is True, 'Yalnızca otomatik WireGuard tüneli dönüştürülebilir.')
    return config


def verify_source(role, config):
    require(running(SERVICE[role]) and running(TIMER[role]), 'Mevcut sunucu çalışır durumda olmalıdır.')
    for name in (SERVICE[role], TIMER[role]):
        require(unit('is-enabled', name) == 'enabled')
    if role == 'node':
        for name in TOOLS:
            tool = SBIN / name
            require(tool.is_symlink() and tool.readlink() == CURRENT / name)
            ENGINE['trusted'](tool.resolve(strict=True))
        ENGINE['trusted'](NODE['OCSERV'])
        text = NODE['OCSERV'].read_text()
        require(b'engine-admission.lock' in NODE_AGENT.read_bytes() and NODE['has_admission_hooks']()
                and not re.search(r'(?m)^\s*(?:\[|include\s*=)', text)
                and re.findall(r'(?m)^[ \t]*auth[ \t]*=[ \t]*([^#\n]+)', text)
                == ['"plain[passwd=/run/ocserv-node/ocpasswd]"']
                and all(re.findall(rf'(?m)^[ \t]*{proto}-port[ \t]*=[ \t]*([^#\s]+)', text) == ['443']
                        for proto in ('tcp', 'udp'))
                and not running('ocserv.socket') and running(NAT)
                and 'path=/usr/sbin/ocserv ' in unit('show', '-p', 'ExecStart', '--value', VPN) + ' ',
                'Yönetilen node doğrulanamadı. Node ajanını güncelleyip tekrar deneyin.')
    else:
        for path in (TUNNEL_AGENT, GATE['WG_CONFIG'], GATE['ROUTE']):
            ENGINE['trusted'](path)
        hub = GATE['hub_parameters'](private(GATE['ROUTE'])['hub'])
        key = GATE['gateway_private_key']()
        require(GATE['WG_CONFIG'].read_text() == GATE['gateway_wireguard'](key, hub)
                and run('wg', 'pubkey', data=key + '\n') == run('wg', 'show', 'userrtm', 'public-key')
                and run('wg', 'show', 'userrtm', 'peers') == hub['public_key']
                and GATE['wireguard_peer'](GATE['HUB']) == hub['public_key']
                and GATE['exists'](), 'Tünel yapılandırması veya WireGuard eşi doğrulanamadı.')


def verify_target(role):
    require(not any(os.path.lexists(p) for p in paths(role) if p != NODE['OCSERV'])
            and not os.path.lexists(RUNTIME[role]) and not running(TIMER[role])
            and not running(SERVICE[role]), 'Hedefte başka bir kurulum bulundu. İşlem durduruldu.')
    PRE['check_port'](80, 'tcp')
    if role == 'node':
        require(not running('ocserv.socket') and not running(NAT) and not os.path.lexists(NODE_DROP))
        if os.path.lexists(NODE['OCSERV']):
            # The previous apt transaction may have left its inactive stock sample.
            ENGINE['trusted'](NODE['OCSERV'])
            require(run('dpkg-query', '-S', str(NODE['OCSERV'])).startswith('ocserv: ')
                    and str(NODE['OCSERV']) not in run('dpkg', '--verify', 'ocserv'),
                    'Mevcut ocserv yapılandırmasının üzerine yazılamaz.')
        PRE['check_vpn_ports'](443)
    else:
        require(not os.path.lexists('/sys/class/net/userrtm'))
        # Process titles differ across packaged and managed ocserv builds.
        # Only the main PID of this unit may own either public listener.
        pid = unit('show', '-p', 'MainPID', '--value', VPN)
        require(re.fullmatch(r'[1-9][0-9]*', pid))
        for flag in ('-Hlntp', '-Hlnup'):
            lines = run('ss', flag, 'sport = :443').splitlines()
            require(lines and all(set(re.findall(r'pid=([0-9]+)', line)) == {pid} for line in lines),
                    '443 portunu yalnızca yönetilen node kullanmalıdır.')


def packages(role):
    script = 'install-node.sh' if role == 'node' else 'install-tunnel.sh'
    actions = ('for name in "${node_units[@]}"; do check_idle "$name"; done; install_node_packages'
               if role == 'node' else 'ROLE=--gateway; PACKAGES=("${GATEWAY_PACKAGES[@]}"); install_tunnel_packages')
    run('/bin/bash', '-ec', 'source "$1"; ' + actions, 'packages', SCRIPTS / script, timeout=900)
    if role == 'gateway':
        require('table ip userrtm_relay' not in run('nft', 'list', 'tables').splitlines(),
                'Başka bir yönlendirme kuralı bulundu.')


def request(tx, phase, **extra):
    config = tx['original']
    data = {field: tx[field] for field in ('source', 'target', 'code')}
    body = json.dumps({**data, 'phase': phase, **extra}).encode()
    # The panel checks the public TLS endpoint before marking a candidate
    # ready and again on commit. This can spend 12s on a slow mobile path.
    response = GATE['request_panel'](config, '/api/servers/convert', body,
                                     {'Authorization': 'Bearer ' + config['key'],
                                      'Content-Type': 'application/json'},
                                     timeout=22 if phase in ('status', 'commit') else 6)
    require(len(response) <= 2048)
    result = json.loads(response)
    require(isinstance(result, dict) and result.get('state') in
            ('busy', 'prepared', 'switched', 'ready', 'committed', 'aborted'))
    if result['state'] not in ('aborted', 'busy'):
        host = GATE['gateway_domain'](result['host'])
        require(host == result['host'] and host == tx.get('host', config.get('host', host))
                and result.get('port') == 443, 'Kayıtlı sunucu adresi veya portu değişti.')
    if phase == 'switch' and result['state'] == 'switched':
        if tx['target'] == 'gateway':
            require(GATE['TOKEN'].fullmatch(result['key']))
            GATE['hub_parameters'](result['hub'])
        else:
            require(NODE['KEY'].fullmatch(result['key']))
    return result


def wait_panel(tx, phase, waiting, ready):
    deadline = time.monotonic() + 300
    while True:
        reply = request(tx, phase)
        if reply['state'] == ready:
            return reply
        require(reply['state'] == waiting and time.monotonic() < deadline,
                'Sunucu henüz hazır değil. Bağlantılar kapatılmadı.')
        print('Açık oturumların bitmesi bekleniyor…' if waiting == 'busy'
              else 'Yeni sunucunun VPN ve TLS doğrulaması bekleniyor…', flush=True)
        time.sleep(15 if waiting == 'busy' else 5)


def snapshot(tx):
    directory = Path(tempfile.mkdtemp(prefix='backup-', dir=ROOT))
    for path in [*paths(tx['source']), NODE_DROP]:
        if not os.path.lexists(path):
            continue
        dest = directory / path.relative_to('/')
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        if path.is_symlink():
            dest.symlink_to(path.readlink())
        elif path.is_dir():
            shutil.copytree(path, dest, symlinks=True)
        else:
            shutil.copy2(path, dest)
            require(path.read_bytes() == dest.read_bytes(), 'Yedek doğrulanamadı.')
    require(private(directory / REGISTER[tx['source']].relative_to('/')) == tx['original'])
    if tx['source'] == 'gateway':
        batch = run('nft', '-n', 'list', 'table', 'ip', GATE['TABLE']) + '\n'
        require('table ip userrtm_relay {' in batch and '10.78.0.1' in batch and '"userrtm"' in batch
                and all('counter ' + name in batch for name in ('tcp_rx', 'tcp_tx', 'udp_rx', 'udp_tx')))
        run('nft', '-c', '-f', '-', data='delete table ip userrtm_relay\n' + batch)
        GATE['write'](directory / 'relay.nft', batch)
        if NODE['OCSERV'].is_file():
            shutil.copy2(NODE['OCSERV'], directory / 'ocserv.sample')
    tx['backup'] = directory.name
    print(f'Yedek doğrulandı: {directory}', flush=True)


def checkpoint(tx, stage):
    tx['stage'] = stage
    save(ACTIVE, tx)


def stop_source(tx):
    role = tx['source']
    unit('disable', '--now', TIMER[role])
    unit('stop', TIMER[role].replace('.timer', '.service'))
    if role == 'node':
        ENGINE['idle']()
        unit('disable', '--now', VPN)
        unit('stop', NAT)
        run(SBIN / 'ocserv-nat', '--remove')
    else:
        run('nft', 'delete', 'table', 'ip', GATE['TABLE'])
        unit('disable', '--now', WG)
    require(not running(SERVICE[role]))
    PRE['check_vpn_ports'](443)
    PRE['check_port'](80, 'tcp')


def start_target(tx, reply, secret):
    role = tx['target']
    key = reply['key']
    config = {'panel': tx['original']['panel'], 'key': key}
    if role == 'node':
        save(REGISTER[role], {**config, 'host': tx['host'], 'port': 443, 'admission': True})
        run('/bin/bash', '-ec', 'source "$1"; install_node_units', 'units', SCRIPTS / 'install-node.sh',
            timeout=90)
        unit('daemon-reload')
        run(NODE_AGENT, 'certificate', timeout=240)
        run(NODE_AGENT, 'sync', timeout=60)
    else:
        if tx.get('panel_ip'):
            config['panel_ip'] = tx['panel_ip']
        hub = GATE['gateway_hub'](config, GATE['hub_parameters'](reply['hub']))
        save(REGISTER[role], {**config, 'hub': True})
        GATE['write'](GATE['WG_CONFIG'], GATE['gateway_wireguard'](secret, hub))
        run('install', '-m', '0755', SCRIPTS / 'tunnel-agent.py', TUNNEL_AGENT)
        run('/bin/bash', '-ec', 'source "$1"; install_gateway_units', 'units', SCRIPTS / 'install-tunnel.sh')
        unit('enable', '--now', WG)
        run(TUNNEL_AGENT, 'sync', timeout=40)
    unit('enable', '--now', TIMER[role])


def verified(tx):
    role = tx['target']
    config = private(REGISTER[role])
    require(config.get('panel') == tx['original']['panel'] and running(TIMER[role]) and running(SERVICE[role]))
    if role == 'node':
        require(config.get('admission') is True and config.get('host') == tx['host']
                and NODE['local_health'](config).get('vpn_ready') is True
                and private(NODE['SNAPSHOT'], NODE['MAX_REPLY']).get('deadline', 0) > NODE['boot_seconds']())
    else:
        hub = GATE['hub_parameters'](private(GATE['ROUTE'])['hub'])
        require(GATE['exists']() and GATE['has_recent_handshake'](hub['public_key'])
                and GATE['verify_route']({'domain': tx['host'], 'address': GATE['HUB'],
                                          'port': hub['tcp_port'], 'public_key': hub['public_key']}) is None)


def retire(tx, role):
    """Keep retired files in the private backup. Never purge packages or WG peers."""
    files = paths(role) + [RUNTIME[role]]
    if role == 'node':
        files.append(NODE_DROP)
    for path in files:
        if os.path.lexists(path):
            dest = ROOT / tx['backup'] / 'retired' / path.relative_to('/')
            dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            require(not os.path.lexists(dest))
            shutil.move(path, dest)
    unit('daemon-reload')


def stop_candidate(tx):
    target = tx['target']
    timer = TIMER[target]
    if (UNITS / timer).is_file():
        unit('disable', '--now', timer)
        if (UNITS / timer.replace('.timer', '.service')).is_file():
            unit('stop', timer.replace('.timer', '.service'))
    if target == 'node':
        if running(VPN):
            ENGINE['idle']()
        unit('disable', '--now', VPN)
        if running(NAT):
            unit('stop', NAT)
            run(SBIN / 'ocserv-nat', '--remove')
    else:
        if GATE['exists']():
            run('nft', 'delete', 'table', 'ip', GATE['TABLE'])
        if GATE['WG_CONFIG'].exists():
            unit('disable', '--now', WG)
    retire(tx, target)


def restore(tx):
    role = tx['source']
    require(private(REGISTER[role]) == tx['original'])
    if role == 'node':
        unit('start', NAT)
        unit('enable', '--now', VPN)
    else:
        sample = ROOT / tx['backup'] / 'ocserv.sample'
        if sample.is_file() and not os.path.lexists(NODE['OCSERV']):
            shutil.copy2(sample, NODE['OCSERV'])
        unit('enable', '--now', WG)
        if not GATE['exists']():
            run('nft', '-f', '-', data=(ROOT / tx['backup'] / 'relay.nft').read_text())
    unit('enable', '--now', TIMER[role])
    verify_source(role, tx['original'])


def complete(tx):
    checkpoint(tx, 'committed')
    retire(tx, tx['source'])
    ACTIVE.unlink()
    print('Dönüşüm tamamlandı. Eski rolün dosyaları özel yedekte saklanıyor.')


def resolve(tx):
    # An interrupted commit may already have succeeded. Only the original
    # panel can resolve it. Never tear down a possibly live target on timeout.
    if tx['stage'] == 'committed':
        complete(tx)
        return True
    if tx['stage'] not in ('aborted', 'restoring'):
        for attempt in range(3):
            try:
                reply = request(tx, 'abort')
                break
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(2)
        if reply['state'] == 'committed':
            require(tx['stage'] == 'committing')
            complete(tx)
            return True
        require(reply['state'] == 'aborted')
        checkpoint(tx, 'aborted' if tx['stage'] in ('activating', 'committing') else 'restoring')
    if tx['stage'] == 'aborted':
        stop_candidate(tx)
        checkpoint(tx, 'restoring')
    restore(tx)
    ACTIVE.unlink()
    print('Önceki sunucu rolü geri yüklendi ve doğrulandı.')
    return False


def transition(stack, tx):
    source, target = tx['source'], tx['target']
    require(not os.path.lexists(ACTIVE))
    result = wait_panel(tx, 'prepare', 'busy', 'prepared')
    tx['host'] = result['host']
    PRE['check_node_acme'](tx['host'])
    if target == 'node':
        runpy.run_path(str(SCRIPTS.parent / 'helper/ocserv-panel-helper'))['acme_email']()
    print('Kaynak çalışırken hedef paketleri hazırlanıyor…', flush=True)
    packages(target)
    extra, secret = {}, None
    if target == 'gateway':
        secret = run('wg', 'genkey')
        extra['wireguard_key'] = run('wg', 'pubkey', data=secret + '\n')
        require(GATE['WG_KEY'].fullmatch(secret) and GATE['WG_KEY'].fullmatch(extra['wireguard_key']))
    # Package downloads can outlive a session sample or a pending code.
    wait_panel(tx, 'prepare', 'busy', 'prepared')
    verify_target(target)
    lock(stack, RUNTIME[source] / 'sync.lock', wait=35)
    if source == 'node':
        lock(stack, REGISTER[source].with_suffix('.lock'))
        lock(stack, RUNTIME['node'] / 'engine-admission.lock')
        ENGINE['idle']()
    verify_source(source, tx['original'])
    require(private(REGISTER[source]) == tx['original'])
    snapshot(tx)
    checkpoint(tx, 'switching')
    try:
        reply = request(tx, 'switch', **extra)
        require(reply['state'] == 'switched', 'Sunucu meşgul. Bağlantılar kapatılmadı.')
        stop_source(tx)
        checkpoint(tx, 'activating')
        if target == 'node':
            lock(stack, RUNTIME['node'] / 'engine-admission.lock')
        start_target(tx, reply, secret)
        wait_panel(tx, 'status', 'switched', 'ready')
        verified(tx)
        checkpoint(tx, 'committing')
        require(request(tx, 'commit')['state'] == 'committed')
        complete(tx)
    except BaseException:
        if not resolve(tx):
            raise


def main(args):
    require(os.geteuid() == 0 and not any(os.path.lexists(p) for p in EXCLUDE),
            'Ana panel veya WireGuard merkezi dönüştürülemez.')
    ROOT.mkdir(mode=0o700, exist_ok=True)
    ENGINE['trusted'](ROOT, directory=True)
    require(not ROOT.stat().st_mode & 0o077)
    with ExitStack() as stack:
        lock(stack, ROOT / 'install.lock')
        if os.path.lexists(ACTIVE):
            tx = private(ACTIVE)
            require(tx['target'] == args.target and re.fullmatch(r'backup-[a-zA-Z0-9_-]+', tx['backup']),
                    'Yarım kalan dönüşümü aynı kurulum komutuyla tamamlayın.')
            if args.origin:
                require(GATE['panel_url'](args.origin) == tx['original']['panel'])
            ENGINE['trusted'](ROOT / tx['backup'], directory=True)
            require(private(ROOT / tx['backup'] / REGISTER[tx['source']].relative_to('/')) == tx['original'])
            if tx['stage'] != 'committed' and RUNTIME['node'].exists():
                lock(stack, RUNTIME['node'] / 'engine-admission.lock')
            require(resolve(tx), 'Önceki işlem geri alındı. Yeni dönüşüm için panelden yeni bir kod alın.')
            return
        target = args.target
        source = 'gateway' if target == 'node' else 'node'
        config = source_config(source, args.origin)
        require(args.panel_ip is None or target == 'gateway')
        verify_source(source, config)
        verify_target(target)
        print(f'{source} → {target}. Panelde bu sunucu için oluşturulan rol dönüşüm kodunu girin.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            code = getpass.getpass('Dönüşüm kodu: ').strip()
        require(CODE.fullmatch(code), 'Geçersiz rol dönüşüm kodu.')
        tx = {'source': source, 'target': target, 'original': config, 'code': code, 'panel_ip': args.panel_ip}
        transition(stack, tx)


def interrupted(*args):
    raise Refused('İşlem kesildi.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('target', choices=('node', 'gateway'))
    parser.add_argument('origin', nargs='?')
    route = parser.add_mutually_exclusive_group()
    route.add_argument('--panel-ip', type=GATE['panel_ipv4'])
    route.add_argument('--panel-dns', action='store_const', const='', dest='panel_ip')
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    os.environ['NEEDRESTART_MODE'] = 'l'
    try:
        main(parser.parse_args())
    except (Exception, KeyboardInterrupt) as error:
        # Never echo credential-bearing response bodies, commands or API headers.
        reason = str(error) if isinstance(error, Refused) else type(error).__name__
        if isinstance(error, HTTPError):
            reason = f'Panel dönüşüm isteğini kabul etmedi (HTTP {error.code}).'
        if isinstance(error, (BlockingIOError, ENGINE['Busy'])):
            reason = 'Açık bağlantılar veya bekleyen işlem var. Oturumları kapatmadan tekrar deneyin.'
        if os.path.lexists(ACTIVE):
            reason += ' Kurtarma kaydı saklandı. Aynı kurulum komutunu yeniden çalıştırın.'
        sys.exit(f'Dönüşüm durduruldu. {reason}')
