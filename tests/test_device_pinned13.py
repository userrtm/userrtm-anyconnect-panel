"""V15. Direct enrollment requires the current setup link and the opted-in Userrtm account.

Exercise account and setup-token checks, marker binding, locking and
the embedded device store. Only the availability of the VPN service is simulated.
"""
import base64
import os
import sqlite3
import subprocess
import time
from contextlib import closing
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from test_restore_integration import installed


NAME = 'Userrtm'
OTHER = 'userrtm'
PASSWORD = 'synthetic-vpn-password'
EXPORT = 'test-import-code-for-lab-only'


def password_hash(password):
    return subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'],
                                   input=password.encode()).decode().strip()


def inventory(h):
    # Include stale and unrelated records that a filtered list would hide.
    uri = h.device_store().path.absolute().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return {row[0]: row for row in db.execute('SELECT * FROM devices')}


@pytest.fixture
def lab(installed, monkeypatch):
    h = installed
    monkeypatch.setattr(h.os, 'geteuid', os.geteuid)
    monkeypatch.setattr(h, 'local_device_enabled', lambda: True)
    monkeypatch.setattr(h, 'refresh_local_devices', lambda: None)
    monkeypatch.setattr(h, '_activation_admin', lambda *args, **kwargs: {})
    # A case-distinct customer with the same test password is still a
    # separate principal and stays on the admin-approved enrollment path.
    users = {
        NAME: dict(profile_token='P' * 43, setup_token='S' * 43, status='active', max_same_clients=6),
        OTHER: dict(profile_token='Q' * 43, setup_token='T' * 43, status='active', max_same_clients=1),
    }
    digest = password_hash(PASSWORD)
    h.PASSWD.write_text(''.join(f'{name}:*:{digest}\n' for name in users))
    h.save_meta({'users': users})
    entries = h.users_list()
    for name, row in users.items():
        h.device_window(name, row, entries[name], set_until=0, pilot=True if name == NAME else None)
        (h.USER_CONFIG_DIR / name).write_text(f"max-same-clients = {row['max_same_clients']}\n")
    version = h.device_generation(users[NAME], entries[NAME])
    store = h.device_store()
    first = store.issue(NAME, version, 'Identical', EXPORT, 6)

    def admin(op='list', name=NAME, **extra):
        return h.locked_action(dict(op='device_' + op, username=name,
                                    expected_profile=users[name]['profile_token'], **extra))

    def issue(name=NAME, *, auth=None, **extra):
        if auth is None:
            auth = dict(direct=True) if name == NAME else dict(password=PASSWORD)
        fields = dict(op='device_issue', username=name, token=users[name]['setup_token'],
                      label='Identical', export_password=EXPORT, **auth)
        return h.locked_action(dict(fields, **extra))

    def flags(name=NAME):
        return h.device_setup_flags(name, h.load_meta()['users'][name], h.users_list()[name])

    return SimpleNamespace(h=h, uid=first['id'], admin=admin, issue=issue, flags=flags,
                           store=store, users=users, version=version,
                           marker=store.path.parent / ('enroll-' + NAME))


