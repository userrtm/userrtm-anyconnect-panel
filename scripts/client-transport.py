#!/usr/bin/python3 -I
"""Root-only, reversible transport comparison for one local panel account.

The mode describes the saved preference, not the current traffic. Apply it
by establishing a new session. No service, firewall or session is touched.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile


DIRECTORY = Path('/etc/ocserv/config-per-user')
CONFIG = Path('/etc/ocserv/ocserv.conf')
PASSWD = Path('/etc/ocserv/ocpasswd')
META = Path('/etc/ocserv-panel/users.json')
CUSTOMER_LOCK = Path('/etc/ocserv-panel/users.lock')
MARK = b'UserrTM client transport'
BLOCK = b'# BEGIN ' + MARK + b'\nno-udp = true\n# END ' + MARK + b'\n'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def protected(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(kind and info.st_uid == os.geteuid() and not info.st_mode & 0o7022,
            'Unsafe file ownership, mode or type.')
    return info


def read_file(path, maximum):
    info = protected(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
        require(os.path.samestat(info, os.fstat(src.fileno())), 'File changed.')
        data = src.read(maximum + 1)
        require(len(data) <= maximum and b'\0' not in data, 'Unsupported file.')
        return data, info


def transport_file(path, mode, *, expected_limit=None):
    """Caller holds CUSTOMER_LOCK on the hub. Prefix leaves even an unterminated last line intact."""
    require(mode in ('status', 'tcp', 'auto'), 'Invalid mode.')
    path = path.absolute()
    require(path.parent.resolve(strict=True) == path.parent, 'Unsafe directory.')
    protected(path.parent, directory=True)
    data, info = read_file(path, 1024 * 1024)
    current = 'tcp' if data.startswith(BLOCK) else 'auto'
    base = data.removeprefix(BLOCK)
    require(MARK not in base and not re.search(rb'(?im)^\s*no-udp\b', base),
            'Custom or conflicting transport directive. No change.')
    limits = re.findall(rb'(?im)^[ \t]*max-same-clients\b[^\n]*', base)
    limit = re.fullmatch(rb'[ \t]*max-same-clients[ \t]*=[ \t]*(10|[1-9])[ \t]*(?:#.*)?\r?',
                         limits[0]) if len(limits) == 1 else None
    require(limit and (expected_limit is None or int(limit[1]) == expected_limit),
            'Missing or inconsistent panel device limit.')
    if mode in ('status', current):
        return current
    new = BLOCK + base if mode == 'tcp' else base
    require(len(new) <= 1024 * 1024, 'Updated configuration would exceed the read limit.')
    fd, temp = tempfile.mkstemp(prefix='.transport.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(new)
            out.flush()
            os.fchown(fd, info.st_uid, info.st_gid)
            os.fchmod(fd, stat.S_IMODE(info.st_mode))
            os.fsync(fd)
        original, last = read_file(path, 1024 * 1024)
        require(os.path.samestat(info, last) and original == data and info.st_ctime_ns == last.st_ctime_ns,
                'Configuration changed. Try again.')
        os.replace(temp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        Path(temp).unlink(missing_ok=True)
    return mode


def account_mode(name, mode):
    require(os.geteuid() == 0, 'Root required.')
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,32}', name), 'Invalid account.')
    for path in (DIRECTORY, CUSTOMER_LOCK.parent):
        for parent in (*reversed(path.parents), path):
            protected(parent, directory=True)
    info = protected(CUSTOMER_LOCK)
    with os.fdopen(os.open(CUSTOMER_LOCK, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK), 'r+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(os.path.samestat(info, os.fstat(lock.fileno())) and
                os.path.samestat(info, protected(CUSTOMER_LOCK)), 'Customer lock changed.')
        config = read_file(CONFIG, 4 * 1024 * 1024)[0]
        paths = re.findall(rb'(?im)^[ \t]*config-per-user[ \t]*=[ \t]*([^\s#;]+)', config)
        require(paths and all(Path(os.fsdecode(value)) == DIRECTORY for value in paths),
                'Unsupported per-user configuration.')
        record = json.loads(read_file(META, 32 * 1024 * 1024)[0])['users'][name]
        limit = record.get('max_same_clients', 1)
        rows = [line for line in read_file(PASSWD, 16 * 1024 * 1024)[0].splitlines()
                if line.startswith(name.encode() + b':')]
        require(type(limit) is int and len(rows) == 1 and rows[0].count(b':') >= 2,
                'Expected a unique local panel account.')
        if mode == 'tcp':
            password = rows[0].rsplit(b':', 1)[-1]
            require(record.get('status', 'active') == 'active' and password and
                    not password.startswith((b'!', b'*')), 'Inactive account.')
        return transport_file(DIRECTORY / name, mode, expected_limit=limit)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username')
    parser.add_argument('mode', choices=('tcp', 'auto', 'status'))
    args = parser.parse_args()
    try:
        print('Saved transport preference:', account_mode(args.username, args.mode))
    except BlockingIOError:
        raise SystemExit('Customer database is busy. Retry later.')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit('Check root access, local account and protected configuration. Verify with status.')
