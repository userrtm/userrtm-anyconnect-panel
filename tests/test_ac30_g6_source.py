"""Offline installer, release and Ubuntu 22.04 engine tests. No real network or services."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = 'userrtm/userrtm-anyconnect-panel'
SHA = 'f' * 40
WORKFLOW = 'tunnel-validation.yml'


def evidence(version, fault=''):
    tag = 'v' + version
    release = dict(tag_name=tag, target_commitish=SHA, published_at='2026-01-01', draft=False, prerelease=False)
    ref = dict(ref='refs/tags/' + tag, object=dict(type='commit', sha=SHA))
    run = dict(path='.github/workflows/' + WORKFLOW, event='push', head_branch='main', head_sha=SHA,
               status='completed', conclusion='success')
    if fault == 'draft':
        release['draft'] = True
    if fault == 'target':
        release['target_commitish'] = 'a' * 40
    if fault == 'stale':
        ref['object']['sha'] = 'b' * 40
    if fault in ('path', 'event', 'head_branch', 'head_sha', 'status', 'conclusion'):
        run[fault] = 'wrong'
    return {
        'releases/tags/' + tag: release, 'git/ref/tags/' + tag: ref,
        'git/ref/heads/main': dict(ref='refs/heads/main', object=dict(type='commit', sha=SHA)),
        f'actions/workflows/{WORKFLOW}/runs?branch=main&event=push&head_sha={SHA}&per_page=1':
            {'workflow_runs': [run]},
    }


def bootstrap(tmp_path, ref, role='--panel', fault='', package='1.8.31', checkpoint=None, lang='C'):
    """Run install.sh with a fixture curl serving only a closed list of local responses."""
    state = tmp_path / 'checkpoint'
    script = (ROOT / 'install.sh').read_text().replace('if [[ $EUID -ne 0 ]]', 'if false')
    runner = tmp_path / 'installer'
    runner.write_text(script.replace('/var/lib/userrtm-panel-install.state', str(state)))
    version = checkpoint or (ref[1:] if ref.startswith('v') else package)
    if checkpoint:
        state.write_text(f'units\n{checkpoint}\nvpn.example.test\nprofile.example.test\n')
        state.chmod(0o644 if fault == 'unsafe' else 0o600)
    metadata = evidence(version, fault)
    archive = tmp_path / 'package.tar.gz'
    files = {'VERSION': (package + '\n').encode(),
             'scripts/install-core.sh': b'printf "%s %s" "$1" "$USERRTM_INSTALL_COMMIT" > "$FIXTURE/installed"\n'}
    tree = [{'type': 'blob', 'mode': '100644', 'path': path, 'size': len(body),
             'sha': hashlib.sha1(f'blob {len(body)}\0'.encode() + body).hexdigest()} for path, body in files.items()]
    metadata[f'git/trees/{SHA}?recursive=1'] = {'truncated': fault == 'truncated', 'tree': tree}
    if fault == 'bytes':
        files['scripts/install-core.sh'] += b'true\n'
    if fault == 'hash':
        tree[-1]['sha'] = 'a' * 40
    if fault == 'traversal':
        files['../outside'] = b'bad'
    if fault == 'missing':
        files.pop('scripts/install-core.sh')
    with tarfile.open(archive, 'w:gz') as tar:
        for path, body in files.items():
            entry = tarfile.TarInfo(f'userrtm-anyconnect-panel-{SHA}/{path}')
            entry.size = len(body)
            tar.addfile(entry, io.BytesIO(body))
            if fault == 'duplicate':
                tar.addfile(entry, io.BytesIO(body))
        if fault == 'symlink':
            entry = tarfile.TarInfo(f'userrtm-anyconnect-panel-{SHA}/link')
            entry.type, entry.linkname = tarfile.SYMTYPE, 'VERSION'
            tar.addfile(entry)
    urls = {f'https://api.github.com/repos/{REPO}/{path}': json.dumps(data) for path, data in metadata.items()}
    urls[f'https://raw.githubusercontent.com/{REPO}/{SHA}/VERSION'] = '9.9.9' if fault == 'declared' else version
    cmd = tmp_path / 'curl'
    cmd.write_text("""#!/usr/bin/python3
import os, sys
from pathlib import Path
root = Path(os.environ['FIXTURE'])
url = sys.argv[-1]
with (root / 'calls').open('a') as log:
    print(url, file=log)
if '/tar.gz/' in url or '/archive/refs/' in url:
    sys.stdout.buffer.write((root / 'package.tar.gz').read_bytes())
else:
    sys.stdout.write(""" + repr(urls) + """[url])
