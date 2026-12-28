"""Publish verified builds in CI and stage one build on a compatible node.

The caller authenticates the *entire* asset against the release digest before
calling stage(). A manifest inside an archive is not an authenticity check.
Source builds need security-patched Python (tarfile.data_filter). Staging
uses the fixed archive reader below and does not extract the upstream source.
Only the CI packer executes the repository's preparation script. Staging never
executes downloaded binaries or scripts and never touches a running service.
"""
import argparse
import fcntl
import gzip
import hashlib
import io
import os
from pathlib import Path
import platform
import stat
import subprocess
import tarfile
import tempfile
import zlib


VERSION = '1.6.1'
SOURCE_HASH = 'a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af'
PREPARE = Path(__file__).with_name('prepare-ocserv-161.sh')
BASE = Path('/opt/userrtm-ocserv')
OWNER = 0
MIB = 1024 * 1024
MAX_ARCHIVE = 64 * MIB
MAX_EXPANDED = 128 * MIB
FILES = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')
MARKERS = {
    'oneconnect': b'Clavister OneConnect/',
    'sleep': b'X-CSTP-TCP-Keepalive: false\r\n',
    'mobile': b'mobile CSTP grace and DTLS fallback active',
    'mobile-recovery': b'iOS DTLS downlink checks active',
    'mobile-adaptive': b'iOS adaptive DTLS size checks active',
}
BUILDS = ('stock', *MARKERS)
SOURCE = 'source/ocserv-' + VERSION + '.tar.xz'
SCRIPT = 'source/prepare-ocserv-161.sh'
NOTICE = b"""ocserv 1.6.1, OpenConnect VPN Server, https://ocserv.openconnect-vpn.net/
Copyright belongs to the respective upstream contributors and patch authors.
See the included upstream source for attribution, individual file licenses and
notices. The VPN server is distributed under the GNU GPL, version 2 or later,
without warranty. See COPYING. This bundle targets Ubuntu @SERIES@ amd64.

The unmodified upstream tarball and complete UserrTM build and patch script
are included in source/. The stock build is unmodified. Later builds apply
cumulative changes for login forms, sleep, mobile sessions, DTLS recovery and
adaptive packet handling. The non-stock builds also schedule GnuTLS handshake retransmission timers.
The script contains the source edits for each build.
To reproduce on a clean Ubuntu @SERIES@ amd64 system with systemd, change to
source/, install the packages listed by bash prepare-ocserv-161.sh --dependencies,
then run sudo bash prepare-ocserv-161.sh [variant] --source ocserv-1.6.1.tar.xz
with no variant for stock, or one of --oneconnect, --sleep, --mobile,
--mobile-recovery, --mobile-adaptive. No proprietary client is included.
"""


def require(condition):
    if not condition:
        raise ValueError('Unexpected node bundle, platform or staging path.')


def ubuntu_series():
    release = platform.freedesktop_os_release()
    require(os.geteuid() == OWNER and platform.machine() == 'x86_64' and
            release.get('ID') == 'ubuntu' and release.get('VERSION_ID') in ('22.04', '24.04', '26.04'))
    return release['VERSION_ID']


def notice():
    # The first canonical archive entry binds each build to the host ABI.
    return NOTICE.replace(b'@SERIES@', ubuntu_series().encode('ascii'))


def trusted_directory(path):
    require(path.is_absolute() and '..' not in path.parts)
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        sticky_tmp = parent == Path('/tmp') and info.st_uid == 0 and info.st_mode & stat.S_ISVTX
        require(stat.S_ISDIR(info.st_mode) and info.st_uid in (0, OWNER)
                and (sticky_tmp or not info.st_mode & 0o022))


def open_regular(path, limit, trusted=True):
    if trusted:
        trusted_directory(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit)
        if trusted:
            require(info.st_nlink == 1 and info.st_uid == OWNER and not info.st_mode & 0o022)
        return os.fdopen(fd, 'rb')
    except Exception:
        os.close(fd)
        raise


def prefix(build):
    require(build in BUILDS)
    return VERSION if build == 'stock' else VERSION + '-' + build


def layout():
    # The same bounded layout is used for writing and reading. Directory
    # names, permissions and owners are always chosen locally.
    for name, limit in [('NOTICE', 8192), ('COPYING', MIB), (SOURCE, 16 * MIB), (SCRIPT, MIB)]:
        yield None, name, 0o644, limit
    for build in BUILDS:
        for name in FILES:
            yield build, name, 0o755, 32 * MIB
        yield build, 'SHA256SUMS', 0o644, 1024


def entry(build, name, mode, size):
    info = tarfile.TarInfo(prefix(build) + '/' + name if build else name)
    info.mode, info.size = mode, size
    return info


