"""Issue one mobile VPN identity per enrollment. Only public issuers persist.

The caller authenticates the account and checks its current generation under
the customer lock. It must supply a fresh grant map for EACH gateway and
replace its entire trust bundle on synchronization, including empty bundles.
Never install these issuers as system-wide trust anchors.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import stat
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


class DeviceError(ValueError):
    """Public error without credential, device label or database details."""


def _account(username, generation):
    if not (isinstance(username, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,32}', username)
            and isinstance(generation, str) and re.fullmatch(r'[0-9a-f]{64}', generation)):
        raise DeviceError('Invalid device account.')


def _label(value):
    if not isinstance(value, str) or len(value) > 64 or any(
            unicodedata.category(c).startswith('C') for c in value):
        raise DeviceError('Invalid device name.')
    value = unicodedata.normalize('NFC', value.strip())
    if not value:
        raise DeviceError('Invalid device name.')
    return value


def _issuer(username, generation, device_id, issued, expires):
    # Keep CA names short for TLS CertificateRequest and avoid disclosing
    # usernames or account generations in gateways' public acceptable-CA lists.
    fields = f'{username}:{generation}:{device_id}:{issued}:{expires}'.encode('ascii')
    suffix = base64.urlsafe_b64encode(hashlib.sha256(fields).digest()[:18]).decode('ascii')
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'UserrTM-' + suffix)])


def _credential(username, generation, label, password, now, expires):
    serial = x509.random_serial_number()
    device_id = f'{serial:040x}'
    issuer = _issuer(username, generation, device_id, now, expires)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, username),
        x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, 'ac98-' + device_id),
    ])
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    client_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    authority = x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key())

    def sign(name, key, number, is_ca):
        public = key.public_key()
        usage = x509.KeyUsage(digital_signature=not is_ca, content_commitment=False,
                              key_encipherment=False, data_encipherment=False, key_agreement=False,
                              key_cert_sign=is_ca, crl_sign=is_ca, encipher_only=False, decipher_only=False)
        return (x509.CertificateBuilder().subject_name(name).issuer_name(issuer)
                .public_key(public).serial_number(number)
                .not_valid_before(datetime.fromtimestamp(now - 300, timezone.utc))
                .not_valid_after(datetime.fromtimestamp(expires, timezone.utc))
                .add_extension(x509.BasicConstraints(ca=is_ca, path_length=0 if is_ca else None), critical=True)
                .add_extension(usage, critical=True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), critical=False)
                .add_extension(authority, critical=False)
                .sign(ca_key, hashes.SHA256()))

    issuer_cert = sign(issuer, ca_key, serial, True)
    client_cert = sign(subject, client_key, x509.random_serial_number(), False)
    # The PKCS#12 friendlyName is a BMPString. Preserve the full UI label
    # in the database even when it contains a non-BMP glyph.
    friendly = ''.join(c for c in label if ord(c) <= 0xffff).strip() or 'UserrTM'
    package = pkcs12.serialize_key_and_certificates(
        friendly.encode('utf-8'), client_key, client_cert, [issuer_cert],
        serialization.BestAvailableEncryption(password.encode('ascii')))
    return device_id, issuer_cert.public_bytes(serialization.Encoding.DER), base64.b64encode(package).decode('ascii')


def _safe_file(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600)


class DeviceStore:
    """A private directory with one transactional public-issuer inventory."""

    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / 'devices.sqlite3'

    def _ready(self, create):
        if create:
            self.root.mkdir(mode=0o700, exist_ok=True)
        try:
            info = self.root.lstat()
        except FileNotFoundError:
            return False
        if not (stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
                and stat.S_IMODE(info.st_mode) == 0o700):
            raise DeviceError('Unsafe device directory.')
        if create:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            return False
        if not _safe_file(info):
            raise DeviceError('Unsafe device inventory.')
        for suffix in ('-wal', '-shm', '-journal'):
            try:
                side = self.path.with_name(self.path.name + suffix).lstat()
            except FileNotFoundError:
                continue
            if not _safe_file(side):
                raise DeviceError('Unsafe device inventory.')
        return True

    @contextmanager
    def _connection(self, *, write=False, create=False):
        db = None
        try:
            if not self._ready(create):
                yield None
                return
            db = sqlite3.connect(self.path.absolute().as_uri() + '?mode=rw', uri=True, timeout=5)
            db.row_factory = sqlite3.Row
            db.text_factory = lambda raw: raw.decode('utf-8', 'surrogateescape')
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('PRAGMA foreign_keys = ON')
            db.execute('PRAGMA synchronous = FULL')
            with db:
                if write:
                    db.execute('BEGIN IMMEDIATE')
                if create:
                    db.execute('CREATE TABLE IF NOT EXISTS devices ('
                               'id TEXT PRIMARY KEY NOT NULL, username TEXT NOT NULL, generation TEXT NOT NULL, '
                               'label TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, '
                               'issuer BLOB NOT NULL)')
                    db.execute('CREATE INDEX IF NOT EXISTS by_user ON devices(username, generation)')
                yield db
        except (sqlite3.Error, OSError):
            raise DeviceError('Device inventory unavailable.') from None
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def _records(db, accounts, now, username=None):
        if db is None or not accounts:
            return
        sql = 'SELECT * FROM devices WHERE expires_at > ?'
        params = [now]
        if username is not None:
            sql += ' AND username = ?'
            params.append(username)
        for row in db.execute(sql + ' ORDER BY id', params):
            name, generation = row['username'], row['generation']
            if accounts.get(name) != generation:
                continue
            try:
                _account(name, generation)
                identifier = row['id']
                created, expires = row['created_at'], row['expires_at']
                if (not re.fullmatch(r'[0-9a-f]{40}', identifier) or type(created) is not int
                        or type(expires) is not int or not 0 < expires - created <= 365 * 86400
                        or created > now + 300 or not isinstance(row['issuer'], bytes)
                        or len(row['issuer']) > 4096):
                    continue
                issuer = x509.load_der_x509_certificate(row['issuer'])
                if (issuer.serial_number != int(identifier, 16)
                        or issuer.subject != _issuer(name, generation, identifier, created, expires)
                        or issuer.subject != issuer.issuer):
                    continue
                public = issuer.public_key()
                if not isinstance(public, rsa.RSAPublicKey) or public.key_size != 2048:
                    continue
                # Even a damaged but parseable DER value must not poison
                # the entire trust update when it reaches a remote gateway.
                public.verify(issuer.signature, issuer.tbs_certificate_bytes, padding.PKCS1v15(), hashes.SHA256())
                item = {'id': identifier, 'label': _label(row['label']),
                        'created_at': created, 'expires_at': expires}
            except (TypeError, ValueError, InvalidSignature, UnsupportedAlgorithm):
                # Broken rows are neither trusted nor counted against other devices.
                continue
            yield item, issuer

    def list_devices(self, username, generation):
        _account(username, generation)
        with self._connection() as db:
            return [d for d, _ in self._records(db, {username: generation}, int(time.time()), username)]

    @staticmethod
    def _options(password, limit, days, *, subscription=False):
        if not isinstance(password, str) or not re.fullmatch(r'[!-~]{16,128}', password):
            raise DeviceError('Invalid device import password.')
        if ((not subscription and (type(limit) is not int or not 1 <= limit <= 10))
                or type(days) is not int or not 1 <= days <= 365):
            raise DeviceError('Invalid device limit or lifetime.')

    def issue(self, username, generation, label, password, limit, *, days=90,
              subscription=False, customer_subscription=False):
        # The privileged helper has already bound the personal link to the
        # current account. Keep the two enrollment policies disjoint.
        if (type(subscription) is not bool or type(customer_subscription) is not bool
                or (subscription and (username != 'Userrtm' or limit is not None))
                or (customer_subscription and (username == 'Userrtm' or limit is not None))):
            raise DeviceError('Invalid subscription enrollment.')
        subscription = subscription or customer_subscription
        _account(username, generation)
        label = _label(label)
        self._options(password, limit, days, subscription=subscription)
        # Initialize under the writer lock so competing first enrollments
        # cannot observe an empty schema. Do not hold it during key generation.
        with self._connection(write=True, create=True) as db:
            if not subscription and sum(1 for _ in self._records(
                    db, {username: generation}, int(time.time()), username)) >= limit:
                raise DeviceError('Device limit reached.')
        now = int(time.time())
        expires = now + days * 86400
        identifier, issuer, package = _credential(username, generation, label, password, now, expires)
        with self._connection(write=True, create=True) as db:
            if not subscription:
                db.execute('DELETE FROM devices WHERE username = ? AND (generation <> ? OR expires_at <= ?)',
                           (username, generation, now))
                if sum(1 for _ in self._records(db, {username: generation}, now, username)) >= limit:
                    raise DeviceError('Device limit reached.')
            # A later reassignment can place every registered device on one
            # gateway. Never commit an inventory above its TLS CA name budget.
            if db.execute('SELECT COUNT(*) FROM devices WHERE expires_at > ?', (now,)).fetchone()[0] >= 640:
                raise DeviceError('Device gateway capacity reached.')
            db.execute('INSERT INTO devices(id, username, generation, label, created_at, expires_at, issuer)'
                       ' VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (identifier, username, generation, label, now, expires, issuer))
        return {'id': identifier, 'label': label, 'created_at': now, 'expires_at': expires, 'pkcs12': package}

    def _target(self, db, username, generation, device_id, limit, now):
        if not isinstance(device_id, str) or not re.fullmatch(r'[0-9a-f]{40}', device_id):
            raise DeviceError('Invalid device identifier.')
        if type(limit) is not int or not 1 <= limit <= 10:
            raise DeviceError('Invalid device limit.')
        items = {d['id']: d for d, _ in self._records(db, {username: generation}, now, username)}
        if device_id not in items or len(items) > limit:
            raise DeviceError('Device replacement unavailable.')
        return items[device_id]

    @staticmethod
    def _pending_table(db):
        # A legacy registry is usable without running a migration on startup.
        return db is not None and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pending_replacements'").fetchone()

    def prepare_replacement(self, username, generation, device_id, password, limit, *, days=365):
        """Stage a single public issuer, leaving all trusted devices intact.

        The helper must first authorize this exact old ID under its customer
        lock. Device labels, IP addresses and handset models are not proof.
        """
        _account(username, generation)
        self._options(password, limit, days)
        with self._connection() as db:
            prior = self._target(db, username, generation, device_id, limit, int(time.time()))
        now = int(time.time())
        expires = now + days * 86400
        label = prior['label']
        identifier, issuer, package = _credential(username, generation, label, password, now, expires)
        ticket = secrets.token_hex(32)
        proof = hmac.digest(bytes.fromhex(ticket), device_id.encode('ascii') + issuer, 'sha256')
        with self._connection(write=True) as db:
            current = int(time.time())
            if (not 0 <= current - now < 600 or
                    self._target(db, username, generation, device_id, limit, current) != prior):
                raise DeviceError('Device replacement unavailable.')
            # The active table is the only source of trust. One pending entry per
            # account, invalidated on a new preparation, revocation or deletion.
            db.execute('CREATE TABLE IF NOT EXISTS pending_replacements ('
                       'username TEXT NOT NULL, generation TEXT NOT NULL, '
                       'old_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE, '
                       'new_id TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, '
                       'issuer BLOB NOT NULL, proof BLOB NOT NULL, PRIMARY KEY(username, generation))')
            db.execute('DELETE FROM pending_replacements WHERE created_at <= ?', (current - 600,))
            db.execute('INSERT OR REPLACE INTO pending_replacements '
                       '(username, generation, old_id, new_id, created_at, expires_at, issuer, proof) '
                       'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                       (username, generation, device_id, identifier, now, expires, issuer, proof))
        return {'id': identifier, 'label': label, 'created_at': now, 'expires_at': expires,
                'pkcs12': package, 'ticket': ticket}

    def cancel_replacement(self, username, generation):
        _account(username, generation)
        with self._connection(write=True) as db:
            if not self._pending_table(db):
                return False
            return db.execute('DELETE FROM pending_replacements WHERE username=? AND generation=?',
                              (username, generation)).rowcount == 1

    def confirm_replacement(self, username, generation, device_id, ticket, limit):
        """Swap only the selected grant once, after explicit import confirmation."""
        _account(username, generation)
        if not isinstance(ticket, str) or not re.fullmatch(r'[0-9a-f]{64}', ticket):
            raise DeviceError('Invalid device confirmation.')
        with self._connection(write=True) as db:
            now = int(time.time())
            prior = self._target(db, username, generation, device_id, limit, now)
            if not self._pending_table(db):
                raise DeviceError('Device replacement unavailable.')
            pending = db.execute('SELECT * FROM pending_replacements '
                                 'WHERE username=? AND generation=? AND old_id=?',
                                 (username, generation, device_id)).fetchone()
            if (not pending or type(pending['created_at']) is not int or
                    not 0 <= now - pending['created_at'] < 600 or
                    not isinstance(pending['issuer'], bytes) or len(pending['issuer']) > 4096 or
                    not isinstance(pending['proof'], bytes) or not hmac.compare_digest(
                        pending['proof'], hmac.digest(bytes.fromhex(ticket),
                                                      device_id.encode('ascii') + pending['issuer'], 'sha256'))):
                raise DeviceError('Device replacement unavailable.')
            # Deleting this row consumes the pending proof via ON DELETE CASCADE.
            # Any failure restores both rows. No reader sees a gap or a 7th grant.
            if db.execute('DELETE FROM devices WHERE username=? AND generation=? AND id=?',
                          (username, generation, device_id)).rowcount != 1:
                raise DeviceError('Device replacement unavailable.')
            identifier = pending['new_id']
            db.execute('INSERT INTO devices(id, username, generation, label, created_at, expires_at, issuer)'
                       ' VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (identifier, username, generation, prior['label'], pending['created_at'],
                        pending['expires_at'], pending['issuer']))
            # Apply the same validity checks used by gateway synchronization
            # before committing, including issuer signature and account binding.
            self._target(db, username, generation, identifier, limit, now)
        return {'id': identifier}

    def revoke(self, username, generation, device_id):
        _account(username, generation)
        if not isinstance(device_id, str) or not re.fullmatch(r'[0-9a-f]{40}', device_id):
            raise DeviceError('Invalid device identifier.')
        with self._connection(write=True) as db:
            return db is not None and db.execute(
                'DELETE FROM devices WHERE username = ? AND generation = ? AND id = ?',
                (username, generation, device_id)).rowcount == 1

    def revoke_account(self, username, generation):
        _account(username, generation)
        with self._connection(write=True) as db:
            return 0 if db is None else db.execute(
                'DELETE FROM devices WHERE username = ? AND generation = ?',
                (username, generation)).rowcount

    def access_bundle(self, accounts):
        if not isinstance(accounts, dict):
            raise DeviceError('Invalid gateway grants.')
        with self._connection() as db:
            entries = [ca.public_bytes(serialization.Encoding.PEM).decode('ascii')
                       for _, ca in self._records(db, accounts, int(time.time()))]
        return {'ca': ''.join(entries), 'count': len(entries)}
