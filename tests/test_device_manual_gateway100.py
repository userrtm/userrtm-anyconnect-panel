"""Certificate activation only against an explicitly reviewed synthetic inventory."""
import fcntl
import json
import re
import runpy
import textwrap
from types import SimpleNamespace

import pytest

from test_device_gateway98 import CONFIG, EMPTY, ROOT, g, lab


MINUTE = 1735726260
LEGACY = {'ID': '15', 'Username': 'legacy.name', 'State': 'connected',
          'Connected at': '2025-01-01 10:11', 'RX': '10'}
CURRENT = {'ID': 34, 'Username': 'test-only', 'State': 'connected',
           'Last connected at': '2025-01-01 10:11', 'raw_connected_at': MINUTE + 23,
           'Full session': 'never-return', 'IP': '192.0.2.3', 'TX': 12}
ROWS = [LEGACY, CURRENT]
RESTART = ('systemctl', 'restart', 'ocserv.service')


def test_stable_private_inventory_and_embedded_copy():
    helper = ROOT / 'helper' / 'ocserv-panel-helper'
    source = (ROOT / 'scripts' / 'device-gateway.py').read_text()
    assert 'def device_gateway_module():\n' + textwrap.indent(source, '    ') + '    return locals()' in helper.read_text()
    embedded = runpy.run_path(str(helper))['device_gateway_module']()
    preview = g.activation_inventory(ROWS)
    assert preview == embedded['activation_inventory'](ROWS)
    assert set(preview) == {'stamp', 'count'} and preview['count'] == 2
    assert re.fullmatch('[a-f0-9]{64}', preview['stamp'])
    assert g.activation_inventory([])['count'] == 0
    assert preview == g.activation_inventory([
        dict(CURRENT, raw_connected_at=str(MINUTE + 23), TX=345), dict(LEGACY, RX=0, ID=15)])
    for replacement in [dict(CURRENT, ID=35), dict(CURRENT, Username='other'),
                        dict(CURRENT, raw_connected_at=MINUTE + 24)]:
        assert g.activation_inventory([LEGACY, replacement]) != preview
    old = dict(CURRENT, raw_connected_at=MINUTE)
    assert g.activation_inventory([old]) != g.activation_inventory([
        {k: v for k, v in old.items() if k != 'raw_connected_at'}])


@pytest.mark.parametrize('bad', [
    None, False, '[]', {}, [None], [1], [{}], [LEGACY, dict(CURRENT, ID='015')],
    [LEGACY, LEGACY], [dict(CURRENT, ID=True)], [dict(CURRENT, ID=2**31)],
    [dict(CURRENT, ID=0)], [dict(CURRENT, ID='not-a-number')],
    [dict(CURRENT, Username='')], [dict(CURRENT, Username='a\nb')], [dict(CURRENT, Username=None)],
    [dict(CURRENT, State='auth')], [dict(CURRENT, State='pre-auth')], [dict(CURRENT, State=None)],
    [dict(CURRENT, raw_connected_at=True)], [dict(CURRENT, raw_connected_at='bad')],
    [dict(CURRENT, raw_connected_at=MINUTE - 1)], [dict(CURRENT, raw_connected_at=MINUTE + 60)],
    [dict(CURRENT, raw_connected_at=10**14)], [dict(CURRENT, **{'Connected at': '2025-01-01 10:12'})],
    [dict(LEGACY, **{'Connected at': 'not-for-export'})],
    [dict(LEGACY, **{'Connected at': '2025-02-31 10:11'})],
    [dict(LEGACY, **{'Connected at': '9999-12-31 23:59'})],
    [dict(ID=1, Username='alice', State='connected', raw_session_started_at=MINUTE)],
])
def test_invalid_or_unidentified_inventory_is_not_confirmable(bad):
    with pytest.raises(ValueError) as error:
        g.activation_inventory(bad)
    assert 'test-only' not in str(error.value) and 'not-for-export' not in str(error.value)


def command_for(lab, *snapshots):
    sequence = iter(snapshots)

    def command(*args, **kw):
        response = lab.command(*args, **kw)
        if args[0] == 'occtl':
            with lab.options['gate'].open('a') as lock:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            rows = next(sequence)
            return SimpleNamespace(returncode=int(rows is None), stdout=json.dumps(rows))
        return response

    return command


def test_explicit_confirmation_works_only_for_initial_enable(lab):
    proof = g.activation_inventory(ROWS)
    with pytest.raises(RuntimeError):
        lab.apply(EMPTY, command=command_for(lab, ROWS))
    assert lab.apply(EMPTY, confirmed=proof, command=command_for(lab, ROWS, ROWS[::-1])) == 'ready'
    assert lab.calls.count(RESTART) == 1
    original = lab.config.read_bytes()
    for bundle in (EMPTY, None):
        with pytest.raises(ValueError):
            lab.apply(bundle, confirmed=proof)
    assert lab.calls.count(RESTART) == 1 and lab.config.read_bytes() == original


