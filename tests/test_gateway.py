import json
import os
import runpy
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[1]
agent = runpy.run_path(str(ROOT / 'scripts/tunnel-agent.py'))['fetch'].__globals__
CONFIG = {'panel': 'https://panel.example.test:8443', 'key': 'a' * 43, 'hub': False}


class GatewayTests(unittest.TestCase):
    def test_denied_first_enrollment_leaves_no_gateway_configuration(self):
        forbidden = HTTPError(CONFIG['panel'], 403, 'Forbidden', {}, BytesIO(b'Denied'))
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'gateway.json'
            wireguard = Path(directory) / 'userrtm.conf'
            with patch.dict(agent, {'STATE': Path(directory), 'CONFIG': config, 'WG_CONFIG': wireguard,
                    'command': Mock(return_value=SimpleNamespace(stdout='test key')),
                    'gateway_checks': dict, 'request_panel': Mock(side_effect=forbidden)}), \
                    patch.object(agent['getpass'], 'getpass', return_value=CONFIG['key']):
                with self.assertRaisesRegex(HTTPError, '403'):
                    agent['setup_gateway'](CONFIG['panel'], '192.0.2.2')
            self.assertFalse(config.exists())
            self.assertFalse(wireguard.exists())

    def test_installed_gateway_saves_only_validated_panel_ip(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'gateway.json'
            wireguard = Path(directory) / 'userrtm.conf'
            config.write_text(json.dumps(CONFIG))
            wireguard.write_text('PrivateKey = ' + 'b' * 43 + '=\n')
            ip = '192.0.2.2'
            forbidden = HTTPError(CONFIG['panel'], 403, 'Forbidden', {}, None)
            with patch.dict(agent, {'STATE': Path(directory), 'CONFIG': config, 'WG_CONFIG': wireguard,
                                    'command': lambda *args, **kwargs: SimpleNamespace(stdout='public key'),
                                    'gateway_checks': dict}):
                with patch.dict(agent, {'request_panel': lambda *args: b'{}'}):
                    agent['setup_gateway'](CONFIG['panel'], ip)
                self.assertEqual(json.loads(config.read_text()), {**CONFIG, 'panel_ip': ip})
                previous = config.read_bytes(), wireguard.read_bytes()
                with patch.dict(agent, {'request_panel': Mock(side_effect=forbidden)}):
                    with self.assertRaisesRegex(HTTPError, '403'):
                        agent['setup_gateway'](CONFIG['panel'], '192.0.2.3')
                self.assertEqual((config.read_bytes(), wireguard.read_bytes()), previous)
                with patch.dict(agent, {'request_panel': lambda *args: b'{}'}):
                    agent['setup_gateway'](CONFIG['panel'], '')
                self.assertEqual(json.loads(config.read_text()), CONFIG)
                self.assertEqual(wireguard.read_bytes(), previous[1])

    def test_gateway_offers_direct_https_once_after_an_interactive_403(self):
        config = dict(CONFIG)
        refused = HTTPError(CONFIG['panel'], 403, 'Forbidden', {}, None)
        with patch.object(agent['sys'].stdin, 'isatty', return_value=True), \
                patch('builtins.input', return_value='192.0.2.2') as prompt, \
                patch.dict(agent) as functions:
            calls = []

            def fetch(current, report):
                calls.append((current.get('panel_ip'), current['key'], report))
                if not current.get('panel_ip'):
                    raise refused
                return {}

            functions['fetch'] = fetch
            self.assertEqual(agent['enroll_request'](config, {}, offer_direct=True), {})
            self.assertEqual(calls, [(None, CONFIG['key'], {}), ('192.0.2.2', CONFIG['key'], {})])
            prompt.assert_called_once()

    def test_fetch_distinguishes_panel_revocation_from_generic_http_responses(self):
        for code, body, expected in (
            (401, b'{"error":"Invalid gateway credentials."}', agent['GatewayKeyRejected']),
            (401, b'Login required', HTTPError),
            (403, b'Forbidden', HTTPError),
        ):
            error = HTTPError(CONFIG['panel'], code, 'Denied', {'CF-Ray': 'test-FRA'}, BytesIO(body))
            with self.subTest(code=code, body=body), patch.dict(agent, {'gateway_checks': dict,
                    'request_panel': Mock(side_effect=error)}):
                with self.assertRaises(HTTPError) as raised:
                    agent['fetch'](CONFIG, {})
                self.assertIs(type(raised.exception), expected)
                if code == 403:
                    self.assertIn('test-FRA', str(raised.exception))

    def test_direct_panel_address_applies_to_wireguard_only_for_the_same_hostname(self):
        config = {**CONFIG, 'panel_ip': '192.0.2.2'}
        shared = {'endpoint': 'panel.example.test:51821'}
        separate = {'endpoint': 'vpn.example.test:51821'}
        self.assertEqual(agent['gateway_hub'](config, shared)['endpoint'], '192.0.2.2:51821')
        self.assertEqual(agent['gateway_hub'](config, separate), separate)
        self.assertEqual(agent['gateway_hub'](CONFIG, shared), shared)

    def test_origin_https_preserves_sni_and_host_and_rejects_mismatched_certificate(self):
        calls = []

        class PanelRequest(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                calls.append((self.path, self.headers['Host'], self.headers['Authorization'], json.loads(body)))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{}')

        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            cert, key = directory / 'cert.pem', directory / 'key.pem'
            subprocess.run(['openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '1',
                            '-subj', '/CN=panel.example.test', '-addext', 'subjectAltName=DNS:panel.example.test',
                            '-out', str(cert), '-keyout', str(key)], check=True, capture_output=True)
            server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_tls.load_cert_chain(cert, key)
            names = []
            server_tls.sni_callback = lambda connection, name, context: names.append(name)
            with HTTPServer(('127.0.0.1', 0), PanelRequest) as server:
                server.socket = server_tls.wrap_socket(server.socket, server_side=True)
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                self.addCleanup(worker.join, 2)
                port = server.server_port
                try:
                    with patch.dict(os.environ, {'SSL_CERT_FILE': str(cert)}), \
                            patch.dict(agent, {'panel_ipv4': str, 'gateway_checks': dict}):
                        config = {**CONFIG, 'panel': f'https://panel.example.test:{port}', 'panel_ip': '127.0.0.1'}
                        self.assertEqual(agent['fetch'](config, {}), {})
                        wrong = {**config, 'panel': f'https://wrong.example.test:{port}'}
                        with self.assertRaises(ssl.SSLCertVerificationError):
                            agent['fetch'](wrong, {})
                finally:
                    server.shutdown()
        self.assertEqual(names, ['panel.example.test', 'wrong.example.test'])
        self.assertEqual(calls, [('/api/tunnel/sync', f'panel.example.test:{port}', 'Bearer ' + CONFIG['key'],
                                  {'peer_config': True, 'checks': {}})])
