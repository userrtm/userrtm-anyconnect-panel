"""Verify the actual ocserv hook boundary without touching any installed VPN."""
import json
from types import SimpleNamespace

import pytest

from test_restore_integration import load_module


@pytest.fixture
def ingress(tmp_path):
    local = load_module("ingress_hook", "helper/panel-traffic")
    local.NODE_CONFIG = tmp_path / "node.json"
    local.NODE_REGISTRY = tmp_path / "nodes.json"
    local.GRANTS = tmp_path / "grants"
    (tmp_path / "users.json").write_text(json.dumps({
        "tunnel_policy": {"managed": ["a.example.test"]},
        "users": {"alice": {"tunnel": "a.example.test"}},
    }))
    (tmp_path / "tunnel.json").write_text(json.dumps({
        "gateways": {"a.example.test": {"hub_address": "10.78.0.2"}},
    }))
    calls = []

    def decide(request):
        assert request["op"] == "session_admission"
        body = request["admission"]
        calls.append(body)
        return {"allowed": body["event"] == "disconnect" or body["ingress_ip"] == "10.78.0.2"}

    local.runpy = SimpleNamespace(run_path=lambda _: {"locked_action": decide})
    return local, calls


def event(**fields):
    return {"REASON": "connect", "USERNAME": "alice", "ID": "51", **fields}


@pytest.mark.parametrize("peer", ["10.78.0.2", "::ffff:10.78.0.2"])
def test_hub_without_nodes_uses_server_peer_and_vhost(ingress, peer):
    local, calls = ingress
    assert local.check_admission(event(IP_REAL=peer, VHOST="A.Example.TEST", IP_REMOTE="10.20.30.5"))
    assert calls[0]["ingress_ip"] == "10.78.0.2"
    assert calls[0]["vhost"] == "a.example.test"
    # A refused connection on another worker must not release an existing grant.
    assert not local.check_admission(event(ID="52", IP_REAL="10.78.0.3", IP_REMOTE="10.78.0.2",
                                           REMOTE_HOSTNAME="a.example.test", VHOST="a.example.test"))
    assert sorted(p.name for p in local.GRANTS.iterdir()) == ["alice.51"]
    assert local.check_admission(event(REASON="disconnect"))
    assert calls[-1]["grant"] == calls[0]["grant"]
    assert "ingress_ip" not in calls[-1] and "vhost" not in calls[-1]
    assert not list(local.GRANTS.iterdir())


def test_hub_requires_source_even_for_unassigned_customers(ingress):
    local, calls = ingress
    assert not local.check_admission(event(USERNAME="bob", IP_REMOTE="10.78.0.2", VHOST="a.example.test"))
    assert not local.check_admission(event(USERNAME="bob", IP_REAL="10.78.0.2.invalid"))
    assert not any(c.get("ingress_ip") == "10.78.0.2" for c in calls)
    assert not (local.GRANTS / "bob.51").exists()


@pytest.mark.parametrize("corrupt", [None, "{", "[]", '{"users": null}'])
def test_missing_or_unreadable_hub_state_denies_connect_but_releases_grants(ingress, tmp_path, corrupt):
    local, calls = ingress
    assert local.check_admission(event(IP_REAL="10.78.0.2"))
    meta = tmp_path / "users.json"
    if corrupt is None:
        meta.unlink()
    else:
        meta.write_text(corrupt)
    assert not local.check_admission(event(ID="52", IP_REAL="10.78.0.2"))
    assert local.check_admission(event(REASON="disconnect"))
    assert [c["event"] for c in calls] == ["connect", "disconnect"]
    assert not list(local.GRANTS.iterdir())


def test_legacy_accounts_without_managed_policy_keep_native_admission(ingress, tmp_path):
    local, calls = ingress
    (tmp_path / "users.json").write_text('{"users":{"alice":{}}}')
    assert local.check_admission(event())
    assert local.check_admission(event(REASON="disconnect"))
    assert not calls and not local.GRANTS.exists()


def test_external_node_does_not_send_local_ingress_attributes(ingress):
    local, calls = ingress
    local.NODE_CONFIG.write_text('{"admission":true}')
    local.runpy = SimpleNamespace(run_path=lambda _: {"request_admission": lambda body: calls.append(body) or True})
    assert local.check_admission(event(IP_REAL="10.78.0.2", VHOST="a.example.test"))
    assert "ingress_ip" not in calls[0] and "vhost" not in calls[0]
