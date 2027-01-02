"""Install a device-only trust set alongside a managed ocserv password login.

No private CA data is distributed. A sync may change the public trust set but
never opts a gateway in, restarts an active service or replaces custom auth.
The caller holds the role's configuration lock. The online admission hook
still checks the device generation and account on every connection.
"""
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time

SERVICE = 'ocserv.service'
HOOK = '/usr/local/sbin/ocserv-panel-traffic'
CA_FILE = 'device-ca.pem'
# The TLS authorities vector has a 16-bit length. Bound the total names as
# well as the response, even if a future certificate template changes.
MAX_DEVICES = 640
MAX_PEM_BYTES = 2 * 1024 * 1024
PEM = re.compile(r'-----BEGIN CERTIFICATE-----\n(?:[A-Za-z0-9+/=]+\n)+-----END CERTIFICATE-----\n')
AUTH = {'"plain[passwd=/run/ocserv-node/ocpasswd]"', '"plain[passwd=/etc/ocserv/ocpasswd]"'}
POLICY = ('enable-auth', 'ca-cert', 'cert-user-oid', 'cert-group-oid')
UNMANAGED = {'config-per-group', 'default-group-config', 'select-group', 'default-select-group',
             'auto-select-group', 'select-group-by-url', 'acct', 'include', 'crl'}


def require(condition):
    if not condition:
        raise ValueError('Unsafe or unsupported VPN device gateway configuration.')


def validated_groups(bundle):
    """Validate every trust anchor, including boundaries between PEM records."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    require(isinstance(bundle, dict) and set(bundle) == {'ca', 'count'})
    data, count = bundle['ca'], bundle['count']
    require(isinstance(data, str) and len(data) <= MAX_PEM_BYTES and data.isascii()
            and type(count) is int and 0 <= count <= MAX_DEVICES)
    names, groups = set(), set()
    offset = name_size = 0
    now = datetime.datetime.now(datetime.timezone.utc)
    for _ in range(count):
        match = PEM.match(data, offset)
        require(match and len(match[0]) <= 3072)
        offset = match.end()
        raw = match[0].encode('ascii')
        try:
            cert = x509.load_pem_x509_certificate(raw)
            require(cert.public_bytes(serialization.Encoding.PEM) == raw and cert.subject == cert.issuer)
            cn, = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
            group = f'ac98-{cert.serial_number:040x}'
            require(len(cert.subject) == 1 and re.fullmatch(r'UserrTM-[A-Za-z0-9_-]{24}', cn.value)
                    and cn.value not in names and 0 < cert.serial_number < 2**159 and group not in groups)
            name_size += 2 + len(cert.subject.public_bytes())
            require(name_size <= 48 * 1024)
            names.add(cn.value)
            groups.add(group)
            basic = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
            key_use = cert.extensions.get_extension_for_class(x509.KeyUsage).value
            require(basic.ca and basic.path_length == 0 and key_use.key_cert_sign)
            if hasattr(cert, 'not_valid_before_utc'):
                start, end = cert.not_valid_before_utc, cert.not_valid_after_utc
            else:
                start = cert.not_valid_before.replace(tzinfo=datetime.timezone.utc)
                end = cert.not_valid_after.replace(tzinfo=datetime.timezone.utc)
            key = cert.public_key()
            require(start <= now < end and isinstance(key, rsa.RSAPublicKey) and key.key_size == 2048
                    and isinstance(cert.signature_hash_algorithm, hashes.SHA256))
            key.verify(cert.signature, cert.tbs_certificate_bytes, padding.PKCS1v15(), hashes.SHA256())
        except (x509.ExtensionNotFound, x509.DuplicateExtension, InvalidSignature, UnsupportedAlgorithm) as error:
            raise ValueError('Invalid device trust certificate.') from error
    require(offset == len(data))
    return groups


def _inert_ca():
    """An empty CA file is not loadable by all ocserv versions. Discard its
    only signing key without ever issuing a client certificate."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'UserrTM-Disabled')])
    now = datetime.datetime.now(datetime.timezone.utc)
    return (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))


