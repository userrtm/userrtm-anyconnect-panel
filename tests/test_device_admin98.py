"""The opt-in is admin-only. All credentials, assignments and service calls here are fixtures."""
import subprocess
import os
import textwrap
import time
from pathlib import Path

import pytest
import update_panel as updater
from test_diagnostics37 import web, login, HEADERS, BASE
from test_tunnel_policy import call, installed, customer, hub
from test_personal59 import personal
from test_update_safety import installation
from test_ui_browser import panel, browser, dashboard, fits, pw, LABELS
from test_settings_drafts_browser97 import settings_page

HERE = Path(__file__).resolve().parents[1]
URI = '/api/users/sam/device-login'


@pytest.mark.parametrize('action', ['allow', 'cancel', 'list', 'revoke'])
def test_device_admin_https_csrf_and_pin(web, action):
    body = dict(action=action, expected_profile='P' * 43)
    if action == 'revoke':
        body['device_id'] = 'a' * 40
    post = lambda **kwargs: client.post(URI, base_url=BASE, headers=HEADERS, json=kwargs)
    assert login(web, name=None).post(URI, base_url=BASE, json=body,headers=HEADERS).status_code == 401
    client = login(web)
    assert client.post(URI, base_url=BASE, json=body).status_code == 400
    assert client.post(URI, base_url=BASE.replace('https:', 'http:'), json=body, headers=HEADERS).status_code in (401, 403)
    assert post(**dict(body, expected_profile='')).status_code == 400
    assert post(**body, username='foreign').status_code == 400
    assert post(**dict(body, action='issue')).status_code == 400
    assert post(**dict(body, device_id='../other')).status_code == 400
    web.helper.assert_not_called()
    web.helper.return_value = dict(devices=[], until=0, ready=False, limit=1)
    assert post(**body).status_code == 200
    body.pop('action')
    web.helper.assert_called_once_with(dict(op='device_' + action,username='sam',**body))


