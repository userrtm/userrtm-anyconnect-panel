"""Use Flask's admin and agent endpoints, the actual root helper and real on-disk fixtures."""
import base64
import hashlib
import importlib
import json
import os
import runpy
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_restore_integration import installed, seed

ROOT = Path(__file__).resolve().parents[1]
AGENT = runpy.run_path(str(ROOT / 'scripts/youtube-agent.py'))
ORIGIN = 'https://panel.example.org:8443'
NODE = 'e'*24
AUTH = {'X-CSRF-Token': 'this-is-a-test'}
SOURCES = [{'id': 'main', 'endpoint': '8.8.8.8'}]
SECOND = {'id': NODE, 'endpoint': '1.1.1.1'}
BASE = '/api/youtube'


@pytest.fixture
def env(installed, monkeypatch):
    h = installed
    monkeypatch.setenv('PANEL_SECRET_KEY', 'example-test')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    seed(h, 'alice')
    h.PASSWD.write_text('alice::test-one\nbob::test-two\n')
    h.META.write_text(json.dumps({'users': {
        'alice': {'status': 'active', 'profile_token': 'a'*43},
        'bob': {'status': 'active', 'profile_token': 'b'*43},
    }}))
    h.NODES.write_text(json.dumps({'nodes': {NODE: {'name': 'de02', 'host': 'node.example.org'}}}))
    module = importlib.import_module('app')
    monkeypatch.setattr(module, 'DB_PATH', h.PANEL_DATABASE)
    def local_helper(payload):
        try:
            return h.locked_action(payload)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
    monkeypatch.setattr(module, 'helper', local_helper)
    api = module.app.test_client()
    with api.session_transaction(base_url=ORIGIN) as sess:
        sess.update(csrf=AUTH['X-CSRF-Token'], admin='tester', login_at=time.time())

    def status():
        return api.get(BASE, base_url=ORIGIN).get_json()

    def post(op, code=200, **values):
        rev = values.pop('revision', None) or status()['revision']
        response = api.post(BASE, base_url=ORIGIN, headers=AUTH, json={'op': op, 'revision': rev, **values})
        assert response.status_code == code, response.data
        return response.get_json()

    def rpc(action, token, body, code=200):
        response = api.post(BASE + '/' + action, base_url=ORIGIN, headers={'Authorization': 'Bearer ' + token},
                            json=body)
        assert response.status_code == code, response.data
        assert 'no-store' in response.headers['Cache-Control']
        return response.get_json()

    return SimpleNamespace(h=h, api=api, post=post, status=status, rpc=rpc, module=module)


def create(env):
    item, = env.post('add', name='Tiran', endpoint='9.9.9.9')['exits']
    assert item['enabled'] is False
    env.post('save', id=item['id'], sources=SOURCES, users=['alice'], enabled=False)
    return item['id']


def enroll(env, eid, sid, num, confirm=True):
    info = env.post('pair', id=eid, server=sid)['pairing']
    assert info['token'] not in info['command']
    assert 'USERRTM_INSTALL_REF=v1.8.41' in info['command']
    assert '--adguard-' + info['role'] + ' ' + ORIGIN + ' --reenroll' in info['command']
    subprocess.run(['bash','-n','-c',info['command']], check=True)
    identity = {'public_key': base64.b64encode(bytes([num])*32).decode(), 'role': info['role']}
    agent_key = env.rpc('enroll', info['token'], identity)['key']
    env.rpc('enroll', info['token'], identity, 401)
    for secret in (info['token'], agent_key, identity['public_key']):
        assert secret not in json.dumps(env.status())
    for secret in (info['token'], agent_key):
        assert secret not in env.h.YT_RUNTIME.read_text()
    def sync(state='off', expect=200, **kwargs):
        report = dict(AGENT['empty_report'](state), **identity, dns_only=True, version=AGENT['VERSION'])
        if kwargs.pop('legacy', False):
            report.pop('dns_only')
        value = env.rpc('sync', agent_key, {**report, **kwargs}, expect)
        if expect == 200:
            return AGENT['validate'](value['config'], identity)
        return value
    assert not sync('waiting')['enabled']
    if confirm:
        assert not sync()['enabled']
    return sync


def configured(env):
    eid = create(env)
    host = enroll(env, eid, 'exit', 12)
    de = enroll(env, eid, 'main', 13)
    return eid, host, de