def _settings(directory):
    require(directory.is_absolute() and '..' not in directory.parts
            and re.fullmatch(r'/[A-Za-z0-9_./-]+', str(directory)))
    return {'enable-auth': '"certificate"', 'ca-cert': str(directory / CA_FILE),
            'cert-user-oid': '2.5.4.3', 'cert-group-oid': '2.5.4.11'}


# Dormant distribution defaults left by password-only installations. Never
# import these as device issuers, merge with a custom CA or change server TLS.
_UBUNTU_DEFAULTS = {'ca-cert': '/etc/ssl/certs/ssl-cert-snakeoil.pem',
                    'cert-user-oid': '0.9.2342.19200300.100.1.1'}


def prepare_config(text, directory, *, enabled):
    """Update the global policy and only the hub's managed copies of it."""
    policy = _settings(directory)
    lines = text.splitlines(keepends=True)
    sections = [{}]
    managed = False
    remove = set()
    for i, line in enumerate(lines):
        if line.strip() == '# BEGIN UserrTM ingress vhosts':
            require(not managed and len(sections) == 1)
            managed = True
        if line.strip() == '# END UserrTM ingress vhosts':
            require(managed)
            managed = False
        stripped = line.partition('#')[0].strip()
        if stripped.startswith('['):
            require(managed and re.fullmatch(r'\[vhost:[a-zA-Z0-9.-]+\]', stripped))
            sections.append({})
            continue
        if not stripped or stripped.startswith(';'):
            continue
        key, sep, value = stripped.partition('=')
        key = key.strip().lower()
        require(sep and key not in UNMANAGED)
        if '_' in key:
            require(key.replace('_', '-') not in UNMANAGED.union(POLICY))
        if key in {*POLICY, 'auth', 'connect-script', 'disconnect-script'}:
            require(key not in sections[-1])
            sections[-1][key] = (i, value.strip())
            if key in policy:
                remove.add(i)
    require(not managed)
    original = sections[0]
    for hook in ('connect-script', 'disconnect-script'):
        require(original.get(hook, (None, None))[1] == HOOK)
    active = original.get('ca-cert', (None, None))[1] == policy['ca-cert']
    expected = policy if active else {}
    if (not active and original.get('auth', (None, None))[1] == '"plain[passwd=/etc/ocserv/ocpasswd]"'
            and original.get('ca-cert', (None, None))[1] == _UBUNTU_DEFAULTS['ca-cert']):
        # Require the complete, identical inactive pair on the hub and every
        # managed vhost. Replacement is staged and rolled back by apply_gateway.
        expected = _UBUNTU_DEFAULTS
    insert = set()
    for section in sections:
        auth_index, auth = section.get('auth', (None, None))
        require(auth in AUTH and auth == original['auth'][1])
        if section is not original:
            require('connect-script' not in section and 'disconnect-script' not in section)
        present = {key: pair[1] for key, pair in section.items() if key in policy}
        require(present == expected)
        insert.add(auth_index)
    if active == enabled:
        return text
    block = ''.join(f'{key} = {value}\n' for key, value in policy.items()) if enabled else ''
    result = []
    for i, line in enumerate(lines):
        if i not in remove:
            result.append(line)
            if i in insert and block:
                require(line.endswith('\n'))
                result.append(block)
    return ''.join(result)