def test_device_approval_never_survives_credential_replacement(personal, monkeypatch):
    h, _, token = personal
    monkeypatch.setattr(h.os,'geteuid',os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    row = h.load_meta()['users']['sam']
    entry = h.users_list()['sam']
    ref = dict(username='sam', expected_profile=row['profile_token'])
    old = (h.META.read_bytes(), h.PASSWD.read_bytes())
    with pytest.raises(ValueError):
        call(h, 'device_allow', username='sam', expected_profile='X'*43)
    assert not h.device_setup_flags('sam',row,entry)
    assert call(h,'device_allow',**ref)['until']
    assert h.device_setup_flags('sam',row,entry)['device_enrollment']
    assert not h.device_setup_flags('sam',row,entry+'X')['device_enrollment']
    assert h.device_setup_flags('sam',dict(row,profile_token='X'*43),entry)=={}
    assert not call(h,'device_cancel',**ref)['until']
    assert h.device_setup_flags('sam',row,entry)=={'device_login':True,'device_enrollment':False}
    assert (h.META.read_bytes(), h.PASSWD.read_bytes())==old


def test_window_expires_without_changing_assignments(personal, monkeypatch):
    h, now, token = personal
    monkeypatch.setattr(h.os,'geteuid',os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    row = h.load_meta()['users']['sam']
    ref = dict(username='sam', expected_profile=row['profile_token'])
    before = h.META.read_bytes()
    monkeypatch.setattr(h.time,'time',lambda:now)
    assert call(h, 'device_allow', **ref)['until'] == now + 600
    monkeypatch.setattr(h.time,'time',lambda:now+600)
    assert call(h, 'device_list', **ref)['until'] == 0
    assert h.META.read_bytes() == before


def test_local_certificate_deny_even_without_a_node(personal, monkeypatch):
    h, _, _ = personal
    record = h.load_meta()['users']['sam']
    gen = h.device_generation(record,h.users_list()['sam'])
    store = h.device_store()
    item = store.issue('sam',gen,'Same phone','fictitious-key-for-lab',1)
    monkeypatch.setattr(h,'local_device_enabled',lambda:True)
    req = dict(event='connect',username='sam',device_group='ac98-'+item['id'])
    def gate(**kw):
        return h.session_admission({'nodes':{}},'local',dict(req,**kw))
    assert gate()['device_allowed']
    assert not gate(device_group='ac98-'+'a'*40)['allowed']
    assert not gate(device_group=None)['allowed']
    assert store.revoke('sam',gen,item['id'])
    assert not gate()['allowed']
    req.pop('device_group')
    assert gate()['allowed']


def test_legacy_rollback_guard_before_writes(installation):
    p = updater.CONFIG
    p.write_text(p.read_text()+'\nca-cert = /etc/ocserv/userrtm-devices/device-ca.pem\n')
    old = p.read_bytes()
    with pytest.raises(RuntimeError,match='Disable device login'):
        updater.apply_release({updater.FILES['helper/panel-traffic']:(b'# old',0o755)})
    assert p.read_bytes() == old
    assert not installation.commands


def test_no_portable_trust_or_single_use_grant(hub):
    for path in ('etc/ocserv-panel/device-login/devices.sqlite3',
                 'etc/ocserv-panel/device-login/enroll-sam',
                 'etc/ocserv/userrtm-devices/device-ca.pem'):
        assert hub.runtime_backup_path(path)
    assert not hub.runtime_backup_path('etc/ocserv/ocpasswd')


def test_online_updater_bundles_match():
    source=(HERE/'helper/ocserv-panel-helper').read_text()
    for part in ('identity','gateway'):
        start='def device_'+part+'_module():\n'
        module=source.split(start,1)[1].split('\n    return locals()\n',1)[0]
        assert textwrap.dedent(module)==(HERE/f'scripts/device-{part}.py').read_text().rstrip()


def test_admin_device_dialog_and_revoke_no_html_injection(panel):
    page,_=panel
    state = dict(ready=True,devices=[],limit=2,until=0)
    calls=[]
    def intercept(route):
        req=route.request
        body=req.post_data_json
        assert body['expected_profile']=='0'*43
        calls.append(body['action'])
        if body['action']=='allow':
            state['until']=int(time.time())+600
        if body['action']=='cancel':
            state['until']=0
        if body['action']=='revoke':
            assert body['device_id']=='a'*40
            state['devices']=[]
        route.fulfill(json=state)
    page.route('**/api/users/member00/device-login', intercept)
    dashboard(page)
    if page.viewport_size['width']<500:
        page.set_viewport_size(dict(width=320,height=700))
    page.fill('#customer-search','member00')
    row=page.locator('details[data-user="member00"]')
    if not row.evaluate('e=>e.open'):
        row.locator('summary').click()
    for lang in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }",lang)
        row.locator('[data-menu-toggle]').click()
        row.locator('[data-action=device-login]').click()
        box=page.locator('#device-login-dialog')
        content=box.locator('#device-login-panel')
        pw.expect(content.locator('button.primary')).to_be_visible()
        assert 'deviceTitle98' not in box.inner_text()
        assert box.evaluate('el=>el.scrollWidth <= el.clientWidth')
        if lang=='tr':
            content.locator('button.primary').click()
            content.get_by_text('İzni kapat',exact=True).click()
            pw.expect(content.locator('button.primary')).to_be_visible()
            state['devices']=[dict(id='a'*40,label='<img src=x>'+'Ö'*45,expires_at=1900000000)]
            content.locator('button').last.click()
            pw.expect(content.locator('.cert-device-row')).to_be_visible()
            assert not content.locator('img').count()
            assert box.evaluate('el=>el.scrollWidth <= el.clientWidth')
            content.locator('.cert-device-row button').click()
            page.locator('#submit-action').click()
            pw.expect(content.locator('.cert-device-row')).to_have_count(0)
            assert calls[:5]==['list','allow','cancel','list','revoke']
        box.locator('#device-login-close').click()
        pw.expect(box).to_be_hidden()
        fits(page)


def test_preserve_52_customers_including_cross_node_and_tunnel_grants(personal, monkeypatch):
    h, now, _ = personal
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    monkeypatch.setattr(h, 'refresh_local_devices', lambda: None)
    a, b = 'a' * 24, 'b' * 24
    nodes = {key: dict(admission=True, checks={'device_gateway': 'ready'}, last_seen=now,
                       vpn_ready=True, certificate_expires=now + 3600)
             for key in (a, b)}
    monkeypatch.setattr(h, 'load_nodes', lambda: dict(nodes=nodes, admission={'epoch': '', 'slots': {}}))
    meta = h.load_meta()
    template = meta['users']['sam']
    records = meta['users'] = {}
    password = 'Example-Password-873'
    digest = subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'],
                                     input=password.encode()).decode().strip()
    for i in range(52):
        name = f'lab{i:02}'
        row = records[name] = dict(template, profile_token=f'P{i:042}', setup_token=f'S{i:042}',
                                   status='disabled' if i in (2, 39) else 'active')
        if i < 36 or i >= 46:
            row['nodes'] = [a]
        elif i < 42:
            row['nodes'] = [b]
        if i == 51:
            row['nodes'].append(b)
        if i >= 42:
            row['tunnel'] = 'one.example.test'
    h.save_meta(meta)
    h.PASSWD.write_text(''.join(f'{name}:*:{digest}\n' for name in records))
    for key in nodes:
        nodes[key]['revision'] = h.node_accounts(key)[1]
    assert [sum(k in row.get('nodes', []) for row in records.values()) for k in nodes] == [42, 7]
    assert sum('tunnel' in row for row in records.values()) == 10
    def snapshot():
        return (h.META.read_bytes(), h.PASSWD.read_bytes(), h.node_accounts(a), h.node_accounts(b))
    def trust():
        return [h.device_trust(records, accounts)['count']
                for accounts in (h.node_accounts(a)[0], h.node_accounts(b)[0], None)]
    before = snapshot()
    assert [len(t[0]) for t in before[2:]] == [41, 6]
    for i, expected in ((2, None), (39, None), (51, [1,1,1]), (0, [1,0,0]),
                        (37, [0,1,0]), (44, [0,0,1]), (47, [1,0,1])):
        name = f'lab{i:02}'
        row = records[name]
        ref = dict(username=name, expected_profile=row['profile_token'])
        if expected is None:
            with pytest.raises(ValueError):
                call(h, 'device_allow', **ref)
            continue
        assert call(h, 'device_allow', **ref)['until']
        device = call(h, 'device_issue', username=name, token=row['setup_token'],
                      password=password, label='Test phone', export_password='lab-98-export-0001')
        assert trust() == expected
        assert snapshot() == before
        call(h, 'device_revoke', device_id=device['id'], **ref)
        assert trust() == [0,0,0]
        assert snapshot() == before