def test_defaults_and_access(env):
    assert not env.status()['exits'] and not env.h.YT_SETTINGS.exists() and not env.h.YT_RUNTIME.exists()
    assert env.module.app.test_client().get(BASE, base_url=ORIGIN).status_code == 401
    assert env.api.post(BASE, json={}, base_url=ORIGIN).status_code == 400
    assert env.api.post(BASE+'/sync', json={}, base_url=ORIGIN).status_code == 401
    assert env.api.post(BASE+'/enroll', base_url=ORIGIN, json={}, headers={'Authorization':'Bearer '+'x'*43}).status_code == 401
    assert env.api.post(BASE+'/sync', json={}, headers={'Authorization':'Bearer '+'a'*24+'.'+'x'*43}).status_code == 401
    env.rpc('sync','a'*24+'.'+'x'*43,{'op':'delete_user'},400)
    env.post('remove_node', code=400, id=NODE)
    env.post('add', code=400, name='test', endpoint='8.8.8.8', key='abc')
    assert env.status()['users'] == ['alice','bob']


@pytest.mark.parametrize('bad', ['127.0.0.1','10.1.1.1','::1','169.254.169.254','1.2.3.4;echo 1',
                                 True, '100.70.0.1','224.0.0.1','168.63.129.16'])
def test_public_addresses_only(env, bad):
    env.post('add', code=400, name='Tiran', endpoint=bad)
    assert not env.h.YT_SETTINGS.exists()


def test_server_pairing_and_auto_deauthorization(env):
    original = {p:p.read_bytes() for p in (env.h.PASSWD,env.h.META,env.h.CONFIG,env.h.NODES)}
    eid, host, de = configured(env)
    saved = env.post('save', id=eid, sources=SOURCES, users=['alice'], enabled=True)
    assert saved['exits'][0]['enabled'] is True
    assert env.h.YT_SETTINGS.stat().st_mode & 0o777 == env.h.YT_RUNTIME.stat().st_mode & 0o777 == 0o600
    plans = [de()]
    dest = host()
    assert 'users' not in dest and 'alice' not in str(dest)
    assert len(dest['peers']) == 1 and dest['peers'][0]['endpoint'] == '8.8.8.8'
    assert {p['ip'] for p in plans} == {p['ip'] for p in dest['peers']} == {'10.244.231.2'}
    for cfg in plans:
        assert cfg['users']==['alice'] and cfg['endpoint']=='9.9.9.9' and cfg['peer_key']==plans[0]['peer_key']
    assert all(p.read_bytes()==v for p,v in original.items())
    env.post('pair', code=400, id=eid, server='exit')
    env.post('remove', code=400, id=eid)
    env.h.NODES.write_text('{"nodes":{}}')
    assert len(host()['peers'])==1 and de()['enabled']
    env.post('save', id=eid, sources=SOURCES, users=['alice'], enabled=False)
    assert not host()['enabled'] and not de()['enabled']
    env.post('remove',id=eid)
    host(expect=401)
    de(expect=401)


def test_pilot_only_and_credential_lifecycle(env):
    eid = create(env)
    env.post('save', code=400, id=eid, enabled=True, sources=SOURCES, users=['alice'])
    old = enroll(env,eid,'main',1)
    new = enroll(env,eid,'main',2,confirm=False)
    assert not old()['enabled']
    assert not new()['enabled']
    old(expect=401)
    enroll(env,eid,'exit',4)
    for users in ([], ['*'], ['bob','alice'],['bob','bob']):
        env.post('save',code=400,id=eid,sources=SOURCES,users=users,enabled=True)
    env.post('save',id=eid,sources=SOURCES,users=['alice','bob'],enabled=True,tested=True)
    assert new()['users']==['alice','bob']
    users = json.loads(env.h.META.read_bytes())
    users['users']['bob']['profile_token']='x'*43
    env.h.META.write_text(json.dumps(users))
    assert new()['users']==['alice']
    users['users']['alice']['expires_at']=1
    env.h.META.write_text(json.dumps(users))
    assert not new()['enabled']


@pytest.mark.parametrize('password', ['', '!locked', '*'])
def test_last_pilot_locked_disables_both_ends(env, password):
    eid, host, de = configured(env)
    env.post('save', id=eid, sources=SOURCES, users=['alice'], enabled=True)
    assert host()['enabled'] and de()['enabled']
    env.h.PASSWD.write_text(f'alice::{password}\nbob::test-two\n')
    assert env.status()['users'] == ['bob']
    assert not any(sync()['enabled'] for sync in (de, host))


