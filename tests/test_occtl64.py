"""occtl 1.3 and 1.6.1 snapshots, including a reconnect and missing netlink stats."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed, load_module


MINUTE = 1735726260  # 2025-01-01 10:11 UTC
CURRENT = {"Username": "alice", "ID": 23, "State": "connected", "Device": "vpns2",
           "Last connected at": "2025-01-01 10:11", "raw_connected_at": MINUTE + 23,
           "Session started at": "2025-01-01 09:11", "raw_session_started_at": MINUTE - 3600,
           "TLS ciphersuite": "TLS1.3", "DTLS cipher": "(DTLS1.2)-(ECDHE-RSA)-(AES-256-GCM)",
           "Full session": "not-for-export", "IP": "192.0.2.3", "Device Type": "iPhone17,1",
           "User-Agent": "Cisco Secure Client", "vhost": "vpn.example.test"}


@pytest.fixture
def traffic(tmp_path):
    module = load_module("occtl_traffic", "helper/panel-traffic")
    module.DB = tmp_path / "traffic.db"
    module.CONFIG = tmp_path / "ocserv.conf"
    module.CONFIG.write_text("")
    module.cpu_report = module.memory_report = lambda: None
    module.subprocess = SimpleNamespace(run=Mock())
    return module


def test_reconnected_worker_and_legacy_traffic_do_not_mix(traffic, installed):
    legacy = {"ID": "24", "Username": "alice", "State": "connected", "Device": "vpns1",
              "Connected at": "2025-01-01 10:10", "TLS cipher": "TLS1.2", "RX": "0", "TX": "19"}
    current = dict(CURRENT, RX="123", TX=456)
    traffic.subprocess.run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps([current, legacy]))
    data = traffic.node_report(include_users=True)["usage"]
    call = traffic.subprocess.run.call_args
    assert call.args == (["occtl", "--json", "show", "users"],)
    assert call.kwargs["env"]["TZ"] == "UTC"
    row = data["users"]["alice"]
    assert row["live_counters"] == {f"23:{MINUTE}": [123, 456], f"24:{MINUTE-60}": [0, 19]}
    assert row["sessions"] == 2 and row["dtls"] == 1
    assert row["session_details"][f"23:{MINUTE}"]["connected_at"] == MINUTE + 23
    assert row["devices"][0]["model"] == "iPhone 16 Pro"
    assert row["session_details"][f"24:{MINUTE-60}"]["transport"] == "TLS"
    assert data["live_traffic"] == {"upload": 123, "download": 475, "partial": False}
    assert "not-for-export" not in json.dumps(data) and "192.0.2.3" not in json.dumps(data)
    details = installed.tunnel_presence_details([current, legacy], vars(traffic), {}, MINUTE + 60)
    assert details["session_traffic"] == dict(upload=123, download=475, measured=2)


@pytest.mark.parametrize("extra", [{}, {"TX": "-", "RX": "1.2 KB"},
                                    {"RX": str(2**64), "TX": 2**64}])
def test_unmeasured_worker_is_online_and_does_not_create_speed_sample(traffic, installed, extra):
    # A control socket can be visible outside the tunnel's network namespace.
    row = {**CURRENT, "_RX": "2.0 KB", "_TX": "5.0 MB", **extra}
    traffic.live_sessions = lambda: [row]
    sample = traffic.usage_report()
    assert sample["available"] and sample["live_traffic"]["partial"]
    user = sample["users"]["alice"]
    assert user["sessions"] == user["dtls"] == 1
    assert user["partial"] and not user.get("live_counters")
    assert installed.slowdown_worker(row, MINUTE + 60, None) is None
    assert "session_traffic" not in installed.tunnel_presence_details([row], vars(traffic), {}, MINUTE + 60)


@pytest.mark.parametrize("time_fields", [{"Connected at": "2025-01-01 10:11"},
                                         {"Last connected at": "2025-01-01 10:11"},
                                         {"raw_connected_at": MINUTE}])
def test_limit_action_uses_only_valid_numeric_worker_id(traffic, time_fields):
    row = {"ID": "23", "Username": "-alice", "State": "connected", **time_fields}
    traffic.live_sessions = lambda **kw: [row]
    traffic.subprocess.run.return_value = SimpleNamespace(returncode=0)
    assert traffic.disconnect_sessions({"-alice": [f"23:{MINUTE-60}"]}, budget=1) == 0
    assert traffic.disconnect_sessions({"-alice": [f"23:{MINUTE}"]}, budget=1) == 1
    assert traffic.subprocess.run.call_count == 1
    assert traffic.subprocess.run.call_args.args == (["occtl", "disconnect", "id", "23"],)


def test_ambiguous_worker_cannot_be_targeted_by_admin_or_limit_change(traffic):
    for changes in ({"raw_connected_at": MINUTE - 1}, {"raw_connected_at": "bad"},
                    {"raw_connected_at": 99999999999}, {"ID": "--help"}, {"ID": 2**31}):
        traffic.live_sessions = lambda: [{**CURRENT, **changes}]
        assert traffic.disconnect_sessions({"alice": None}) == 0
    traffic.live_sessions = lambda **kw: [CURRENT, dict(CURRENT, ID="023", Username="bob")]
    for budget in (None, 1):
        with pytest.raises(RuntimeError, match="ambiguous"):
            traffic.disconnect_sessions({"alice": None}, budget=budget)
    traffic.subprocess.run.assert_not_called()


def test_five_gateway_diagnostics_follow_current_wireguard_peer(traffic, installed):
    gateways, rows = {}, []
    for i in range(1, 6):
        host = f"entry{i}.example.test"
        peer = f"10.78.0.{i+1}"
        gateways[host] = dict(hub_address=peer, hub_key="present", registered_at=MINUTE,
                              applied=dict(target="local", domain=host))
        # One account roaming between gateways. The old session and reported
        # hostname must not move this worker to a different gateway.
        row = dict(CURRENT, ID=50 + i, IP=f"[::ffff:{peer}]:4123", vhost="entry1.example.test",
                   MTU=1300 + i, Device=f"vpns{i}", RX=str(i), TX=str(i * 3))
        if i == 5:
            del row["DTLS cipher"]
        rows.append(row)
    rows.append({"State": "pre-auth"})
    traffic.live_sessions = lambda **kw: rows
    installed.read_tunnel_sessions = lambda **kw: rows
    details = {}
    groups = installed.local_session_groups(gateways, details=details)
    assert groups == {host: {"alice": 1} for host in gateways}
    for i, host in enumerate(gateways, 1):
        report = installed.gateway_session_diagnostics(gateways, host, host, vars(traffic))
        assert report == dict(ocserv_connected=5, ocserv_other_states=1, sessions_dtls=int(i != 5),
                              sessions_tls=int(i == 5), mtu_sessions={f"vpns{i}": 1300 + i})
        assert details[host]["alice"]["session_traffic"] == dict(upload=i, download=i * 3, measured=1)


@pytest.mark.parametrize("missing", ["", "-", "None", "(none)", "(No DTLS)", None])
def test_placeholder_is_not_a_datagram_cipher(traffic, missing):
    assert not traffic.dtls_session({"DTLS cipher": missing, "TLS ciphersuite": "TLS1.3"})
