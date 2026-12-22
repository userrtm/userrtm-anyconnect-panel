"""Simulated Linux socket and service snapshots. No real VPN or client data."""
from subprocess import TimeoutExpired
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_tunnel_policy import installed


def reply(text):
    return SimpleNamespace(returncode=0, stdout=text)


def test_diagnostics_only_measure_the_busiest_listener_of_the_selected_service(installed):
    h = installed
    h.CONFIG.write_text('tcp-port = 8444\n[vhost:x.test]\ntcp-port = 443\n')
    h.run = Mock(side_effect=[
        reply('ActiveState=active\nMainPID=55\nTasksCurrent=31\nTasksMax=1024\nNRestarts=2'),
        reply('LISTEN 45 100 *:8444 *:* users:(("ocserv",pid=55,fd=7))\n'
              'LISTEN 15 16 [::]:8444 [::]:* users:(("ocserv",pid=55,fd=8))\n'
              'LISTEN 16 16 *:8444 *:* users:(("other",pid=550,fd=9))\n'
              'LISTEN 16 16 *:443 *:* users:(("ocserv",pid=55,fd=10))\n')])
    assert h.vpn_service_checks() == dict(ocserv_restarts=2, ocserv_active=True, ocserv_tasks=31,
                                          ocserv_tasks_max=1024, ocserv_queue=15, ocserv_backlog=16)
    h.run.assert_called_with(['ss', '-H', '-ltnp', 'sport = :8444'], timeout=0.8)


@pytest.mark.parametrize('data', [TimeoutExpired('ss', 0.8), FileNotFoundError(), reply(''),
                                 reply('LISTEN 0 0 *:443 *:* users:(("ocserv",pid=55,fd=1))'),
                                 reply('LISTEN 0 45 *:443 *:*')])
def test_unavailable_queue_is_unknown_and_does_not_hide_service_health(installed, data):
    h = installed
    h.CONFIG.write_text('tcp-port = 443\n')
    h.run = Mock(side_effect=[reply('ActiveState=active\nMainPID=55\nTasksCurrent=7\nTasksMax=infinity'), data])
    assert h.vpn_service_checks() == {'ocserv_active': True, 'ocserv_tasks': 7}
