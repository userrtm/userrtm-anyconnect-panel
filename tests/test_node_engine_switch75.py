"""Simulate standalone service transitions without root or host service access."""
import fcntl
import hashlib
import os
import json
from pathlib import Path
import runpy
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = 'mobile-adaptive'
BASE = dict(build='system', version='1.2.4', digest='a' * 64)
NEW = dict(build=BUILD, version='1.6.1', digest='b' * 64)


@pytest.fixture
def lab(tmp_path):
    m = runpy.run_path(str(ROOT / 'scripts/node-engine.py'))['activate'].__globals__
    runtime = tmp_path / 'runtime'
    runtime.mkdir()
    m.update(NODE=tmp_path / 'node.json', CONFIG=tmp_path / 'ocserv.conf', VERSION=tmp_path / 'VERSION',
             EXCLUDE=(tmp_path / 'panel',), AGENT=tmp_path / 'agent', HELPER=tmp_path / 'helper',
             TRAFFIC=tmp_path / 'traffic', SYSTEM=tmp_path / 'ocserv', DROP=tmp_path / 'unit' / 'node.conf',
             BASE=tmp_path / 'builds', BACKUPS=tmp_path / 'backups', RUNTIME=runtime,
             os=SimpleNamespace(geteuid=lambda: 0, path=os.path, fchmod=os.fchmod,
                                fsync=os.fsync, replace=os.replace),
             trusted=Mock(), verify=Mock(return_value=NEW))
    m['AGENT'].write_text('engine-admission.lock')
    m['VERSION'].write_text('1.8.103')
    m['HELPER'].touch()
    m['TRAFFIC'].touch()
    m['SYSTEM'].touch()
    m['CONFIG'].write_text('auth = "plain[passwd=/run/ocserv-node/ocpasswd]"\ntcp-port = 443\nudp-port = 443\n')
    m['NODE'].write_text(json.dumps({'admission': True, 'port': 443, 'host': 'node.example.test'}))
    ctx = SimpleNamespace(m=m, activate=m['activate'], inventory='[]', engine=BASE, state='active',
                          health=True, restarts=0, events=[], after=lambda *args: None,
                          gate=runtime / 'engine-admission.lock')
    ctx.agent = {'has_admission_hooks': lambda: True, 'engine_platform': lambda: 'ubuntu24',
                 'CUSTOM_ENGINE_TARGETS': ('ubuntu22', 'ubuntu24'),
                 'local_health': lambda data: {'vpn_ready': ctx.health}}
    policies = runpy.run_path(str(ROOT / 'helper/ocserv-panel-helper'))
    ctx.helper = {'running_ocserv_engine': lambda: ctx.engine, 'eligible_engine': policies['eligible_engine'],
                  '_engine_service': lambda: (str(ctx.restarts + 100), 'invocation')}
    m['runpy'] = SimpleNamespace(run_path=lambda p: ctx.agent if p == str(m['AGENT']) else ctx.helper)

    def fake(*args, **kwargs):
        ctx.events.append(args)
        ctx.after(*args)
        if args[0] == 'occtl':
            return ctx.inventory
        if args[0] == 'ss':
            return f'pid={ctx.restarts+100},'
        if args[:2] == ('systemctl', 'show'):
            return {'ActiveState': 'inactive' if args[-1] == 'ocserv.socket' else ctx.state,
                    'MainPID': '0' if ctx.state == 'failed' else str(ctx.restarts + 100),
                    'RootDirectory': '', 'ExecStart': f"path={m['SYSTEM']} --foreground"}[args[3]]
        if args[0] == 'systemctl' and args[1] in ('restart', 'start'):
            with ctx.gate.open('a') as lock:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            ctx.restarts += 1
            ctx.engine = NEW if m['DROP'].exists() else BASE
        return ''

    m['run'] = fake
    return ctx


