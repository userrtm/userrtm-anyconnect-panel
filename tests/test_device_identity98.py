"""Isolated enrollment and real OpenSSL validation. No panel or VPN required."""
import base64
import importlib.util
import os
import re
import sqlite3
import ssl
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


SPEC = importlib.util.spec_from_file_location('identity98', Path(__file__).resolve().parents[1]
                                             / 'scripts/device-identity.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)
USER, GEN, NEXT = 'Lab_Test-4', 'a' * 64, 'b' * 64
PWD = 'test-import-code-for-lab-only'
LABEL = 'Çalışma telefonu'


@pytest.fixture
def inventory(tmp_path):
    return m.DeviceStore(tmp_path / 'inventory')


def issue(inventory, **extra):
    fields = dict(username=USER, generation=GEN, label=LABEL, password=PWD, limit=3)
    return inventory.issue(**{**fields, **extra})


def load_package(row):
    return pkcs12.load_key_and_certificates(base64.b64decode(row['pkcs12'], validate=True), PWD.encode())


def test_no_side_effects_for_nonparticipants(inventory):
    assert inventory.list_devices(USER, GEN) == []
    assert inventory.access_bundle({USER: GEN}) == {'ca': '', 'count': 0}
    assert not inventory.revoke(USER, GEN, '1' * 40)
    assert inventory.revoke_account(USER, GEN) == 0
    assert not inventory.root.exists()


def test_private_delivery_and_identity(inventory):
    issued = issue(inventory)
    public = dict(issued)
    payload = base64.b64decode(public.pop('pkcs12'), validate=True)
    for wrong in (None, b'', b'wrong'):
        with pytest.raises(ValueError):
            pkcs12.load_key_and_certificates(payload, wrong)
    key, cert, (ca,) = load_package(issued)
    assert key.public_key().public_numbers() == cert.public_key().public_numbers()
    assert cert.public_key().public_numbers() != ca.public_key().public_numbers()
    assert cert.issuer == ca.subject == ca.issuer
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == USER
    assert cert.subject.get_attributes_for_oid(NameOID.ORGANIZATIONAL_UNIT_NAME)[0].value == 'ac98-' + issued['id']
    assert re.fullmatch('UserrTM-[A-Za-z0-9_-]{24}', ca.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value)
    assert re.fullmatch(r'[0-9a-f]{40}', issued['id'])
    assert int(issued['id'], 16) == ca.serial_number != cert.serial_number
    assert public['expires_at'] - public['created_at'] == 90 * 86400
    for c, issuer in ((cert, False), (ca, True)):
        assert c.extensions.get_extension_for_class(x509.BasicConstraints).value == x509.BasicConstraints(
            ca=issuer, path_length=0 if issuer else None)
        assert c.extensions.get_extension_for_class(x509.KeyUsage).value.key_cert_sign is issuer
        assert list(c.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value) == [ExtendedKeyUsageOID.CLIENT_AUTH]
    assert inventory.list_devices(USER, GEN) == [public]
    assert inventory.access_bundle({USER: GEN}) == {
        'ca': ca.public_bytes(serialization.Encoding.PEM).decode(), 'count': 1}
    assert inventory.root.stat().st_mode & 0o777 == 0o700
    assert list(inventory.root.iterdir()) == [inventory.path]
    data = inventory.path.read_bytes()
    assert inventory.path.stat().st_mode & 0o777 == 0o600
    assert PWD.encode() not in data and payload not in data and issued['pkcs12'].encode() not in data
    assert key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()) not in data
    assert b'PRIVATE KEY' not in data


