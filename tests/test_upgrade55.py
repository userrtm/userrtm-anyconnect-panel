"""Upgrade with an active VPN, retain limits and check the rollback snapshot."""
import json
import zipfile

import pytest

import update_panel as updater
from test_yt_upgrade import prior_updater, install_candidate
from test_update_safety import installation


@pytest.mark.parametrize('version,sha', [
    ('1.8.54', 'fdade636cac3b9035905ee9f21ae864a4f284959'),
    ('1.8.55', '7b449203ec7b11c1559a2f26462c71907ddcf610'),
    ('1.8.56', '24d8b315ac83358fcffd6f4a4cb0e2ebeeafcae1'),
    ('1.8.57', '2cd166dadc25ab9c899ef6640f67c1c69a4c1cd5'),
    ('1.8.70', '0646101c603a379a6d71f767b60195014fe9e773'),
    ('1.8.71', '50d65961fd0d44abb8922eb3a6c17b2138051053'),
    ('1.8.72', '19fb0b23f7cef1e43123f22a87a38e7a7e2d58dc'),
])
def test_active_vpn_stays_on(installation, version, sha):
    env = installation
    env.active.update(['ocserv.service', 'ocserv-nat.service'])
    old, before = prior_updater(version, sha)
    cfg = old['ocserv_configuration'](updater.CONFIG.read_text()) + '\nmax-clients = 100\n'
    updater.CONFIG.write_text(cfg)
    env.retained['etc/ocserv/ocserv.conf'] = cfg.encode()
    install_candidate(old)
    assert json.loads(updater.STATUS.read_text())['phase'] == 'installed'
    assert updater.CONFIG.read_text() == cfg
    assert not [c for c in env.commands if c[0] == 'systemctl' and c[1] in ('restart','kill','stop','try-restart')
                and c[-1] in ('ocserv.service', 'ocserv-nat.service')]
    backup, = env.backups.glob('userrtm-panel-pre-update-*.zip')
    with zipfile.ZipFile(backup) as z:
        assert z.testzip() is None
        for name, value in env.retained.items():
            assert z.read('root/'+name) == value
    snapshot, = updater.list_snapshots()
    assert snapshot['version'] == version
    env.cli('--rollback', snapshot['id'])
    assert all(path.read_bytes() == original for path,original in before.items())
    assert all((env.root/key).read_bytes() == value for key,value in env.retained.items())
