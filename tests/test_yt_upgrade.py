"""Reproduce the v1.8.39 Settings updater with the exact previous allowlist."""
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
from unittest.mock import patch

import pytest
import update_panel as updater
from test_update_safety import installation, ROOT

PRIOR = 'a65b3d76b32591db92f26d3502f790e0d1fc71ec'


def test_control_plane_checks_before_writes(tmp_path):
    import shutil
    incomplete = tmp_path / 'stage'
    for name in ('app.py', 'helper/ocserv-panel-helper', 'static/app.js', 'templates/index.html'):
        (incomplete / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, incomplete / name)
    updater.validate_youtube_bundle(incomplete, '1.8.40')
    (incomplete/'static/app.js').write_text('// outdated panel')
    with pytest.raises(RuntimeError, match='incomplete'):
        updater.validate_youtube_bundle(incomplete,'1.8.40')


def test_online_1839_upgrade_preserves_live_settings_and_rollback(installation, monkeypatch):
    prior = os.environ.get('USERRTM_PRIOR_1839')
    if not prior:
        if subprocess.run(['git','cat-file','-e',PRIOR],cwd=ROOT,capture_output=True).returncode:
            pytest.skip('Use a full history or USERRTM_PRIOR_1839')
        def read(name):
            return subprocess.check_output(['git', 'show', PRIOR+':'+name], cwd=ROOT)
    else:
        def read(name):
            return (Path(prior) / name).read_bytes()
    old = {}
    exec(compile(read('update_panel.py'),'v1.8.39/update_panel.py','exec'),old)
    assert set(old['FILES']) == set(updater.FILES)
    for name, path in updater.FILES.items():
        path.write_bytes(read(name))
    (updater.APP/'requirements.txt').write_bytes(read('requirements.txt'))
    for key in ('APP','CONFIG','STATUS','PRIVATE_RECOVERY','UNIT','PANEL_UNIT','MTU_UNIT','RECOVERY_UNIT','CERT_HOOK',
                'DNS_ROUTER_UNIT','BACKUP_UNIT','BACKUP_TIMER','PANEL_SPEED_ACCESS','CONFIG_LOCK','FILES','command','wait_for_panel'):
        old[key] = getattr(updater,key)
    retained = installation.retained
    before = {p:p.read_bytes() for p in updater.FILES.values()}
    assert before[updater.APP/'VERSION'].strip() == b'1.8.39'
    revision = 'd'*40
    body = io.BytesIO()
    with tarfile.open(fileobj=body,mode='w:gz') as archive:
        for name in [*updater.FILES,'requirements.txt','scripts/yt_network.py','scripts/yt_exit.py']:
            archive.add(ROOT/name,arcname='release/'+name)
    body.seek(0)
    body.geturl = lambda: f'https://codeload.github.com/{updater.REPO}/tar.gz/{revision}'
    version = (ROOT/'VERSION').read_text().strip()
    old.update(update_candidate=lambda: (version,revision),urlopen=lambda *_a,**_k:body)
    with patch('sys.argv',['update_panel.py','--online']),patch.object(os,'geteuid',return_value=0):
        old['main']()
    assert json.loads(updater.STATUS.read_text())['phase']=='installed'
    assert all(p.read_bytes()==(ROOT/name).read_bytes() for name,p in updater.FILES.items())
    assert all((installation.root/p).read_bytes()==v for p,v in retained.items())
    assert not (installation.root/'etc/ocserv-panel/youtube.json').exists()
    assert not (installation.root/'etc/userrtm-youtube').exists()
    assert not any(cmd[:2]==('systemctl','restart') and cmd[2]!='ocserv-panel.service'
                   for cmd in installation.commands)
    snapshot, = updater.list_snapshots()
    installation.cli('--rollback',snapshot['id'])
    assert all(p.read_bytes()==v for p,v in before.items())