def test_real_openssl_trust_is_per_device_and_per_gateway(inventory, tmp_path):
    first = issue(inventory)
    second = issue(inventory, label='Planşet')
    other = issue(inventory, username='Other', generation=NEXT)
    _, cert, _ = load_package(first)
    _, other_cert, _ = load_package(other)

    def trusted(c, grants, purpose='sslclient'):
        anchors = tmp_path / 'gateway-ca.pem'
        anchors.write_text(inventory.access_bundle(grants)['ca'])
        result = subprocess.run(['openssl', 'verify', '-purpose', purpose, '-CAfile', str(anchors)],
                                input=c.public_bytes(serialization.Encoding.PEM), capture_output=True, timeout=5)
        return result.returncode == 0

    assert trusted(cert, {USER: GEN})
    assert not trusted(cert, {USER: GEN}, 'sslserver')
    assert not trusted(cert, {'Other': NEXT})
    assert not trusted(other_cert, {USER: GEN})
    assert trusted(other_cert, {USER: GEN, 'Other': NEXT})
    assert inventory.access_bundle({USER: GEN, 'Other': NEXT}) == inventory.access_bundle({'Other': NEXT, USER: GEN})
    assert inventory.access_bundle({USER: GEN, 'Other': NEXT})['count'] == 3
    assert not inventory.revoke('Other', NEXT, first['id'])
    assert not inventory.revoke(USER, NEXT, first['id'])
    assert inventory.revoke(USER, GEN, first['id'])
    assert not inventory.revoke(USER, GEN, first['id'])
    assert not trusted(cert, {USER: GEN, 'Other': NEXT})
    assert trusted(load_package(second)[1], {USER: GEN})
    assert inventory.revoke_account(USER, GEN) == 1
    assert inventory.revoke_account(USER, GEN) == 0
    assert inventory.access_bundle({USER: GEN}) == {'ca': '', 'count': 0}
    assert trusted(other_cert, {'Other': NEXT})


def _memory_chain(context, key, certificate):
    # SSLContext requires a filename. Load test identities entirely from
    # memory, including the ephemeral test gateway, without writing keys.
    with os.fdopen(os.memfd_create('ac98-test'), 'wb') as stream:
        stream.write(certificate.public_bytes(serialization.Encoding.PEM))
        stream.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
        stream.flush()
        context.load_cert_chain(f'/proc/self/fd/{stream.fileno()}')


@pytest.mark.parametrize('version', [ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3])
def test_mutual_tls_on_new_gateway_and_after_revocation(inventory, version):
    # A synthetic gateway and phone use real TLS engines over memory BIOs.
    # Both directions validate certificates, with a different context for
    # each handshake. No remembered SSL session may mask an expired grant.
    gateway_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'lab.invalid')])
    now = datetime.now(timezone.utc)
    gateway_cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                    .serial_number(x509.random_serial_number()).public_key(gateway_key.public_key())
                    .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=1))
                    .add_extension(x509.SubjectAlternativeName([x509.DNSName('lab.invalid')]), critical=False)
                    .sign(gateway_key, hashes.SHA256()))
    enrollment = issue(inventory)
    key, cert, _ = load_package(enrollment)
    issue(inventory, username='Other', generation=NEXT)

    def connect(grants):
        gateway = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        gateway.verify_mode = ssl.CERT_REQUIRED
        gateway.load_verify_locations(cadata=inventory.access_bundle(grants)['ca'])
        _memory_chain(gateway, gateway_key, gateway_cert)
        phone = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        phone.load_verify_locations(cadata=gateway_cert.public_bytes(serialization.Encoding.PEM).decode())
        _memory_chain(phone, key, cert)
        for context in (gateway, phone):
            context.minimum_version = context.maximum_version = version
        up, down = ssl.MemoryBIO(), ssl.MemoryBIO()
        client = phone.wrap_bio(down, up, server_hostname='lab.invalid')
        server = gateway.wrap_bio(up, down, server_side=True)
        ready = set()
        for _ in range(10):
            for peer in (client, server):
                if peer not in ready:
                    try:
                        peer.do_handshake()
                    except ssl.SSLWantReadError:
                        continue
                    ready.add(peer)
            if len(ready) == 2:
                assert server.getpeercert(binary_form=True) == cert.public_bytes(serialization.Encoding.DER)
                client.write(b'lab')
                assert server.read(3) == b'lab'
                return
        pytest.fail('TLS handshake stalled')

    connect({USER: GEN})
    with pytest.raises(ssl.SSLCertVerificationError):
        connect({'Other': NEXT})
    connect({'Other': NEXT, USER: GEN})
    assert inventory.revoke(USER, GEN, enrollment['id'])
    with pytest.raises(ssl.SSLCertVerificationError):
        connect({'Other': NEXT, USER: GEN})


def test_recreated_username_cannot_inherit_old_trust(inventory):
    old = issue(inventory, limit=1)
    assert inventory.list_devices(USER, NEXT) == []
    assert not inventory.access_bundle({USER: NEXT})['ca']
    new = issue(inventory, generation=NEXT, limit=1)
    assert old['id'] != new['id']
    assert not inventory.access_bundle({USER: GEN})['ca']
    assert inventory.revoke_account(USER, GEN) == 0
    assert inventory.list_devices(USER, NEXT)[0]['id'] == new['id']