""")
    cmd.chmod(0o700)
    env = dict(LANG=lang, PATH=f'{tmp_path}:/usr/bin:/bin', USERRTM_INSTALL_REF=ref, FIXTURE=str(tmp_path), TMPDIR=str(tmp_path))
    result = subprocess.run(['bash', str(runner), role], env=env, capture_output=True, timeout=12, text=True)
    calls = (tmp_path / 'calls').read_text().splitlines() if (tmp_path / 'calls').exists() else []
    return result, calls


@pytest.mark.parametrize('fault', [
    'draft', 'target', 'stale', 'path', 'event', 'head_branch', 'head_sha', 'status', 'conclusion',
    'declared', 'truncated', 'hash', 'bytes', 'duplicate', 'symlink', 'traversal', 'missing',
])
def test_unverified_source_never_runs(tmp_path, fault):
    result, calls = bootstrap(tmp_path, 'v1.8.31', fault=fault)
    assert result.returncode != 0 and not (tmp_path / 'installed').exists(), (result, calls)
    assert not (tmp_path / 'outside').exists()


@pytest.mark.parametrize('role', ['--node', '--gateway', '--tunnel-exit', '--tunnel-hub', '--tunnel-setup'])
def test_pinned_agent_command_is_preserved(tmp_path, role):
    result, calls = bootstrap(tmp_path, SHA, role)
    assert result.returncode == 0, (result, calls)
    assert (tmp_path / 'installed').read_text() == f'{role} {SHA}'


@pytest.mark.parametrize('fault', ['', 'unsafe'])
def test_pending_release_has_priority_only_from_a_private_record(tmp_path, fault):
    result, calls = bootstrap(tmp_path, 'v1.8.32', checkpoint='1.8.31', fault=fault)
    if fault:
        assert result.returncode != 0 and not calls
    else:
        assert result.returncode == 0, (result, calls)
        assert any(url.endswith('/releases/tags/v1.8.31') for url in calls)
        assert all('1.8.32' not in url and '/latest' not in url for url in calls)
        assert (tmp_path / 'installed').read_text() == f'--panel {SHA}'


@pytest.mark.parametrize('lang,expected', [('en', 'Installation stopped'), ('tr', 'Kurulum durduruldu'),
                                           ('tk', 'Gurnama togtadyldy'), ('ru', 'Установка остановлена')])
def test_failure_never_reports_success_in_any_language(tmp_path, lang, expected):
    result, _ = bootstrap(tmp_path, 'v1.8.31', fault='draft', lang=lang)
    assert result.returncode != 0 and expected in result.stderr
    assert not (tmp_path / 'installed').exists()


@pytest.mark.parametrize('fault', ['', 'conclusion', 'stale', 'version', 'revision', 'unsafe', 'digest', 'asset'])
def test_jammy_resumes_verified_release_for_metadata_and_engine(tmp_path, monkeypatch, fault):
    spec = importlib.util.spec_from_file_location('jammy', ROOT / 'scripts/jammy-engine.py')
    jammy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(jammy)
    jammy.ROOT = tmp_path
    jammy.INSTALL_STATE = tmp_path / 'state'
    (tmp_path / 'VERSION').write_text('1.8.31\n')
    version = '1.8.32' if fault == 'version' else '1.8.31'
    jammy.INSTALL_STATE.write_text(f'units\n{version}\nvpn.example.test\nprofile.example.test\n')
    jammy.INSTALL_STATE.chmod(0o644 if fault == 'unsafe' else 0o600)
    monkeypatch.setenv('USERRTM_INSTALL_COMMIT', 'a' * 40 if fault == 'revision' else SHA)
    (tmp_path / 'scripts').mkdir()
    shutil.copy(ROOT / 'scripts/install-preflight.py', tmp_path / 'scripts')
    # Real stable-release verifier with an entirely offline metadata transport.
    data = evidence('1.8.31', fault)
    data['releases/latest'] = evidence('1.8.32')['releases/tags/v1.8.32']
    data['git/ref/tags/v1.8.32'] = evidence('1.8.32')['git/ref/tags/v1.8.32']
    name = f'ocserv-1.6.1-ubuntu22-amd64-{SHA}.tar.gz'
    payload = b'isolated-archive'
    asset = dict(name=name, digest='sha256:' + hashlib.sha256(payload).hexdigest(),
                 browser_download_url=f'https://github.com/{REPO}/releases/download/v1.8.31/{name}',
                 size=len(payload), state='uploaded')
    if fault == 'digest':
        asset['digest'] = 'sha256:' + '0' * 64
    if fault == 'asset':
        asset['browser_download_url'] += '?untrusted'
    data['releases/tags/v1.8.31']['assets'] = [asset]
    (tmp_path / 'update_panel.py').write_text((ROOT / 'update_panel.py').read_text() + f"""
DATA = {data!r}
def github_read(url, limit):
    if url.startswith('https://raw.githubusercontent.com/'):
        return b'1.8.32' if Path(__file__).with_name('latest').exists() else b'1.8.31'
    path = url.split(REPO + '/', 1)[1]
    if path == 'releases/latest':
        Path(__file__).with_name('latest').touch()
    return json.dumps(DATA[path]).encode()
""")
    (tmp_path / 'scripts/node-agent.py').write_text((ROOT / 'scripts/node-agent.py').read_text() + f"""
from io import BytesIO
from unittest.mock import Mock
build_opener = Mock()
build_opener.return_value.open.return_value = BytesIO({payload!r})
""")
    dest = tmp_path / 'engine'
    if fault:
        with pytest.raises(ValueError):
            jammy.fetch(dest, {})
        assert not dest.exists()
    else:
        jammy.fetch(dest, {})
        assert dest.read_bytes() == payload
    assert not (tmp_path / 'latest').exists()
