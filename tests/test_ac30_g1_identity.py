"""Use the JSON entry point with real customer locks and isolated files."""
import fcntl
import hashlib
import io
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_customer_integrity import customer, installed
from test_tunnel_policy import call, ref


@pytest.fixture
def panel(customer):
    h = customer
    h.sys.argv = ['helper']
    h.sys.stderr = io.StringIO()
    h.snapshot(h.load_meta())
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db, db:
        db.execute('CREATE TABLE setup_device_reports (username TEXT PRIMARY KEY, setup_hash TEXT)')
    return h


def delete(h, **body):
    h.sys.stdin = io.StringIO(json.dumps({'op': 'delete_user', 'username': 'alice', **body}))
    h.main()


def credentials(h):
    return [p.read_bytes() for p in (h.META, h.PASSWD, h.USER_CONFIG_DIR / 'alice')]


@pytest.mark.parametrize('body', [
    {}, {'expected_profile': None}, {'expected_profile': ''}, {'expected_profile': ['Q' * 43]},
    {'permanent': True}, {'force': True}, {'expected_profile': 'Q' * 43},
])
def test_missing_invalid_or_wrong_identity_fails_before_side_effects(panel, body):
    before = credentials(panel)
    with patch.object(panel, 'run') as command, pytest.raises(ValueError):
        delete(panel, **body)
    command.assert_not_called()
    assert credentials(panel) == before


def test_recycling_replay_restore_and_permanent_delete(panel, capsys):
    h = panel
    old = ref(h, 'alice')
    delete(h, **old)
    [item] = h.load_meta()['management81']['trash']
    with pytest.raises(ValueError, match='Customer changed'):
        delete(h, **old)
    call(h, 'management81', action='restore', id=item['id'], password='fixture')
    current = ref(h, 'alice')
    assert current != old
    before = credentials(h)
    for body in (old, {}, dict(old, permanent=True), dict(current, permanent=1)):
        with pytest.raises(ValueError):
            delete(h, **body)
        assert credentials(h) == before
    delete(h, **current, permanent=True)
    assert 'alice' not in h.users_list() and not h.load_meta()['management81']['trash']
    with pytest.raises(ValueError, match='Customer changed'):
        delete(h, **current, permanent=True)
    output = capsys.readouterr().out
    assert 'permanently removed' in output
    assert all(r['expected_profile'] not in output for r in (old, current))


@pytest.mark.parametrize('body', ['missing', 'old', 'old_api'])
def test_delayed_request_checks_identity_after_concurrent_creation(panel, body):
    h = panel
    old = ref(h, 'alice')
    delete(h, **old)
    delayed = {'missing': {}, 'old': old, 'old_api': dict(old, permanent=True)}[body]
    writing, waiting, release = threading.Event(), threading.Event(), threading.Event()
    original = h.set_password

    def pause(*args):
        writing.set()
        assert release.wait(5)
        return original(*args)

    def flock(file, mode):
        if mode == fcntl.LOCK_EX and writing.is_set():
            waiting.set()
        return fcntl.flock(file, mode)

    h.set_password = pause
    h.fcntl = SimpleNamespace(**vars(fcntl))
    h.fcntl.flock = flock
    with ThreadPoolExecutor(max_workers=2) as pool:
        adding = pool.submit(call, h, 'add_user', username='alice', password='replacement')
        try:
            assert writing.wait(5)
            deleting = pool.submit(delete, h, **delayed)
            assert waiting.wait(5) and not deleting.done()
        finally:
            release.set()
        created = adding.result(timeout=5)
        with pytest.raises(ValueError, match='Customer changed'):
            deleting.result(timeout=5)
    assert ref(h, 'alice')['expected_profile'] == created['profile_token'] != old['expected_profile']
    assert 'alice' in h.users_list() and not h.load_meta()['management81']['trash']


@pytest.mark.parametrize('same', [True, False])
def test_report_cleanup_only_for_committed_matching_setup_identity(panel, same):
    h = panel
    token = h.load_meta()['users']['alice']['setup_token'] if same else 'Z' * 43
    digest = hashlib.sha256(token.encode()).hexdigest()
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        with db:
            db.execute("INSERT INTO setup_device_reports VALUES ('alice', ?)", (digest,))
        lookup = 'SELECT setup_hash FROM setup_device_reports'
        current = ref(h, 'alice')
        with patch.object(h, 'reset_local_customer_usage', side_effect=OSError), pytest.raises(OSError):
            delete(h, **current)
        assert db.execute(lookup).fetchall() == [(digest,)]
        delete(h, **current)
        assert db.execute(lookup).fetchall() == ([] if same else [(digest,)])


def test_invalid_legacy_setup_hint_does_not_turn_committed_delete_into_error(panel):
    h = panel
    metadata = h.load_meta()
    metadata['users']['alice']['setup_token'] = '\ud800'
    h.META.write_text(json.dumps(metadata))
    delete(h, **ref(h, 'alice'))
    assert 'alice' not in h.users_list() and 'alice' not in h.load_meta()['users']