def test_reversible_systemd_selection_retains_config_and_private_backup(lab):
    m = lab.m
    config = m['CONFIG'].read_bytes()
    assert lab.activate(BUILD) == 'installed'
    assert lab.restarts == 1 and m['DROP'].read_bytes() == m['override'](BUILD)
    assert m['CONFIG'].read_bytes() == config
    backup, = m['BACKUPS'].iterdir()
    assert (backup / 'ocserv.conf').read_bytes() == config
    assert (backup / 'ocserv.conf').stat().st_mode & 0o777 == 0o600
    assert (backup / 'status').read_text() == 'installed'
    assert lab.activate(BUILD) == 'unchanged' and lab.restarts == 1
    assert all(c[1] not in ('disconnect', 'stop', 'kill') for c in lab.events)
    with lab.gate.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)


@pytest.mark.parametrize('bad', [
    'staged', 'next_host', 'reenroll', 'admission', 'version', 'gate', 'helper', 'hooks', 'panel', 'platform', 'ubuntu26',
    'legacy', 'unmanaged', 'vhost', 'config', 'unknown', 'override', 'backup', 'health', 'unsupported', 'newer',
])
def test_refuse_before_service_reload(lab, bad):
    m = lab.m
    if bad in ('staged', 'next_host', 'reenroll', 'admission'):
        node = json.loads(m['NODE'].read_bytes())
        node[bad] = bad != 'admission'
        m['NODE'].write_text(json.dumps(node))
    elif bad == 'version':
        m['VERSION'].write_text('1.8.74')
    elif bad == 'gate':
        m['AGENT'].write_text('missing lock support')
    elif bad == 'helper':
        m['HELPER'].unlink()
    elif bad == 'hooks':
        lab.agent['has_admission_hooks'] = lambda: False
    elif bad in ('platform', 'ubuntu26'):
        lab.agent['engine_platform'] = lambda: 'unsupported' if bad == 'platform' else 'ubuntu26'
    elif bad == 'panel':
        m['EXCLUDE'][0].touch()
    elif bad == 'newer':
        lab.engine = {**BASE, 'version': '2.0.0'}
    elif bad == 'legacy':
        lab.engine = {**BASE, 'build': 'local'}
    elif bad == 'unmanaged':
        m['CONFIG'].write_text('auth = "pam"')
    elif bad == 'vhost':
        m['CONFIG'].write_text(m['CONFIG'].read_text() + '[vhost:extra.example.test]\n')
    elif bad == 'config':
        def invalid(*args):
            if '-t' in args:
                raise subprocess.CalledProcessError(1, args)
        lab.after = invalid
    elif bad == 'unknown':
        lab.engine = None
    elif bad == 'override':
        m['DROP'].parent.mkdir()
        m['DROP'].write_text('custom')
    elif bad == 'backup':
        m['backup'] = Mock(side_effect=OSError())
    elif bad == 'health':
        lab.health = False
    assert lab.activate('../unsafe' if bad == 'unsupported' else BUILD) == 'failed'
    assert not lab.restarts and ('systemctl', 'daemon-reload') not in lab.events


@pytest.mark.parametrize('rows', ['{}', '', 'null', '[null]', '[{"State":"connected"}]', '[{}]', 'invalid', 'timeout'])
def test_busy_or_unreliable_inventory_never_switches(lab, rows):
    lab.inventory = rows
    if rows == 'timeout':
        def timeout(*args):
            if args[0] == 'occtl':
                raise subprocess.TimeoutExpired(args, 2)
        lab.after = timeout
    assert lab.activate(BUILD) == 'busy'
    assert not lab.restarts and not lab.m['DROP'].exists()


@pytest.mark.parametrize('which', ['gate', 'sync', 'cert'])
def test_concurrent_login_cert_or_sync_leaves_service_alone(lab, which):
    path = {'gate': lab.gate, 'sync': lab.m['RUNTIME'] / 'sync.lock', 'cert': lab.m['NODE'].with_suffix('.lock')}[which]
    with path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        assert lab.activate(BUILD) == 'busy'
    assert not lab.restarts and not lab.m['DROP'].exists()


def test_session_just_before_restart_cancels_without_interrupting_it(lab):
    def late(*args):
        if args == ('systemctl', 'daemon-reload'):
            lab.inventory = '[{"State":"connected"}]'
    lab.after = late
    assert lab.activate(BUILD) == 'busy'
    assert not lab.restarts and not lab.m['DROP'].exists()


