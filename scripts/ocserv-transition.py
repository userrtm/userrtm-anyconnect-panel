#!/usr/bin/python3 -I
"""Opt-in maintenance for the panel's systemd-based ocserv 1.3.0 hub.

The original package and unit stay installed. A service-private bind mount
selects 1.6.1; the panel and admin CLI use the corresponding local tools.
No network downloads, package management, firewall edits or customer restores.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack

APP = Path('/opt/ocserv-panel')
HELPER = Path('/usr/local/sbin/ocserv-panel-helper')
HUB = Path('/usr/local/sbin/userrtm-tunnel-hub')
PREFIX = Path('/opt/userrtm-ocserv/1.6.1')
STAGE = Path(__file__).with_name('prepare-ocserv-161.sh')
STATE_ROOT = Path('/var/lib/userrtm-ocserv-transition')
STATE = STATE_ROOT
DROP = Path('/etc/systemd/system/ocserv.service.d/95-userrtm-161.conf')
OLD = Path('/usr/sbin/ocserv')
TOOLS = {Path('/usr/local') / f: PREFIX / f for f in ('sbin/ocserv', 'bin/occtl', 'bin/ocpasswd')}
NEW = PREFIX / 'sbin/ocserv'
COMPAT = False  # All overlays keep the stock 1.6.1 CLI links.
SLEEP = False
MOBILE = False
MOBILE_RECOVERY = False
MOBILE_ADAPTIVE = False
ALTERNATE = PREFIX.with_name('1.6.1-oneconnect') / 'sbin/ocserv'
SLEEP_BINARY = PREFIX.with_name('1.6.1-sleep') / 'sbin/ocserv'
MOBILE_BINARY = PREFIX.with_name('1.6.1-mobile') / 'sbin/ocserv'
RECOVERY_BINARY = PREFIX.with_name('1.6.1-mobile-recovery') / 'sbin/ocserv'
ADAPTIVE_BINARY = PREFIX.with_name('1.6.1-mobile-adaptive') / 'sbin/ocserv'
SERVICE = 'ocserv.service'
TIMER = 'userrtm-ocserv-revert-'
WINDOW = 600
SAFE_PATH = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'


def run(*args, timeout=25):
    return subprocess.run([str(x) for x in args], check=True, timeout=timeout, text=True,
                          capture_output=True, stdin=subprocess.DEVNULL).stdout.strip()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def trusted(path, directory=False):
    for entry in [path, *path.parents]:
        mode = entry.lstat()
        good = stat.S_ISDIR(mode.st_mode) if directory or entry != path else stat.S_ISREG(mode.st_mode)
        require(good and mode.st_uid == 0 and not mode.st_mode & 0o022,
                'Root ownership and protected paths required for ' + str(path))


def sync_dir(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(path, data, mode=0o600, owner=(0, 0)):
    updater['replace_file'](path, data, mode, owner)
    sync_dir(path.parent)
    require(path.read_bytes() == data, 'Read-back verification failed for ' + path.name)


def overlay_name():
    if MOBILE_ADAPTIVE:
        return 'mobile-adaptive'
    if MOBILE_RECOVERY:
        return 'mobile-recovery'
    if MOBILE:
        return 'mobile'
    return 'sleep' if SLEEP else 'oneconnect'


def candidate_binary():
    if MOBILE_ADAPTIVE:
        return ADAPTIVE_BINARY
    if MOBILE_RECOVERY:
        return RECOVERY_BINARY
    if MOBILE:
        return MOBILE_BINARY
    if SLEEP:
        return SLEEP_BINARY
    return ALTERNATE if COMPAT else NEW


def confirmed_mobile():
    prior = current(STATE.parent / 'mobile')
    require(prior, 'First confirm the mobile build.')
    trusted(prior / 'status')
    require((prior / 'status').read_text() == 'confirmed', 'First confirm the mobile build.')
    require(read_record(prior)['override'] == dropin(MOBILE_BINARY).decode(),
            'Unexpected mobile service override.')
    return prior


def confirmed_parent():
    if not MOBILE_ADAPTIVE:
        return confirmed_mobile()
    prior = current(STATE.parent / 'mobile-recovery')
    require(prior, 'First confirm the mobile-recovery build.')
    trusted(prior / 'status')
    require((prior / 'status').read_text() == 'confirmed', 'First confirm the mobile-recovery build.')
    record = read_record(prior)
    require(record['override'] == dropin(RECOVERY_BINARY).decode(),
            'Unexpected mobile-recovery service override.')
    require(record['parent'] == confirmed_mobile().name, 'Mobile parent changed.')
    check_build(record, RECOVERY_BINARY)
    return prior


def baseline_binary():
    if MOBILE_ADAPTIVE:
        confirmed_parent()
        return RECOVERY_BINARY
    if MOBILE_RECOVERY:
        confirmed_mobile()
        return MOBILE_BINARY
    if MOBILE:
        prior = current(STATE.parent / 'sleep')
        require(prior and (prior / 'status').read_text() == 'confirmed',
                'First confirm the sleep build.')
        require(read_record(prior)['override'] == dropin(SLEEP_BINARY).decode(),
                'Unexpected sleep service override.')
        return SLEEP_BINARY
    if SLEEP:
        # Only a confirmed v1.8.66 overlay can be the parent. Its original
        # manifest and the exact pre-trial drop-in are checked independently.
        prior = current(STATE.parent / 'oneconnect')
        if prior:
            status = (prior / 'status').read_text()
            if status == 'confirmed':
                require(read_record(prior)['override'] == dropin(ALTERNATE).decode(),
                        'Unexpected OneConnect service override.')
                return ALTERNATE
            require(status in ('restored', 'aborted'), 'Resolve the OneConnect maintenance trial first.')
    return NEW if COMPAT else OLD


def dropin(binary=None):
    binary = binary or candidate_binary()
    mounts = f'{binary}:{OLD}'
    worker = OLD.with_name('ocserv-worker')
    if worker.is_file():
        mounts += f' {binary.with_name("ocserv-worker")}:{worker}'
    return (f'[Service]\nBindReadOnlyPaths={mounts}\n'
            f'Environment="PATH={SAFE_PATH}"\n').encode()


def service_property(key):
    return run('systemctl', 'show', '-p', key, '--value', SERVICE, timeout=6)


def no_socket_activation():
    state = run('systemctl', 'show', '-p', 'ActiveState', '--value', 'ocserv.socket')
    require(state in ('failed', 'inactive'), 'Socket-activated VPN services need separate maintenance.')


def tools_before():
    no_socket_activation()
    require(not os.path.lexists(DROP), 'Existing service override. No migration performed.')
    trusted(OLD)
    require(Path(shutil.which('ocserv') or '') == OLD and updater['ocserv_version'](str(OLD)) == (1, 3, 0),
            'Only the packaged /usr/sbin/ocserv 1.3.0 layout is supported.')
    for alias in TOOLS:
        trusted(alias.parent, directory=True)
        require(not os.path.lexists(alias), 'An existing local VPN tool would be shadowed.')
    require('path=' + str(OLD) + ' ' in service_property('ExecStart') + ' ',
            'Unsupported ocserv systemd command.')
    require(not service_property('RootDirectory'), 'Custom service root is unsupported.')


def require_idle():
    # TLS probes can briefly leave pre-auth workers. Never terminate a client to get a free slot.
    for attempt in range(6):
        rows = json.loads(run('occtl', '--json', 'show', 'users', timeout=6))
        if isinstance(rows, list) and not rows:
            return
        if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get('State') == 'pre-auth' for row in rows):
            break
        time.sleep(0.3)
    raise RuntimeError('VPN sessions are present or unknown. Retry during maintenance.')


def topology():
    gateways = helper['load_tunnels']()['gateways']
    keys = helper['eligible_tunnels'](gateways)
    expected = hub['peers']({'gateways': gateways})
    require(len(keys) == len(gateways) == len(expected) and len(keys) >= 4
            and len(set(expected.values())) == len(keys),
            'Expected at least four fully configured local gateways.')
    names = sorted(gateways[k]['applied']['domain'] for k in keys)
    require(len(set(names)) == len(keys), 'Duplicate ingress names.')
    actual = {}
    for line in run('wg', 'show', hub['WG'], 'allowed-ips').splitlines():
        fields = line.split()
        require(len(fields) == 2 and fields[0] not in actual, 'Ambiguous WireGuard peer.')
        key, *ips = fields
        actual[key] = ips
    require(actual == {key: [addr + '/32'] for key, addr in expected.items()},
            'WireGuard peers and panel differ.')
    tcp, udp = hub['vpn_ports'](helper)
    return dict(names=names, tcp=tcp, udp=udp,
                peers=digest(json.dumps(expected, sort_keys=True).encode()))


def health(binary, layout):
    run('systemctl', 'is-active', '--quiet', SERVICE)
    pid = int(service_property('MainPID'))
    require(pid > 1 and Path(f'/proc/{pid}/exe').samefile(binary), 'Unexpected running VPN binary.')
    require(topology() == layout, 'Gateway inventory or port changed.')
    # Type=simple and Type=exec return before the daemon has opened both sockets.
    deadline = time.monotonic() + 10
    for proto, flag in [('tcp', '-Hlntp'), ('udp', '-Hlnup')]:
        while True:
            sockets = run('ss', flag, 'sport = :' + str(layout[proto]), timeout=4)
            if 'pid=' + str(pid) + ',' in sockets:
                break
            require(time.monotonic() < deadline, 'Missing VPN listener ' + proto)
            time.sleep(0.15)
    for name in layout['names']:
        hub['wait_for_ingress'](hub['HUB'], layout['tcp'], name,
                                hub['lineage'](name) / 'fullchain.pem', timeout=4)
    require(isinstance(json.loads(run('occtl', '--json', 'show', 'users', timeout=6)), list),
            'occtl could not read session inventory.')
    require(int(service_property('MainPID')) == pid, 'VPN restarted during verification.')


def stock_layout():
    # Keep the existing confirmed transition and all CLI symlinks untouched.
    no_socket_activation()
    primary = current(STATE.parent)
    require(primary and (primary / 'status').read_text() == 'confirmed',
            'First confirm the stock 1.6.1 transition.')
    saved = read_record(primary)
    trusted(DROP)
    require(saved['override'] == dropin(NEW).decode() and
            DROP.read_bytes() == dropin(baseline_binary()) and
            all(a.is_symlink() and a.readlink() == t for a, t in TOOLS.items()),
            'Unexpected 1.6.1 override or tools.')
    require('path=' + str(OLD) + ' ' in service_property('ExecStart') + ' ' and
            not service_property('RootDirectory'), 'Unsupported VPN service layout.')


def ingress_candidate(text, names):
    """Preview a cold start. Never prune a loaded vhost via reload."""
    begin, end = hub['RETIRED_BEGIN'], hub['RETIRED_END']
    if not (MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE):
        require(begin not in text and end not in text, 'Retired host entries require mobile maintenance.')
        return text
    for marker in (hub['BEGIN'], hub['END']):
        require(text.count(marker) == 1 and '\n' + marker + '\n' in text,
                'Missing or ambiguous managed ingress boundaries.')
    active, retired = hub['managed_names'](text)
    declared = re.findall(r'(?im)^[ \t]*\[vhost:([^\]\n]+)\]', text)
    require(active == set(names) and not active.intersection(retired)
            and sorted(declared) == sorted(active | retired),
            'Ingress names do not match the complete local gateway inventory.')
    if begin not in text and end not in text:
        require(hub['vhost_config'](text, active) == text,
                'The hub would rewrite the current configuration. Review before maintenance.')
        return text
    require(retired and text.count(begin) == text.count(end) == 1
            and '\n\n' + begin + '\n' in text and text.endswith('\n' + end + '\n' + hub['END'] + '\n'),
            'Invalid retired ingress boundaries.')
    try:
        require(all(helper['validate_endpoint_host'](n) == n and '.' in n and ':' not in n
                    and not re.fullmatch(r'[0-9.]+', n) for n in retired), 'Invalid retired ingress name.')
        # Refuse custom settings, foreign sections and mismatched certificate
        # paths. The periodic hub sync must also leave the startup hash intact.
        require(hub['vhost_config'](text, active, retired=retired) == text,
                'Managed ingress differs from the hub rendering. Review before maintenance.')
        cleaned = text[:text.index(begin) - 1] + text[text.index(end) + len(end) + 1:]
        require(hub['vhost_config'](cleaned, active) == cleaned,
                'The hub would rewrite the startup configuration.')
    except ValueError as error:
        raise RuntimeError('Invalid managed ingress configuration.') from error
    return cleaned


def validate_original():
    if COMPAT:
        stock_layout()
    else:
        tools_before()
    require((APP / 'VERSION').read_text().strip() == '1.8.104', 'Install panel 1.8.104 first.')
    require(helper['tunnel_hook_ready'](), 'Panel authorization hook is not active.')
    # install.sh extracts the release under a private mktemp directory.
    for member in (STAGE, STAGE.parent, STAGE.parent.parent):
        info = member.lstat()
        require(info.st_uid == 0 and not info.st_mode & 0o022 and not member.is_symlink(),
                'The maintenance bundle must be root-owned and protected.')
    run('/bin/bash', STAGE, '--verify', timeout=60)
    if COMPAT and not (MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE) and (not SLEEP or baseline_binary() == ALTERNATE):
        run('/bin/bash', STAGE, '--oneconnect', '--verify', timeout=60)
    if SLEEP or MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE:
        run('/bin/bash', STAGE, '--sleep', '--verify', timeout=60)
    if MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE:
        run('/bin/bash', STAGE, '--mobile', '--verify', timeout=60)
    if MOBILE_RECOVERY or MOBILE_ADAPTIVE:
        run('/bin/bash', STAGE, '--mobile-recovery', '--verify', timeout=60)
    if MOBILE_ADAPTIVE:
        run('/bin/bash', STAGE, '--mobile-adaptive', '--verify', timeout=60)
    require(updater['ocserv_version'](str(candidate_binary())) == (1, 6, 1), 'Unexpected candidate build.')
    original = config.read_bytes()
    text = original.decode()
    require(re.search(r'(?m)^[ \t]*mtu[ \t]*=', re.split(r'(?m)^[ \t]*\[', text, maxsplit=1)[0]),
            'Set the global MTU before migration to prevent an unexpected startup rewrite.')
    layout = topology()
    names = set(re.findall(r'(?im)^[ \t]*\[vhost:([^\]]+)\]', text))
    require(set(layout['names']) <= names, 'Missing ingress vhost.')
    candidate = updater['remove_vhost_udp_ports'](text).encode()
    if COMPAT:
        require(candidate == original, 'Overlay maintenance must preserve the VPN configuration.')
    candidate = ingress_candidate(candidate.decode(), layout['names']).encode()
    report = updater['check_ocserv'](str(candidate_binary()))
    run(baseline_binary(), '-t', '-c', config)
    if COMPAT and candidate != original:
        with tempfile.NamedTemporaryFile(dir=config.parent) as tmp:
            tmp.write(candidate)
            tmp.flush()
            for binary in (baseline_binary(), candidate_binary()):
                run(binary, '-t', '-c', tmp.name)
        print('Retired ingress entries verified in a temporary copy:', len(hub['managed_names'](text)[1]))
    health(baseline_binary(), layout)
    require(config.read_bytes() == original, 'Configuration changed while validating.')
    print('Preflight OK. Verified ingress certificates:', len(layout['names']),
          'UDP duplicates to remove:', report['udp_copies_removed'], flush=True)
    return original, candidate, layout


def save_backup(directory, original, candidate, layout):
    # This backup is private, not part of Telegram delivery or rotating panel exports.
    with helper['CUSTOMER_LOCK'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        customer = helper['pack_backup'](*helper['backup_sources']())
        write(directory / 'panel.zip', customer)
    paths = {OLD, config, hub['WG_FILE'], Path(service_property('FragmentPath')),
             *map(Path, service_property('DropInPaths').split()),
             *[Path(shutil.which(binary)) for binary in ('occtl', 'ocpasswd')]}
    if COMPAT:
        baseline = baseline_binary()
        paths.update((NEW, NEW.with_name('ocserv-worker'), DROP,
                      baseline, baseline.with_name('ocserv-worker')))
    if MOBILE_RECOVERY or MOBILE_ADAPTIVE:
        binary = candidate_binary()
        paths.update((binary, binary.with_name('ocserv-worker')))
    for optional in ('/usr/sbin/ocserv-worker', '/etc/default/ocserv', '/etc/pam.d/ocserv',
                     '/etc/pam.d/ocserv-panel', '/etc/systemd/system/ocserv-panel.service'):
        if Path(optional).is_file():
            paths.add(Path(optional))
    for root in ('/etc/wireguard', '/etc/systemd/system/ocserv.service.d'):
        paths.update(p for p in Path(root).rglob('*') if p.is_file())
    for item in updater['FILES'].values():
        if item.is_file():
            paths.add(item)
    files = {}
    for idx, path in enumerate(sorted(paths)):
        require(path.is_absolute() and path.is_file(), 'Backup source is missing.')
        info = path.stat()
        data = path.read_bytes()
        name = f'file-{idx}'
        write(directory / name, data)
        files[str(path)] = [name, digest(data), stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid]
    require(files[str(config)][1] == digest(original), 'Configuration changed during backup.')
    if COMPAT:
        require(files[str(DROP)][1] == digest(dropin(baseline_binary())), 'Override changed during backup.')
    record = dict(files=files, layout=layout, candidate=digest(candidate), backup=digest(customer),
                  override=dropin().decode(), created=int(time.time()))
    if (MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE) and original != candidate:
        record['retired_cleanup'] = True
    if MOBILE_RECOVERY or MOBILE_ADAPTIVE:
        record['parent'] = confirmed_parent().name
    write(directory / 'manifest.json', json.dumps(record, sort_keys=True).encode())
    write(directory / 'guard.py', Path(__file__).read_bytes())
    print('Verified local maintenance backup:', directory, flush=True)
    return record


def read_record(directory):
    trusted(directory, directory=True)
    trusted(directory / 'manifest.json')
    return json.loads((directory / 'manifest.json').read_bytes())


def original_config(directory, record):
    name, checksum, mode, uid, gid = record['files'][str(config)]
    data = (directory / name).read_bytes()
    require(digest(data) == checksum, 'Configuration backup damaged.')
    return data, mode, (uid, gid)


def check_build(record, binary):
    for path in (binary, binary.with_name('ocserv-worker')):
        trusted(path)
        require(digest(path.read_bytes()) == record['files'][str(path)][1], 'Mobile build changed.')


def check_recovery_files(record):
    # Refuse a changed candidate or rollback target before stopping or confirming.
    # A damaged candidate must never prevent restoring the intact parent.
    require(record['parent'] == confirmed_parent().name, 'Mobile parent changed.')
    check_build(record, RECOVERY_BINARY if MOBILE_ADAPTIVE else MOBILE_BINARY)
    check_build(record, candidate_binary())


def restore(directory, record):
    original, mode, owner = original_config(directory, record)
    baseline = baseline_binary()
    if MOBILE_RECOVERY or MOBILE_ADAPTIVE:
        require(record['parent'] == confirmed_parent().name, 'Mobile parent changed.')
    require(digest(OLD.read_bytes()) == record['files'][str(OLD)][1], 'Original daemon changed.')
    if COMPAT:
        trusted(DROP)
        require(record['files'][str(DROP)][1] == digest(dropin(baseline)), 'Unknown original override.')
        for path in {NEW, NEW.with_name('ocserv-worker'), baseline, baseline.with_name('ocserv-worker')}:
            trusted(path)
            require(digest(path.read_bytes()) == record['files'][str(path)][1], 'Baseline binary changed.')
    current = config.read_bytes()
    require(current == original or digest(current) == record['candidate'],
            'VPN configuration changed after staging. Manual review required.')
    restart_config = original
    if record.get('retired_cleanup'):
        # The private backup retains all bytes, but a cold rollback must not
        # resurrect retired entries, even if staging failed before writing.
        restart_config = ingress_candidate(original.decode(), record['layout']['names']).encode()
        require(digest(restart_config) == record['candidate'], 'Cold startup configuration changed.')
    if os.path.lexists(DROP):
        allowed = {record['override']}
        if COMPAT:
            allowed.add(dropin(baseline).decode())
        require(not DROP.is_symlink() and DROP.read_text() in allowed, 'Unexpected override.')
    for alias, target in TOOLS.items():
        if COMPAT or os.path.lexists(alias):
            require(alias.is_symlink() and alias.readlink() == target, 'Unexpected local VPN tool.')
    with tempfile.NamedTemporaryFile(dir=config.parent) as tmp:
        tmp.write(restart_config)
        tmp.flush()
        run(baseline, '-t', '-c', tmp.name)
    run('systemctl', 'stop', SERVICE, timeout=90)
    if COMPAT:
        if record.get('retired_cleanup') and current != restart_config:
            require(service_property('MainPID') == '0' and config.read_bytes() == current,
                    'VPN still running or configuration changed on stop.')
            write(config, restart_config, mode, owner)
        write(DROP, dropin(baseline), 0o644)
    else:
        for alias in TOOLS:
            alias.unlink(missing_ok=True)
            sync_dir(alias.parent)
        DROP.unlink(missing_ok=True)
        sync_dir(DROP.parent)
        write(config, original, mode, owner)
    run('systemctl', 'daemon-reload', timeout=45)
    # A cleanly stopped unit may already have been garbage-collected on daemon-reload.
    if service_property('ActiveState') == 'failed':
        run('systemctl', 'reset-failed', SERVICE)
    run('systemctl', 'start', SERVICE, timeout=90)
    # An unrelated failed peer check must never restart an already restored service in a loop.
    write(directory / 'status', b'restored-unverified')
    health(baseline, record['layout'])
    write(directory / 'status', b'restored')
    print('Restored and verified', baseline, flush=True)


def trial():
    original, candidate, layout = validate_original()
    require_idle()
    STATE.mkdir(mode=0o700, exist_ok=True)
    trusted(STATE, directory=True)
    require(not STATE.stat().st_mode & 0o077, 'Private maintenance directory required.')
    key = secrets.token_hex(12)
    directory = STATE / key
    directory.mkdir(mode=0o700)
    record = save_backup(directory, original, candidate, layout)
    DROP.parent.mkdir(mode=0o755, exist_ok=True)
    trusted(DROP.parent, directory=True)
    write(directory / 'status', b'pending')
    write(STATE / 'current', key.encode())
    timer = TIMER + key
    try:
        mode = '--' + overlay_name()
        run('systemd-run', '--quiet', '--unit=' + timer, '--on-active=' + str(WINDOW) + 's',
            '--timer-property=AccuracySec=1s', '--property=Restart=on-failure',
            '--property=RestartSec=10s', '--property=RuntimeMaxSec=360s',
            '/usr/bin/python3', '-I', directory / 'guard.py',
            *([mode] if COMPAT else []), 'expire', key)
        run('systemctl', 'is-active', '--quiet', timer + '.timer')
        if COMPAT:
            stock_layout()
        if MOBILE_RECOVERY or MOBILE_ADAPTIVE:
            check_recovery_files(record)
        if record.get('retired_cleanup'):
            require(topology() == layout, 'Gateway inventory or port changed before maintenance.')
        require(config.read_bytes() == original, 'Configuration changed before stop.')
        require_idle()
    except BaseException:
        write(directory / 'status', b'aborted')
        raise
    try:
        run('systemctl', 'stop', SERVICE, timeout=90)
        require(service_property('MainPID') == '0', 'Service is still running.')
        require(config.read_bytes() == original, 'Configuration changed on stop.')
        if COMPAT:
            stock_layout()
        else:
            for alias, target in TOOLS.items():
                alias.symlink_to(target)
                sync_dir(alias.parent)
        write(DROP, dropin(), 0o644)
        _, mode, owner = original_config(directory, record)
        if candidate != original:
            write(config, candidate, mode, owner)
        run('systemctl', 'daemon-reload', timeout=45)
        run('systemctl', 'start', SERVICE, timeout=90)
        health(candidate_binary(), layout)
        require(digest(config.read_bytes()) == record['candidate'], 'VPN startup changed configuration.')
        print('Trial started:', candidate_binary(), 'Confirm after phone checks within 10 minutes of launch.',
              'Without confirmation, the timer restores', baseline_binary(), 'Do not reboot.', flush=True)
    except BaseException:
        restore(directory, record)
        raise


def current(base=None):
    base = base or STATE
    pointer = base / 'current'
    if not os.path.lexists(pointer):
        return None
    trusted(pointer)
    key = pointer.read_text()
    require(re.fullmatch('[0-9a-f]{24}', key), 'Invalid backup identifier.')
    return base / key


def dispatch(action, token=None):
    directory = current()
    if action == 'expire' and (not directory or token != directory.name):
        return
    status = (directory / 'status').read_text() if directory else 'none'
    if action == 'expire' and status != 'pending':
        return
    if action != 'status':
        for name, selected in [('mobile-adaptive', MOBILE_ADAPTIVE),
                               ('mobile-recovery', MOBILE_RECOVERY)]:
            if selected:
                break
            other = current((STATE.parent if COMPAT else STATE) / name)
            if other:
                trusted(other / 'status')
                require((other / 'status').read_text() in ('aborted', 'restored'),
                        f'Restore the {name} maintenance trial first.')
    if not (MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE) and action in ('check', 'trial', 'rollback'):
        other = current((STATE.parent if COMPAT else STATE) / 'mobile')
        require(not other or (other / 'status').read_text() in ('aborted', 'restored'),
                'Restore the mobile maintenance trial first.')
    if not (SLEEP or MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE) and action in ('check', 'trial', 'rollback'):
        other = current((STATE.parent if COMPAT else STATE) / 'sleep')
        require(not other or (other / 'status').read_text() in ('aborted', 'restored'),
                'Restore the sleep maintenance trial first.')
    if not COMPAT and action in ('check', 'trial', 'rollback'):
        other = current(STATE / 'oneconnect')
        require(not other or (other / 'status').read_text() in ('aborted', 'restored'),
                'Restore the OneConnect maintenance trial first.')
    if action == 'status':
        print('Transition:', status)
        if directory:
            print('Backup:', directory)
        if status == 'pending':
            timer_state = run('systemctl', 'show', '-p', 'ActiveState', '--value', TIMER + directory.name + '.timer')
            print('Rollback timer:', timer_state)
        return
    if status == 'restored-unverified' and action in ('check', 'rollback'):
        health(baseline_binary(), read_record(directory)['layout'])
        write(directory / 'status', b'restored')
        print('Rechecked without restarting:', baseline_binary())
        return
    if action in ('check', 'trial'):
        require(status in ('none', 'restored', 'aborted'), 'A transition is already in progress or confirmed.')
        if action == 'check':
            validate_original()
        else:
            trial()
        return
    require(status == 'pending' or (action == 'rollback' and status == 'confirmed'),
            'No eligible trial to confirm or restore.')
    record = read_record(directory)
    if action == 'confirm':
        if MOBILE_RECOVERY or MOBILE_ADAPTIVE:
            check_recovery_files(record)
        require(digest(config.read_bytes()) == record['candidate'], 'Configuration changed during trial.')
        require(not DROP.is_symlink() and DROP.read_text() == record['override'] and
                all(a.is_symlink() and a.readlink() == t for a, t in TOOLS.items()),
                'VPN tools or service configuration changed during trial.')
        health(candidate_binary(), record['layout'])
        run('systemctl', 'is-active', '--quiet', TIMER + directory.name + '.timer')
        write(directory / 'status', b'confirmed')
        # A queued or late timer checks both the transaction ID and the durable state.
        print('Confirmed', candidate_binary(), 'The backup remains available.')
    elif action in ('rollback', 'expire'):
        if status == 'confirmed' or (MOBILE_ADAPTIVE and action == 'rollback'):
            no_socket_activation()
            if service_property('ActiveState') not in ('failed', 'inactive') or service_property('MainPID') != '0':
                require_idle()
        restore(directory, record)


def main():
    global helper, hub, updater, config, COMPAT, SLEEP, MOBILE, MOBILE_RECOVERY, MOBILE_ADAPTIVE, STATE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'trial', 'confirm', 'rollback', 'status', 'expire'])
    parser.add_argument('key', nargs='?')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--oneconnect', action='store_true')
    modes.add_argument('--sleep', action='store_true', help='OneConnect plus iOS sleep fix (#808)')
    modes.add_argument('--mobile', action='store_true', help='Mobile overlay on a confirmed sleep build')
    modes.add_argument('--mobile-recovery', action='store_true', help='Recovery overlay on a confirmed mobile build')
    modes.add_argument('--mobile-adaptive', action='store_true',
                       help='Adaptive overlay on a confirmed mobile-recovery build')
    args = parser.parse_args()
    require(os.geteuid() == 0, 'Root required.')
    require((args.action == 'expire') == bool(args.key), 'Unexpected or missing timer identifier.')
    os.umask(0o077)
    os.environ['PATH'] = SAFE_PATH
    os.environ['LC_ALL'] = 'C.UTF-8'
    for path in (APP / 'update_panel.py', HELPER, HUB):
        trusted(path)
    updater, helper, hub = [runpy.run_path(str(p)) for p in (APP / 'update_panel.py', HELPER, HUB)]
    config = updater['CONFIG']
    trusted(config)
    STATE = STATE_ROOT
    if STATE.exists():
        trusted(STATE, directory=True)
    SLEEP = args.sleep
    MOBILE = args.mobile
    MOBILE_RECOVERY = args.mobile_recovery
    MOBILE_ADAPTIVE = args.mobile_adaptive
    COMPAT = args.oneconnect or SLEEP or MOBILE or MOBILE_RECOVERY or MOBILE_ADAPTIVE
    if COMPAT:
        STATE = STATE / overlay_name()
        if STATE.exists():
            trusted(STATE, directory=True)
    with ExitStack() as stack:
        # Same order as the hub, never hold the customer lock across a restart.
        for path in (hub['LOCK'], updater['CONFIG_LOCK']):
            lock = stack.enter_context(path.open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dispatch(args.action, args.key)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Never dump raw occtl, private configuration, or command output to the journal.
        reason = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        if isinstance(error, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
            program = Path(error.cmd[0]).name
            operation = str(error.cmd[1]) if program == 'systemctl' else ''
            reason += ' (' + (program + ' ' + operation).strip() + ')'
        print('VPN maintenance stopped:', reason, file=sys.stderr)
        sys.exit(1)