def _trusted(path, *, folder=False):
    info = path.lstat()
    require((stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            and info.st_uid == os.geteuid() and not info.st_mode & 0o022)
    return stat.S_IMODE(info.st_mode)


def _replace(path, data, mode=0o600):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                os.fchmod(out.fileno(), mode)
                out.write(data)
                out.flush()
                # ocserv compares integral mtime with the last TLS load using
                # strict >. Cover two issuer changes in the same second,
                # including a rollback, without sleeping in the login path.
                if path.name == CA_FILE:
                    stamp = os.fstat(out.fileno()).st_mtime_ns + 1_000_000_000
                    os.utime(out.fileno(), ns=(stamp, stamp))
                os.fsync(out.fileno())
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _session_number(value, maximum):
    if isinstance(value, str):
        require(re.fullmatch(r'[0-9]{1,12}', value))
        value = int(value)
    require(type(value) is int and 0 < value <= maximum)
    return value


def _connection_start(row, now):
    # Current occtl exposes a Unix timestamp. Older workers give a UTC
    # minute. Never use "Session started at", which survives a reconnect.
    raw = _session_number(row['raw_connected_at'], now) if 'raw_connected_at' in row else None
    minute = None
    for key in ('Connected at', 'Last connected at'):
        if key not in row:
            continue
        value = row[key]
        require(isinstance(value, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}', value))
        try:
            parsed = datetime.datetime.strptime(value, '%Y-%m-%d %H:%M')
            stamp = int(parsed.replace(tzinfo=datetime.timezone.utc).timestamp())
        except (ValueError, OverflowError, OSError):
            raise ValueError('Invalid VPN connection time.') from None
        require(0 < stamp <= now and (minute is None or stamp == minute))
        require(raw is None or stamp <= raw < stamp + 60)
        minute = stamp
    require(raw is not None or minute is not None)
    # Losing second-level evidence must not match an earlier confirmation.
    return ('raw', raw) if raw is not None else ('minute', minute)


def _pending_worker(pid):
    """Identify a local worker even before occtl can report a username or VPN start."""
    require(pid > 1)
    proc = Path('/proc') / str(pid)
    try:
        # occtl's worker ID is a PID. Only accept live processes in this
        # service. Check the kernel birth time as well to catch PID reuse.
        def birth():
            raw = (proc / 'stat').read_bytes()
            fields = raw.rsplit(b') ', 1)[1].split()
            require(raw.startswith(str(pid).encode() + b' (') and fields[0] not in (b'Z', b'X', b'x'))
            require(fields[19].isdigit() and int(fields[19]) > 0)
            return int(fields[19])
        started = birth()
        groups = (proc / 'cgroup').read_bytes().splitlines()
        require(any(line.endswith(b'/ocserv.service') for line in groups))
        require(birth() == started)
        return started
    except (FileNotFoundError, ProcessLookupError):
        raise ProcessLookupError('VPN worker departed.') from None
    except (OSError, IndexError):
        raise ValueError('VPN worker identity unavailable.') from None


def activation_inventory(rows, *, local=False):
    """Count every reviewed worker. State transitions invalidate consent."""
    require(isinstance(rows, list) and len(rows) <= 1_000_000)
    workers = {}
    now = int(time.time())
    for row in rows:
        require(isinstance(row, dict))
        worker = _session_number(row.get('ID'), 2**31 - 1)
        require(worker not in workers)
        state, name = row.get('State'), row.get('Username')
        if local and state in ('pre-auth', 'auth'):
            # No authenticated account yet. Bind the state and any supplied
            # name to the live worker. Never skip this row or treat it as idle.
            require(name is None or isinstance(name, str) and len(name) <= 128)
            workers[worker] = (state, name, _pending_worker(worker))
        else:
            require(state == 'connected')
            require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', name))
            workers[worker] = (name, _connection_start(row, now))
    payload = json.dumps(sorted(workers.items()), separators=(',', ':')).encode('ascii')
    return {'count': len(workers), 'stamp': hashlib.sha256(payload).hexdigest()}


def _check_sessions(command, confirmed, *, local=False):
    result = command('occtl', '--json', 'show', 'users', timeout=3)
    if result.returncode:
        raise RuntimeError('VPN session inventory unavailable.')
    rows = json.loads(result.stdout)
    if confirmed is not None:
        if activation_inventory(rows, local=local) != confirmed:
            raise RuntimeError('VPN sessions changed. Check active sessions again.')
    elif rows != []:
        raise RuntimeError('VPN sessions still active. Wait for an empty session list.')


def apply_gateway(bundle, *, config_path, directory, command, admission,
                  allow_restart=False, gate=None, health=None, confirmed=None, local=False):
    """A first enable requires idle or individually confirmed active sessions.
    Removal still requires idle. Timer calls can replace public CAs using HUP.
    A revoked group is also refused by the online gate, even for cached TLS."""
    directory, config_path = Path(directory), Path(config_path)
    require(directory.parent == config_path.parent)
    _trusted(config_path.parent, folder=True)
    mode = _trusted(config_path)
    old = config_path.read_bytes()
    text = old.decode()
    target = directory / CA_FILE
    active = str(target) in text
    want = bundle is not None
    if confirmed is not None:
        require(want and not active and allow_restart is True and gate is not None and admission is True)
        require(isinstance(confirmed, dict) and set(confirmed) == {'count', 'stamp'}
                and type(confirmed['count']) is int and 0 < confirmed['count'] <= 1_000_000
                and isinstance(confirmed['stamp'], str) and re.fullmatch(r'[0-9a-f]{64}', confirmed['stamp']))
        confirmed = dict(confirmed)
    if not active and not want:
        return 'disabled'
    if want:
        require(admission is True)
        validated_groups(bundle)
    if not active and not allow_restart:
        return 'pending'
    enabled = want or not allow_restart
    candidate = prepare_config(text, directory, enabled=enabled).encode()
    transition = candidate != old
    if transition:
        require(allow_restart is True and gate is not None)
    if not directory.exists():
        directory.mkdir(mode=0o700)
    require(not _trusted(directory, folder=True) & 0o077)
    for item in (target, directory / 'disabled.pem'):
        if os.path.lexists(item):
            _trusted(item)
            require(item.stat().st_size <= MAX_PEM_BYTES)
    previous = target.read_bytes() if target.exists() else None
    data = None
    if enabled:
        if want and bundle['count']:
            data = bundle['ca'].encode('ascii')
        else:
            inert = directory / 'disabled.pem'
            if not inert.exists():
                _replace(inert, _inert_ca())
            data = inert.read_bytes()
    state = 'ready' if want else 'disabled'
    if not transition and data == previous:
        return state
    with contextlib.ExitStack() as stack:
        if transition:
            lock = stack.enter_context(Path(gate).open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _check_sessions(command, confirmed, local=local)
        command('systemctl', 'is-active', '--quiet', SERVICE, timeout=3)
        require(config_path.read_bytes() == old)
        with tempfile.TemporaryDirectory(dir=directory) as folder:
            scratch = Path(folder)
            staged = scratch / 'candidate.conf'
            if data is not None:
                (scratch / CA_FILE).write_bytes(data)
            staged.write_bytes(candidate.replace(str(target).encode(), str(scratch / CA_FILE).encode()))
            command('ocserv', '-t', '-c', str(staged), timeout=8)
        if transition:
            _check_sessions(command, confirmed, local=local)
        require(config_path.read_bytes() == old)

        def activate():
            if transition:
                command('systemctl', 'restart', SERVICE, timeout=45)
            else:
                command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', SERVICE, timeout=5)
            command('systemctl', 'is-active', '--quiet', SERVICE, timeout=3)
            if health is not None and health() is not True:
                raise RuntimeError('VPN service did not pass the post-change health check.')

        launched = False
        try:
            if enabled:
                _replace(target, data)
            if transition:
                _replace(config_path, candidate, mode)
            command('ocserv', '-t', '-c', str(config_path), timeout=8)
            launched = True
            activate()
            if not enabled:
                _replace(target, None)
        except BaseException:
            try:
                if transition:
                    _replace(config_path, old, mode)
                _replace(target, previous)
                if launched:
                    activate()
            except Exception as error:
                raise RuntimeError('VPN device login rollback requires inspection.') from error
            raise
    return state
