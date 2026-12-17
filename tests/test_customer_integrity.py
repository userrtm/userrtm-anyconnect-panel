"""Cross-check customer mutations against actual restore and node consumers."""
import io
import json
import os
import sqlite3
from contextlib import closing
from unittest.mock import patch

import pytest

from test_restore_integration import installed, load_module, seed


@pytest.fixture
def customer(installed):
    from test_devices_customers import CustomerTests

    h = installed
    seed(h, 'alice')
    commands = CustomerTests()
    commands.commands = []
    h.run = commands.fake_run
    return h


@pytest.mark.parametrize('operation,extra', [
    ('enable_user', {}),
    ('disable_user', {}),
    ('set_expiry', {'days': 30}),
    ('reset_password', {'password': 'replacement'}),
    ('delete_user', {}),
    ('add_user', {'username': 'additional', 'password': 'temporary'}),
])
def test_failed_metadata_write_preserves_credentials_and_settings(customer, operation, extra):
    h = customer
    if operation in ('enable_user', 'set_expiry'):
        h.action({'op': 'disable_user', 'username': 'alice'})
        if operation == 'set_expiry':
            meta = h.load_meta()
            meta['users']['alice'].update(status='expired', expires_at=1)
            h.save_meta(meta)
    limit = h.USER_CONFIG_DIR / 'alice'
    limit.write_bytes(b'max-same-clients = 10\nroute = 192.0.2.0/24\n')
    files = (h.PASSWD, h.META, limit)
    before = [p.read_bytes() for p in files]
    with patch.object(h, 'save_meta', side_effect=OSError('disk full')):
        with pytest.raises(OSError, match='disk full'):
            h.locked_action({'op': operation, 'username': 'alice', **extra})
    assert [p.read_bytes() for p in files] == before
    assert not (h.USER_CONFIG_DIR / 'additional').exists()
    assert not list(h.PASSWD.parent.rglob('.customer-change-*'))
    h.create_backup()


def test_committed_delete_survives_failure_clearing_session_marker(customer):
    h = customer
    h.sys.stderr = io.StringIO()
    write = h.save_meta

    def fail_cleanup(meta):
        if not meta.get('pending_revocations'):
            raise OSError('disk full on final revocation check')
        write(meta)

    with patch.object(h, 'save_meta', side_effect=fail_cleanup):
        h.locked_action({'op': 'delete_user', 'username': 'alice'})
    assert 'retry clearing' in h.sys.stderr.getvalue()
    assert h.load_meta()['pending_revocations'] == ['alice']
    assert 'alice' not in h.users_list() and 'alice' not in h.load_meta()['users']
    h.locked_action({'op': 'add_user', 'username': 'alice', 'password': 'replacement'})
    assert not h.load_meta()['pending_revocations']
    assert h.load_meta()['users']['alice']['status'] == 'active'


def test_reused_customer_rejects_late_disconnect_when_ledger_was_missing(customer):
    h = customer
    traffic = load_module('customer_traffic', 'helper/panel-traffic')
    traffic.DB = h.META.with_name('traffic.db')
    assert not traffic.DB.exists()
    h.locked_action({'op': 'delete_user', 'username': 'alice'})
    h.locked_action({'op': 'add_user', 'username': 'alice', 'password': 'new'})
    with patch.dict(os.environ, clear=True, USERNAME='alice', REASON='disconnect', ID='88',
                    DEVICE_TYPE='Prior device', STATS_BYTES_IN='100', STATS_BYTES_OUT='200',
                    STATS_DURATION='7200'):
        traffic.save_session()
    with closing(sqlite3.connect(traffic.DB)) as con:
        for table in ('usage', 'client_history', 'device_history', 'parallel_history'):
            assert con.execute(f'SELECT * FROM {table}').fetchall() == []


def test_bad_row_cannot_block_other_node_accounts(customer):
    h = customer
    h.PASSWD.write_text('alice:*:x\nbob:*:$6$example$accountTwo\nlocked:*:!$6$example$locked\n')
    agent = load_module('node_account_check', 'scripts/node-agent.py')
    accounts, revision = h.node_accounts()
    agent.validate_accounts(accounts, revision)
    assert set(accounts) == {'bob'}


@pytest.mark.parametrize('database,ddl', [
    ('panel', 'CREATE TABLE login_attempts(ip TEXT PRIMARY KEY)'),
    ('panel', 'CREATE TABLE setup_device_reports(username TEXT PRIMARY KEY, model TEXT)'),
    ('panel', 'CREATE TABLE admin_events(id INTEGER PRIMARY KEY, actor TEXT)'),
    ('traffic', 'CREATE TABLE client_history(username TEXT PRIMARY KEY, model TEXT)'),
    ('traffic', "INSERT INTO usage VALUES ('alice', 'invalid', 6)"),
    ('traffic', "INSERT INTO usage VALUES ('alice', 3, -6)"),
    ('traffic', "INSERT INTO usage VALUES ('alice', NULL, 6)"),
])
def test_sqlite_integrity_alone_cannot_validate_a_backup(installed, database, ddl):
    h = installed
    seed(h, 'alice')
    path = h.PANEL_DATABASE if database == 'panel' else h.META.with_name('traffic.db')
    with closing(sqlite3.connect(path)) as con, con:
        if database == 'traffic':
            con.execute('CREATE TABLE usage(username TEXT PRIMARY KEY, up INTEGER, down INTEGER)')
        con.execute(ddl)
        assert con.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    with pytest.raises(ValueError, match='SQLite'):
        h.create_backup()


@pytest.mark.parametrize('bad', ['host', 'token_digest', 'port', 'upload', 'username'])
def test_invalid_node_identity_or_accounting_cannot_replace_backup(installed, bad):
    h = installed
    seed(h, 'alice')
    node = h.action({'op': 'add_node', 'name': 'West', 'host': 'west.example.test'})['id']
    path, saved = h.create_backup()
    if bad in ('host', 'port', 'token_digest'):
        registry = h.load_nodes()
        registry['active'] = node
        del registry['nodes'][node][bad]
        h.save_nodes(registry)
    else:
        usage = h.node_usage_path(node)
        usage.parent.mkdir(exist_ok=True)
        name = 'invalid user' if bad == 'username' else 'alice'
        usage.write_text(json.dumps({'sample_time': 1, 'users': {
            name: {'upload': 'bad' if bad == 'upload' else 3, 'download': 6}}}))
    with pytest.raises(ValueError, match='node'):
        h.create_backup(path)
    assert path.read_bytes() == saved
