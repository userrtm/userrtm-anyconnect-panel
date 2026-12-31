"""Activate a prebuilt ocserv on an idle standalone node. No panel or hub operations.

The release installer holds /run/userrtm-node-install.lock and verifies the build
before invoking activate(). Do not replace the distro tools or edit VPN settings.
"""
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import tempfile
import time

BUILDS = ('stock', 'oneconnect', 'sleep', 'mobile', 'mobile-recovery', 'mobile-adaptive')
BASE = Path('/opt/userrtm-ocserv')
CONFIG = Path('/etc/ocserv/ocserv.conf')
NODE = Path('/etc/ocserv-node/node.json')
RUNTIME = Path('/run/ocserv-node')
VERSION = Path('/usr/local/lib/userrtm-node/current/VERSION')
AGENT = Path('/usr/local/sbin/any-node')
HELPER = Path('/usr/local/sbin/ocserv-node-connectivity')
TRAFFIC = Path('/usr/local/sbin/ocserv-panel-traffic')
EXCLUDE = (Path('/opt/ocserv-panel/VERSION'), Path('/etc/userrtm-tunnel/gateway.json'),
           Path('/etc/systemd/system/ocserv-panel.service'))
SERVICE = 'ocserv.service'
DROP = Path('/etc/systemd/system/ocserv.service.d/96-userrtm-node-engine.conf')
BACKUPS = Path('/var/lib/userrtm-node-engine')
SYSTEM = Path('/usr/sbin/ocserv')
ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)


class Busy(Exception):
    """No authoritative empty inventory, or another node operation in progress."""


class RestoreError(Exception):
    """The original service could not be verified after recovery."""


def require(ok):
    if not ok:
        raise ValueError('Node engine precondition failed.')


def run(*args, timeout=6):
    return subprocess.run(args, text=True, capture_output=True, check=True, timeout=timeout,
                          stdin=subprocess.DEVNULL).stdout.strip()


def prop(name, service=SERVICE):
    return run('systemctl', 'show', '-p', name, '--value', service)


