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
PRIOR_1840 = 'df1a92609d4c12a5808a0b2c13bdd423ca2f40f8'
PRIOR_1841 = 'ac57e7d5a93e809e12f8795af661bd37b1ceba94'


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
        for name in [*updater.FILES,'requirements.txt']:
            archive.add(ROOT/name,arcname='release/'+name)
    body.seek(0)
    body.geturl = lambda: f'https://codeload.github.com/{updater.REPO}/tar.gz/{revision}'
    version = (ROOT/'VERSION').read_text().strip()
    old.update(update_candidate=lambda: (version,revision),urlopen=lambda *_a,**_k:body)
    with patch('sys.argv',['update_panel.py','--online']),patch.object(os,'geteuid',return_value=0):
        old['main']()


@pytest.mark.parametrize('previous,revision', [
    ('1.8.39', PRIOR), ('1.8.42', '1d6222392e82785901fb7530395c39759cde50d3'),
    ('1.8.43', '1d070a88913ca30a06b5cb597c2439241758b4e1'),
    ('1.8.44', 'b3f51eee084ff57484dd76b0fa21b084db7b69b5'),
    ('1.8.45', 'baab656af026a1e4f54d0b0444b60aa01b20a7f5'),
    ('1.8.46', 'e1a06557c800ad1c48545a15942ffa313e00bd72'),
    ('1.8.47', '40418180e2fba1461517d6c11af34943e20bd00a'),
    ('1.8.48', '8e63719cf50848c31ab30edbb1b6db6a4b88e78b'),
    ('1.8.49', '16b9a323d875850425aae0e88e7c6276b1a0feba'),
    ('1.8.50', '3c731c34375e3263e4d0aa3a554ce07a3b4dc523'),
    ('1.8.51', '769c015693605c2c920862d0c476777adf802513'),
    ('1.8.52', '325c8f9df9cb6fa12ebd5dcbdb11882985f6245f'),
    ('1.8.53', '67c52fb225732570ae1a360ab7f59443f2259670'),
    ('1.8.54', 'fdade636cac3b9035905ee9f21ae864a4f284959'),
    ('1.8.55', '7b449203ec7b11c1559a2f26462c71907ddcf610'),
    ('1.8.56', '24d8b315ac83358fcffd6f4a4cb0e2ebeeafcae1'),
    ('1.8.57', '2cd166dadc25ab9c899ef6640f67c1c69a4c1cd5'),
    ('1.8.58', '3a301bfce2283cafcaff22d34a8235cee80122a4'),
    ('1.8.59', 'bc46718c795c34e97d7bd5c7f7b1ded5829a1a10'),
    ('1.8.60', 'a730c2cec05d312e45be3f74f4b9f81eef8feb10'),
    ('1.8.61', '22d6cdd8ea7f9094ffa8c4848558b0dc9ba16d4b'),
    ('1.8.62', '7c13e301533deecf32586936c5125aaefc3223d0'),
    ('1.8.63', 'b0e47696c41580fb513f5ea0c5dd741da2fce6b3'),
    ('1.8.64', '7ddc26f9ea42122ad092bacb413989fdc180dcbb'),
    ('1.8.65', '02ee68836ee67bc52b3aee26db651e4fc54b6010'),
    ('1.8.66', '7c2f14a47e1af9b33a4e76daf7782235c449d696'),
    ('1.8.67', 'f975d021f5cb5dce3b9c3314e7eea0d52f8632cb'),
    ('1.8.68', '32336924e7a9af90e5d7a5249a68ea7296ed08ae'),
    ('1.8.69', '04e72af36d1da20cc281dc3ead0deb4b4cdd8bd7'),
    ('1.8.70', '0646101c603a379a6d71f767b60195014fe9e773'),
    ('1.8.71', '50d65961fd0d44abb8922eb3a6c17b2138051053'),
    ('1.8.72', '19fb0b23f7cef1e43123f22a87a38e7a7e2d58dc'),
    ('1.8.73', '66f27038239710533c08e97593fbc6f1b618f634'),
    ('1.8.74', '19bf3395a296e6b0e9342f15f98f4e519845b34c'),
])
def test_online_upgrade_preserves_live_settings_and_rollback(installation, previous, revision):
    old, before = prior_updater(previous, revision)
    retained = installation.retained
    install_candidate(old)
    assert json.loads(updater.STATUS.read_text())['phase']=='installed'
    check_general_dns_only()
    assert all(p.read_bytes()==(ROOT/name).read_bytes() for name,p in updater.FILES.items())
    assert all((installation.root/p).read_bytes()==v for p,v in retained.items())
    assert not (installation.root/'etc/ocserv-panel/youtube.json').exists()
    assert not (installation.root/'etc/userrtm-youtube').exists()
    assert not any(cmd[:2]==('systemctl','restart') and cmd[2]!='ocserv-panel.service'
                   for cmd in installation.commands)
    snapshot, = updater.list_snapshots()
    installation.cli('--rollback',snapshot['id'])
    assert all(p.read_bytes()==v for p,v in before.items())


def check_general_dns_only():
    template = updater.FILES['templates/index.html'].read_text()
    js = updater.FILES['static/app.js'].read_text()
    for control in ('dns-input', 'save-dns', 'dns-test', 'adguard-preset'):
        assert f'id="{control}"' in template and f'#{control}' in js
    # Earlier updaters require inert compatibility markers. Check actual controls.
    for retired in ('adguard-home', 'yt-create', 'yt-save'):
        assert f'id="{retired}"' not in template
        assert f'#{retired}' not in js
    assert 'tiran-dns.py install' not in template


