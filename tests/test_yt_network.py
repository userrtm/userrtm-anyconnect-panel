"""Source packet policy and service lifecycle without modifying the host network."""
import base64
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest


@pytest.fixture
def yt(tmp_path):
    d = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/yt_network.py'))['cleanup'].__globals__
    d.update(CONFIG=tmp_path / 'ocserv.conf', SMART=tmp_path / 'dns.json',
             STATE=tmp_path / 'journal', PILOT=tmp_path / 'pilot', PILOT_STATUS=tmp_path / 'status',
             IPV4=tmp_path / 'v4', IPV6=tmp_path / 'v6')
    d['CONFIG'].write_text('dns = 1.1.1.1\ndns = 8.8.4.4\n')
    d['PILOT'].write_text(json.dumps(dict(user='alpha', exit_id=valid()['exit_id'], peer_key=valid()['peer_key'])))
    d['PILOT'].chmod(0o600)
    return d


def valid(**changes):
    return {'role': 'source', 'exit_id': 'a' * 24, 'enabled': True, 'users': ['alpha'],
            'ip': '10.244.231.2', 'endpoint': '9.77.0.6', 'port': 51986,
            'peer_key': base64.b64encode(b'k' * 32).decode(), **changes}


@pytest.mark.parametrize('bad', [
    {'role': 'exit'}, {'exit_id': 'bogus'}, {'enabled': False}, {'enabled': 1},
    {'users': []}, {'users': ['*']}, {'users': ['alpha', 'alpha']}, {'users': ['user\n']},
    {'users': [str(n) for n in range(33)]}, {'users': 'alpha'}, {'users': [';reboot']},
    {'ip': '10.244.231.1'}, {'ip': '10.244.231.255'}, {'ip': '10.244.230.4'},
    {'endpoint': '168.63.129.16'}, {'endpoint': '169.254.169.254'}, {'endpoint': '127.0.0.1'},
    {'endpoint': '192.168.10.1'}, {'endpoint': '224.0.0.1'}, {'endpoint': '::1'},
    {'endpoint': '10.20.30.5; echo a'}, {'peer_key': 'A' * 43 + '='}, {'peer_key': 'invalid'},
    {'port': 0}, {'port': 53}, {'port': 65536}, {'port': True},
])
def test_config_before_any_kernel_changes(yt, bad):
    yt['run'] = Mock(side_effect=AssertionError)
    with pytest.raises(ValueError):
        yt['Network'](valid(**bad), '/private')
    yt['run'].assert_not_called()


def inventory(yt):
    rows, links, routes = [], [], []
    for i, user in enumerate(('alpha', 'alpha', 'bravo'), 1):
        peer, host, dev = f'10.20.30.{10+i}', '10.20.30.1', f'vpns{i}'
        rows.append({'Username': user, 'State': 'connected', 'ID': i, 'IPv4': peer,
                     'P-t-P IPv4': host, 'Device': dev, 'IP': '10.77.0.2'})
        links.append({'ifname': dev, 'ifindex': 10+i, 'flags': ['UP', 'POINTOPOINT'],
                      'addr_info': [{'local': host, 'family': 'inet', 'address': peer}]})
        routes.append({'dev': dev, 'dst': peer, 'prefsrc': host})
    yt.update(occtl=lambda: rows, ipj=Mock(side_effect=[links, routes]))
    return rows, links, routes


def test_only_selected_sessions_and_bounded_queries(yt):
    _, links, routes = inventory(yt)
    addr = links[1]['addr_info'][0]
    addr['peer'] = addr.pop('address') + '/32'
    routes[1]['dst'] += '/32'
    assert yt['sessions']({'alpha'}) == [(11, '10.20.30.11'), (12, '10.20.30.12')]
    assert yt['ipj'].call_count == 2


@pytest.mark.parametrize('which,key,value', [
    (0, 'State', 'disconnected'), (0, 'Device', 'eth0'), (0, 'ID', 0),
    (0, 'IPv4', '10.77.0.2'), (0, 'P-t-P IPv4', '10.20.30.88'),
    (1, 'ifindex', -1), (1, 'flags', ['UP']), (1, 'addr_info', []),
    (2, 'dev', 'eth0'), (2, 'gateway', '8.8.8.8'), (2, 'dst', '10.20.30.11/24'),
])
def test_incomplete_or_mismatched_runtime_identity(yt, which, key, value):
    items = inventory(yt)
    items[which][0][key] = value
    assert yt['sessions']({'alpha'}) == [(12, '10.20.30.12')]


