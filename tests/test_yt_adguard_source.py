"""The optional Tiran DNS path must fail back without affecting the ordinary WG path."""
import base64
import ipaddress
import json
from pathlib import Path
import runpy
import socket
import stat
import struct
import threading
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest


def cfg(**changes):
    return dict({'role': 'source', 'enabled': True, 'users': ['alpha'], 'ip': '10.244.231.2',
                 'endpoint': '9.77.0.6', 'port': 51986, 'exit_id': 'a' * 24,
                 'peer_key': base64.b64encode(b'x' * 32).decode()}, **changes)


@pytest.fixture
def yt(tmp_path):
    module = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/yt_network.py'))['cleanup'].__globals__
    module.update(CONFIG=tmp_path/'ocserv.conf', SMART=tmp_path/'dns.json',
                  STATE=tmp_path/'journal', PILOT=tmp_path/'pilot.json', PILOT_STATUS=tmp_path/'status')
    module['CONFIG'].write_text('dns = 1.1.1.1\ndns = 9.9.9.9\n')
    module['PILOT'].write_text(json.dumps(dict(user='alpha', exit_id=cfg()['exit_id'], peer_key=cfg()['peer_key'])))
    module['PILOT'].chmod(0o600)
    return module


@pytest.mark.parametrize('invalid', ['extra', 'user', 'key', 'exit', 'permissions', 'symlink',
                                     'smart', 'missing', 'broken', 'busy', 'incompatible'])
def test_opt_in_checks_before_preparation(yt, invalid):
    path = yt['PILOT']
    settings = json.loads(path.read_text())
    yt['run'] = Mock(return_value=SimpleNamespace(stdout=''))
    if invalid == 'extra':
        settings['all'] = True
    elif invalid == 'user':
        settings['user'] = '*'
    elif invalid == 'key':
        settings['peer_key'] = base64.b64encode(b'y' * 32).decode()
    elif invalid == 'exit':
        settings['exit_id'] = 'b' * 24
    elif invalid == 'permissions':
        path.chmod(0o640)
    elif invalid == 'symlink':
        path.symlink_to(path.rename(path.with_suffix('.link')))
    elif invalid == 'busy':
        yt['run'].return_value.stdout = 'LISTEN'
    elif invalid == 'incompatible':
        yt['run'].side_effect = RuntimeError('unsupported')
    path.write_text('{' if invalid == 'broken' else json.dumps(settings))
    if invalid == 'missing':
        path.unlink()
    engine = yt['Network'](cfg(), '/private')
    engine.servers = yt['resolvers']()
    info = dict(smart=invalid == 'smart', count=2, owner='1'*24)
    engine.prepare_pilot(info)
    assert 'pilot' not in info and engine.filter_port is None
    assert not yt['PILOT_STATUS'].exists()
    if invalid not in ('busy', 'incompatible'):
        yt['run'].assert_not_called()


def test_pilot_policy_and_atomic_lease(yt):
    ip, endpoint = cfg()['ip'], cfg()['endpoint']
    servers = yt['resolvers']()
    normal = yt['rules'](ip, endpoint, servers, 'a'*24)
    assert 'filtered4' not in normal and '30553' not in normal
    rules = yt['rules'](ip, endpoint, servers, 'a'*24, pilot=True)
    assert 'oifname != "uyt-source" ip daddr 10.244.231.1 meta l4proto { tcp, udp } th dport 30553 drop' in rules
    assert rules.count('dnat to 10.244.231.2:30682') == 4
    assert 'th dport 30682 drop' in rules
    for server, _ in servers:
        for proto in ('tcp', 'udp'):
            match = f'ip daddr {server} {proto} dport 53'
            assert rules.index('@filtered4 '+match) < rules.index('@clients '+match)
    with pytest.raises(ValueError):
        yt['rules'](ip, endpoint, [('127.0.0.1', 5353)], 'a'*24, pilot=True)
    args = yt['pilot_args'](ip, 30682)
    assert [arg for arg in args if arg.startswith('--server=')] == ['--server=10.244.231.1#30553@uyt-source']
    assert '--no-resolv' in args and '--listen-address='+ip in args
    assert [arg.rsplit('#', 1)[1] for arg in args if arg.startswith('--nftset=')] == ['yt4', 'other4']
    info = dict(ip=ip, count=2, smart=False, pilot=True, owner='a'*24)
    assert sum('30680:30682' in line for line in yt['permits'](info)) == 2
    yt['run'] = Mock()
    for ready, healthy in ((True, True), (False, True), (True, False)):
        yt['lease']([(12, '10.44.0.3')], ready, filtered=healthy)
        data = yt['run'].call_args.kwargs['data']
        assert 'flush set ip uyt_source filtered4' in data
        assert 'add element ip uyt_source clients' in data
        assert ('add element ip uyt_source filtered4' in data) == (ready and healthy)
    assert yt['run'].call_count == 3


