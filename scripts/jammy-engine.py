"""Fresh Jammy panels only. Preserve worker isolation with the native stock 1.6.1 build."""
import hashlib
import importlib.util
import os
from os import getenv
from pathlib import Path
import platform
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
INSTALL_STATE = Path('/var/lib/userrtm-panel-install.state')
PREFIX = Path('/opt/userrtm-ocserv/1.6.1')
DROP = Path('/etc/systemd/system/ocserv.service.d/80-userrtm-jammy.conf')
# The unpublished candidate can be tested offline using precisely this archive.
# Published builds go through the normal GitHub release and workflow checks.
LAB_DIGEST = 'd6c931fd8ce1b4f2fad8fd786f2c746f5202b0cb1d5be7bac8f136149d0a1a0f'


def release_verifier(version):
    if not os.path.lexists(INSTALL_STATE):
        return runpy.run_path(str(ROOT / 'update_panel.py'))
    preflight = runpy.run_path(str(ROOT / 'scripts/install-preflight.py'))
    stage, _, _ = preflight['check_panel_state'](INSTALL_STATE, version)
    if stage != 'units':
        raise ValueError('Unexpected Jammy installation stage.')

    # Resolve both update_candidate and download_engines against this exact
    # published release. Keep all normal workflow, tag and asset checks intact.
    spec = importlib.util.spec_from_file_location('install_release', ROOT / 'update_panel.py')
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    read = verifier.api_json
    verifier.api_json = lambda path: read('releases/tags/v' + version if path == 'releases/latest' else path)
    return vars(verifier)


def fetch(path, bundle):
    local = ROOT / 'offline/ocserv-1.6.1-ubuntu22-amd64-lab.tar.gz'
    if os.path.lexists(local):
        with bundle['open_regular'](local, bundle['MAX_ARCHIVE'], trusted=False) as stream:
            data = stream.read(bundle['MAX_ARCHIVE'] + 1)
        if hashlib.sha256(data).hexdigest() != LAB_DIGEST:
            raise ValueError('Jammy archive does not match the test candidate.')
        path.write_bytes(data)
        return
    installed = (ROOT / 'VERSION').read_text().strip()
    updater = release_verifier(installed)
    version, revision = updater['update_candidate']()
    if version != installed or revision != getenv('USERRTM_INSTALL_COMMIT', revision):
        raise ValueError('Use the matching published installer or the complete offline test package.')
    agent = runpy.run_path(str(ROOT / 'scripts/node-agent.py'))
    agent['download_engines'](updater, version, revision, path, 'ubuntu22')


def setup():
    os_release = platform.freedesktop_os_release()
    if (os.geteuid() != 0 or os_release.get('ID') != 'ubuntu' or
            os_release.get('VERSION_ID') != '22.04' or platform.machine() != 'x86_64'):
        raise ValueError('Requires Ubuntu 22.04 amd64.')
    if (Path('/var/lib/ocserv-panel/panel.db').exists() or
            Path('/etc/ocserv-node/node.json').exists()):
        raise ValueError('Existing server. Plan a separate engine migration.')
    bundle = runpy.run_path(str(ROOT / 'scripts/node-bundle.py'))
    binary = PREFIX / 'sbin/ocserv'
    worker = binary.with_name('ocserv-worker')
    mounts = f'{binary}:/usr/sbin/ocserv'
    if Path('/usr/sbin/ocserv-worker').is_file():
        mounts += f' {worker}:/usr/sbin/ocserv-worker'
    data = f'[Service]\nBindReadOnlyPaths={mounts}\n'.encode()
    DROP.parent.mkdir(mode=0o755, exist_ok=True)
    bundle['trusted_directory'](DROP.parent)
    if os.path.lexists(DROP):
        with bundle['open_regular'](DROP, 2048) as existing:
            if existing.read() != data:
                raise ValueError('A different Jammy service override already exists.')
    # Always authenticate the complete archive. A resumed installation must
    # compare all existing files before binding anything in the service.
    with tempfile.TemporaryDirectory(dir='/run') as work:
        path = Path(work) / 'bundle.tar.gz'
        fetch(path, bundle)
        path.chmod(0o600)
        if os.path.lexists(PREFIX):
            bundle['trusted_directory'](PREFIX)
            expected = bundle['stage']('stock', path, base=Path(work) / 'check')
            for name in (*bundle['FILES'], 'SHA256SUMS'):
                with bundle['open_regular'](PREFIX / name, bundle['MAX_ARCHIVE']) as saved:
                    if saved.read() != (expected / name).read_bytes():
                        raise ValueError('Existing stock engine differs. No override was written.')
        else:
            if bundle['stage']('stock', path) != PREFIX:
                raise ValueError('Unexpected engine location.')
    subprocess.run([binary, '-t', '-c', '/etc/ocserv/ocserv.conf'], check=True, timeout=25)
    if not os.path.lexists(DROP):
        with tempfile.NamedTemporaryFile(dir=DROP.parent) as tmp:
            tmp.write(data)
            tmp.flush()
            os.fchmod(tmp.fileno(), 0o644)
            os.link(tmp.name, DROP)
    print('Ubuntu 22.04 • native ocserv 1.6.1 for fresh installation. Worker isolation preserved.')


if __name__ == '__main__':
    setup()
