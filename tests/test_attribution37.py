"""Transport diagnostics and presence must describe the same observed workers."""
import json
import runpy
import time
from types import SimpleNamespace

import pytest

from test_gateway_metrics import inventory, session
from test_presence36 import register_node, sample
from test_tunnel_policy import IP, MAIN, ONE, TWO, call, customer, hub, installed


DTLS = {'DTLS cipher': 'AES-GCM'}
TLS = {'TLS ciphersuite': 'TLS_AES_256_GCM_SHA384'}


def diagnose(h, key, rows):
    traffic = runpy.run_path(h.TRAFFIC)
    traffic['live_sessions'] = lambda timeout: rows
    h.runpy = SimpleNamespace(run_path=lambda _: traffic)
    h.diagnostic_targets = lambda: h.published_tunnels(h.load_tunnels())
    h.run = lambda *args, **kwargs: SimpleNamespace(returncode=1)
    h.vpn_service_checks = lambda: {}
    h.check_whatsapp_media = lambda *args: {}
    h.public_endpoint_checks = lambda *args: {}
    h.gateway_endpoint_checks = lambda *args: {}
    return h.diagnose_target('tunnel:' + key)


def test_diagnostics_follow_the_actual_peer_without_or_despite_sni(hub):
    h = hub
    rows = [
        session('alice', IP[ONE], MTU=1262, **DTLS),
        session('alice', '::ffff:' + IP[ONE], TWO, MTU='1254', **TLS),
        session('alice', host=TWO.upper() + '.', MTU=1262, **DTLS),
        session('alice', host=ONE, **{'Remote IP': IP[TWO] + ':443', **DTLS}),
        session('alice', IP[MAIN], TWO, **{'DTLS cipher': '(no dtls)'}),
        session('alice', IP[TWO], TWO, State='disconnected', **DTLS),
        session('alice', 'malformed', ONE, **TLS),
        session('former', IP[ONE], ONE, raw_connected_at=1, **DTLS),
    ]
    inventory(h, rows)
    complete, servers = sample(h)
    assert not complete and servers['unknown']['users'] == {'alice': 1}
    assert h.run.call_count == 1
    assert servers[ONE]['details'] == {'alice': {'dtls': 1, 'tls': 1, 'mtus': [1254, 1262]}}
    assert servers[TWO]['details'] == {'alice': {'dtls': 2, 'tls': 0}}
    assert servers['local']['details'] == {'alice': {'dtls': 0, 'tls': 1}}
    assert all(secret not in json.dumps(servers) for secret in [*IP.values(), 'AES', 'malformed', 'former'])
    for key in (ONE, TWO):
        report = diagnose(h, key, rows)
        details = servers[key]['details']['alice']
        assert report['sessions_dtls'] == details['dtls']
        assert report['sessions_tls'] == details['tls']


def test_legacy_named_workers_use_published_host_and_registered_alias_only(hub):
    h = hub
    registry = h.load_tunnels()
    gateway = registry['gateways'][ONE]
    gateway['applied'] = dict(gateway['applied'], domain='current.test')
    gateway['desired'] = dict(gateway['desired'], domain='pending.test')
    h.save_tunnels(registry)
    rows = [session('alice', host=host, **DTLS) for host in (ONE, 'CURRENT.TEST.', 'pending.test')]
    inventory(h, rows)
    assert sample(h)[1][ONE]['details']['alice']['dtls'] == 2
    assert diagnose(h, ONE, rows)['sessions_dtls'] == 2


@pytest.mark.parametrize('bad', ['duplicate', 'no key', 'offline', 'malformed', 'no transport', 'no peer'])
def test_no_false_zeros_or_tls_when_gateway_inventory_is_inconclusive(hub, bad):
    h = hub
    registry = h.load_tunnels()
    rows = [session('alice', IP[ONE], ONE, **DTLS)]
    if bad == 'duplicate':
        registry['gateways'][TWO]['hub_address'] = IP[ONE]
    if bad == 'no key':
        registry['gateways'][ONE].pop('hub_key')
    if bad == 'offline':
        rows = None
    if bad == 'malformed':
        rows = [False]
    if bad == 'no transport':
        rows.append(session('alice', IP[ONE]))
    if bad == 'no peer':
        rows = [session('alice', **DTLS)]
    h.save_tunnels(registry)
    inventory(h, rows)
    assert 'details' not in sample(h)[1][ONE]
    report = diagnose(h, ONE, rows)
    assert 'sessions_dtls' not in report and 'sessions_tls' not in report


def test_empty_inventory_is_a_measured_zero(hub):
    report = diagnose(hub, ONE, [])
    assert report['sessions_dtls'] == report['sessions_tls'] == 0
    assert report['mtu_sessions'] == {}


def test_gateway_mtu_lists_only_its_observed_workers(hub):
    rows = [session('alice', IP[ONE], TWO, Device='vpns1', MTU=1254, **DTLS),
            session('alice', IP[MAIN], TWO, Device='vpns2', MTU=1434, **TLS),
            session('alice', IP[TWO], Device='vpns3', MTU='1262', **DTLS),
            session('alice', IP[ONE], Device='vpns4', MTU=1262, **DTLS)]
    assert diagnose(hub, ONE, rows)['mtu_sessions'] == {'vpns1': 1254, 'vpns4': 1262}
    assert diagnose(hub, TWO, rows)['mtu_sessions'] == {'vpns3': 1262}
    rows[0].pop('Device')
    assert 'mtu_sessions' not in diagnose(hub, ONE, rows)
    assert 'mtu_sessions' not in diagnose(hub, ONE, None)