@pytest.mark.parametrize('field', ['IPv4', 'Device', 'ID'])
def test_collisions_even_with_unselected_users(yt, field):
    rows, _, _ = inventory(yt)
    rows[2][field] = rows[0][field]
    assert yt['sessions']({'alpha'}) == [(12, '10.20.30.12')]


def test_dns_discovery_and_fallback_order(yt):
    yt['CONFIG'].write_text('# dns = 8.8.8.8\ndns = "1.1.1.1"\n[vhost:x]\ndns = 9.9.9.9\n'
                            'dns = 2606:4700:4700::1111\ndns = 1.1.1.1\n')
    servers = yt['resolvers']()
    assert servers == [('1.1.1.1', 53), ('9.9.9.9', 53)]
    rules = yt['rules']('10.244.231.3', servers, 'a'*24, pilot=True)
    assert 'ip daddr 1.1.1.1 udp dport 53' in rules
    assert 'ip daddr 9.9.9.9 tcp dport 53' in rules
    assert 'dnat to 10.244.231.3:30680' in rules and 'dnat to 10.244.231.3:30681' in rules
    yt['SMART'].write_text('{"enabled":true}')
    servers = yt['resolvers']()
    assert servers == [('127.0.0.1', 5353)]
    rules = yt['rules']('10.244.231.3', servers, 'b'*24)
    assert 'dnat to' not in rules and '5353' not in rules
    with pytest.raises(ValueError):
        yt['rules']('10.244.231.3', servers, 'b'*24, pilot=True)


@pytest.mark.parametrize('pilot', [False, True])
def test_no_web_classification_forwarding_or_wide_policy(yt, pilot):
    rules = yt['rules']('10.244.231.2', [('1.1.1.1', 53)], 'f'*24, pilot=pilot)
    assert 'table ip uyt_source' in rules and 'ip6' not in rules and 'flush ruleset' not in rules
    assert 'iifname "uyt-source" drop' in rules and 'oifname "uyt-source" drop' in rules
    assert 'oifname "uyt-source" ip daddr 10.244.231.1 meta l4proto { tcp, udp } th dport 30553 accept' in rules
    assert not any(term in rules for term in ('@yt4', '@other4', '443', 'snat ', 'meta mark set'))
    assert (rules.count('dnat to') == 4) == pilot
    assert list(yt['policy_rules']()) == [('priority', '108', 'oif', 'uyt-source', 'lookup', '41986')]
    permits = list(yt['permits'](dict(dns_only=True, pilot=pilot, smart=False, count=1, ip='10.244.231.2')))
    assert len(permits) == (2 if pilot else 0)
    assert all(rule[1] == 'INPUT' for rule in permits)


def test_atomic_lease_disable_and_restore(yt):
    yt['run'] = Mock()
    for online in (True, False, True):
        yt['lease']([(100, '10.2.3.4')], online)
        command = yt['run'].call_args
        assert command.args == ('nft', '-f', '-')
        batch = command.kwargs['data']
        assert 'flush set ip uyt_source filtered4' in batch
        assert 'add element ip uyt_source clients { 100 . 10.2.3.4 }' in batch
        assert ('add element ip uyt_source filtered4' in batch) == online
    yt['lease']([], True)
    assert 'add element' not in yt['run'].call_args.kwargs['data']


def test_health_checks_use_only_wg(yt):
    yt['run'] = Mock(return_value=SimpleNamespace(returncode=0, stdout='time=31.6 ms'))
    assert yt['ping']() == 32
    assert 'uyt-source' in yt['run'].call_args.args
    yt['run'].assert_called_once()
    yt['run'] = Mock(return_value=SimpleNamespace(returncode=1, stdout=''))
    assert yt['ping']() is None
    yt['run'].assert_called_once()