def test_restore_never_reexposes_password_for_opted_in_link(personal, monkeypatch):
    h, _, token = personal
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    meta = h.load_meta()
    row = meta['users']['sam']
    row['web_login_codes'] = []
    h.save_meta(meta)
    assert h.customer_setup(token)['password'] == 'fixture'
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    assert h.device_backup_metadata(before[0]) == before[0]
    call(h, 'device_allow', username='sam', expected_profile=row['profile_token'])
    assert h.customer_setup(token)['password'] is None
    h.CONFIG.write_text('auth = "plain[passwd=/etc/ocserv/ocpasswd]"\n'
                        'connect-script = /usr/local/sbin/ocserv-panel-traffic\n'
                        'disconnect-script = /usr/local/sbin/ocserv-panel-traffic\n')
    plain = h.CONFIG.read_bytes()
    managed = h.device_gateway_module()['prepare_config'](
        plain.decode(), h.CONFIG.parent / 'userrtm-devices', enabled=True)
    h.CONFIG.write_text(managed)
    with pytest.raises(RuntimeError, match='Disable device login'):
        h.configure_web_login(True)
    files, _ = h.backup_sources()
    assert h.CONFIG.read_text() == managed and files[h.BACKUP_CONFIG][0] == plain
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == before
    assert files[h.BACKUP_PASSWORDS][0] == before[1]
    result = h.backup_json(files[h.BACKUP_META][0])
    assert result['users']['alice'] == meta['users']['alice']
    assert result['users']['sam'] == {k:v for k,v in row.items()
                                      if k not in {'setup_password', 'setup_password_revision', 'web_login_codes'}}
    assert not any('/device-login/' in path or '/userrtm-devices/' in path for path in files)
    # Model a fresh host with no approval marker or old issuer database.
    (h.META.parent / 'device-login').rename(h.META.parent / 'old-runtime')
    h.META.write_bytes(files[h.BACKUP_META][0])
    h.CONFIG.write_bytes(plain)
    assert h.customer_setup(token)['password'] is None
    assert not h.customer_setup(token).get('device_enrollment')


def test_legacy_dotted_login_keeps_private_profile_without_enrollment(personal, monkeypatch):
    h, _, token = personal
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    meta = h.load_meta()
    row = meta['users'].pop('sam')
    meta['users']['sam.lab'] = row
    h.PASSWD.write_text(h.PASSWD.read_text().replace('sam:', 'sam.lab:'))
    h.save_meta(meta)
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    for created in (False, True):
        if created:
            (h.META.parent / 'device-login').mkdir(mode=0o700, exist_ok=True)
        for details in (h.customer_profile(row['profile_token']), h.customer_setup(token)):
            assert details['username'] == 'sam.lab'
            assert not details.get('device_login')
            assert not details.get('device_enrollment')
        with pytest.raises(ValueError):
            h.device_window('sam.lab', row, h.users_list()['sam.lab'], set_until=123)
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == before


# Personal subscription enrollment for existing and future customers.
URL = '/api/customer-link-policy'
PIN = 'a' * 64