def test_expired_identity_releases_its_slot(inventory, monkeypatch):
    old = issue(inventory, days=1, limit=1)
    with pytest.raises(m.DeviceError, match='limit'):
        issue(inventory, limit=1)
    monkeypatch.setattr(m.time, 'time', lambda: old['expires_at'])
    assert not inventory.list_devices(USER, GEN)
    assert not inventory.access_bundle({USER: GEN})['ca']
    assert issue(inventory, limit=1)['id'] != old['id']


@pytest.mark.parametrize('bad', [
    {'limit': 0}, {'limit': 11}, {'limit': True}, {'days': 0}, {'days': 366}, {'days': 1.5},
    {'username': '../bad'}, {'username': 'a' * 33}, {'generation': None}, {'generation': 'z' * 64},
    {'label': ' '}, {'label': 'a' * 65}, {'label': 'a\n'}, {'label': 'a\u202eb'},
    {'password': ''}, {'password': 'p' * 15}, {'password': 'x' * 129}, {'password': 'p' * 16 + '\x00'},
])
def test_invalid_input_rejected_before_registration(inventory, bad):
    with pytest.raises(m.DeviceError):
        issue(inventory, **bad)
    assert not inventory.root.exists()


@pytest.mark.parametrize('bad_der', [True, False])
def test_corrupt_row_does_not_break_other_accounts(inventory, bad_der):
    bad = issue(inventory)
    good = issue(inventory, username='Other', generation=NEXT, label='iPhone 📱')
    with sqlite3.connect(inventory.path) as db:
        data = db.execute('SELECT issuer FROM devices WHERE id = ?', (bad['id'],)).fetchone()[0]
        damaged = b'not DER' if bad_der else data[:-1] + bytes([data[-1] ^ 1])
        db.execute('UPDATE devices SET issuer = ? WHERE id = ?', (damaged, bad['id']))
    assert inventory.list_devices(USER, GEN) == []
    assert inventory.access_bundle({USER: GEN, 'Other': NEXT}) == inventory.access_bundle({'Other': NEXT})
    assert inventory.list_devices('Other', NEXT)[0]['id'] == good['id']
    assert issue(inventory, limit=1)['id'] != bad['id']


def test_failure_rolls_back_old_generation(inventory):
    old = issue(inventory)
    with sqlite3.connect(inventory.path) as db:
        db.execute("CREATE TRIGGER simulate_error BEFORE INSERT ON devices "
                   "BEGIN SELECT RAISE(ABORT, 'disk full'); END;")
    with pytest.raises(m.DeviceError):
        issue(inventory, generation=NEXT)
    assert not inventory.list_devices(USER, NEXT)
    assert inventory.list_devices(USER, GEN)[0]['id'] == old['id']


def test_parallel_enrollments_cannot_exceed_limit(inventory, monkeypatch):
    barrier = threading.Barrier(3)
    original = m._credential

    def compete(*args):
        barrier.wait(timeout=10)
        return original(*args)

    def enroll(index):
        try:
            return issue(inventory, limit=1, label=f'Device {index}')['id']
        except m.DeviceError as exc:
            assert str(exc) == 'Device limit reached.'
            return None

    monkeypatch.setattr(m, '_credential', compete)
    with ThreadPoolExecutor(max_workers=3) as pool:
        success = [x for x in pool.map(enroll, range(3)) if x]
    assert success == [x['id'] for x in inventory.list_devices(USER, GEN)]
    assert len(success) == 1


@pytest.mark.parametrize('unsafe', ['directory', 'permissions', 'symlink', 'hardlink', 'sidecar'])
def test_reject_unsafe_paths(inventory, tmp_path, unsafe):
    victim = tmp_path / 'unrelated'
    victim.write_bytes(b'protected')
    victim.chmod(0o600)
    if unsafe == 'directory':
        inventory.root.symlink_to(tmp_path)
    else:
        inventory.root.mkdir(mode=0o700)
        if unsafe == 'permissions':
            inventory.root.chmod(0o755)
        elif unsafe == 'symlink':
            inventory.path.symlink_to(victim)
        elif unsafe == 'hardlink':
            os.link(victim, inventory.path)
        elif unsafe == 'sidecar':
            Path(str(inventory.path) + '-journal').symlink_to(victim)
    with pytest.raises(m.DeviceError):
        issue(inventory)
    assert victim.read_bytes() == b'protected'
