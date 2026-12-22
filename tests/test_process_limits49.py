"""Read-only ocserv service diagnostics with isolated configuration and procfs."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed


@pytest.fixture
def service(installed, tmp_path):
    h = installed
    proc = tmp_path / 'proc'
    pid = proc / '55'
    (pid / 'fd').mkdir(parents=True)
    (pid / 'comm').write_text('ocserv\n')
    (pid / 'limits').write_text('Max processes    1024  1024  processes\n'
                                'Max open files   2048  4096  files\n')
    (pid / 'fd' / '0').symlink_to('/private/missing')
    (pid / 'fd' / '14').symlink_to('/private/customer')
    path = h.Path
    h.Path = lambda name: proc if name == '/proc' else path(name)
    h.run = Mock(side_effect=[
        SimpleNamespace(returncode=0, stdout='ActiveState=active\nMainPID=55\n'),
        SimpleNamespace(returncode=0, stdout='LISTEN 2 512 *:443 *:* users:(("ocserv",pid=55,fd=7))\n')])
    return h, pid


def test_read_only_global_config_and_main_descriptor_count(service):
    h, _ = service
    h.CONFIG.write_text('tcp-port = 443\n# max-clients = 999\n  max-clients = 16  # on disk\n'
                        'rate-limit-ms=0\nauth-timeout = 45 ; note\nmax-same-clients = 3\n'
                        'server-key = /private/key\n[vhost:other.example]\nmax-clients = 100\n'
                        'rate-limit-ms = 3\nauth-timeout = 9\n')
    assert h.vpn_service_checks() == {
        'ocserv_active': True, 'ocserv_max_clients': 16, 'ocserv_rate_limit_ms': 0,
        'ocserv_auth_timeout': 45, 'ocserv_open_files': 2, 'ocserv_open_files_max': 2048,
        'ocserv_queue': 2, 'ocserv_backlog': 512,
    }
    assert [call.args[0][0] for call in h.run.call_args_list] == ['systemctl', 'ss']


def test_ambiguous_malformed_or_missing_limits_are_unknown(service):
    h, pid = service
    h.CONFIG.write_text('max-clients = 15\nmax-clients = 18\nrate-limit-ms = -2\n'
                        'auth-timeout = 15 /private/key\n')
    (pid / 'limits').write_text('Max open files       unlimited    unlimited     files\n')
    assert h.vpn_service_checks() == {'ocserv_active': True, 'ocserv_queue': 2, 'ocserv_backlog': 512,
                                      'ocserv_open_files': 2}
    h.CONFIG.write_text('max-clients = 0\nrate-limit-ms = 9999999999\nauth-timeout = ٣\n')
    assert h.vpn_config_limits() == {'ocserv_max_clients': 0}
    h.CONFIG.unlink()
    assert h.vpn_config_limits() == {}


def test_wrong_or_missing_process_never_reports_file_counts(service):
    h, pid = service
    for bad in ('', '0', '../proc/55', '055', 'unknown', '56'):
        assert h.vpn_file_limits(bad) == {}
    (pid / 'comm').write_text('ocserv-other\n')
    assert h.vpn_file_limits('55') == {}
    (pid / 'comm').unlink()
    assert h.vpn_service_checks() == {'ocserv_active': True, 'ocserv_queue': 2, 'ocserv_backlog': 512}


def test_process_changes_during_sampling_discard_measurement(service):
    h, pid = service
    scan = h.os.scandir

    def replace_process(path):
        iterator = scan(path)
        pid.rename(pid.with_name('old'))
        pid.mkdir()
        return iterator

    h.os.scandir = replace_process
    assert h.vpn_file_limits('55') == {}


def test_inactive_service_does_not_report_limits(service):
    h, _ = service
    h.CONFIG.write_text('max-clients = 15\n')
    h.run = Mock(return_value=SimpleNamespace(returncode=0, stdout='ActiveState=inactive\nMainPID=55\n'))
    assert h.vpn_service_checks() == {'ocserv_active': False}
    assert h.run.call_count == 1
