"""Public trust rotation, admission and idle rollout on synthetic nodes only."""
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import ssl
import subprocess
import time
from types import SimpleNamespace

import pytest

from test_session_admission import fleet, gated, installed

ROOT = Path(__file__).resolve().parents[1]
HOOK = '/usr/local/sbin/ocserv-panel-traffic'
AUTH = 'auth = "plain[passwd=/run/ocserv-node/ocpasswd]"\n'
PANEL = 'auth = "plain[passwd=/etc/ocserv/ocpasswd]"\n'
CONFIG = AUTH + f'connect-script = {HOOK}\ndisconnect-script = {HOOK}\nmtu = 1320\n'
EMPTY = {'ca': '', 'count': 0}


def load(name):
    spec = importlib.util.spec_from_file_location('lab_' + name, ROOT / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


g = load('device-gateway')


@pytest.fixture(scope='module')
def issued(tmp_path_factory):
    store = load('device-identity').DeviceStore(tmp_path_factory.mktemp('lab98') / 'store')
    entries = []
    for username, generation in (('alice', 'a' * 64), ('bob', 'b' * 64)):
        credential = store.issue(username, generation, 'Lab', 'trial-device-code-1234', 2)
        entries.append((store.access_bundle({username: generation}), 'ac98-' + credential['id']))
    return entries


@pytest.fixture
def lab(tmp_path):
    path = tmp_path / 'ocserv.conf'
    path.write_text(CONFIG)
    directory = tmp_path / 'userrtm-devices'
    calls = []

    def command(*args, **kwargs):
        calls.append(args)
        if args[:2] == ('ocserv', '-t'):
            candidate = Path(args[-1]).read_text()
            assert AUTH in candidate and f'connect-script = {HOOK}' in candidate
            for line in candidate.splitlines():
                if line.startswith('ca-cert = '):
                    trust = Path(line.split(' = ')[1])
                    assert trust.is_relative_to(directory)
                    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_verify_locations(cafile=str(trust))
        return SimpleNamespace(returncode=0, stdout='[]')

    options = dict(config_path=path, directory=directory, command=command, admission=True,
                   gate=tmp_path / 'gate', allow_restart=True)
    return SimpleNamespace(config=path, directory=directory, ca=directory / g.CA_FILE,
                           command=command, calls=calls, options=options,
                           apply=lambda bundle, **kw: g.apply_gateway(bundle, **{**options, **kw}))


def test_ca_revocation_and_legacy_rollback_without_automatic_restart(issued, lab):
    (one, a), (two, b) = issued
    assert g.validated_groups(one) == {a}
    assert g.validated_groups({'ca': one['ca'] + two['ca'], 'count': 2}) == {a, b}
    assert lab.apply(None, allow_restart=False) == 'disabled'
    assert lab.apply(one, allow_restart=False) == 'pending'
    assert not lab.directory.exists() and not lab.calls
    assert lab.apply(one) == 'ready'
    first = lab.config.read_bytes()
    assert lab.ca.read_text() == one['ca']
    assert lab.ca.stat().st_mode & 0o777 == 0o600
    assert lab.directory.stat().st_mode & 0o777 == 0o700
    assert lab.calls.count(('systemctl', 'restart', 'ocserv.service')) == 1
    lab.calls.clear()
    assert lab.apply(one, allow_restart=False) == 'ready'
    assert not lab.calls
    assert lab.apply(two, allow_restart=False) == 'ready'
    assert lab.ca.read_text() == two['ca']
    assert lab.apply(None, allow_restart=False) == 'disabled'
    assert lab.ca.read_text() not in (one['ca'], two['ca'], '')
    assert lab.config.read_bytes() == first
    assert sum('--signal=HUP' in args for args in lab.calls) == 2
    assert not any('restart' in args for args in lab.calls)
    assert lab.apply(None) == 'disabled'
    assert lab.config.read_text() == CONFIG and not lab.ca.exists()


@pytest.mark.parametrize('bad', [
    {'ca': '', 'count': True}, {'ca': '', 'count': 1}, {'ca': 'not a certificate', 'count': 0},
    {'ca': '-----BEGIN PRIVATE KEY-----\n', 'count': 1}, {'ca': '', 'count': 641},
    {'ca': '-----BEGIN CERTIFICATE-----\nA\n-----END CERTIFICATE-----\n', 'count': 1},
    {'ca': '', 'count': 0, 'path': '/custom'}, {'ca': ['x'], 'count': 2}, 1, [], {},
])
def test_invalid_trust_never_touches_configuration(lab, bad):
    with pytest.raises(ValueError):
        lab.apply(bad)
    assert not lab.calls and not lab.directory.exists() and lab.config.read_text() == CONFIG


def test_repeated_and_modified_anchors_rejected(issued, lab):
    pem = issued[0][0]['ca']
    for value, count in [(pem * 2, 2), (pem + '\n', 1), ('\n' + pem, 1),
                         (pem[:-32] + ('B' if pem[-32] == 'A' else 'A') + pem[-31:], 1)]:
        with pytest.raises(ValueError):
            lab.apply({'ca': value, 'count': count})
    assert not lab.directory.exists()


@pytest.mark.parametrize('variation', [
    'enable-auth = "certificate"\n', 'cert-group-oid = 2.5.4.11\n', 'auth = "pam"\n',
    'ca-cert = /foreign\n', 'crl = /custom\n', 'select-group = admin\n', 'include = file\n',
    'connect-script = /opt/custom\n', '[vhost:custom.invalid]\n' + AUTH,
    'config-per-group = /custom\n',
])
def test_refuse_custom_auth_and_unmanaged_vhosts(variation, lab):
    initial = CONFIG + variation
    lab.config.write_text(initial)
    with pytest.raises(ValueError):
        lab.apply(EMPTY)
    assert lab.config.read_text() == initial and not lab.calls


def test_hub_ingress_and_future_profile_rebuild_keep_the_managed_policy(lab):
    hub = load('tunnel-hub')
    original = hub.vhost_config(CONFIG.replace(AUTH, PANEL), {'a.example', 'b.example'})
    candidate = g.prepare_config(original, lab.directory, enabled=True)
    assert candidate.count('enable-auth = "certificate"') == 3
    assert candidate.count(PANEL) == 3
    assert g.prepare_config(candidate, lab.directory, enabled=False) == original
    refreshed = hub.vhost_config(candidate, {'a.example', 'b.example', 'c.example'})
    assert refreshed.count('cert-group-oid = 2.5.4.11') == 4
    assert g.prepare_config(refreshed, lab.directory, enabled=True) == refreshed
    restored = g.prepare_config(refreshed, lab.directory, enabled=False)
    assert restored.count(PANEL) == 4 and str(lab.directory) not in restored


def test_nonzero_sessions_or_failed_admission_never_restart(issued, lab):
    bundle = issued[0][0]
    with pytest.raises(ValueError):
        lab.apply(bundle, admission=False)
    with lab.options['gate'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        with pytest.raises(BlockingIOError):
            lab.apply(bundle)
    for result in ('{}', 'null', 'false', 'not json', '[{"State":"connected"}]'):
        def command(*args, **kw):
            assert args[0] == 'occtl'
            return SimpleNamespace(returncode=0, stdout=result)
        with pytest.raises((ValueError, RuntimeError)):
            lab.apply(bundle, command=command)
    assert not lab.calls and not lab.ca.exists() and lab.config.read_text() == CONFIG


@pytest.mark.parametrize('failure', ['first-test', 'second-test', 'restart', 'health', 'reload'])
def test_rollback_of_failed_transitions(issued, lab, failure):
    (first, _), (second, _) = issued
    if failure == 'reload':
        lab.apply(first)
    old = lab.config.read_bytes()
    failed = []

    def command(*args, **kw):
        if not failed and ((failure == 'first-test' and args[0] == 'ocserv')
                           or (failure == 'second-test' and args[-1] == str(lab.config))
                           or (failure == 'restart' and 'restart' in args)
                           or (failure == 'reload' and '--signal=HUP' in args)):
            failed.append(True)
            raise subprocess.CalledProcessError(1, args)
        return lab.command(*args, **kw)

    def health():
        if failure == 'health' and not failed:
            failed.append(True)
            return False
        return True

    with pytest.raises((RuntimeError, subprocess.CalledProcessError)):
        lab.apply(second, command=command, health=health, allow_restart=failure != 'reload')
    assert failed and lab.config.read_bytes() == old
    if failure == 'reload':
        assert lab.ca.read_text() == first['ca']
    else:
        assert not lab.ca.exists()


def test_refuse_symlink_trust_store(issued, lab, tmp_path):
    dummy = tmp_path / 'other'
    dummy.mkdir(mode=0o700)
    lab.directory.symlink_to(dummy)
    with pytest.raises(ValueError):
        lab.apply(issued[0][0])
    assert not list(dummy.iterdir()) and not lab.calls


@pytest.fixture
def node(issued, lab, tmp_path):
    agent = load('node-agent')
    agent.RUNTIME = tmp_path / 'run'
    agent.CONFIG = tmp_path / 'node.json'
    agent.OCSERV = lab.config
    agent.PASSWD = agent.RUNTIME / 'ocpasswd'
    agent.LIMITS = agent.RUNTIME / 'limits'
    agent.SNAPSHOT = agent.RUNTIME / 'snapshot.json'
    agent.REVOCATIONS = agent.RUNTIME / 'revocations.json'
    agent.prepare_runtime()
    agent.write_json(agent.CONFIG, {'admission': True, 'host': 'example.invalid', 'port': 443})
    agent.repair_transport = lambda **kw: None
    agent.local_health = lambda config: {'vpn_ready': True}
    agent.collect_node_report = agent.collect_connectivity = agent.report_update = agent.engine_state = lambda: {}
    agent.command = lab.command
    agent.TRAFFIC = str(ROOT / 'helper' / 'panel-traffic')
    agent.has_admission_hooks = lambda: True
    agent.video_report = lambda *a: None
    accounts = {'alice': ['alice:*:$6$longHashValue', 0, 1]}
    reply = {'admission': True, 'host': 'example.invalid', 'port': 443, 'accounts': accounts,
             'device_trust': issued[0][0], 'revision': hashlib.sha256(json.dumps(accounts).encode()).hexdigest()}
    requests = []
    answer = {'allowed': True, 'device_allowed': True}

    def fetch(config, report, *, action='sync'):
        requests.append(report)
        return answer if action == 'admission' else reply

    agent.fetch = fetch
    return SimpleNamespace(a=agent, reply=reply, answer=answer, requests=requests,
                           connect=lambda **kw: agent.request_admission(dict(
                               event='connect', username='alice', worker='7', grant='a' * 32, **kw)))


def test_opt_in_and_downgrade_preserve_passwords_and_limits(issued, lab, node, monkeypatch):
    agent, group = node.a, issued[0][1]
    agent.synchronize()
    assert node.requests[-1]['checks']['device_gateway'] == 'off'
    original = (agent.PASSWD.read_bytes(), (agent.LIMITS / 'alice').read_bytes())
    assert not lab.ca.exists() and node.connect() and not node.connect(device_group=group)
    agent.synchronize(enable_devices=True)
    assert node.requests[-1]['checks']['device_gateway'] == 'pending'
    assert node.connect(device_group=group)
    assert node.requests[-1]['device_group'] == group and node.requests[-1]['proof']
    with monkeypatch.context() as context:
        context.setenv('GROUPNAME', group)
        assert node.connect() and node.requests[-1]['device_group'] == group
        assert not node.connect(device_group=issued[1][1])
    node.answer.pop('device_allowed')
    assert node.connect() and not node.connect(device_group=group)
    node.answer['device_allowed'] = True
    node.reply['accounts'] = None
    node.reply.pop('device_trust')
    agent.synchronize()
    assert node.requests[-1]['checks']['device_gateway'] == 'ready'
    assert node.connect() and not node.connect(device_group=group)
    assert lab.ca.read_text() != issued[0][0]['ca']
    assert original == (agent.PASSWD.read_bytes(), (agent.LIMITS / 'alice').read_bytes())
    agent.disable_device_login()
    assert not lab.ca.exists() and lab.config.read_text() == CONFIG


def test_unchanged_accounts_never_skip_device_refresh(issued, node, lab):
    agent, group = node.a, issued[0][1]
    agent.synchronize(enable_devices=True)
    assert node.connect(device_group=group)
    node.reply['accounts'] = None
    node.reply['device_trust'] = EMPTY
    agent.synchronize()
    assert not node.connect(device_group=group) and node.connect()
    node.reply['device_trust'] = issued[0][0]
    agent.synchronize()
    assert node.connect(device_group=group)
    node.reply['device_trust'] = {'bad': True}
    agent.synchronize()
    assert not node.connect(device_group=group) and node.connect()
    assert lab.calls.count(('systemctl', 'restart', 'ocserv.service')) == 1


def test_valid_device_does_not_override_admission_lease_or_revocation(issued, node):
    agent, group = node.a, issued[0][1]
    agent.synchronize(enable_devices=True)
    assert node.connect(device_group=group) and not node.connect(device_group='ac98-incomplete')
    node.answer['allowed'] = False
    assert not node.connect(device_group=group)
    node.answer['allowed'] = True
    agent.write_json(agent.REVOCATIONS, ['alice'])
    assert not node.connect(device_group=group)
    agent.REVOCATIONS.unlink()
    node.reply['accounts']['alice'][1] = int(time.time()) - 1
    node.reply['revision'] = hashlib.sha256(json.dumps(node.reply['accounts']).encode()).hexdigest()
    agent.synchronize()
    assert not node.connect(device_group=group)
    assert not agent.PASSWD.read_bytes()


def test_no_window_of_denied_devices_on_normal_refresh(node, issued):
    agent, group = node.a, issued[0][1]
    agent.synchronize(enable_devices=True)
    writes = []
    write = agent.write_json

    def track(path, value):
        if path == agent.SNAPSHOT:
            writes.append(value.get('device_groups'))
        return write(path, value)

    agent.write_json = track
    node.reply['accounts'] = None
    agent.synchronize()
    assert writes == [[group]]


def test_old_hook_cannot_opt_in(node, lab, tmp_path):
    old = tmp_path / 'old-hook'
    old.write_text('# Old release\n')
    node.a.TRAFFIC = str(old)
    with pytest.raises(RuntimeError, match='Device login activation failed'):
        node.a.synchronize(enable_devices=True)
    assert not lab.ca.exists() and node.connect()


def test_legacy_embedded_helper_matches_local_module(issued):
    import runpy
    module = runpy.run_path(str(ROOT / 'helper' / 'ocserv-panel-helper'))['device_gateway_module']()
    bundle, group = issued[0]
    assert module['validated_groups'](bundle) == {group}
    folder = Path('/etc/ocserv/userrtm-devices')
    assert module['prepare_config'](CONFIG, folder, enabled=True) == g.prepare_config(CONFIG, folder, enabled=True)


def test_real_admission_route_across_two_nodes_and_recreation(gated):
    """Real helper, Flask API, synchronization and hooks. Only service commands are simulated."""
    h, _, nodes, _ = gated
    a, b = nodes
    meta = h.load_meta()
    row = meta['users']['alice']
    row.update(profile_token='A' * 43, nodes=[a.id])
    h.save_meta(meta)
    generation = h.device_generation(row, h.users_list()['alice'])
    device = h.device_store().issue('alice', generation, 'Lab', 'trial-device-code-1234', 1)
    group = 'ac98-' + device['id']

    def enter(node, worker, **extra):
        return node.traffic.admit_session({'USERNAME': 'alice', 'ID': str(worker), 'REASON': 'connect',
                                          'GROUPNAME': group, **extra})

    for current in nodes:
        agent = current.agent
        agent.OCSERV.write_text(CONFIG)
        agent.repair_transport = lambda **kw: None
        agent.synchronize(enable_devices=True)
        agent.synchronize()
    assert h.load_meta()['users']['alice'] == row
    assert not enter(b, 401) and not enter(a, 402, USERNAME='bob')
    assert enter(a, 403)
    assert not enter(a, 404)  # Account-wide session limit still applies.
    assert enter(a, 403, REASON='disconnect')
    row['nodes'] = [b.id]
    h.save_meta(meta)
    assert not enter(a, 405)  # Stale local trust is insufficient.
    b.agent.synchronize()
    assert enter(b, 406)
    assert enter(b, 406, REASON='disconnect')
    row['profile_token'] = 'B' * 43
    h.save_meta(meta)
    assert not enter(b, 407)  # Same username, password and profile addresses.
    assert enter(b, 408, GROUPNAME='')  # Ordinary password path remains open.
    assert enter(b, 408, REASON='disconnect')
    assert h.load_meta()['users']['alice'] == row


_STOCK_CA = 'ca-cert = /etc/ssl/certs/ssl-cert-snakeoil.pem\n'
_STOCK_UID = 'cert-user-oid = 0.9.2342.19200300.100.1.1\n'
_STOCK_HUB = CONFIG.replace(AUTH, PANEL) + _STOCK_CA + _STOCK_UID
_STOCK_DOMAINS = {f'hub{i}.example' for i in range(7)}


def test_stock_hub_preserves_passwords_tls_and_rebuilt_vhosts(lab):
    import runpy
    hub = load('tunnel-hub')
    original = hub.vhost_config(_STOCK_HUB, _STOCK_DOMAINS)

    def prepare(text, enabled):
        return g.prepare_config(text, lab.directory, enabled=enabled)

    assert prepare(original, False) == original
    active = prepare(original, True)
    embedded = runpy.run_path(str(ROOT / 'helper' / 'ocserv-panel-helper'))['device_gateway_module']()
    assert embedded['prepare_config'](original, lab.directory, enabled=True) == active
    rebuilt = hub.vhost_config(active, _STOCK_DOMAINS | {'new.example'})
    for text, count in ((active, 8), (rebuilt, 9)):
        assert prepare(text, True) == text
        for line in ('enable-auth = "certificate"', f'ca-cert = {lab.ca}',
                     'cert-user-oid = 2.5.4.3', 'cert-group-oid = 2.5.4.11'):
            assert text.splitlines().count(line) == count
        disabled = prepare(text, False)
        assert str(lab.directory) not in disabled and 'enable-auth =' not in disabled
        assert text.count(PANEL) == disabled.count(PANEL) == count
        assert prepare(disabled, False) == disabled
        assert prepare(disabled, True) == text

    def tls(text):
        return [s for s in text.splitlines() if s.startswith(('server-cert = ', 'server-key = '))]

    assert tls(active) == tls(original)
    assert tls(prepare(rebuilt, False)) == tls(hub.vhost_config(_STOCK_HUB, _STOCK_DOMAINS | {'new.example'}))


@pytest.mark.parametrize('before,after,count', [
    (_STOCK_CA, 'ca-cert = /opt/custom.pem\n', -1),
    (_STOCK_UID, 'cert-user-oid = 1.2.3.4\n', -1),
    (_STOCK_UID, '', -1), (_STOCK_CA, '', -1),
    (_STOCK_CA + _STOCK_UID, '', 1),
    (_STOCK_HUB, CONFIG.replace(AUTH, PANEL), 1),
    (_STOCK_UID, _STOCK_UID * 2, 1),
    (_STOCK_CA, _STOCK_CA + 'enable-auth = "certificate"\n', -1),
    (PANEL, AUTH, -1), (PANEL, 'auth = "pam"\n', -1),
    ('[vhost:hub3.example]\n' + PANEL, '[vhost:hub3.example]\n' + AUTH, 1),
])
def test_stock_hub_rejects_unmanaged_or_partial_policy(lab, before, after, count):
    original = load('tunnel-hub').vhost_config(_STOCK_HUB, _STOCK_DOMAINS)
    changed = after.join(original.rsplit(before, count))
    assert changed != original
    lab.config.write_text(changed)
    with pytest.raises(ValueError):
        lab.apply(EMPTY)
    assert lab.config.read_text() == changed and not lab.calls and not lab.directory.exists()


def test_stock_hub_failed_restart_restores_exact_original(issued, lab):
    original = load('tunnel-hub').vhost_config(_STOCK_HUB, _STOCK_DOMAINS).encode()
    lab.config.write_bytes(original)
    restarts = []

    def command(*args, **kwargs):
        if args == ('systemctl', 'restart', 'ocserv.service'):
            restarts.append(lab.config.read_bytes())
            if len(restarts) == 1:
                raise subprocess.CalledProcessError(1, args)
        return SimpleNamespace(returncode=0, stdout='[]')

    with pytest.raises(subprocess.CalledProcessError):
        lab.apply(issued[0][0], command=command)
    assert len(restarts) == 2 and restarts[0].count(b'enable-auth = "certificate"') == 8
    assert restarts[1] == lab.config.read_bytes() == original and not lab.ca.exists()
