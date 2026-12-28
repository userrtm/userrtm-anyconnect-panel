"""Use the real HTTP client, TLS, multipart parser and restore worker on loopback."""
import json
import ssl
import threading
import urllib.request
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from werkzeug.serving import make_ssl_devcert
from test_encrypted_backups import TOKEN, SECRET, upload
from test_restore_integration import installed, seed


def test_private_https_receiver_to_replacement_host(installed, tmp_path):
    h = installed
    seed(h, 'alice')
    for path in (h.TELEGRAM_BACKUP_TIMER, h.TELEGRAM_BACKUP_UNIT):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    jobs = []

    def service(args, **kw):
        if args[0] == 'systemd-run':
            jobs.append(args)
        elif args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        else:
            assert args[0] in ('ocserv', 'ss', h.NAT)
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    h.run = service
    h.ufw_udp_status = lambda *a: None
    h.configure_telegram_backup(TOKEN, '-77', 'off', SECRET)
    cert, key = make_ssl_devcert(str(tmp_path/'loopback'), host='localhost')
    packets = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The Telegram request path contains the test token.

        def do_POST(self):
            assert self.path == '/bot' + TOKEN + '/sendDocument'
            body = self.rfile.read(int(self.headers['Content-Length']))
            headers = ('Content-Type: ' + self.headers['Content-Type'] + '\r\n\r\n').encode()
            parts = {p.get_param('name', header='content-disposition'): p
                     for p in BytesParser(policy=policy.default).parsebytes(headers+body).iter_parts()}
            assert parts['document'].get_filename().endswith('.ugbackup')
            assert parts['chat_id'].get_content() == '-77'
            assert SECRET.encode() not in body and b'alice:*:test-alice' not in body
            packets.append(parts['document'].get_payload(decode=True))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true,"result":{"message_id":1,"chat":{"id":-77}}}')

    with ThreadingHTTPServer(('127.0.0.1', 0), Receiver) as server:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=cert)))

        def local_endpoint(request, timeout):
            assert request.host == 'api.telegram.org'
            request.full_url = f'https://localhost:{server.server_port}' + request.selector
            return client.open(request, timeout=timeout)

        h.urllib = SimpleNamespace(request=SimpleNamespace(Request=urllib.request.Request, urlopen=local_endpoint),
                                   error=urllib.error)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            h.run_telegram_backup(force=True)
        finally:
            server.shutdown()
            worker.join()
    assert len(packets) == 1 and packets[0].startswith(h.TELEGRAM_MAGIC)
    h.TELEGRAM_BACKUP.unlink()
    h.SECRET_KEY.write_text('other-host')
    h.PASSWD.write_text('')
    h.META.write_text('{"users":{}}')
    result = upload(h, packets[0], SECRET)
    h.sys.argv = jobs[-1][-3:]
    h.main()
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['id'] == result['restore_id'] and status['phase'] == 'restored'
    assert h.users_list() == {'alice': 'alice:*:test-alice'}