def test_legacy_utc_clock_in_diagnostics_keeps_only_current_gateway_workers(hub, monkeypatch):
    h = hub
    start = h.load_tunnels()['gateways'][ONE]['registered_at']
    stamp = lambda seconds: time.strftime('%Y-%m-%d %H:%M', time.gmtime(seconds))
    rows = [session('alice', IP[ONE], **{'Connected at': stamp(start - 120), **TLS}),
            session('alice', IP[ONE], **{'Connected at': stamp(start), **DTLS})]
    monkeypatch.setattr(h.time, 'mktime', lambda _: 0)
    report = diagnose(h, ONE, rows)
    assert (report['sessions_dtls'], report['sessions_tls']) == (1, 0)


def test_mtu_fallback_uses_only_exact_worker_device(hub, tmp_path):
    h = hub
    original = h.Path
    h.Path = lambda arg: tmp_path if arg == '/sys/class/net' else original(arg)
    (tmp_path / 'vpns12').mkdir()
    (tmp_path / 'vpns12' / 'mtu').write_text('1262\n')
    assert h.session_mtu({'Device': 'vpns12'}) == 1262
    assert h.session_mtu({'Device': 'vpns12', 'MTU': '1254'}) == 1254
    for device in ('vpns1', 'eth0', 'vpns12/../vpns12', 'vpns12\n', True, None):
        assert h.session_mtu({'Device': device}) is None
    for value in (True, 67, 65536, '1.2e3', '1320 bytes', ['1320']):
        assert h.session_mtu({'MTU': value}) is None
    inventory(h, [session('alice', IP[ONE], Device='vpns12')])
    assert sample(h)[1][ONE]['details'] == {'alice': {'mtus': [1262]}}


@pytest.mark.parametrize('dtls', [0, 1, True, 3, '1'])
def test_node_counts_require_valid_reported_transport(hub, dtls):
    h = hub
    key = register_node(h)
    inventory(h, [])
    assert 'details' not in sample(h)[1][key]  # No dtls field in original node report.
    node = call(h, 'add_node', host='other.example.test', name='Other')
    reply = call(h, 'sync_node', key=node['key'])
    call(h, 'node_usage', key=node['key'], usage={
        'available': True, 'sample_time': 101, 'sampled_at': int(time.time()),
        'usage_ticket': reply['usage_ticket'], 'users': {
            'alice': {'sessions': 2, 'dtls': dtls, 'mtus': [1111, 2222]},
        },
    })
    server = sample(h)[1][node['id']]
    if type(dtls) is int and dtls <= 2:
        assert server['details'] == {'alice': {'dtls': dtls, 'tls': 2 - dtls}}
    else:
        assert 'details' not in server


def test_unknown_transport_survives_node_and_fleet_aggregation(hub):
    now = int(time.time())
    h = hub
    node = h.normalize_usage({'sample_time': 101, 'available': True, 'users': {
        'alice': {'sessions': 1, 'dtls': 0, 'transport_known': False},
        'bob': {'sessions': 1, 'dtls': 0},
    }}, now)
    local = {'available': True, 'users': {'alice': {'sessions': 1, 'dtls': 1}}}
    combined = h.merge_usage(local, {'node1': node}, now)['users']
    assert combined['alice']['sessions'] == 2
    assert combined['alice']['transport_known'] is False
    assert combined['bob'].get('transport_known', True) is True


def test_gateway_mtu_comparison_ignores_other_domains(hub):
    hub.CONFIG.write_text(f'mtu = 1320\n[vhost:{ONE}]\nmtu = 1290\n[vhost:{TWO}]\nmtu = 1500\n')
    first = diagnose(hub, ONE, [])
    second = diagnose(hub, TWO, [])
    assert first['mtu_config'] == 1290
    assert first['mtu_config_values'] == [1290]
    assert hub.mtu_comparison(dict(first, wg_mtu=1420)) is True
    assert hub.mtu_comparison(dict(second, wg_mtu=1420)) is False
    hub.CONFIG.write_text(f'mtu = 1320\n[vhost:{ONE}]\ndns = 192.0.2.1\n[vhost:{TWO}]\nmtu = 1500\n')
    inherited = diagnose(hub, ONE, [])
    assert inherited['mtu_config_values'] == [1320]
    assert inherited['mtu_policy_ok'] is True


def test_remote_exit_never_presents_unattributed_interfaces_as_an_entry(hub):
    key = 'f' * 24
    gateways = hub.load_tunnels()
    gateways['gateways'][ONE]['applied']['target'] = key
    hub.load_tunnels = lambda: gateways
    checks = {'mtu_config': 1320, 'mtu_config_values': [1320, 1500],
              'mtu_sessions': {'vpns1': 1254, 'vpns9': 1420}}
    hub.load_nodes = lambda: {'nodes': {key: {'last_seen': int(time.time()), 'checks': checks}}}
    first = diagnose(hub, ONE, [])
    assert 'mtu_sessions' not in first and 'mtu_config' not in first
    checks.update(mtu_config_values=[1320, 1320])
    uniform = diagnose(hub, ONE, [])
    assert 'mtu_sessions' not in uniform and uniform['mtu_config'] == 1320