def test_counters_only_client_dns(yt):
    blob = {'nftables': [{'metainfo': {}}, *(
        {'counter': {'name': name, 'bytes': value}}
        for name, value in (('filtered_reply', 2010), ('filtered_dns', 703)))]}
    yt['run'] = Mock(return_value=SimpleNamespace(stdout=json.dumps(blob)))
    assert yt['counters']() == (2010, 703)
    yt['run'].assert_called_once_with('nft', '-j', 'list', 'table', 'ip', 'uyt_source')


def active(yt, **fields):
    engine = yt['Network'](valid(**fields), '/private')
    engine.owned = True
    engine.owner = 'b'*24
    engine.servers = yt['resolvers']()
    engine.filter_port = 30682
    engine.check_pilot = lambda: True
    return engine


def test_pre_enrollment_tunnel_is_only_for_bootstrap(yt):
    yt['PILOT'].unlink()
    engine = active(yt)
    engine.filter_port = None
    yt.update(ping=lambda: 50, lease=Mock(), sessions=Mock(), counters=lambda: (0, 0))
    assert engine.tick() == dict(state='fallback', ping_ms=50, sessions=0, rx_bytes=0, tx_bytes=0)
    yt['lease'].assert_called_once_with([], False)
    yt['sessions'].assert_not_called()
    assert not yt['PILOT_STATUS'].exists()


def test_health_transition_and_changed_opt_in_without_kernel_restart(yt):
    members = [(50, '10.20.30.9')]
    engine = active(yt)
    yt.update(lease=Mock(), forget=Mock(), ping=Mock(side_effect=[11, None, None, 21, 22]),
              sessions=Mock(side_effect=[members]*4+[[]]), counters=lambda: (300, 82))
    before = engine.tick()
    assert before == dict(state='ready', rx_bytes=300, tx_bytes=82, ping_ms=11, sessions=1)
    assert engine.tick()['state'] == 'fallback'
    assert engine.tick()['sessions'] == 0
    assert yt['forget'].call_args_list == [call(engine.ip, dns=True)] * 2
    assert engine.tick()['state'] == 'ready'
    engine.reconfigure(valid(users=['bravo']))
    assert engine.tick()['state'] == 'waiting'
    yt['sessions'].assert_called_with({'bravo'})
    assert yt['lease'].call_args_list == [call(members, True), call(members, False), call(members, False),
                                         call(members, True), call([], True)]
    assert yt['forget'].call_args_list == [call(engine.ip, dns=True)] * 4
    with pytest.raises(ValueError):
        engine.reconfigure(valid(ip='10.244.231.9'))


def test_cleanup_scoped_to_journal_owner(yt):
    yt['run'] = Mock()
    yt['cleanup']()
    yt['run'].assert_not_called()
    yt['STATE'].write_text(json.dumps({'owner': 'a'*24, 'ip': '10.244.231.3', 'count': 1,
                                       'smart': False}))
    yt['STATE'].chmod(0o600)
    yt['run'].return_value.stdout = json.dumps([{'ifname': yt['WG'], 'ifalias': 'foreign'}])
    with pytest.raises(ValueError, match='owner'):
        yt['cleanup']()
    assert yt['STATE'].exists() and len(yt['run'].call_args_list) == 1