def trusted(path, directory=False):
    for item in (path, *path.parents):
        info = item.lstat()
        kind = stat.S_ISDIR if directory or item != path else stat.S_ISREG
        require(kind(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)


def load_node():
    require(os.geteuid() == 0 and not any(os.path.lexists(p) for p in EXCLUDE))
    for path in (NODE, CONFIG, SYSTEM):
        trusted(path)
    for path in (VERSION, AGENT, HELPER, TRAFFIC):
        # The managed tools are symlinks into the current immutable release.
        trusted(path.parent.resolve(strict=True), directory=True)
        trusted(path.resolve(strict=True))
    require(VERSION.read_text().strip() == '1.8.102' and b'engine-admission.lock' in AGENT.read_bytes())
    node = json.loads(NODE.read_bytes())
    require(isinstance(node, dict) and node.get('admission') is True
            and not any(node.get(key) for key in ('staged', 'reenroll', 'next_host'))
            and type(node.get('port')) is int and 0 < node['port'] <= 65535
            and isinstance(node.get('host'), str) and node['host'])
    agent = runpy.run_path(str(AGENT))
    require(agent['engine_platform']() in agent['CUSTOM_ENGINE_TARGETS'])
    text = CONFIG.read_text()
    require(agent['has_admission_hooks']() and not re.search(r'(?m)^\s*(?:\[|include\s*=)', text)
            and re.findall(r'(?m)^[ \t]*auth[ \t]*=[ \t]*([^#\n]+)', text)
            == ['"plain[passwd=/run/ocserv-node/ocpasswd]"'])
    for name in ('tcp-port', 'udp-port'):
        require(re.findall(rf'(?m)^[ \t]*{name}[ \t]*=[ \t]*([^#\s]+)', text) == [str(node['port'])])
    require(prop('ActiveState', 'ocserv.socket') in ('inactive', 'failed')
            and 'path=' + str(SYSTEM) + ' ' in prop('ExecStart') + ' ' and not prop('RootDirectory'))
    return node, agent, runpy.run_path(str(HELPER))


def prefix(build):
    return BASE / ('1.6.1' if build == 'stock' else '1.6.1-' + build)


def verify(helper, build):
    """Validate all five manifest entries, including the worker's feature markers."""
    root = prefix(build)
    observed = {}
    manifest = helper['_engine_file'](root / 'SHA256SUMS', observed)
    hashes = {}
    for name in ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw'):
        path = root / name
        if name == 'libexec/ocserv-fw':
            helper['_engine_trusted'](path)
            data = path.read_bytes()
            require(data.startswith((b'\x7fELF', b'#!')))
        else:
            data = helper['_engine_file'](path, observed)
        hashes[name] = hashlib.sha256(data).digest()
        if name == 'sbin/ocserv-worker':
            worker = data
    require(manifest == ''.join(f'{value.hex()}  {name}\n' for name, value in hashes.items()).encode())
    main, child = hashes['sbin/ocserv'], hashes['sbin/ocserv-worker']
    require(helper['_engine_overlay'](build, manifest, main, child, worker))
    if build == 'mobile-recovery':
        # Preserve both login paths before activating the node build.
        require(b'Please enter your username and password.' in worker
                and b'Please enter your username.' in worker)
    if build == 'mobile-adaptive':
        require(b'iOS adaptive video checks v77' in worker)
    return dict(build=build, version='1.6.1', digest=hashlib.sha256(main + child).hexdigest())


def binary(build):
    return SYSTEM if build == 'system' else prefix(build) / 'sbin/ocserv'


def override(build):
    if build == 'system':
        return None
    target = binary(build)
    mounts = f'{target}:{SYSTEM}'
    worker = SYSTEM.with_name('ocserv-worker')
    if worker.is_file():
        mounts += f' {target.with_name("ocserv-worker")}:{worker}'
    return f'[Service]\nBindReadOnlyPaths={mounts}\n'.encode()


def current_drop():
    if not os.path.lexists(DROP):
        return None
    trusted(DROP)
    return DROP.read_bytes()


def write(path, data, mode=0o600):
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
    require(path.read_bytes() == data)


def backup(original, prior, candidate):
    BACKUPS.mkdir(mode=0o700, exist_ok=True)
    trusted(BACKUPS, directory=True)
    require(not BACKUPS.stat().st_mode & 0o077)
    directory = Path(tempfile.mkdtemp(dir=BACKUPS))
    write(directory / 'ocserv.conf', original)
    if prior is not None:
        write(directory / 'prior.conf', prior)
    write(directory / 'candidate.conf', candidate)
    write(directory / 'status', b'prepared')
    return directory


def idle(command='occtl'):
    # Do not interpret invalid JSON, a socket timeout or incomplete rows as zero.
    # The local certificate check can briefly leave a pre-auth worker.
    for attempt in range(5):
        try:
            rows = json.loads(run(command, '--json', 'show', 'users', timeout=3))
        except ERRORS as error:
            raise Busy from error
        if rows == []:
            return
        if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get('State') == 'pre-auth'
                                                  for row in rows):
            break
        time.sleep(0.15)
    raise Busy


def check_service(node, agent, helper, expected):
    identity = helper['_engine_service']()
    pid = 'pid=' + identity[0] + ','
    deadline = time.monotonic() + 8
    for flag in ('-Hlntp', '-Hlnup'):
        while pid not in run('ss', flag, 'sport = :' + str(node['port'])):
            require(time.monotonic() < deadline)
            time.sleep(0.15)
    require(helper['running_ocserv_engine']() == expected)
    # Check the same local TLS hostname, routes and NAT as an actual sync.
    require(agent['local_health'](node).get('vpn_ready') is True)
    idle()
    require(helper['_engine_service']() == identity)
    return identity