def test_six_plus_one_is_additive_and_only_connections_are_limited(lab):
    h = lab.h
    for _ in range(5):
        lab.store.issue(NAME, lab.version, 'Identical', EXPORT, 6)
    old = lab.admin()
    assert len(old['devices']) == old['limit'] == 6 and not old['until']
    assert old['self_service'] and old['direct'] is True
    assert lab.flags()['device_enrollment'] and lab.flags()['device_direct'] is True
    assert not {'replacement_id', 'pilot_target', 'replacement_code'} & old.keys()
    protected = [h.META, h.PASSWD, lab.marker, *(h.USER_CONFIG_DIR / u for u in lab.users)]
    files = {path: path.read_bytes() for path in protected}
    before = inventory(h)
    seventh = lab.issue()
    assert 'ticket' not in seventh and seventh['id'] not in before
    current = lab.admin()
    assert len(current['devices']) == 7 and current['limit'] == 6 and not current['until']
    assert before.items() <= inventory(h).items() and len(inventory(h)) == 7
    assert {path: path.read_bytes() for path in protected} == files
    key, cert, _ = pkcs12.load_key_and_certificates(base64.b64decode(seventh['pkcs12']), EXPORT.encode())
    assert key and cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == NAME
    issuer = cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    assert current['issuer_refs'][seventh['id']] == issuer[-8:]
    for uid in inventory(h):
        result = h.locked_action(dict(op='device_check', username=NAME,
                                      token=lab.users[NAME]['setup_token'], device_id=uid))
        assert result == {'active': True, 'pending': False}
    # Lowering the panel setting cannot shrink the inventory or cap issuance.
    meta = h.load_meta()
    meta['users'][NAME]['max_same_clients'] = 1
    h.save_meta(meta)
    before = inventory(h)
    lab.issue()
    assert lab.admin()['limit'] == 1 and len(lab.admin()['devices']) == 8
    assert before.items() <= inventory(h).items()

    # With a shared registry the helper enforces the updated limit of one
    # across different certificates, releasing only the disconnected worker.
    registry = {'nodes': {'a' * 24: {}}, 'admission': {'epoch': '', 'slots': {}}}

    def admit(uid, worker, event='connect'):
        attempt = dict(username=NAME, worker=str(worker), grant=f'{worker:032x}', event=event)
        if event == 'connect':
            attempt['device_group'] = 'ac98-' + uid
        return h.session_admission(registry, 'local', attempt)['allowed']

    assert admit(lab.uid, 10)
    assert not admit(seventh['id'], 11)
    assert admit(lab.uid, 10, 'disconnect')
    assert admit(seventh['id'], 11)
    assert admit(seventh['id'], 11, 'disconnect')


def test_old_admin_and_replacement_operations_cannot_change_existing_grants(lab):
    before, marker = inventory(lab.h), lab.marker.read_bytes()
    for action, fields in [('allow', {}), ('cancel', {}), ('replace', {'device_id': lab.uid})]:
        with pytest.raises(ValueError):
            lab.admin(action, **fields)
    with pytest.raises(ValueError):
        lab.h.locked_action(dict(op='device_confirm', username=NAME, token=lab.users[NAME]['setup_token'],
                                 device_id=lab.uid, ticket='a' * 64))
    with pytest.raises(ValueError):
        lab.issue(replacement_code='12345678')
    assert inventory(lab.h) == before and lab.marker.read_bytes() == marker
    assert lab.admin()['self_service'] and not lab.admin()['until']


@pytest.mark.parametrize('case', ['no-marker', 'different-owner', 'password-rotated', 'disabled',
                                  'expired', 'locked', 'no-gateway'])
def test_account_or_gateway_must_still_authorize_issuance(lab, case, monkeypatch):
    h = lab.h
    meta = h.load_meta()
    row = meta['users'][NAME]
    if case == 'no-marker':
        lab.marker.unlink()
    elif case == 'different-owner':
        # The same username, setup URL and password cannot inherit a different
        # profile owner's authorization, even when the new password is valid.
        row['profile_token'] = 'Z' * 43
        h.save_meta(meta)
    elif case == 'password-rotated':
        password = 'new-synthetic-vpn-password'
        entry = NAME + ':*:' + password_hash(password)
        h.PASSWD.write_text(h.PASSWD.read_text().replace(h.users_list()[NAME], entry))
        assert h.verify_vpn_password(password.encode(), h.users_list()[NAME].rsplit(':', 1)[1])
    elif case == 'disabled':
        row['status'] = 'disabled'
        h.save_meta(meta)
    elif case == 'expired':
        row['expires_at'] = int(time.time()) - 10
        h.save_meta(meta)
    elif case == 'locked':
        h.PASSWD.write_text(h.PASSWD.read_text().replace(NAME + ':*:', NAME + ':*:!'))
    else:
        monkeypatch.setattr(h, 'local_device_enabled', lambda: False)
    before = inventory(h)
    if case != 'no-gateway':
        assert not lab.flags().get('device_enrollment')
        assert not lab.flags().get('device_direct')
    with pytest.raises(ValueError):
        lab.issue()
    assert inventory(h) == before and not lab.admin(name=OTHER).get('self_service')


