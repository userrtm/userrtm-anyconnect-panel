"""Opt-in legacy node login migration, entirely synthetic engines and panel data."""
import hashlib
import runpy
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from test_tunnel_policy import call, hub, customer, installed
from test_engine_agent75 import agent
from test_engine_comparison75 import OTHER, report
from test_engine_identity75 import host
from test_node_access74 import enroll

RELAY = dict(build='mobile-relay', version='1.6.1', digest='a' * 64)
TARGET = dict(RELAY, build='mobile-recovery', digest='d' * 64)
USER = b'Please enter your username.'
BOTH = b'Please enter your username and password.'


@pytest.mark.parametrize('monolithic', [False, True])
@pytest.mark.parametrize('prompt,legacy', [(USER, True), (BOTH, False), (USER+BOTH, False), (b'?', False)])
def test_running_worker_not_command_line_or_version_controls_hint(tmp_path, agent, monolithic, prompt, legacy):
    s = host(tmp_path, 'system')
    if monolithic:
        s.worker.unlink()
        s.mounted.unlink()
    with (s.binary if monolithic else s.worker).open('ab') as stream:
        stream.write(prompt)
    if not monolithic:
        with s.binary.open('ab') as stream:
            stream.write(BOTH if legacy else USER)
    agent.connectivity_tools = lambda: dict(node_engine_report=s.h.node_engine_report,
        checked_engine=s.h.checked_engine, ufw_udp_status=lambda *args, **kwargs: None)
    data = agent.report_checks(dict(port=443), dict(checks=dict(keepalive=True)))
    assert data.get('legacy_prompt', False) is legacy
    assert data['engine']['build'] == 'system'
    assert len(s.calls) == 3  # Single service inspection, no extra request.
    s.bad.add(s.binary)
    assert s.h.node_engine_report() == (None, False)


def make_node(h, engine=OTHER, platform='ubuntu24', legacy=True, main=RELAY):
    node = enroll(h, 'test')
    h.running_ocserv_engine = Mock(return_value=main)
    report(h, node, engine, engine_platform=platform, legacy_prompt=legacy)
    return node


def beat(h, n, engine=OTHER, platform='ubuntu24', legacy=True, sessions=0, status=None):
    account = h.load_nodes()['nodes'][n['id']]
    return call(h, 'sync_node', key=n['key'], revision=account['revision'],
                checks=dict(admission=True, engine=engine, engine_platform=platform, legacy_prompt=legacy),
                telemetry=dict(sessions=sessions), engine_status=status, version=account['version'],
                vpn_ready=True, certificate_expires=int(time.time()) + 5000).get('engine_job')


@pytest.mark.parametrize('platform', ['ubuntu22', 'ubuntu24'])
def test_legacy_form_opt_in_and_verified_install(hub, platform):
    h = hub
    node = make_node(h, platform=platform)
    other = enroll(h, 'other')
    report(h, other, TARGET, engine_platform=platform)
    view = call(h, 'nodes')
    assert view['local_engine']['build'] == 'mobile-relay'
    entry = next(row for row in view['nodes'] if row['id'] == node['id'])
    assert entry['legacy_prompt'] and entry['engine_sync'] == dict(phase='', available=False, profile='login')
    assert not beat(h, node, platform=platform)
    for profile in ({}, {'profile':'video'}, {'profile':'mobile-relay'}, {'profile':'login','wait':True}):
        with pytest.raises(ValueError):
            call(h, 'node_align_engine', id=node['id'], **profile)
    assert call(h, 'node_align_engine', id=node['id'], profile='login')['phase'] == 'queued'
    assert not beat(h, other, engine=TARGET, platform=platform)
    job = beat(h, node, platform=platform)
    assert job['build'] == 'mobile-recovery' and set(job) == {'id', 'build', 'deadline'}
    assert not beat(h, node, platform=platform)
    assert not beat(h, node, engine=TARGET, platform=platform, legacy=False,
                    status={'id':job['id'], 'phase':'installed'})
    entry = next(row for row in call(h, 'nodes')['nodes'] if row['id'] == node['id'])
    assert 'legacy_prompt' not in entry and entry['engine_sync'] == dict(phase='installed', available=False)
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=node['id'], profile='login')


