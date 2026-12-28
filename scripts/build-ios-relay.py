"""Create one independent ocserv build directory. Never install or start it."""

import argparse
import hashlib
import os
import runpy
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREPARE = '388388d86327e7f15eb3daa659205bf8def20297ddbb2c063d2cc20131cf65ed'
ARCHIVE = 'a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af'


def checked(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'Unexpected file: {path.name}')
    return data


def prepare(archive, directory, baseline=False):
    # Reuse the exact upstream extraction filter and the target's patch chain.
    # Only the checked build fragment runs, without the installation wrapper.
    recipe = checked(HERE / 'prepare-ocserv-161.sh', PREPARE).decode()
    segment = recipe[
        recipe.index('# Keep archive I/O') : recipe.index('# Match the portable upstream build')
    ]
    source = checked(archive, ARCHIVE)
    directory.mkdir(mode=0o700, exist_ok=False)
    subprocess.run(
        [
            '/bin/bash',
            '-euo',
            'pipefail',
            '-c',
            segment,
            'build',
            '/opt/userrtm-ocserv/1.6.1-mobile-recovery',
        ],
        cwd=directory,
        input=source,
        check=True,
    )
    root = directory / 'src/ocserv-1.6.1'
    patch = runpy.run_path(str(HERE / 'ios-relay-worker.py'))
    worker = root / 'src/worker-vpn.c'
    checked(worker, patch['BASE'])
    if not baseline:
        patch['apply'](worker)
        checked(worker, patch['RESULT'])
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('archive', type=Path, help='ocserv 1.6.1 source tar.xz')
    parser.add_argument('output', type=Path, help='new unoccupied directory')
    parser.add_argument(
        '--baseline', action='store_true', help='build the original recovery worker for A/B'
    )
    parser.add_argument('--lab', action='store_true', help='minimal build for the disposable QEMU fixture')
    parser.add_argument(
        '--hub-worker', action='store_true',
        help='build the relay worker for the hub recovery prefix, without installing it',
    )
    parser.add_argument('--prepare-only', action='store_true', help='stop before Meson')
    args = parser.parse_args()
    if args.hub_worker and (args.lab or args.baseline):
        parser.error('--hub-worker requires a full relay build')
    if not os.geteuid():
        parser.error('Use an unprivileged build user')
    output = args.output.resolve()
    root = prepare(args.archive, output, args.baseline)
    if args.prepare_only:
        return
    build = output / 'build'
    if args.lab:
        options = ['-Dtests=false', '-Dgssapi=disabled', '-Dsystemd=disabled', '--prefix=/usr']
    else:
        # A standalone build has a distinct prefix. The release worker must
        # use the existing hub's compiled paths. Meson never installs here.
        variant = 'recovery' if args.baseline or args.hub_worker else 'relay'
        options = [
            '-Dpam=enabled',
            '-Dsystemd=enabled',
            '-Dseccomp=enabled',
            f'--prefix=/opt/userrtm-ocserv/1.6.1-mobile-{variant}',
        ]
    subprocess.run(
        [
            'meson',
            'setup',
            str(build),
            str(root),
            '-Dlocal-talloc=true',
            '-Dlocal-protobuf=true',
            *options,
            '--sysconfdir=/etc',
            '--localstatedir=/var',
            '--libexecdir=libexec',
            '--buildtype=release',
            '--wrap-mode=nodownload',
        ],
        check=True,
    )
    subprocess.run(['meson', 'compile', '-C', str(build), '-j', '2'], check=True)
    binary = (build / 'src/ocserv-worker').read_bytes()
    if (
        b'iOS DTLS downlink checks active' not in binary
        or (b'iOS relay bounded DPD retry active' in binary) == args.baseline
    ):
        raise SystemExit('Unexpected worker variant')


if __name__ == '__main__':
    main()