def test_other_customer_needs_own_permission_and_retains_legacy_limit(lab):
    before = inventory(lab.h)
    assert not lab.flags(OTHER)['device_enrollment'] and not lab.flags(OTHER).get('device_direct')
    for fields in [dict(auth={'password': 'incorrect'}), dict(token=lab.users[OTHER]['setup_token']),
                   dict(name=OTHER, token=lab.users[NAME]['setup_token']), dict(name=OTHER)]:
        with pytest.raises(ValueError):
            lab.issue(**fields)
    with pytest.raises(ValueError):
        lab.store.issue(OTHER, lab.version, 'Identical', EXPORT, None, subscription=True)
    assert inventory(lab.h) == before
    assert lab.admin('allow', name=OTHER)['until']
    for auth in (dict(direct=True), dict(direct=True, password=PASSWORD), dict(password='incorrect')):
        with pytest.raises(ValueError):
            lab.issue(name=OTHER, auth=auth)
    assert lab.admin(name=OTHER)['until'] and inventory(lab.h) == before
    other = lab.issue(name=OTHER)
    state = lab.admin(name=OTHER)
    assert not state['until'] and not state.get('self_service') and state['limit'] == 1
    assert [row['id'] for row in state['devices']] == [other['id']]
    with pytest.raises(ValueError):
        lab.admin('allow', name=OTHER)
    before = inventory(lab.h)
    lab.issue()
    assert before.items() <= inventory(lab.h).items()


def test_subscription_does_not_prune_prior_generations_or_expired_records(lab):
    stale = lab.store.issue(NAME, '0' * 64, 'Prior owner', EXPORT, None, subscription=True)
    expired = lab.store.issue(NAME, lab.version, 'Expired', EXPORT, None, subscription=True)
    with closing(sqlite3.connect(lab.store.path)) as db, db:
        db.execute('UPDATE devices SET expires_at = 1 WHERE id = ?', (expired['id'],))
    before = inventory(lab.h)
    issued = lab.issue()
    after = inventory(lab.h)
    assert len(after) == len(before) + 1 and before.items() <= after.items()
    assert {stale['id'], expired['id']} <= after.keys()
    assert {d['id'] for d in lab.admin()['devices']} == {lab.uid, issued['id']}


def test_gateway_capacity_is_still_global_and_refusal_is_atomic(lab):
    # The gateway budget counts all non-expired rows. Populate just the
    # counter's input, without generating hundreds of unnecessary key pairs.
    with closing(sqlite3.connect(lab.store.path)) as db, db:
        db.executemany('INSERT INTO devices(id, username, generation, label, created_at, expires_at, issuer) '
                       'SELECT ?, ?, generation, label, created_at, expires_at, issuer FROM devices WHERE id = ?',
                       ((f'{n:040x}', OTHER, lab.uid) for n in range(639)))
    before = inventory(lab.h)
    assert len(before) == 640
    with pytest.raises(ValueError, match='capacity'):
        lab.issue()
    assert inventory(lab.h) == before


def test_direct_operation_rejects_old_password_or_coerced_flags_and_injected_fields(lab):
    before, marker = inventory(lab.h), lab.marker.read_bytes()
    # The old correct VPN password alone or alongside direct=True must
    # never silently select a different authorization path for this account.
    for auth in ({}, dict(password=PASSWORD), dict(password=PASSWORD, direct=True),
                 *(dict(direct=value) for value in (False, None, 1, 1.0, 'true', [], {}))):
        with pytest.raises(ValueError):
            lab.issue(auth=auth)
    for extra in (dict(generation=lab.version), dict(device_id=lab.uid), dict(limit=10),
                  dict(expected_profile=lab.users[NAME]['profile_token']),
                  dict(subscription=True), dict(label=''), dict(label='a' * 65),
                  dict(label=['phone']), dict(label='bad\nname')):
        with pytest.raises(ValueError):
            lab.issue(**extra)
    assert inventory(lab.h) == before and lab.marker.read_bytes() == marker
    issued = lab.issue()
    assert issued['id'] not in before and before.items() <= inventory(lab.h).items()


