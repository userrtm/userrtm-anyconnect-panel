"""First remote node on a hub with no previous admission registry."""
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

from test_restore_integration import load_module
from test_tunnel_policy import ONE, assign, call, customer, hub, installed
from test_vps_conversion89 import PANEL, lab


def test_first_node_bootstraps_from_gateway_with_real_sync_and_locks(hub, lab):
    h = hub
    assign(h, ONE, 'alice')
    assert not h.load_nodes()['nodes'] and not h.load_nodes().get('admission')
    key = call(h, 'tunnel_key', gateway=ONE)['key']
    call(h, 'tunnel_sync', key=key, wireguard_key='A' * 43 + '=', forwarding_ready=True,
         checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
    h.read_tunnel_sessions = Mock(return_value=[])
    h.local_admission_inventory = Mock(return_value=[])
    h.conversion_address = lambda domain: '8.8.8.8'
    h.public_endpoint_checks = Mock(return_value={'endpoint_dns': True, 'endpoint_tcp': True, 'endpoint_tls': True})
    issued = call(h, 'conversion_code', source='gateway', id=ONE, host=ONE)
    m, s, seed = lab
    args = seed('gateway')
    m.save(m.REGISTER['gateway'], {'panel': PANEL, 'key': key, 'hub': True})
    m.getpass.getpass = lambda prompt: issued['code']
    m.PRE['check_node_acme'] = lambda host: m.require(host == ONE)

    def convert(config, path, body, headers, **options):
        assert config['key'] == key and headers['Authorization'] == 'Bearer ' + key
        return json.dumps(call(h, 'server_convert', key=key, **json.loads(body))).encode()
    m.GATE['request_panel'] = convert
    agent = load_module('first_node_agent', 'scripts/node-agent.py')
    for field in ('CONFIG', 'OCSERV', 'RUNTIME', 'PASSWD', 'LIMITS', 'REVOCATIONS', 'SNAPSHOT'):
        setattr(agent, field, m.NODE[field])
    agent.repair_transport = lambda **kwargs: None
    agent.local_health = lambda config: {'vpn_ready': True, 'certificate_expires': int(time.time()) + 86400}
    agent.has_admission_hooks = lambda: True
    agent.collect_node_report = lambda: {'summary': {'sessions': 0}}
    agent.collect_connectivity = agent.report_update = agent.engine_state = dict
    agent.command = lambda *a, **k: SimpleNamespace(returncode=3)
    agent.TRAFFIC = h.TRAFFIC

    def send(config, report, *, action='sync'):
        assert action == 'sync' and report['checks']['admission'] is True
        assert 'initial_workers' not in report and config['admission'] is True
        return call(h, 'sync_node', key=config['key'], **report)
    agent.fetch = send
    run = m.run

    def handle(*cmd, **kwargs):
        if cmd[:2] == (m.NODE_AGENT, 'sync'):
            agent.prepare_runtime()
            agent.synchronize()
            assert 'alice' in agent.read_json(agent.SNAPSHOT, {})['accounts']
            # The next timer tick acknowledges the accounts from the first sync.
            agent.synchronize()
            return ''
        return run(*cmd, **kwargs)
    m.run = handle
    m.main(args)
    registry = h.load_nodes()
    remote, = registry['nodes']
    assert registry['nodes'][remote]['admission'] is True
    assert h.admission_state(registry) is not None
    assert h.load_meta()['users']['alice']['nodes'] == [remote]
    assert ONE not in h.load_tunnels()['gateways']
