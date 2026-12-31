"""Install with the preceding panel's updater and exercise the real restore path."""
import json
import zipfile

import pytest

import update_panel as updater
from test_update_safety import CANDIDATE, installation
from test_yt_upgrade import install_candidate, prior_updater


@pytest.mark.parametrize('previous,revision', [
    ('1.8.76', '186020f6d1ffd265656266025217e234ffab4590'),
    ('1.8.77', 'v1.8.77'),
    ('1.8.79', 'v1.8.79'),
    ('1.8.80', 'v1.8.80'),
    ('1.8.81', 'v1.8.81'),
    ('1.8.82', 'v1.8.82'),
    ('1.8.83', 'v1.8.83'),
    ('1.8.84', 'v1.8.84'),
    ('1.8.85', 'v1.8.85'),
    ('1.8.86', 'v1.8.86'),
    ('1.8.87', 'v1.8.87'),
    ('1.8.88', 'v1.8.88'),
    ('1.8.89', 'v1.8.89'),
    ('1.8.94', 'v1.8.94'),
    ('1.8.95', 'v1.8.95'),
    ('1.8.96', 'v1.8.96'),
    ('1.8.97', 'v1.8.97'),
    ('1.8.98', 'v1.8.98'),
    ('1.8.99', 'v1.8.99'),
    ('1.8.100', 'v1.8.100'),
    ('1.8.101', 'v1.8.101'),
])
def test_upgrade_and_return_with_active_vpn_and_profile_balancing(installation, previous, revision):
    env = installation
    old, before = prior_updater(previous, revision)
    env.active.update(['ocserv.service', 'ocserv-nat.service'])
    registered = {'a' * 24: dict(name='Node', host='entry.example.test', port=443, token_digest='b'*64)}
    registry = dict(nodes=registered, active='a' * 24, standby='local')
    if previous in ('1.8.77', '1.8.79', '1.8.80', '1.8.81'):
        registry['profile_balance'] = True
    for name, data in [
        ('etc/ocserv-panel/nodes.json', json.dumps(registry).encode()),
        ('var/lib/ocserv-panel/network.json', b'{"subscription_base_url":"https://panel.example.test:8443"}'),
    ]:
        env.retained[name] = data
        (env.root / name).write_bytes(data)
    original_unit = updater.PANEL_UNIT.read_bytes()
    install_candidate(old)
    assert json.loads(updater.STATUS.read_text())['phase'] == 'installed'
    assert (updater.APP / 'VERSION').read_text().strip() == CANDIDATE
    assert b'--panel-port' in updater.FILES['scripts/any-menu.sh'].read_bytes()
    assert b'--panel-port' in updater.FILES['update_panel.py'].read_bytes()
    backup, = env.backups.glob('userrtm-panel-pre-update-*.zip')
    with zipfile.ZipFile(backup) as archive:
        assert archive.testzip() is None
        for path, data in env.retained.items():
            assert archive.read('root/' + path) == data == (env.root / path).read_bytes()
    snapshot, = updater.list_snapshots()
    assert snapshot['version'] == previous
    env.cli('--rollback', snapshot['id'])
    assert all(p.read_bytes() == v for p, v in before.items())
    assert all((env.root / p).read_bytes() == v for p, v in env.retained.items())
    assert updater.PANEL_UNIT.read_bytes() == original_unit
    assert not [cmd for cmd in env.commands if cmd[0] == 'systemctl'
                and cmd[1] in ('restart','kill','stop','try-restart') and cmd[-1] in ('ocserv.service','ocserv-nat.service')]
