"""Private DNS is retired. Exercise both supported legacy stop handshakes."""
import base64
import hashlib
import importlib
import json
from pathlib import Path
import runpy

import pytest

from admin_fixture import bind_admin_session
from test_restore_integration import installed, seed
from test_yt_backup import EXIT, topology

ROOT = Path(__file__).resolve().parents[1]
AGENT = runpy.run_path(str(ROOT / 'scripts/youtube-agent.py'))
ORIGIN = 'https://panel.example.org:8443'
AUTH = {'X-CSRF-Token': 'this-is-a-test'}
BASE = '/api/youtube'


@pytest.fixture
def api(installed, monkeypatch):
    h = installed
    monkeypatch.setenv('PANEL_SECRET_KEY', 'example-test')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    seed(h, 'alice')
    module = importlib.import_module('app')
    monkeypatch.setattr(module, 'DB_PATH', h.PANEL_DATABASE)
    monkeypatch.setattr(module, 'helper', h.locked_action)
    client = module.app.test_client()
    with client.session_transaction(base_url=ORIGIN) as sess:
        bind_admin_session(module, sess, 'tester', AUTH['X-CSRF-Token'])
    return client


def legacy_peer(h, role, version='1.8.41', kind='active'):
    settings = topology()
    if version == '1.8.41':
        settings['exits'][EXIT]['dns_only'] = True
    generation = ('a' if role == 'exit' else 'b') * 24
    key = generation + '.' + 't'*43
    public = base64.b64encode(b'q'*32).decode()
    saved = {'digest': hashlib.sha256(key.encode()).hexdigest(), 'public_key': public}
    h.YT_RUNTIME.write_text(json.dumps({generation: {kind: saved}}))
    h.YT_SETTINGS.write_text(json.dumps(settings))
    report = dict(AGENT['empty_report']('ready'), version=version, role=role, public_key=public)
    if version == '1.8.41':
        report['dns_only'] = True
    return key, report


def sync(client, key, report, origin=ORIGIN):
    return client.post(BASE+'/sync', base_url=origin, headers={'Authorization': 'Bearer '+key}, json=report)


@pytest.mark.parametrize('version', ['1.8.40', '1.8.41'])
@pytest.mark.parametrize('role', ['source', 'exit'])
def test_stop_even_if_saved_policy_was_enabled(api, installed, role, version):
    h = installed
    key, report = legacy_peer(h, role, version)
    original = {p: p.read_bytes() for p in (h.PASSWD, h.CONFIG, h.META, h.YT_SETTINGS, h.YT_RUNTIME)}
    for state in ('ready', 'off', 'waiting'):
        response = sync(api, key, dict(report, state=state))
        assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
        assert response.json == {'config': {'role': role, 'exit_id': EXIT, 'enabled': False}}
        assert not AGENT['validate'](response.json['config'], dict(report, exit_id=EXIT))['enabled']
    assert all(p.read_bytes() == data for p, data in original.items())


def test_no_administration_or_registration_even_for_admin(api, installed):
    assert api.get(BASE, base_url=ORIGIN).status_code == 404
    for path in (BASE, BASE+'/enroll'):
        assert api.post(path, base_url=ORIGIN, headers=AUTH, json={'op':'add'}).status_code == 404
    for op in ('youtube_enroll', 'youtube_admin', 'youtube_view'):
        with pytest.raises(ValueError, match='Unsupported operation'):
            installed.locked_action({'op': op})
    assert not installed.YT_SETTINGS.exists() and not installed.YT_RUNTIME.exists()


@pytest.mark.parametrize('kind', ['pending', 'invite'])
def test_pending_enrollment_is_never_promoted(api, installed, kind):
    key, report = legacy_peer(installed, 'source', kind=kind)
    before = installed.YT_RUNTIME.read_bytes()
    assert sync(api, key, report).status_code == 401
    assert before == installed.YT_RUNTIME.read_bytes()


def test_identity_and_report_checks(api, installed):
    key, report = legacy_peer(installed, 'source')
    assert api.post(BASE+'/sync', base_url=ORIGIN, json=report).status_code == 401
    assert sync(api, key, report, 'http://panel.example.org').status_code == 401
    assert sync(api, key[:-1]+'x', report).status_code == 401
    assert sync(api, key, dict(report, role='exit')).status_code == 401
    for wrong in ('invalid', base64.b64encode(b'x'*32).decode(), base64.b64encode(bytes(32)).decode()):
        assert sync(api, key, dict(report, public_key=wrong)).status_code == 401
    for bad in (dict(dns_only=1), dict(extra=1), dict(sessions=-1), dict(rx_bps=True), dict(state='bogus')):
        assert sync(api, key, dict(report, **bad)).status_code == 400
    installed.YT_RUNTIME.unlink()
    assert sync(api, key, report).status_code == 401
    assert not installed.YT_RUNTIME.exists()


@pytest.mark.parametrize('bad', ['127.0.0.1','10.1.1.1','::1','169.254.169.254','1.2.3.4;echo 1',
                                 True, '100.70.0.1','224.0.0.1','168.63.129.16'])
def test_legacy_backups_still_validate_endpoints(installed, bad):
    data = topology()
    data['exits'][EXIT]['endpoint'] = bad
    with pytest.raises(ValueError):
        installed.yt_validate(data)


def test_control_plane_has_no_dependency_on_retired_agent():
    import update_panel
    assert {'app.py','helper/ocserv-panel-helper','templates/index.html',
            'static/style.css','static/app.js','VERSION'} <= set(update_panel.FILES)
    assert not any('youtube' in name or 'yt_' in name or 'tiran-dns' in name for name in update_panel.FILES)
    for name in ('helper/ocserv-panel-helper','app.py'):
        source = (ROOT/name).read_text()
        assert 'import yt_' not in source and 'youtube-agent.py' not in source