def test_stale_forms_invitations_and_duplicates(env, monkeypatch):
    revision=env.status()['revision']
    eid=create(env)
    env.post('remove',id=eid,revision=revision,code=409)
    env.post('add',name='Again',endpoint='9.9.9.9',code=400)
    other=env.post('add',name='Backup',endpoint='8.8.4.4')['exits'][-1]['id']
    env.post('save',id=other,users=[],enabled=False,sources=SOURCES,code=400)
    invite = env.post('pair',id=eid,server='exit')['pairing']
    claim = {'role':'exit','public_key':base64.b64encode(b'a'*32).decode()}
    env.rpc('enroll',invite['token'],{**claim,'role':'source'},401)
    monkeypatch.setattr(env.h,'time',SimpleNamespace(time=lambda:invite['expires_at']+1))
    env.rpc('enroll',invite['token'],claim,401)


def test_live_status_offline_and_private_material(env, monkeypatch):
    eid,host,de=configured(env)
    de('ready',rx_bps=812,tx_bps=72,day_bytes=100000,month_bytes=810000,ping_ms=12,sessions=1)
    stats=env.status()['exits'][0]['sources'][0]['stats']
    assert stats['state']=='ready' and stats['rx_bps']==812 and stats['ping_ms']==12 and stats['day_bytes']==100000
    monkeypatch.setattr(env.h,'time',SimpleNamespace(time=lambda:stats['seen']+62,gmtime=time.gmtime))
    stale=env.status()['exits'][0]['sources'][0]['stats']
    assert stale['state']=='offline' and not stale['rx_bps'] and stale['month_bytes']==810000
    assert not any(word in json.dumps(env.status()) for word in ('public_key','private_key','digest','generation'))
    assert 'private_key' not in env.h.YT_SETTINGS.read_text()


def test_pre_1840_updater_delivers_entire_control_plane():
    # A previous updater installs only its original allowlist. It must not
    # depend on separately deployed agent code for app or helper startup.
    import update_panel
    assert {'app.py','helper/ocserv-panel-helper','templates/index.html',
            'static/style.css','static/app.js','VERSION'} <= set(update_panel.FILES)
    assert not any('youtube' in name or 'yt_' in name for name in update_panel.FILES)
    assert 'youtube-agent.py' not in (ROOT/'app.py').read_text()
    for name in ('helper/ocserv-panel-helper','app.py'):
        assert 'import yt_' not in (ROOT/name).read_text()

def test_no_implicit_consent_or_video_after_upgrade(env):
    eid, host, de = configured(env)
    previous = json.loads(env.h.YT_SETTINGS.read_text())
    previous['exits'][eid].pop('dns_only', None)
    previous['exits'][eid]['enabled'] = True
    env.h.YT_SETTINGS.write_text(json.dumps(previous))
    assert not env.status()['exits'][0]['enabled']
    assert not host()['enabled'] and not de()['enabled']
    assert json.loads(env.h.YT_SETTINGS.read_text()) == previous
    assert env.status()['exits'][0]['users'] == ['alice']
    assert all('--reenroll' not in cmd for cmd in env.status()['upgrade'].values())
    for cmd in env.status()['upgrade'].values():
        subprocess.run(['bash','-n','-c',cmd], check=True)
    env.post('save', id=eid, sources=SOURCES, users=['alice'], enabled=True)
    assert host()['enabled'] and de()['enabled']
    assert not de(legacy=True)['enabled'] and not host()['enabled']
    assert not env.status()['exits'][0]['sources'][0]['dns_only']
    env.post('save', id=eid, sources=SOURCES, users=['alice'], enabled=False)
    env.post('save', id=eid, sources=SOURCES, users=['alice'], enabled=True,code=400)
    de(dns_only=1,expect=400)


def test_one_source_per_adguard_binding(env):
    eid = create(env)
    env.post('save', code=400, id=eid, sources=SOURCES+[SECOND], users=['alice'], enabled=False)
    env.post('save', id=eid, sources=[SECOND], users=['alice'], enabled=False)
    host = enroll(env, eid, 'exit', 12)
    de2 = enroll(env, eid, NODE, 14)
    env.post('save', id=eid, sources=[SECOND], users=['alice'], enabled=True)
    assert de2()['enabled'] and len(host()['peers']) == 1
    env.h.NODES.write_text('{"nodes":{}}')
    assert not de2()['enabled'] and not host()['enabled']