@pytest.mark.parametrize('previous,revision', [('1.8.40', PRIOR_1840), ('1.8.41', PRIOR_1841)],
                         ids=['v1.8.40', 'v1.8.41'])
@pytest.mark.parametrize('bad_health', [False, True], ids=['manual-rollback', 'failed-health'])
def test_online_upgrade_retires_tiran_but_preserves_data(installation, previous, revision, bad_health):
    from test_yt_backup import EXIT, topology

    old, before = prior_updater(previous, revision)
    root = installation.root
    installation.active.update({'ocserv.service', 'ocserv-nat.service', 'userrtm-youtube.service',
                                'userrtm-tiran-dns.service'})
    account = json.loads(installation.retained['etc/ocserv-panel/users.json'])
    token = 'A' * 43
    account['users']['alice'].update(profile_token=token, expires_at=4102444800)
    settings = topology()
    route = settings['exits'][EXIT]
    route['users']['alice'] = hashlib.sha256(token.encode()).hexdigest()
    if previous == '1.8.41':
        route['dns_only'] = True
        # A manually chosen public resolver pair must survive retirement of
        # the separate private DNS service, just like the custom .40 resolver.
        config = 'etc/ocserv/ocserv.conf'
        installation.retained[config] = installation.retained[config].replace(
            b'dns = 9.9.9.9\n', b'dns = 94.140.14.14\ndns = 94.140.15.15\n')
    installation.retained.update({
        'etc/ocserv-panel/users.json': json.dumps(account).encode(),
        'etc/ocserv-panel/youtube.json': json.dumps(settings).encode(),
    })
    for name, value in installation.retained.items():
        (root / name).write_bytes(value)

    # Private agent and AdGuard Home files are outside both the panel archive
    # and the software rollback. Protect their contents and permissions.
    exit_key, source_key = (base64.b64encode(c * 32).decode() for c in (b'e', b's'))
    runtime, requests = {}, {}
    for role, host, key in (('exit', route, exit_key), ('source', route['sources']['main'], source_key)):
        generation = host['generation']
        secret = generation + '.' + role[0] * 43
        stats = dict(version=previous, state='ready', sessions=1, ping_ms=50, rx_bps=20, tx_bps=10,
                     day_bytes=90, month_bytes=100)
        if previous == '1.8.41':
            stats['dns_only'] = True
        runtime[generation] = {'active': {'public_key': key, 'digest': hashlib.sha256(secret.encode()).hexdigest()},
                               'stats': stats}
        requests[role] = dict(op='youtube_sync', key=secret, report=dict(stats, role=role, public_key=key))
    pilot = {'user': 'alice', 'exit_id': EXIT, 'peer_key': exit_key}
    private = {
        'etc/ocserv-panel/youtube-runtime.json': json.dumps(runtime).encode(),
        'etc/userrtm-tiran-dns/pilot.json': json.dumps(pilot).encode(),
        'etc/userrtm-youtube/agent.json': json.dumps({'role': 'source', 'key': requests['source']['key']}).encode(),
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

    def installed_action():
        helper = runpy.run_path(str(updater.FILES['helper/ocserv-panel-helper']))
        action = helper['action']
        for key in ('META', 'NODES', 'PASSWD', 'YT_SETTINGS', 'YT_RUNTIME'):
            action.__globals__[key] = root / helper[key].relative_to('/')
        return action

    def check_old_pairing():
        action = installed_action()
        row, = action({'op': 'youtube_view'})['exits']
        assert row['id'] == EXIT and row['paired'] and row['users'] == ['alice']
        main, = row['sources']
        assert main['paired'] and main['id'] == 'main'
        assert row['enabled']
        # Confirm both old requests actually had a live plan. Suppress only the
        # old helper's heartbeat timestamp write for the byte comparison.
        with patch.dict(action.__globals__, yt_store=lambda *_: None):
            for req in requests.values():
                assert action(req)['config']['enabled'] is True

    check_old_pairing()
    health = []

    def verify(version):
        health.append(version)
        assert (updater.APP / 'VERSION').read_text().strip() == version
        check_data()
        if version != previous:
            check_general_dns_only()
            action = installed_action()
            for role, req in requests.items():
                assert action(req) == {'config': {'role': role, 'exit_id': EXIT, 'enabled': False}}
            check_data()
            if bad_health:
                raise RuntimeError('injected health failure')

    old['wait_for_panel'] = verify
    candidate = (ROOT / 'VERSION').read_text().strip()
    if bad_health:
        with pytest.raises(RuntimeError, match='injected health failure'):
            install_candidate(old)
        assert updater.read_status()['phase'] == 'failed'
        assert health == [candidate, previous]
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
        assert snapshot['version'] == previous
        installation.cli('--rollback', snapshot['id'])
        assert updater.read_status()['phase'] == 'rolled_back'
    assert all(p.read_bytes() == data for p, data in before.items())
    check_old_pairing()
    check_data()
    assert not any(cmd[0] == 'systemctl' and cmd[1] in ('start', 'restart', 'stop', 'reload', 'enable', 'disable')
                   and cmd[2] != 'ocserv-panel.service' for cmd in installation.commands)