@pytest.mark.parametrize('stage', ['wg', 'nft', 'iptables', 'dns', 'success'])
def test_install_and_transactional_rollback(yt, tmp_path, monkeypatch, stage):
    key = tmp_path / 'key'
    key.write_text('dummy fixture')
    key.chmod(0o600)
    wgdir = yt['IPV4'] / 'conf' / yt['WG']
    wgdir.mkdir(parents=True)
    records, links = [], []
    issued = set()
    yt['preflight'] = Mock()
    monkeypatch.setattr(yt['time'], 'sleep', lambda delay: None)
    proc = SimpleNamespace(terminate=Mock(), poll=lambda: 1 if stage == 'dns' else None, wait=Mock())
    monkeypatch.setattr(yt['subprocess'], 'Popen', Mock(return_value=proc))

    def execute(*args, **kw):
        records.append(args)
        result = SimpleNamespace(returncode=0, stdout='', stderr='')
        if args[:4] == ('ip', 'link', 'set', 'dev') and args[5] == 'name':
            owner = json.loads(yt['STATE'].read_text())['owner']
            links.append({'ifname': yt['WG'], 'ifalias': 'uyts-'+owner,
                          'linkinfo': {'info_kind': 'wireguard'}})
        if args[:3] == ('ip', '-j', '-d'):
            result.stdout = json.dumps(links)
        if args[0] == 'nft' and args[1] == 'list' and 'table' not in issued:
            result.returncode = 1
        if args[0] == stage and 'fault' not in issued and (stage != 'nft' or '-c' not in args):
            issued.add('fault')
            raise RuntimeError(stage)
        if args[0] == 'nft' and args[1] == '-f':
            issued.add('table')
        return result

    yt['run'] = execute
    engine = yt['Network'](valid(), key)
    if stage == 'success':
        engine.start()
        assert yt['STATE'].exists()
    else:
        with pytest.raises((ValueError, RuntimeError), match='DNS' if stage == 'dns' else stage):
            engine.start()
    engine.close()
    n = len(records)
    engine.close()
    assert len(records) == n
    assert not yt['STATE'].exists()
    assert ('ip', 'link', 'del', 'dev', yt['WG']) in records
    assert not any('flush' in command for command in records)
    for args in records:
        assert 'default' not in args and '0.0.0.0/0' not in args and 'FORWARD' not in args
        if args[0] == 'wg':
            assert args[args.index('allowed-ips')+1] == '10.244.231.1/32'
        if 'route' in args:
            assert '10.244.231.1/32' in args and args[-2:] == ('table', yt['ROUTE'])
        if args[0] == 'conntrack':
            assert '--mark' in args and '10.244.231.2' in args
    if stage == 'success':
        proc.terminate.assert_called()


def test_one_session_removed_other_session_remains(yt):
    first, second = (61, '10.20.30.11'), (62, '10.20.30.12')
    engine = active(yt, users=['alpha', 'bravo'])
    yt.update(lease=Mock(), forget=Mock(), ping=lambda: 7,
              sessions=Mock(side_effect=[[first, second], [second]]), counters=lambda: (31, 92))
    assert engine.tick()['sessions'] == 2
    engine.reconfigure(valid(users=['bravo']))
    assert engine.tick()['sessions'] == 1
    yt['lease'].assert_called_with([second], True)
    assert yt['forget'].call_args_list == [call(engine.ip, dns=True),
                                           call(engine.ip, dns=True, client=first[1])]


def test_offline_panel_cannot_admit_reused_name_or_new_session(yt):
    first, second = (61, '10.20.30.11'), (62, '10.20.30.11')
    engine = active(yt)
    yt.update(lease=Mock(), forget=Mock(), ping=lambda: 7,
              sessions=Mock(side_effect=[[first], [first], [second], [second]]), counters=lambda: (31, 92))
    assert engine.tick()['sessions'] == 1
    assert engine.tick(admit=False)['sessions'] == 1
    assert engine.tick(admit=False)['sessions'] == 0
    yt['lease'].assert_called_with([], True)
    assert engine.tick()['sessions'] == 1


def test_empty_conntrack_and_permission_failure(yt):
    yt['run'] = Mock(return_value=SimpleNamespace(returncode=1, stderr='0 flow entries have been deleted.'))
    yt['forget']('10.244.231.2', client='10.20.30.5')
    assert yt['run'].call_args.args[4:] == ('--reply-dst', '10.244.231.2', '--mark', yt['MARK'],
                                            '--orig-src', '10.20.30.5')
    yt['run'].return_value.stderr = 'Permission denied'
    with pytest.raises(ValueError):
        yt['forget']('10.244.231.2', dns=True)

def test_legacy_journal_cleans_only_original_web_paths(yt):
    owner = 'a'*24
    yt['STATE'].write_text(json.dumps(dict(owner=owner, ip='10.244.231.2', count=2, smart=True)))
    yt['STATE'].chmod(0o600)
    yt['run'] = Mock(return_value=SimpleNamespace(returncode=0, stdout='[]'))
    yt['cleanup']()
    calls = [c.args for c in yt['run'].call_args_list]
    assert ('ip', '-4', 'rule', 'del', 'priority', '109', 'fwmark', yt['MARK'], 'lookup', '41986') in calls
    assert all('uyts-' + owner in args and '-I' not in args for args in calls if args[0] == 'iptables')
    assert all('--mark' in args and '10.244.231.2' in args for args in calls if args[0] == 'conntrack')
    assert not yt['STATE'].exists()