def validate(build, name, data, hashes):
    if name == 'NOTICE':
        require(data == notice())
    elif name == 'COPYING':
        require(b'GNU GENERAL PUBLIC LICENSE' in data and b'Version 2, June 1991' in data)
    elif name == SOURCE:
        require(hashlib.sha256(data).hexdigest() == SOURCE_HASH)
    elif name == SCRIPT:
        require(('digest=' + SOURCE_HASH).encode() in data.splitlines())
    elif name == 'SHA256SUMS':
        require(data == ''.join(f'{hashes[path]}  {path}\n' for path in FILES).encode('ascii'))
        hashes.clear()
    else:
        # ELF64 little-endian x86-64, except the optional shell firewall helper.
        require((data.startswith(b'\x7fELF\x02\x01') and data[18:20] == b'\x3e\x00') or
                (name == 'libexec/ocserv-fw' and data.startswith(b'#!')))
        if name == 'sbin/ocserv-worker':
            count = BUILDS.index(build)
            require((b'iOS adaptive video checks v77' in data) == (build == 'mobile-adaptive'))
            require((b'DTLS timer fired' in data) == (build != 'stock'))
            require(all((marker in data) == (i < count) for i, marker in enumerate(MARKERS.values())))
            require(count < 2 or b'X-CSTP-TCP-Keepalive: true' not in data)
        hashes[name] = hashlib.sha256(data).hexdigest()


def pack(output, source):
    """Run on a disposable CI runner after all six builds and their tests."""
    ubuntu_series()
    trusted_directory(BASE)
    for build in BUILDS:
        variant = [] if build == 'stock' else ['--' + build]
        subprocess.run(['/bin/bash', str(PREPARE), *variant, '--verify'], check=True, timeout=30)
    inputs = {'COPYING': Path('/usr/share/common-licenses/GPL-2'), SOURCE: source, SCRIPT: PREPARE}
    hashes = {}
    with output.open('xb') as raw:
        try:
            with gzip.GzipFile(fileobj=raw, mode='wb', filename='', mtime=0) as stream, \
                    tarfile.open(fileobj=stream, mode='w|', format=tarfile.USTAR_FORMAT) as tar:
                for build, name, mode, limit in layout():
                    if name == 'NOTICE':
                        data = notice()
                    else:
                        path = BASE / prefix(build) / name if build else inputs[name]
                        with open_regular(path, limit, trusted=bool(build)) as src:
                            data = src.read(limit + 1)
                    require(0 < len(data) <= limit)
                    validate(build, name, data, hashes)
                    tar.addfile(entry(build, name, mode, len(data)), io.BytesIO(data))
                    require(tar.offset <= MAX_EXPANDED)
            require(raw.tell() <= MAX_ARCHIVE)
            os.fchmod(raw.fileno(), 0o644)
        except Exception:
            output.unlink(missing_ok=True)
            raise


def unpack(stream, target, root):
    # Compare each raw header to a canonical USTAR regular file *before*
    # processing its body. No archive path, PAX, sparse, link or owner handling.
    hashes = {}
    for build, name, mode, limit in layout():
        header = stream.read(tarfile.BLOCKSIZE)
        parsed = tarfile.TarInfo.frombuf(header, 'utf-8', 'strict')
        size = parsed.size
        require(0 < size <= limit and stream.tell() + size <= MAX_EXPANDED)
        require(header == entry(build, name, mode, size).tobuf(tarfile.USTAR_FORMAT))
        data = stream.read(size)
        require(len(data) == size)
        padding = -size % tarfile.BLOCKSIZE
        require(stream.read(padding) == bytes(padding))
        validate(build, name, data, hashes)
        if build == target:
            with (root / name).open('xb') as dest:
                dest.write(data)
                os.fchmod(dest.fileno(), mode)
    # The writer always finishes with two zero blocks and record padding.
    end = 2 * tarfile.BLOCKSIZE
    end += -(stream.tell() + end) % tarfile.RECORDSIZE
    require(stream.read(end + 1) == bytes(end))


def stage(build, archive_path, *, base=None):
    """Publish exactly one previously absent tree, without activation."""
    ubuntu_series()
    if base is None:
        base = BASE
    target = base / prefix(build)
    trusted_directory(base.parent)
    with open_regular(archive_path, MAX_ARCHIVE) as raw:
        if not os.path.lexists(base):
            base.mkdir(mode=0o755)
            base.chmod(0o755)
        trusted_directory(base)
        fd = os.open(base, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            # Interoperate with the preparation script's advisory build lock.
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(not os.path.lexists(target))
            with tempfile.TemporaryDirectory(prefix='.bundle-', dir=base) as tmp:
                tree = Path(tmp) / 'tree'
                tree.mkdir(mode=0o700)
                for name in ('bin', 'sbin', 'libexec'):
                    (tree / name).mkdir()
                    (tree / name).chmod(0o755)
                try:
                    with gzip.GzipFile(fileobj=raw, mode='rb') as stream:
                        unpack(stream, build, tree)
                except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile) as exc:
                    raise ValueError('Invalid node engine archive.') from exc
                tree.chmod(0o755)
                require(not os.path.lexists(target))
                tree.rename(target)
        finally:
            os.close(fd)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pack', type=Path, nargs=2, required=True, metavar=('OUTPUT', 'SOURCE'))
    pack(*parser.parse_args().pack)