def restore(node, agent, helper, old, identity, prior, candidate, directory):
    require(current_drop() in (prior, candidate))
    if prior is None:
        DROP.unlink(missing_ok=True)
    else:
        require((directory / 'prior.conf').read_bytes() == prior)
        write(DROP, prior, 0o644)
    run('systemctl', 'daemon-reload', timeout=30)
    state = prop('ActiveState')
    if state in ('failed', 'inactive') and prop('MainPID') == '0':
        if state == 'failed':
            run('systemctl', 'reset-failed', SERVICE)
        run('systemctl', 'start', SERVICE, timeout=45)
    elif helper['_engine_service']() == identity:
        # A late pre-auth connection may have appeared after daemon-reload.
        # The old process never stopped. Do not disturb or reject this session.
        require(helper['running_ocserv_engine']() == old)
        write(directory / 'status', b'aborted')
        return
    else:
        # Even with admission locked, recheck before undoing a running trial.
        idle()
        try:
            run('systemctl', 'restart', SERVICE, timeout=45)
        except subprocess.CalledProcessError:
            # A restart can stop the candidate and then hit systemd's start
            # limit for the old binary. Recover that exact previous unit once.
            # No retry of the candidate, no change to the manager's policy.
            require(prop('ActiveState') == 'failed' and prop('Result') == 'start-limit-hit'
                    and prop('MainPID') == '0' and current_drop() == prior
                    and CONFIG.read_bytes() == (directory / 'ocserv.conf').read_bytes())
            run('systemctl', 'reset-failed', SERVICE)
            run('systemctl', 'start', SERVICE, timeout=45)
            write(directory / 'limit-recovery', b'previous')
    check_service(node, agent, helper, old)
    write(directory / 'status', b'rolled_back')


def video_pair(previous, adaptive):
    """Pin a return to the exact prior mobile-recovery daemon and worker."""
    require(previous['version'] == adaptive['version'] == '1.6.1'
            and previous['build'] == 'mobile-recovery' and adaptive['build'] == 'mobile-adaptive')
    digests = [previous['digest'], adaptive['digest']]
    require(all(isinstance(s, str) and re.fullmatch('[a-f0-9]{64}', s) for s in digests))
    return (' '.join(digests) + '\n').encode()


def transition(stack, build):
    node, agent, helper = load_node()
    old = helper['running_ocserv_engine']()
    require(old and old['build'] in ('system', *BUILDS))
    prior = override(old['build'])
    require(current_drop() == prior)
    if old['build'] == build:
        return 'unchanged'
    idle()
    expected = verify(helper, build)
    # Re-evaluate the upgrade policy locally. A queued job may outlive other maintenance.
    origin = BACKUPS / 'video-origin'
    if old['build'] == 'mobile-adaptive' and build == 'mobile-recovery':
        trusted(origin)
        require(origin.read_bytes() == video_pair(expected, old))
    else:
        require(helper['eligible_engine'](expected, old))
    original = CONFIG.read_bytes()
    for executable in (binary(old['build']), binary(build)):
        run(executable, '-t', '-c', CONFIG, timeout=12)
    identity = check_service(node, agent, helper, old)
    candidate = override(build)
    DROP.parent.mkdir(mode=0o755, exist_ok=True)
    trusted(DROP.parent, directory=True)
    directory = backup(original, prior, candidate)
    if old['build'] == 'mobile-recovery' and build == 'mobile-adaptive':
        # A failed switch still uses restore() with this backup under the same gate.
        write(origin, video_pair(old, expected))
    # The 1.8.77 connect hook holds a shared lock while admitting a worker.
    # Do not wait on logins. Hold this gate through verification and recovery.
    lock(stack, RUNTIME / 'engine-admission.lock')
    require(CONFIG.read_bytes() == original and current_drop() == prior
            and helper['_engine_service']() == identity and verify(helper, build) == expected)
    idle()
    try:
        write(DROP, candidate, 0o644)
        run('systemctl', 'daemon-reload', timeout=30)
        require(CONFIG.read_bytes() == original and helper['_engine_service']() == identity)
        idle()
        run('systemctl', 'restart', SERVICE, timeout=45)
        check_service(node, agent, helper, expected)
        require(CONFIG.read_bytes() == original and current_drop() == candidate)
        write(directory / 'status', b'installed')
        return 'installed'
    except BaseException as error:
        try:
            restore(node, agent, helper, old, identity, prior, candidate, directory)
        except BaseException as recovery:
            raise RestoreError('Node recovery requires inspection.') from recovery
        return 'busy' if isinstance(error, Busy) else 'rolled_back'


def lock(stack, path):
    stream = stack.enter_context(path.open('a'))
    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def activate(build):
    if build not in BUILDS or os.geteuid() != 0:
        return 'failed'
    try:
        with ExitStack() as stack:
            for path in (RUNTIME / 'sync.lock', NODE.with_suffix('.lock')):
                trusted(path.parent, directory=True)
                lock(stack, path)
            return transition(stack, build)
    except (Busy, BlockingIOError):
        return 'busy'
    except ERRORS:
        return 'failed'