def test_dns_health_real_loopback_udp_and_tcp(yt):
    def answer(query, ip):
        rr = bytes.fromhex('c00c000100010000003c0004') + socket.inet_aton(ip)
        return query[:2] + bytes.fromhex('81800001000100000000') + query[12:] + rr

    with socket.socket(type=socket.SOCK_DGRAM) as udp, socket.socket() as tcp:
        tcp.bind(('127.0.0.1', 0))
        addr = tcp.getsockname()
        udp.bind(addr)
        tcp.listen()
        udp.settimeout(3)
        tcp.settimeout(3)

        def serve():
            query, sender = udp.recvfrom(1024)
            assert b'check\x05tiran\x04test' in query
            udp.sendto(answer(query, '192.0.2.89'), sender)
            client, _ = tcp.accept()
            with client:
                client.settimeout(3)
                length = int.from_bytes(client.recv(2, socket.MSG_WAITALL), 'big')
                query = client.recv(length, socket.MSG_WAITALL)
                assert b'www\x07youtube\x03com' in query
                reply = answer(query, '9.77.0.9')
                client.sendall(struct.pack('!H', len(reply)) + reply)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        assert yt['pilot_health'](*addr)
        thread.join(3)
        assert not thread.is_alive()


@pytest.mark.parametrize('responses', [
    [TimeoutError()], [set()], [{'192.0.2.88'}], [{'192.0.2.89'}, struct.error()],
    [{'192.0.2.89'}, {'0.0.0.0'}], [{'192.0.2.89'}, {'10.0.0.7'}], [{'192.0.2.89'}, set()],
])
def test_both_health_answers_required(yt, responses):
    yt['pilot_query'] = Mock(side_effect=[
        {ipaddress.IPv4Address(a) for a in item} if isinstance(item, set) else item for item in responses])
    assert not yt['pilot_health']('127.0.0.1', 30682)


def test_mode_transitions_keep_vpn_and_expire_only_dns(yt):
    members = [(8, '10.20.30.4'), (9, '10.20.30.5')]
    yt.update(lease=Mock(), forget=Mock(), health=Mock(return_value=60),
              pilot_health=Mock(return_value=True), sessions=Mock(return_value=[]),
              counters=lambda: (100, 5), run=Mock(return_value=SimpleNamespace(stdout='')))
    engine = yt['Network'](cfg(), '/private')
    engine.owned = True
    engine.owner = 'c'*24
    engine.servers = yt['resolvers']()
    engine.prepare_pilot(dict(smart=False, count=2, owner=engine.owner))
    engine.filter_process = Mock()
    engine.filter_process.poll.return_value = None
    status = yt['PILOT_STATUS']
    assert engine.tick()['state'] == 'waiting' and engine.filter_active
    assert json.loads(status.read_text()) == dict(active=True, port=30682, sessions=0, owner=engine.owner)
    assert stat.S_IMODE(status.stat().st_mode) == 0o600
    yt['sessions'].return_value = members
    assert engine.tick()['state'] == 'ready'
    assert json.loads(status.read_text())['sessions'] == 2
    yt['lease'].assert_called_with(members, True, filtered=True)
    yt['forget'].reset_mock()
    yt['pilot_health'].return_value = False
    assert engine.tick()['state'] == 'ready' and not engine.filter_active
    assert not json.loads(status.read_text())['active']
    yt['lease'].assert_called_with(members, True, filtered=False)
    assert engine.tick()['state'] == 'ready'
    yt['forget'].assert_called_once_with(engine.ip, dns=True)
    yt['pilot_health'].return_value = True
    assert engine.tick()['state'] == 'ready' and engine.filter_active
    assert yt['forget'].call_args_list == [call(engine.ip, dns=True)] * 2
    for selection in (['bravo'], ['alpha', 'bravo']):
        engine.reconfigure(cfg(users=selection))
        assert engine.tick()['state'] == 'ready' and not engine.filter_active
        yt['lease'].assert_called_with(members, True, filtered=False)
    engine.reconfigure(cfg())
    assert engine.tick()['state'] == 'ready' and engine.filter_active
    yt['health'].return_value = None
    assert engine.tick()['state'] == 'fallback' and not engine.filter_active
    yt['health'].return_value = 30
    assert engine.tick()['state'] == 'ready' and engine.filter_active
    yt['PILOT'].unlink()
    assert engine.tick()['state'] == 'ready' and not engine.filter_active
    yt['lease'].assert_called_with(members, True, filtered=False)
    assert engine.owned and engine.ready