def test_verify_before_and_after_staging(lab):
    lab.m['verify'].side_effect = [NEW, {**NEW, 'digest': 'f' * 64}]
    assert lab.activate(BUILD) == 'failed'
    assert not lab.restarts and not lab.m['DROP'].exists()


@pytest.mark.parametrize('fault', ['tls', 'failed-start', 'recovery'])
def test_failed_candidate_restores_only_previous_service(lab, fault):
    if fault == 'failed-start':
        def fail(*args):
            if args[:2] == ('systemctl', 'restart'):
                lab.state = 'failed'
                raise subprocess.CalledProcessError(1, args)
            if args[:2] == ('systemctl', 'start'):
                lab.state = 'active'
        lab.after = fail
    else:
        lab.agent['local_health'] = lambda n: {'vpn_ready': not lab.restarts or (lab.restarts == 2 and fault == 'tls')}
    if fault == 'recovery':
        with pytest.raises(lab.m['RestoreError']):
            lab.activate(BUILD)
    else:
        assert lab.activate(BUILD) == 'rolled_back'
    assert not lab.m['DROP'].exists() and lab.engine == BASE
    assert lab.restarts == (1 if fault == 'failed-start' else 2)


def test_manifest_covers_worker_and_cli_before_invocation(tmp_path):
    from test_engine_identity75 import host
    s = host(tmp_path, BUILD)
    m = runpy.run_path(str(ROOT / 'scripts/node-engine.py'))['verify'].__globals__
    root = s.binary.parent.parent
    m['BASE'] = root.parent
    for name in ('bin/occtl', 'bin/ocpasswd', 'libexec/ocserv-fw'):
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'\x7fELFtest')
        path.chmod(0o755)
    paths = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')
    (root / 'SHA256SUMS').write_text(''.join(hashlib.sha256((root / p).read_bytes()).hexdigest() + '  ' + p + '\n' for p in paths))
    with pytest.raises(ValueError):
        m['verify'](vars(s.h), BUILD)  # pre-v77 adaptive binary
    with (root / 'sbin/ocserv-worker').open('ab') as stream:
        stream.write(b'iOS adaptive video checks v77')
    (root / 'SHA256SUMS').write_text(''.join(hashlib.sha256((root / p).read_bytes()).hexdigest() + '  ' + p + '\n' for p in paths))
    assert m['verify'](vars(s.h), BUILD) == s.h.running_ocserv_engine()
    (root / 'bin/occtl').write_bytes(b'\x7fELFmodified')
    with pytest.raises(ValueError):
        m['verify'](vars(s.h), BUILD)


@pytest.mark.parametrize('fault', ['limit', 'other', 'pid', 'config', 'again'])
def test_recovery_start_limit_only_retries_stopped_known_service_once(lab, fault):
    original = lab.m['run']
    lab.agent['local_health'] = lambda n: {'vpn_ready': lab.restarts != 1}
    def start_limit(*args, **kwargs):
        if args[:2] == ('systemctl', 'restart') and lab.restarts == 1:
            lab.state = 'failed'
            if fault == 'config':
                lab.m['CONFIG'].write_text('external change')
            raise subprocess.CalledProcessError(1,args)
        if args[:3] == ('systemctl', 'show', '-p'):
            if args[3] == 'Result':
                return 'exit-code' if fault == 'other' else 'start-limit-hit'
            if args[3] == 'MainPID' and fault == 'pid':
                return '9988'
        if args[:2] == ('systemctl','start'):
            if fault == 'again':
                lab.events.append(args)
                raise subprocess.CalledProcessError(1,args)
            assert not lab.m['DROP'].exists()
            lab.state = 'active'
        return original(*args, **kwargs)
    lab.m['run'] = start_limit
    if fault == 'limit':
        assert lab.activate(BUILD) == 'rolled_back'
        assert lab.engine == BASE
        assert len(list(lab.m['BACKUPS'].glob('*/limit-recovery'))) == 1
    else:
        with pytest.raises(lab.m['RestoreError']):
            lab.activate(BUILD)
    expected = int(fault in ('limit','again'))
    for op in ('reset-failed','start'):
        assert lab.events.count(('systemctl', op, 'ocserv.service')) == expected
