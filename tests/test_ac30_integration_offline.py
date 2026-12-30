"""Execute just the two offline download adapters. Never run a VM or the real install-core."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
GUESTS = ('tests/ubuntu79-guest.sh', 'tests/ubuntu80/run.sh')


def adapter(guest):
    text = (ROOT / guest).read_text()
    return text[text.index('install_panel() ('):text.index('wireguard_ping() {')]


def test_guest_adapters_match_and_parse():
    assert adapter(GUESTS[0]) == adapter(GUESTS[1])
    for guest in GUESTS:
        subprocess.run(['bash', '-n', str(ROOT / guest)], check=True)


def installer(version):
    if version == (ROOT / 'VERSION').read_text().strip():
        return (ROOT / 'install.sh').read_text()
    prior = os.environ.get('USERRTM_PRIOR_' + version.replace('.', ''))
    if prior:
        return (Path(prior) / 'install.sh').read_text()
    result = subprocess.run(['git', 'show', 'v' + version + ':install.sh'], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        pytest.skip(f'Local v{version} installer is missing')
    return result.stdout


def run_guest(tmp_path, guest, version, name, fault=None):
    lab = tmp_path / 'lab'
    root = lab / 'data' / name
    (root / 'scripts').mkdir(parents=True)
    # Use the actual initializer with a synthetic state location and no root requirement.
    source = installer(version).replace('if [[ $EUID -ne 0 ]]', 'if false')
    source = source.replace('/var/lib/userrtm-panel-install.state', str(lab / 'checkpoint'))
    (root / 'install.sh').write_text(source)
    (root / 'VERSION').write_text(version + '\n')
    core = root / 'scripts/install-core.sh'
    core.write_text('set -eu\nread -r tag\nprintf "%s %s %s" "$1" "$tag" "${USERRTM_INSTALL_COMMIT:-legacy}" > "$LAB_ROOT/result"\n')
    core.chmod(0o755)
    (root / 'offline').mkdir()
    engine = root / 'offline/ocserv-1.6.1-ubuntu22-amd64-lab.tar.gz'
    engine.write_bytes(b'local fixture only')
    archive = root.with_suffix('.tar.gz')
    if fault == 'version':
        (root / 'VERSION').write_text('0.0.0\n')
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(root, arcname=name)
    (root / 'VERSION').write_text(version + '\n')
    if fault == 'hash':
        engine.write_bytes(b'local fixture edit')
    if fault == 'missing':
        (root / 'missing').write_text('absent from archive')
    # No curl or service manager in the caller's PATH. Only the guest adapter
    # supplies a download command. An unrecognized request must fail closed.
    tools = tmp_path / 'bin'
    tools.mkdir()
    for tool in ('bash', 'mktemp', 'rm', 'cat', 'chmod', 'tar', 'gzip'):
        (tools / tool).symlink_to(shutil.which(tool))
    command = adapter(guest).replace('/lab/', str(lab) + '/')
    if fault == 'unrecognized':
        command = command.replace('PATH="$lab_bin:$PATH" bash "$LAB_SOURCE/install.sh" --panel',
                                  '"$lab_bin/curl" https://example.invalid/unknown')
    result = subprocess.run([str(tools / 'bash'), '-c', command + 'install_panel "$1"', 'lab', name],
                            env={'TMPDIR': str(tmp_path), 'LAB_ROOT': str(lab), 'PATH': str(tools)},
                            input='preserved-stdin\n', text=True, capture_output=True, timeout=15)
    assert not list(lab.glob('installer.*'))
    assert not list(tmp_path.glob('ocserv-panel.*'))
    if fault:
        assert result.returncode != 0 and not (lab / 'result').exists(), result
        if fault == 'unrecognized':
            assert result.returncode == 22
    else:
        expected = hashlib.sha256(archive.read_bytes()).hexdigest()[:40] if 'USERRTM_INSTALL_COMMIT' in source else 'legacy'
        assert result.returncode == 0, result
        assert (lab / 'result').read_text() == '--panel preserved-stdin ' + expected


@pytest.mark.parametrize('guest', GUESTS)
@pytest.mark.parametrize('fault', [None, 'version', 'hash', 'missing', 'unrecognized'])
def test_verified_guest_installer(tmp_path, guest, fault):
    run_guest(tmp_path, guest, (ROOT / 'VERSION').read_text().strip(), 'new', fault)


@pytest.mark.parametrize('guest, version', [(GUESTS[0], '1.8.79'), (GUESTS[1], '1.8.80')])
@pytest.mark.parametrize('fault', [None, 'version'])
def test_legacy_guest_installer(tmp_path, guest, version, fault):
    name = 'old' if version == '1.8.79' else 'new'
    run_guest(tmp_path, guest, version, name, fault)
