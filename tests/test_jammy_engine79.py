"""Fresh-install fix for Ubuntu 22.04. No live services, downloads or OS writes."""
import hashlib
from pathlib import Path
from unittest.mock import Mock

import pytest

from test_restore_integration import load_module


@pytest.fixture
def jammy(tmp_path, monkeypatch):
    j = load_module('lab_jammy_engine', 'scripts/jammy-engine.py')
    j.ROOT = tmp_path
    j.platform = Mock(machine=Mock(return_value='x86_64'),
                      freedesktop_os_release=Mock(return_value={'ID': 'ubuntu', 'VERSION_ID': '22.04'}))
    j.os = Mock(geteuid=lambda: 0, path=__import__('os').path)
    j.runpy = Mock()
    return j


@pytest.mark.parametrize('arch, os_id, release', [
    ('aarch64', 'ubuntu', '22.04'), ('x86_64', 'debian', '22.04'),
    ('x86_64', 'ubuntu', '24.04'), ('x86_64', 'ubuntu', '26.04')])
def test_wrong_target_never_staged(jammy, arch, os_id, release):
    jammy.platform.machine.return_value = arch
    jammy.platform.freedesktop_os_release.return_value = {'ID': os_id, 'VERSION_ID': release}
    with pytest.raises(ValueError, match='amd64'):
        jammy.setup()
    assert not jammy.runpy.mock_calls


@pytest.mark.parametrize('existing', ['/var/lib/ocserv-panel/panel.db', '/etc/ocserv-node/node.json'])
def test_does_not_replace_an_existing_install(jammy, existing):
    (jammy.ROOT / Path(existing).name).touch()
    jammy.Path = lambda value: jammy.ROOT / Path(value).name
    with pytest.raises(ValueError, match='Existing server'):
        jammy.setup()
    assert not jammy.runpy.mock_calls


def test_offline_archive_must_match_pinned_bytes(jammy):
    bundle = load_module('jammy_tars', 'scripts/node-bundle.py')
    offline = jammy.ROOT / 'offline/ocserv-1.6.1-ubuntu22-amd64-lab.tar.gz'
    offline.parent.mkdir()
    dest = jammy.ROOT / 'staging'
    offline.write_bytes(b'wrong')
    with pytest.raises(ValueError, match='test candidate'):
        jammy.fetch(dest, vars(bundle))
    assert not dest.exists() and not jammy.runpy.mock_calls
    offline.unlink()
    offline.symlink_to('/dev/null')
    with pytest.raises(OSError):
        jammy.fetch(dest, vars(bundle))
    offline.unlink()
    offline.write_bytes(b'demo')
    jammy.LAB_DIGEST = hashlib.sha256(b'demo').hexdigest()
    jammy.fetch(dest, vars(bundle))
    assert dest.read_bytes() == b'demo' and not jammy.runpy.mock_calls


@pytest.mark.parametrize('version', ['1.8.79', '1.8.80', '1.8.81'])
def test_release_must_be_verified_and_match_installer(jammy, version):
    (jammy.ROOT / 'VERSION').write_text('1.8.80\n')
    release = {'update_candidate': lambda: (version, 'a'*40)}
    download = Mock()
    jammy.runpy.run_path.side_effect = [release, {'download_engines': download}]
    target = jammy.ROOT / 'download'
    if version != '1.8.80':
        with pytest.raises(ValueError, match='matching published installer'):
            jammy.fetch(target, {})
        assert not download.called
    else:
        jammy.fetch(target, {})
        download.assert_called_once_with(release, version, 'a'*40, target, 'ubuntu22')