def test_only_current_setup_token_can_issue_even_after_a_cached_lookup(lab):
    h = lab.h
    before = inventory(h)
    setup = lab.users[NAME]['setup_token']
    for token in (None, '', lab.users[NAME]['profile_token'], lab.users[OTHER]['setup_token'],
                  lab.users[OTHER]['profile_token'], setup[:-1] + 'X', 'F' * 43, [setup]):
        with pytest.raises(ValueError):
            lab.issue(token=token)
    assert inventory(h) == before
    # Prime the real lookup cache, then retire only the URL. Existing sign-in
    # certificates must remain valid while the former link loses authority.
    previous = lab.issue()
    meta = h.load_meta()
    row = meta['users'][NAME]
    row['setup_token'] = 'R' * 43
    h.save_meta(meta)
    before = inventory(h)
    with pytest.raises(ValueError):
        lab.issue(token=setup)
    with pytest.raises(ValueError):
        h.locked_action(dict(op='device_check', username=NAME, token=setup, device_id=previous['id']))
    assert inventory(h) == before
    assert h.device_admitted(NAME, row, 'ac98-' + previous['id'])


def test_revoking_one_certificate_denies_only_that_identity(lab):
    second = lab.issue()
    before = inventory(lab.h)
    prior = lab.admin()['pilot_control']
    after = lab.admin('revoke', device_id=second['id'])
    assert after['direct'] and after['pilot_control'] != prior
    assert lab.flags()['device_direct']
    assert inventory(lab.h) == {key: value for key, value in before.items() if key != second['id']}
    for device_id, allowed in ((second['id'], False), (lab.uid, True)):
        check = lab.h.locked_action(dict(op='device_check', username=NAME,
                                        token=lab.users[NAME]['setup_token'], device_id=device_id))
        assert check == dict(active=allowed, pending=False)
        assert lab.h.device_admitted(NAME, lab.users[NAME], 'ac98-' + device_id) is allowed


def test_ambiguous_setup_or_profile_identifiers_cannot_authorize_direct_enrollment(lab):
    # A previous exact match cannot authorize a later ambiguous request.
    h = lab.h
    lab.issue()
    before = inventory(h)
    for target, source in [('setup_token', 'setup_token'), ('profile_token', 'setup_token'),
                           ('profile_token', 'profile_token')]:
        meta = h.load_meta()
        meta['users'][OTHER] = dict(lab.users[OTHER])
        meta['users'][OTHER][target] = lab.users[NAME][source]
        h.save_meta(meta)
        with pytest.raises(ValueError):
            lab.issue()
        assert inventory(h) == before


def test_pilot_self_service_needs_distinct_account_consent(lab,monkeypatch):
    h = lab.h
    row, entry = h.load_meta()['users'][NAME], h.users_list()[NAME]
    h.device_window(NAME, row, entry, set_until=0)
    old = lab.admin()
    assert not old['direct'] and not old['self_service']
    before = inventory(h), h.PASSWD.read_bytes(), h.META.read_bytes()
    with pytest.raises(ValueError):
        lab.issue()
    monkeypatch.setattr(h,'refresh_local_devices',lambda: pytest.fail('must not change gateway'))
    with pytest.raises(ValueError):
        h.locked_action(dict(op='device_pilot_on',username=NAME,expected_profile='X'*43,
                             targets=old['pilot_control']))
    for body in (dict(name=OTHER),dict(targets='a'*64)):
        with pytest.raises(ValueError):
            lab.admin('pilot_on', **dict({'targets':old['pilot_control']}, **body))
    assert not lab.flags()['device_direct']
    allowed = lab.admin('pilot_on',targets=old['pilot_control'])
    assert allowed['direct'] and lab.flags()['device_direct']
    assert 'idle_nodes' not in allowed
    assert h.device_admitted(NAME,row,'ac98-'+lab.uid)
    with pytest.raises(ValueError):
        lab.admin('pilot_off',targets=old['pilot_control'])
    closed = lab.admin('pilot_off',targets=allowed['pilot_control'])
    assert not closed['direct'] and not lab.flags()['device_direct']
    assert h.device_admitted(NAME,row,'ac98-'+lab.uid)
    assert (inventory(h), h.PASSWD.read_bytes(), h.META.read_bytes())==before
    with pytest.raises(ValueError):
        lab.admin('pilot_on',targets=old['pilot_control'])
