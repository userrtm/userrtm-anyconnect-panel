"""Upgrade with an active VPN, retain limits and check the rollback snapshot."""
import json
import zipfile

import update_panel as updater
from test_yt_upgrade import prior_updater, install_candidate
from test_update_safety import installation


def test_active_vpn_stays_on(installation):
    env = installation
    env.active.update(['ocserv.service', 'ocserv-nat.service'])
    old, before = prior_updater('1.8.54', 'fdade636cac3b9035905ee9f21ae864a4f284959')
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
    assert snapshot['version'] == '1.8.54'
    env.cli('--rollback', snapshot['id'])
    assert all(path.read_bytes() == original for path,original in before.items())
    assert all((env.root/key).read_bytes() == value for key,value in env.retained.items())
