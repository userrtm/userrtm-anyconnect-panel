"""Restoring an explicitly authorized slot must not affect any other grant."""
import base64
import re
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.hazmat.primitives import serialization
from test_device_identity98 import GEN, NEXT, PWD, USER, issue, load_package, m


@pytest.fixture
def store(tmp_path):
    return m.DeviceStore(tmp_path / 'inventory')


def prepare(store, old, limit=6):
    return store.prepare_replacement(USER, GEN, old['id'], PWD, limit)


def confirm(store, old, new, limit=6):
    return store.confirm_replacement(USER, GEN, old['id'], new['ticket'], limit)


def test_full_slot_import_preserves_five_identical_labels_and_other_account(store, tmp_path):
    phones = [issue(store, limit=6) for _ in range(6)]
    other = issue(store, username='Other', generation=NEXT)
    before = store.list_devices(USER, GEN)
    grants = {USER: GEN, 'Other': NEXT}

    def accepted(devices):
        anchors = tmp_path / 'public.pem'
        anchors.write_text(store.access_bundle(grants)['ca'])
        return [subprocess.run(
            ['openssl', 'verify', '-purpose', 'sslclient', '-CAfile', str(anchors)],
            input=load_package(row)[1].public_bytes(serialization.Encoding.PEM),
            capture_output=True, timeout=5).returncode == 0 for row in devices]

    original = store.access_bundle(grants)
    target = phones[3]
    new = prepare(store, target)
    assert new['id'] != target['id'] and new['label'] == target['label']
    assert new['expires_at'] - new['created_at'] == 365 * 86400
    assert re.fullmatch('[a-f0-9]{64}', new['ticket'])
    assert original == store.access_bundle(grants)
    assert before == store.list_devices(USER, GEN)
    all_certs = phones + [other, new]
    assert accepted(all_certs) == [True] * 7 + [False]
    with pytest.raises(m.DeviceError, match='limit'):
        issue(store, limit=6)
    key = load_package(new)[0]
    db_bytes = store.path.read_bytes()
    for secret in (PWD.encode(), new['ticket'].encode(), bytes.fromhex(new['ticket']),
                   new['pkcs12'].encode(), base64.b64decode(new['pkcs12']),
                   key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption())):
        assert secret not in db_bytes

    assert confirm(store, target, new) == {'id': new['id']}
    assert accepted(all_certs) == [item != target for item in all_certs]
    after = store.list_devices(USER, GEN)
    assert len(after) == 6 and store.access_bundle(grants)['count'] == 7
    assert [r for r in before if r['id'] != target['id']] == [r for r in after if r['id'] != new['id']]
    with pytest.raises(m.DeviceError):
        confirm(store, target, new)
    with sqlite3.connect(store.path) as db:
        assert not db.execute('SELECT * FROM pending_replacements').fetchall()


def test_only_authenticated_target_can_change_after_preparation(store):
    old = issue(store)
    other = issue(store)
    foreign = issue(store, username='Other', generation=NEXT)
    before = store.list_devices(USER, GEN)
    with pytest.raises(m.DeviceError):
        prepare(store, foreign)
    with pytest.raises(m.DeviceError):
        store.prepare_replacement(USER, NEXT, old['id'], PWD, 6)
    with pytest.raises(m.DeviceError):
        prepare(store, old, 1)
    new = prepare(store, old)
    for name, generation, device, ticket, limit in (
            ('Other', NEXT, foreign, new['ticket'], 6),
            (USER, NEXT, old, new['ticket'], 6),
            (USER, GEN, other, new['ticket'], 6),
            (USER, GEN, old, new['ticket'], 1),
            (USER, GEN, old, new['ticket'], True),
            (USER, GEN, old, 'f' * 64, 6),
            (USER, GEN, old, '', 6),
            (USER, GEN, old, None, 6)):
        with pytest.raises(m.DeviceError):
            store.confirm_replacement(name, generation, device['id'], ticket, limit)
    assert before == store.list_devices(USER, GEN)
    assert not store.cancel_replacement('Other', NEXT)
    assert not store.cancel_replacement(USER, NEXT)
    assert confirm(store, old, new) == {'id': new['id']}


def test_only_latest_ticket_is_valid_and_cancel_preserves_originals(store):
    first, second = issue(store), issue(store)
    before = store.list_devices(USER, GEN)
    first1 = prepare(store, first)
    first2 = prepare(store, first)
    with pytest.raises(m.DeviceError):
        confirm(store, first, first1)
    second1 = prepare(store, second)
    with pytest.raises(m.DeviceError):
        confirm(store, first, first2)
    assert store.cancel_replacement(USER, GEN)
    assert not store.cancel_replacement(USER, GEN)
    with pytest.raises(m.DeviceError):
        confirm(store, second, second1)
    assert store.list_devices(USER, GEN) == before


@pytest.mark.parametrize('age', [-1, 599, 600, 601])
def test_ticket_ten_minute_boundary_and_clock_rollback(store, monkeypatch, age):
    old = issue(store, limit=1)
    new = prepare(store, old, 1)
    monkeypatch.setattr(m.time, 'time', lambda: new['created_at'] + age)
    if age == 599:
        assert confirm(store, old, new, 1) == {'id': new['id']}
    else:
        with pytest.raises(m.DeviceError):
            confirm(store, old, new, 1)
        assert [x['id'] for x in store.list_devices(USER, GEN)] == [old['id']]


