"""Private replacement must never become an enrollment when code is rolled back."""
import base64
import hashlib
import json
import time

import pytest

from test_restore_integration import load_module

NAME = 'Userrtm'
ROW = {'profile_token': 'p' * 43}
ENTRY = 'Userrtm:lab:synthetic'
CODE = {'id': 'a' * 40, 'salt': 'b' * 32, 'code': 'c' * 64}
PENDING = {'id': 'a' * 40, 'pending': 'e' * 40}
CLOCK = 1800000000


@pytest.fixture
def marker_lab(tmp_path, monkeypatch):
    h = load_module('lab_device_marker', 'helper/ocserv-panel-helper')
    h.META = tmp_path / 'fixture.json'
    monkeypatch.setattr(time, 'time', lambda: CLOCK)
    return h, tmp_path / 'device-login' / ('enroll-' + NAME)


@pytest.mark.parametrize('replacement', [CODE, PENDING])
def test_compact_marker_is_disabled_for_stock_reader(marker_lab, replacement, monkeypatch):
    h, path = marker_lab
    end = CLOCK + 600
    args = NAME, ROW, ENTRY
    assert h.device_window(*args, set_until=end, replacement=replacement) == end
    raw = path.read_bytes()
    assert len(raw) <= 256 and path.stat().st_mode & 0o777 == 0o600
    # 1.8.103 sees a permanent opt-in and a closed window even at full capacity.
    doc = json.loads(raw)
    assert doc['profile'] == hashlib.sha256(ROW['profile_token'].encode()).hexdigest()
    assert doc['until'] == 0 and 'generation' not in doc
    assert h.device_window(NAME, ROW, '') == 0
    assert h.device_window(NAME, dict(profile_token='z'*43), ENTRY) is None
    assert h.device_window(NAME, ROW, ENTRY + 'changed') == 0
    state = {}
    assert h.device_window(*args, state=state) == end and state == replacement
    assert h.device_setup_flags(*args) == dict(device_login=True, device_enrollment=False, device_self_service=False, device_direct=False)

    monkeypatch.setattr(time, 'time', lambda: end)
    state = {}
    assert h.device_window(*args, state=state) == 0 and not state
    assert h.device_setup_flags(*args) == dict(device_login=True, device_enrollment=False, device_self_service=False, device_direct=False)
    assert h.device_window(*args, set_until=0) == 0
    assert json.loads(path.read_bytes()) == dict(generation=h.device_generation(ROW, ENTRY),
                                               profile=doc['profile'], until=0)


def test_normal_marker_still_byte_identical(marker_lab):
    h, path = marker_lab
    end = CLOCK + 600
    standard = dict(generation=h.device_generation(ROW, ENTRY),
                    profile=hashlib.sha256(ROW['profile_token'].encode()).hexdigest(), until=end)
    assert h.device_window(NAME, ROW, ENTRY, set_until=end) == end
    assert path.read_bytes() == json.dumps(standard).encode()
    closed = dict(device_login=True, device_enrollment=False, device_self_service=False, device_direct=False)
    assert h.device_setup_flags(NAME, ROW, ENTRY) == closed
    for old in (CLOCK-1, 0):
        h.device_window(NAME, ROW, ENTRY, set_until=old)
        assert h.device_setup_flags(NAME, ROW, ENTRY) == closed
    h.device_window(NAME, ROW, ENTRY, set_until=0, pilot=True)
    assert h.device_setup_flags(NAME, ROW, ENTRY) == dict(device_login=True, device_enrollment=True, device_self_service=True, device_direct=True)
    assert h.device_setup_flags(NAME, ROW, ENTRY+'changed') == closed
    h.device_window(NAME, ROW, ENTRY, set_until=0, pilot=False)
    assert h.device_setup_flags(NAME, ROW, ENTRY) == closed


@pytest.mark.parametrize('plan', [CODE, PENDING])
def test_corrupt_markers_cannot_authorize_an_enrollment(marker_lab, plan):
    h, path = marker_lab
    end = CLOCK + 600
    args = NAME, ROW, ENTRY
    h.device_window(*args, set_until=end, replacement=plan)
    doc = json.loads(path.read_bytes())
    raw = base64.b64decode(doc['r'])
    for offset in range(len(raw)):
        changed = bytearray(raw)
        changed[offset] ^= 1
        doc['r'] = base64.b64encode(changed).decode()
        path.write_text(json.dumps(doc, separators=(',', ':')))
        state = {}
        assert h.device_window(*args, state=state) == 0 and not state
    for invalid in [dict(doc, r=None), dict(doc, r='!'), dict(doc, r='AA=='),
                    dict(doc, r='a' * 26, until=end), dict(doc, r='bad', generation=h.device_generation(ROW, ENTRY), until=end)]:
        path.write_text(json.dumps(invalid, separators=(',', ':')))
        assert h.device_setup_flags(*args) == dict(device_login=True, device_enrollment=False, device_self_service=False, device_direct=False)


@pytest.mark.parametrize('name, plan', [('Other', CODE), (NAME, dict(CODE, code='')), (NAME, dict(CODE, id=1)),
                                        (NAME, dict(CODE, pending='c'*40)), (NAME, dict(PENDING, pending='!'))])
def test_invalid_replacement_does_not_overwrite_prior_marker(marker_lab, name, plan):
    h, path = marker_lab
    h.device_window(NAME, ROW, ENTRY, set_until=0)
    original = path.read_bytes()
    with pytest.raises(ValueError):
        h.device_window(name, ROW, ENTRY, set_until=CLOCK+600, replacement=plan)
    assert path.read_bytes() == original
