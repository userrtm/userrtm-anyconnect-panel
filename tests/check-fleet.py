"""One real ocserv per server, two HTTPS node hooks and concurrent account logins.

Only the disposable namespace is used. Service paths and the helper process
boundary are adapted to the test directory. The server, client, hook, request,
Flask endpoint, locking and admission decisions run without stubbed responses.
"""
import hashlib
import json
import os
import runpy
import secrets
import sqlite3
import subprocess as sp
import sys
import tempfile
import threading
import time
from pathlib import Path
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
CHILDREN = []


def child(args, log, data=None):
    with log.open('wb') as out:
        p = sp.Popen(args, stdout=out, stderr=sp.STDOUT, stdin=sp.PIPE)
    CHILDREN.append(p)
    if data:
        p.stdin.write(data)
    p.stdin.close()
    return p


def until(predicate, label):
    for _ in range(150):
        if predicate():
            return
        time.sleep(.1)
    raise RuntimeError(label)


def install(directory):
    os.environ.update(PANEL_SECRET_KEY=secrets.token_hex(32), PANEL_DB=str(directory/'panel.db'))
    sys.path.insert(0, str(ROOT))
    import app
    password = secrets.token_hex(20).encode() + b'\n'
    sp.run(['ocpasswd', '-c', directory/'ocpasswd', '--', 'fixture'], input=password * 2, check=True)
    sp.run(['openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '1',
            '-subj', '/CN=localhost', '-addext', 'subjectAltName=IP:127.0.0.1,DNS:localhost',
            '-keyout', directory/'key.pem', '-out', directory/'cert.pem'], capture_output=True, check=True)
    (directory/"cert.pem").chmod(0o644)
    keys = [secrets.token_hex(12) + '.' + secrets.token_urlsafe(32) for _ in range(2)]
    nodes = {key[:24]: {'admission': True, 'token_digest': hashlib.sha256(key[25:].encode()).hexdigest()}
             for key in keys}
    (directory/'nodes.json').write_text(json.dumps({'nodes': nodes, 'admission': {'epoch': '', 'slots': {}}}))
    (directory/'users.json').write_text(json.dumps({'users': {'fixture': {'max_same_clients': 10}}}))
    helper = directory/'helper'
    helper.write_text((ROOT/'helper/ocserv-panel-helper').read_text() + f"""
NODES = Path('{directory}/nodes.json')
CUSTOMER_LOCK = Path('{directory}/account.lock')
META = Path('{directory}/users.json')
PASSWD = Path('{directory}/ocpasswd')
""")
    h = runpy.run_path(str(helper))
    h['set_connection_limit'].__globals__['USER_CONFIG_DIR'] = directory/'limits'
    h['set_connection_limit']('fixture', 10)
    app.helper = h['locked_action']
    gate = make_server('127.0.0.1', 8443, app.app, threaded=True,
                       ssl_context=(str(directory/'cert.pem'), str(directory/'key.pem')))
    threading.Thread(target=gate.serve_forever, daemon=True).start()
    for i in range(3):
        site = directory/str(i)
        site.mkdir(mode=0o700)
        # Allow the unprivileged worker to reach the protected sec-mod socket.
        site.chmod(0o711)
        if i:
            (site/'node.json').write_text(json.dumps({'panel': 'https://127.0.0.1:8443',
                                                     'admission': True, 'key': keys[i-1]}))
            (site/'snapshot.json').write_text(json.dumps({'accounts': h['node_accounts']()[0],
                                                         'deadline': time.monotonic()+3600}))
        (site/'agent').write_text((ROOT/'scripts/node-agent.py').read_text() + f"""
CONFIG = Path('{site}/node.json')
SNAPSHOT = Path('{site}/snapshot.json')
os.environ['SSL_CERT_FILE'] = '{directory}/cert.pem'
""")
        traffic = (ROOT/'helper/panel-traffic').read_text()
        start = traffic.index('if __name__ == "__main__":')
        hook = site/'hook'
        hook.write_text(traffic[:start]+f"""
NODE_CONFIG = Path('{site}/node.json')
NODE_AGENT = '{site}/agent'
NODE_REGISTRY = Path('{directory}/nodes.json')
PANEL_HELPER = '{directory}/helper'
GRANTS = Path('{site}/grants')
DB = Path('{site}/traffic.db')
CONFIG = Path('{site}/ocserv.conf')
""" + traffic[start:])
        hook.chmod(0o700)
        conf = site/'ocserv.conf'
        conf.write_text(f"""auth = "plain[passwd={directory}/ocpasswd]"
listen-host = 127.0.0.1
tcp-port = {4443+i}
udp-port = {4443+i}
socket-file = {site}/socket
run-as-user = nobody
run-as-group = nogroup
device = fleet{i}vpn
ipv4-network = 10.77.{i}.0/24
server-cert = {directory}/cert.pem
server-key = {directory}/key.pem
config-per-user = {directory}/limits/
max-clients = 100
max-same-clients = 1
connect-script = {hook}
disconnect-script = {hook}
route = default
dns = 10.77.{i}.1
""")
        child(['ocserv', '-f', '-d', '2', '-c', conf, '-p', site/'pid'], site/'server.log')
    time.sleep(1)
    assert all(c.poll() is None for c in CHILDREN)
    return gate, password