@pytest.mark.parametrize('event', ['revoke', 'revoke_account', 'expiry', 'recreated'])
def test_cannot_restore_revoked_expired_or_recreated_account(store, monkeypatch, event):
    old = issue(store, days=1)
    # Prepare shortly before expiry so the ticket alone would still be valid.
    monkeypatch.setattr(m.time, 'time', lambda: old['expires_at'] - 60)
    new = prepare(store, old)
    if event == 'revoke':
        assert store.revoke(USER, GEN, old['id'])
    elif event == 'revoke_account':
        assert store.revoke_account(USER, GEN) == 1
    elif event == 'expiry':
        monkeypatch.setattr(m.time, 'time', lambda: old['expires_at'])
    else:
        current = issue(store, generation=NEXT)
    with pytest.raises(m.DeviceError):
        confirm(store, old, new)
    assert not store.list_devices(USER, GEN)
    if event == 'recreated':
        assert [x['id'] for x in store.list_devices(USER, NEXT)] == [current['id']]


def test_atomic_rollback_on_write_failure_permits_retry(store):
    old = issue(store)
    new = prepare(store, old)
    before = store.access_bundle({USER: GEN})
    with sqlite3.connect(store.path) as db:
        db.execute("CREATE TRIGGER broken BEFORE INSERT ON devices "
                   "BEGIN SELECT RAISE(ABORT, 'disk full'); END;")
    with pytest.raises(m.DeviceError):
        confirm(store, old, new)
    assert store.access_bundle({USER: GEN}) == before
    with sqlite3.connect(store.path) as db:
        db.execute('DROP TRIGGER broken')
    assert confirm(store, old, new) == {'id': new['id']}


@pytest.mark.parametrize('column, invalid', [('issuer', b'bad'), ('proof', b'bad'),
                                             ('new_id', 'b' * 40), ('expires_at', 0)])
def test_damaged_staging_row_cannot_destroy_active_grant(store, column, invalid):
    old = issue(store)
    new = prepare(store, old)
    before = store.access_bundle({USER: GEN})
    with sqlite3.connect(store.path) as db:
        db.execute(f'UPDATE pending_replacements SET {column}=?', (invalid,))
    with pytest.raises(m.DeviceError):
        confirm(store, old, new)
    assert store.access_bundle({USER: GEN}) == before


def test_parallel_confirmation_can_swap_only_once(store):
    old = issue(store, limit=1)
    new = prepare(store, old, 1)

    def complete(_):
        try:
            return confirm(store, old, new, 1)
        except m.DeviceError:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(complete, range(6)))
    assert results.count({'id': new['id']}) == 1 and results.count(None) == 5
    assert [x['id'] for x in store.list_devices(USER, GEN)] == [new['id']]


def test_no_side_effects_for_absent_or_legacy_registries(store):
    assert not store.cancel_replacement(USER, GEN)
    with pytest.raises(m.DeviceError):
        prepare(store, {'id': '0' * 40})
    assert not store.root.exists()
    old = issue(store)
    assert not store.cancel_replacement(USER, GEN)
    with pytest.raises(m.DeviceError):
        confirm(store, old, {'ticket': '2' * 64})
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [('devices',)]


def test_revoke_during_key_generation_wins(store, monkeypatch):
    old = issue(store)
    other = issue(store)
    original = m._credential

    def during_prepare(*args):
        result = original(*args)
        assert store.revoke(USER, GEN, old['id'])
        return result

    monkeypatch.setattr(m, '_credential', during_prepare)
    with pytest.raises(m.DeviceError):
        prepare(store, old)
    assert [r['id'] for r in store.list_devices(USER, GEN)] == [other['id']]
    assert not store.cancel_replacement(USER, GEN)


def test_same_slot_remains_renewable_at_gateway_budget(store):
    old = issue(store, limit=1)
    # Mirror the count guard used by issue(). Only this synthetic customer's
    # row needs to be a real certificate to exercise the online swap.
    with sqlite3.connect(store.path) as db:
        db.executemany('INSERT INTO devices VALUES(?, ?, ?, ?, ?, ?, ?)',
                       [(f'{i:040x}', 'Other', NEXT, 'lab', old['created_at'],
                         old['expires_at'], b'fixture') for i in range(639)])
    with pytest.raises(m.DeviceError, match='capacity'):
        issue(store, limit=2)
    new = prepare(store, old, 1)
    assert confirm(store, old, new, 1) == {'id': new['id']}
    with sqlite3.connect(store.path) as db:
        assert db.execute('SELECT COUNT(*) FROM devices').fetchone()[0] == 640
        assert db.execute('SELECT COUNT(*) FROM devices WHERE username=?', ('Other',)).fetchone()[0] == 639


def test_preparation_does_not_consume_a_spare_slot(store):
    old = issue(store, limit=2)
    new = prepare(store, old, 2)
    second = issue(store, limit=2)
    assert confirm(store, old, new, 2) == {'id': new['id']}
    assert {r['id'] for r in store.list_devices(USER, GEN)} == {new['id'], second['id']}
