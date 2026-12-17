"""Test the actual shell downloader with only the EUID check and network substituted."""
from pathlib import Path
import os
import subprocess
import tarfile
import pytest


@pytest.mark.parametrize('ref,ending,success', [
    ('v1.8.31', '/tar.gz/refs/tags/v1.8.31', True),
    ('v1.8.30', '/tar.gz/refs/tags/v1.8.30', False),
    ('f'*40, '/tar.gz/' + 'f'*40, True),
    ('main', '/archive/refs/heads/main.tar.gz', True),
    ('../main', None, False),
])
def test_installer_refs(tmp_path, ref, ending, success):
    script = (Path(__file__).resolve().parents[1] / 'install.sh').read_text()
    runner = tmp_path / 'installer'
    runner.write_text(script.replace('if [[ $EUID -ne 0 ]]', 'if false'))
    (tmp_path/'VERSION').write_text('1.8.31\n')
    (tmp_path/'core').write_text('test "$1" = --panel && touch "$FIXTURE/installed"\n')
    with tarfile.open(tmp_path/'package.tar.gz', 'w:gz') as archive:
        archive.add(tmp_path/'VERSION', 'fixture/VERSION')
        archive.add(tmp_path/'core', 'fixture/scripts/install-core.sh')
    cmd = tmp_path/'curl'
    cmd.write_text('#!/bin/bash\necho "${!#}" > "$FIXTURE/url"\ncat "$FIXTURE/package.tar.gz"\n')
    cmd.chmod(0o700)
    env = dict(os.environ, PATH=f"{tmp_path}:"+os.environ['PATH'], USERRTM_INSTALL_REF=ref, FIXTURE=str(tmp_path))
    result = subprocess.run(['bash', str(runner), '--panel'], env=env, capture_output=True)
    assert (result.returncode == 0) is success
    assert (tmp_path/'installed').exists() is success
    if ending is not None:
        assert (tmp_path/'url').read_text().strip().endswith(ending)
    else:
        assert not (tmp_path/'url').exists()