def exercise(directory):
    gate, password = install(directory)

    def launch(index, site, *options):
        return child(['openconnect', '--protocol=anyconnect', '--user=fixture', '--non-inter',
                      '--passwd-on-stdin', '--cafile', directory/'cert.pem', '--script=/bin/true',
                      f'--interface=lab{index}', *options, f'https://127.0.0.1:{4443+site}'],
                     directory/f'{index}.log', password)

    def active(i):
        return 'Established DTLS connection' in (directory/f'{i}.log').read_text(errors='replace')

    def counts():
        slots = json.loads((directory/'nodes.json').read_text())['admission']['slots']
        return {source: sum(not x.get('released') for x in users.get('fixture', {}).values())
                for source, users in slots.items()}

    # Race for the last slot across all three servers. None reaches ten locally.
    attempts = [launch(i, i % 3) for i in range(12)]
    until(lambda: all(active(i) or p.poll() is not None for i,p in enumerate(attempts)), 'login timeout')
    time.sleep(.5)
    connected = [i for i,p in enumerate(attempts) if active(i) and p.poll() is None]
    print('Real Linux connections:', len(connected), 'durable slot counts:', sorted(counts().values()), flush=True)
    assert len(connected) == 10 and sum(counts().values()) == 10 and len(counts()) == 3
    assert all(v >= 2 for v in counts().values())
    victim = next(i for i in connected if i % 3 == 1)
    attempts[victim].terminate()
    attempts[victim].wait(timeout=8)
    until(lambda: sum(counts().values()) == 9, 'missing release from node 1')
    # A Linux client with an explicit test UA exercises ocserv's real hook.
    # This is not a physical Android device.
    retry = launch(12, 2, '--useragent=OpenConnect (Linux; Android 15; Lab Phone Build/TEST)')
    until(lambda: active(12), 'node 2 could not claim a released slot')
    assert retry.poll() is None and sum(counts().values()) == 10
    with sqlite3.connect(directory/'2'/'traffic.db') as db:
        models = [row[0] for row in db.execute(
            "SELECT model FROM active_devices WHERE username='fixture'")]
    assert models.count('Lab Phone') == 1 and all(not model or model == 'Lab Phone' for model in models)
    print('OpenConnect test UA model recorded for one session only.', flush=True)
    print('Both excess logins refused. Released node 1 slot reused on node 2.', flush=True)
    gate.shutdown()
    gate.server_close()
    for i in connected:
        if i != victim:
            assert attempts[i].poll() is None


if __name__ == '__main__':
    assert sp.check_output(['ip','netns','identify'], text=True).strip() == 'userrtm-fleet-test'
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        base.chmod(0o711)
        try:
            exercise(base)
        except Exception:
            for log in sorted(base.glob('*/server.log')) + [base/'0.log', base/'1.log']:
                if log.exists():
                    messages = [s for s in log.read_text(errors='replace').splitlines()
                                if any(k in s.lower() for k in ('error','failed','refused','script','invalid','cannot','denied'))
                                and not any(k in s.lower() for k in ('cookie','token','password'))]
                    print(log.name, messages[-5:])
            raise
        finally:
            for p in reversed(CHILDREN):
                if p.poll() is None:
                    p.terminate()
            for p in CHILDREN:
                try:
                    p.wait(timeout=3)
                except sp.TimeoutExpired:
                    p.kill()
