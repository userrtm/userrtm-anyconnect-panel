"""Exercise earlier Settings updaters with their exact download allowlists."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tarfile
import zipfile
from unittest.mock import patch

import pytest
import update_panel as updater
from test_update_safety import installation, ROOT

PRIOR = 'a65b3d76b32591db92f26d3502f790e0d1fc71ec'
# The v1.8.40 AppArmor hotfix changed only external agents, tests and CI.
# All installed panel files below are identical to the v1.8.40 release tag.
PRIOR_1840 = 'a2ffa82d6d627a2dacb46d7a224cd0b54e6228e8'


def test_control_plane_checks_before_writes(tmp_path):
    import shutil
    incomplete = tmp_path / 'stage'
    for name in ('app.py', 'helper/ocserv-panel-helper', 'static/app.js', 'templates/index.html'):
        (incomplete / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, incomplete / name)
    version = (ROOT / 'VERSION').read_text().strip()
    updater.validate_youtube_bundle(incomplete, version)
    (incomplete/'static/app.js').write_text('// outdated panel')
    with pytest.raises(RuntimeError, match='incomplete'):
        updater.validate_youtube_bundle(incomplete, version)


def prior_updater(version, revision):
    source = 'USERRTM_PRIOR_' + version.replace('.', '')
    prior = os.environ.get(source)
    if not prior:
        if subprocess.run(['git','cat-file','-e',revision],cwd=ROOT,capture_output=True).returncode:
            pytest.skip(f'Use a full history or {source}')
        def read(name):
            return subprocess.check_output(['git', 'show', revision+':'+name], cwd=ROOT)
    else:
        def read(name):
            return (Path(prior) / name).read_bytes()
    old = {}
    exec(compile(read('update_panel.py'),f'v{version}/update_panel.py','exec'),old)
    assert set(old['FILES']) == set(updater.FILES)
    for name, path in updater.FILES.items():
        path.write_bytes(read(name))
    (updater.APP/'requirements.txt').write_bytes(read('requirements.txt'))
    for key in ('APP','CONFIG','STATUS','PRIVATE_RECOVERY','UNIT','PANEL_UNIT','MTU_UNIT','RECOVERY_UNIT','CERT_HOOK',
                'DNS_ROUTER_UNIT','BACKUP_UNIT','BACKUP_TIMER','PANEL_SPEED_ACCESS','CONFIG_LOCK','FILES','command','wait_for_panel'):
        old[key] = getattr(updater,key)
    before = {p:p.read_bytes() for p in updater.FILES.values()}
    assert before[updater.APP/'VERSION'].strip().decode() == version
    return old, before


def install_candidate(old):
    revision = 'd'*40
    body = io.BytesIO()
    with tarfile.open(fileobj=body,mode='w:gz') as archive:
        for name in [*updater.FILES,'requirements.txt','scripts/yt_network.py','scripts/yt_exit.py',
                     'scripts/tiran-dns.py','scripts/youtube-agent.py']:
            archive.add(ROOT/name,arcname='release/'+name)
    body.seek(0)
    body.geturl = lambda: f'https://codeload.github.com/{updater.REPO}/tar.gz/{revision}'
    version = (ROOT/'VERSION').read_text().strip()
    old.update(update_candidate=lambda: (version,revision),urlopen=lambda *_a,**_k:body)
    with patch('sys.argv',['update_panel.py','--online']),patch.object(os,'geteuid',return_value=0):
        old['main']()


def test_online_1839_upgrade_preserves_live_settings_and_rollback(installation):
    old, before = prior_updater('1.8.39', PRIOR)
    retained = installation.retained
    install_candidate(old)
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


@pytest.mark.parametrize('bad_health', [False, True], ids=['manual-rollback', 'failed-health'])
def test_online_1840_preserves_paired_tiran_and_private_filters(installation, bad_health):
    from test_yt_backup import EXIT, topology

    old, before = prior_updater('1.8.40', PRIOR_1840)
    root = installation.root
    installation.active.update({'ocserv.service', 'ocserv-nat.service', 'userrtm-youtube.service',
                                'userrtm-tiran-dns.service'})
    account = json.loads(installation.retained['etc/ocserv-panel/users.json'])
    token = 'A' * 43
    account['users']['alice'].update(profile_token=token, expires_at=4102444800)
    settings = topology()
    route = settings['exits'][EXIT]
    route['users']['alice'] = hashlib.sha256(token.encode()).hexdigest()
    installation.retained.update({
        'etc/ocserv-panel/users.json': json.dumps(account).encode(),
        'etc/ocserv-panel/youtube.json': json.dumps(settings).encode(),
    })
    for name, value in installation.retained.items():
        (root / name).write_bytes(value)

    # Private agent and AdGuard Home files are outside both the panel archive
    # and the software rollback. Protect their contents and permissions.
    exit_key, source_key = (base64.b64encode(c * 32).decode() for c in (b'e', b's'))
    runtime = {host['generation']: {'active': {'public_key': key, 'digest': 'd' * 64}}
               for host, key in ((route, exit_key), (route['sources']['main'], source_key))}
    pilot = {'user': 'alice', 'exit_id': EXIT, 'peer_key': exit_key}
    private = {
        'etc/ocserv-panel/youtube-runtime.json': json.dumps(runtime).encode(),
        'etc/userrtm-tiran-dns/pilot.json': json.dumps(pilot).encode(),
        'etc/userrtm-youtube/agent.json': b'{"role":"source","key":"test-only"}',
        'var/lib/userrtm-tiran-agh/AdGuardHome.yaml': b'user_rules:\n  - "||local-rule.example^"\n',
        'var/lib/userrtm-tiran-agh/data/filters/1.txt': b'||existing-filter.example^\n',
    }
    for name, value in private.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
        path.chmod(0o600)

    def check_data():
        for name, value in {**installation.retained, **private}.items():
            path = root / name
            assert path.read_bytes() == value, name
            if name in private:
                assert path.stat().st_mode & 0o777 == 0o600

    def check_pairing(enabled):
        helper = runpy.run_path(str(updater.FILES['helper/ocserv-panel-helper']))
        action = helper['yt_action']
        for key in ('META', 'NODES', 'PASSWD', 'YT_SETTINGS', 'YT_RUNTIME'):
            action.__globals__[key] = root / helper[key].relative_to('/')
        row, = action({'op': 'youtube_view'})['exits']
        assert row['id'] == EXIT and row['paired'] and row['users'] == ['alice']
        main, = row['sources']
        assert main['paired'] and main['id'] == 'main'
        assert row['enabled'] is enabled

    check_pairing(True)
    health = []

    def verify(version):
        health.append(version)
        assert (updater.APP / 'VERSION').read_text().strip() == version
        check_data()
        if version != '1.8.40':
            # Old routing consent does not opt anyone into private DNS.
            check_pairing(False)
            if bad_health:
                raise RuntimeError('injected health failure')

    old['wait_for_panel'] = verify
    candidate = (ROOT / 'VERSION').read_text().strip()
    if bad_health:
        with pytest.raises(RuntimeError, match='injected health failure'):
            install_candidate(old)
        assert updater.read_status()['phase'] == 'failed'
        assert health == [candidate, '1.8.40']
    else:
        install_candidate(old)
        assert health == [candidate]
        assert updater.read_status()['phase'] == 'installed'
        assert all(p.read_bytes() == (ROOT / name).read_bytes() for name, p in updater.FILES.items())
        check_data()
        archive, = installation.backups.glob('userrtm-panel-pre-update-*.zip')
        with zipfile.ZipFile(archive) as backup:
            name = 'etc/ocserv-panel/youtube.json'
            assert backup.read('root/' + name) == installation.retained[name]
            assert all('root/' + name not in backup.namelist() for name in private)
        snapshot, = updater.list_snapshots()
        assert snapshot['version'] == '1.8.40'
        installation.cli('--rollback', snapshot['id'])
        assert updater.read_status()['phase'] == 'rolled_back'
    assert all(p.read_bytes() == data for p, data in before.items())
    check_pairing(True)
    check_data()
    assert not any(cmd[0] == 'systemctl' and cmd[1] in ('start', 'restart', 'stop', 'reload', 'enable', 'disable')
                   and cmd[2] != 'ocserv-panel.service' for cmd in installation.commands)