@pytest.mark.parametrize('options', [
    {'engine':TARGET}, {'engine':dict(OTHER,version='1.6.1')}, {'engine':dict(OTHER,version='1.7.0')},
    {'engine':None}, {'main':dict(RELAY,digest=None)}, {'main':None}, {'main':TARGET},
    {'platform':'ubuntu26'}, {'platform':None}, {'legacy':None}, {'legacy':1}, {'legacy':'yes'},
])
def test_hide_and_reject_login_if_unverified_or_already_current(hub, options):
    node = make_node(hub, **options)
    row, = call(hub, 'nodes')['nodes']
    assert row['engine_sync'].get('profile') != 'login'
    if options.get('main') == TARGET:
        assert row['engine_sync']['available']  # Regular alignment preserved.
    with pytest.raises(ValueError):
        call(hub, 'node_align_engine', id=node['id'], profile='login')


@pytest.mark.parametrize('changed', [dict(legacy=False), dict(platform='ubuntu22'), dict(engine=TARGET)])
def test_changed_target_cancels_before_dispatch(hub, changed):
    node = make_node(hub)
    call(hub, 'node_align_engine', id=node['id'], profile='login')
    assert not beat(hub, node, **changed)
    assert call(hub, 'nodes')['nodes'][0]['engine_sync']['phase'] == 'expired'


def test_busy_node_requires_second_confirmation_and_waits_for_empty_sessions(hub):
    n = make_node(hub)
    call(hub, 'node_align_engine', id=n['id'], profile='login')
    job = beat(hub, n)
    assert not beat(hub, n, sessions=1, status={'id':job['id'], 'phase':'busy'})
    assert not beat(hub, n)
    assert call(hub, 'node_align_engine', id=n['id'], profile='login', wait=True)['phase'] == 'waiting'
    for count in (None, False, 1):
        assert not beat(hub, n, sessions=count)
    assert beat(hub, n)['build'] == 'mobile-recovery'


def test_target_must_preserve_openconnect_and_oneconnect_paths(tmp_path):
    s = host(tmp_path, 'mobile-recovery')
    verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/node-engine.py'))['verify']
    root = s.binary.parent.parent
    verify.__globals__['BASE'] = root.parent
    for name in ('bin/occtl', 'bin/ocpasswd', 'libexec/ocserv-fw'):
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'\x7fELFtest')
        path.chmod(0o755)
    paths = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')
    raw = s.worker.read_bytes()
    for markers in (USER, BOTH, USER + BOTH):
        s.worker.write_bytes(raw + markers)
        (root / 'SHA256SUMS').write_text(''.join(hashlib.sha256((root / p).read_bytes()).hexdigest() + '  ' + p + '\n' for p in paths))
        if markers == USER + BOTH:
            assert verify(vars(s.h), 'mobile-recovery') == s.h.running_ocserv_engine()
        else:
            with pytest.raises(ValueError):
                verify(vars(s.h), 'mobile-recovery')


def test_packaged_auth_selector_keeps_android_and_cisco_on_combined_form(tmp_path):
    """Compile the build script's actual selector against synthetic clients, without networking."""
    import shutil
    import subprocess

    compiler = shutil.which('cc')
    if not compiler:
        pytest.skip('A C compiler is needed to exercise the ocserv selector.')
    script = (Path(__file__).resolve().parents[1] / 'scripts/prepare-ocserv-161.sh').read_text()
    selector = script.split("selector = r'''", 1)[1].split("'''", 1)[0]
    source = """
#include <strings.h>
#include <stddef.h>
#include <assert.h>
enum { AUTH_TYPE_PLAIN=1, AUTH_TYPE_USERNAME_PASS=2 };
typedef struct { int type; } auth;
typedef struct { struct { const char *user_agent; } req; const auth *selected_auth; } worker_st;
""" + selector + """
int main(void) {
    auth plain = {AUTH_TYPE_PLAIN | AUTH_TYPE_USERNAME_PASS};
    worker_st ws = {{"OpenConnect VPN Agent for Android"}, &plain};
    assert(!oneconnect_split_form(&ws));
    ws.req.user_agent = "Cisco AnyConnect VPN Agent for Apple iOS";
    assert(!oneconnect_split_form(&ws));
    ws.req.user_agent = "Clavister OneConnect VPN/3.6.5";
    assert(oneconnect_split_form(&ws));
    ws.req.user_agent = "Clavister OneConnect/3.6.5";
    assert(oneconnect_split_form(&ws));
    return 0;
}
"""
    output = tmp_path / 'selector'
    subprocess.run([compiler, '-x', 'c', '-', '-o', str(output)], input=source, text=True, check=True, timeout=10)
    subprocess.run([str(output)], check=True, timeout=5)