@pytest.mark.parametrize('options', [
    {'gate': None}, {'admission': False}, {'allow_restart': False}, {'allow_restart': 1},
    {'confirmed': True}, {'confirmed': []}, {'confirmed': {}},
    {'confirmed': {'count': 1, 'stamp': 'a' * 64, 'extra': True}},
    *({'confirmed': {'count': n, 'stamp': 'a' * 64}} for n in (False, True, 1.0, 0, -1, 1000001)),
    *({'confirmed': {'count': 1, 'stamp': s}} for s in (None, 'a', 'G' * 64, 'B' * 64, 'b' * 65)),
])
def test_malformed_confirmation_or_missing_prerequisite(lab, options):
    with pytest.raises(ValueError):
        lab.apply(EMPTY, **{'confirmed': g.activation_inventory(ROWS), **options})
    assert not lab.calls and not lab.directory.exists() and lab.config.read_text() == CONFIG


@pytest.mark.parametrize('changed', [
    [], [LEGACY], [LEGACY, dict(CURRENT, ID=36)], [LEGACY, dict(CURRENT, Username='new')],
    [LEGACY, dict(CURRENT, raw_connected_at=MINUTE + 1)], [*ROWS, dict(CURRENT, ID=36)],
    [dict(LEGACY, State='unknown')], None,
])
@pytest.mark.parametrize('second', [False, True])
def test_recheck_both_inventories_under_fence(lab, changed, second):
    snapshots = [ROWS, changed] if second else [changed]
    with pytest.raises((ValueError, RuntimeError)):
        lab.apply(EMPTY, confirmed=g.activation_inventory(ROWS), command=command_for(lab, *snapshots))
    assert RESTART not in lab.calls and not lab.ca.exists() and lab.config.read_text() == CONFIG


def test_admission_blocks_confirmed_transition(lab):
    with lab.options['gate'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        with pytest.raises(BlockingIOError):
            lab.apply(EMPTY, confirmed=g.activation_inventory(ROWS), command=command_for(lab, ROWS, ROWS))
    assert not lab.calls and not lab.ca.exists() and lab.config.read_text() == CONFIG


def test_pending_hub_workers_are_counted_and_bound_to_process_birth(tmp_path, monkeypatch):
    from pathlib import Path
    proc = tmp_path / 'proc'
    worker = proc / '16'
    worker.mkdir(parents=True)
    (worker / 'cgroup').write_text('0::/system.slice/ocserv.service\n')
    monkeypatch.setattr(g, 'Path', lambda path: proc if path == '/proc' else Path(path))

    def birth(tick, state='S'):
        (worker / 'stat').write_text(f'16 (worker) {state} ' + '1 ' * 18 + str(tick))

    birth(150)
    waiting = dict(State='pre-auth', ID=16)
    rows = [*ROWS, waiting]
    with pytest.raises(ValueError):
        g.activation_inventory(rows)
    checked = g.activation_inventory(rows, local=True)
    assert checked['count'] == 3 and set(checked) == {'count', 'stamp'}
    assert g.activation_inventory(rows[::-1], local=True) == checked
    for new in [dict(waiting, State='auth'), dict(waiting, Username='user'), dict(CURRENT, ID=16)]:
        assert g.activation_inventory([*ROWS, new], local=True) != checked
    for new in [waiting, dict(waiting, State='unknown'), dict(waiting, ID=True),
                dict(waiting, ID=1), dict(waiting, ID='../16'), dict(waiting, Username=[])]:
        with pytest.raises(ValueError):
            g.activation_inventory([*rows, new], local=True)
    birth(151)
    assert g.activation_inventory(rows, local=True) != checked
    for tick, state in [(0, 'S'), ('bad', 'S'), (150, 'Z')]:
        birth(tick, state)
        with pytest.raises(ValueError):
            g.activation_inventory(rows, local=True)
    birth(150)
    (worker / 'cgroup').write_text('0::/system.slice/other.service\n')
    with pytest.raises(ValueError):
        g.activation_inventory(rows, local=True)
    (worker / 'stat').unlink()
    with pytest.raises(ProcessLookupError):
        g.activation_inventory(rows, local=True)


def test_pending_hub_worker_changes_while_fenced_never_restart(lab, monkeypatch):
    monkeypatch.setattr(g, '_pending_worker', lambda pid: 987)
    waiting = dict(ID=39, State='pre-auth')
    rows = [*ROWS, waiting]
    agreed = g.activation_inventory(rows, local=True)
    for after in [ROWS, [*ROWS, dict(waiting, State='auth')], [*ROWS, dict(CURRENT, ID=39)]]:
        with pytest.raises(RuntimeError):
            lab.apply(EMPTY, confirmed=agreed, local=True, command=command_for(lab, rows, after))
        assert not lab.ca.exists() and RESTART not in lab.calls
    with pytest.raises(RuntimeError):
        lab.apply(EMPTY, local=True, command=command_for(lab, [waiting]))
    assert RESTART not in lab.calls