@pytest.mark.parametrize('action', ['status', 'enable', 'disable'])
def test_link_policy_only_https_admin_with_exact_payload(web, action):
    body = dict(action=action)
    if action != 'status':
        body['revision'] = PIN
    assert login(web, name=None).post(URL, base_url=BASE, json=body,headers=HEADERS).status_code == 401
    client = login(web)
    def post(data, suffix=''):
        return client.post(URL + suffix, base_url=BASE, headers=HEADERS, json=data)
    assert client.post(URL, base_url=BASE, json=body).status_code == 400
    assert client.post(URL, base_url=BASE.replace('https:', 'http:'), json=body, headers=HEADERS).status_code in (401,403)
    assert post(body, '?action=disable').status_code == 400
    assert post(dict(body, restart=True)).status_code == 400
    assert post(dict(body, action='device_now')).status_code == 400
    for invalid in [True, [], 0, 'g'*64, 'b'*63, 'b'*65]:
        assert post(dict(body, revision=invalid)).status_code == 400
    web.helper.assert_not_called()
    web.helper.return_value = dict(enabled=action == 'enable', revision='c'*64)
    assert post(body).status_code == 200
    body.pop('action')
    web.helper.assert_called_once_with(dict(op='customer_link_' + action, **body))


def test_single_policy_record_and_stale_tabs(hub, monkeypatch):
    h = hub
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    def no_service(*a, **k):
        raise AssertionError('No VPN service changes allowed.')
    h.run = h.refresh_local_devices = h.service_local_activation = no_service
    folder = h.META.parent / 'device-login'
    def files():
        return {p:p.read_bytes() for p in (h.META, h.PASSWD, h.CONFIG, h.HUB_CONFIG)}
    initial = files()
    before = call(h, 'customer_link_status')
    assert before['enabled'] is False
    assert not (folder / 'customer-links-v1').exists()
    for change in (dict(),dict(revision='a'*64),dict(revision=before['revision'],restart=True)):
        with pytest.raises(ValueError):
            call(h, 'customer_link_enable', **change)
    enabled = call(h, 'customer_link_enable', revision=before['revision'])
    assert enabled['enabled'] and enabled == call(h, 'customer_link_status')
    assert h.customer_link_enabled() is True
    assert files() == initial
    saved = folder / 'customer-links-v1'
    assert saved.stat().st_mode & 0o777 == 0o600
    for op in ('customer_link_disable','customer_link_enable'):
        with pytest.raises(ValueError):
            call(h, op, revision=before['revision'])
    after = call(h, 'customer_link_disable', revision=enabled['revision'])
    assert not after['enabled'] and after != before and not h.customer_link_enabled()
    assert files() == initial
    with pytest.raises(ValueError):
        call(h, 'customer_link_enable', revision=before['revision'])
    saved.write_bytes(b'1:' + b'x'*32)
    with pytest.raises(ValueError):
        h.customer_link_enabled()
    saved.write_bytes(b'1:' + b'f'*32)
    saved.chmod(0o644)
    with pytest.raises(ValueError):
        h.customer_link_enabled()
    saved.chmod(0o600)
    saved.rename(folder / 'other')
    saved.symlink_to(folder / 'other')
    with pytest.raises(ValueError):
        h.customer_link_enabled()
    assert files() == initial


def test_subscription_control_does_not_save_other_settings(panel):
    page, _ = panel
    calls = []
    def answer(route):
        body = route.request.post_data_json
        calls.append(body)
        enabled = body['action'] == 'enable'
        route.fulfill(json=dict(enabled=enabled, revision='b'*64 if enabled else PIN))
    page.route('**'+URL, answer)
    settings_page(page)
    page.click('#settings-sub > summary')
    page.fill('#primary-host','unchanged-draft.example.test')
    read = page.locator('#customer-link-read')
    edit = page.locator('#customer-link-edit')
    assert not edit.is_visible()
    read.click()
    pw.expect(edit).to_be_visible()
    edit.click()
    pw.expect(page.locator('#action-dialog')).to_be_visible()
    assert PIN not in page.locator('#action-dialog').inner_text()
    page.click('#cancel-action')
    pw.expect(edit).to_be_enabled()
    assert calls == [{'action':'status'}]
    edit.click()
    page.click('#submit-action')
    pw.expect(edit).to_have_attribute('data-i18n','linkDisable107')
    assert calls[-1] == dict(action='enable',revision=PIN)
    assert page.input_value('#primary-host')=='unchanged-draft.example.test'
    assert page.locator('#settings-sub').evaluate('el => el.scrollWidth <= el.clientWidth + 1')
    edit.click()
    page.click('#submit-action')
    pw.expect(edit).to_have_attribute('data-i18n','linkEnable107')
    assert calls[-1] == dict(action='disable',revision='b'*64)
    assert len(calls)==3
