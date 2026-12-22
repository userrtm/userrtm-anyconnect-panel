"""The version check and both online installers must resolve a tested release."""
from copy import deepcopy
import http.client
from io import BytesIO
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

import update_panel as updater
from test_update_safety import installation


SHA = "ad" * 20
VERSION = "1.9.4"
TAG = "v" + VERSION
API = f"https://api.github.com/repos/{updater.REPO}/"
LATEST = API + "releases/latest"
TAG_REF = API + "git/ref/tags/" + TAG
RUNS = API + f"actions/workflows/tunnel-validation.yml/runs?branch=main&event=push&head_sha={SHA}&per_page=1"
DECLARED = f"https://raw.githubusercontent.com/{updater.REPO}/{SHA}/VERSION"


@pytest.fixture
def github(monkeypatch):
    urls = []
    data = {
        LATEST: {"tag_name": TAG, "published_at": "2026-03-24T09:30:00Z", "draft": False,
                 "prerelease": False, "target_commitish": SHA, "tarball_url": "https://example.test/unused"},
        TAG_REF: {"ref": "refs/tags/" + TAG, "object": {"type": "commit", "sha": SHA}},
        RUNS: {"workflow_runs": [{"event": "push", "head_sha": SHA, "head_branch": "main",
                                  "status": "completed", "conclusion": "success",
                                  "path": ".github/workflows/tunnel-validation.yml"}]},
        DECLARED: (VERSION + "\n").encode(),
    }

    def get(request, timeout):
        assert timeout <= 6
        url = request.full_url
        urls.append(url)
        body = data[url]
        if isinstance(body, Exception):
            raise body
        response = BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
        response.geturl = lambda: url
        return response

    monkeypatch.setattr(updater, "urlopen", get)
    return data, urls


def test_published_commit_is_pinned_and_rechecked(github):
    data, urls = github
    assert updater.latest_release() == VERSION
    assert urls == [LATEST, TAG_REF, RUNS, DECLARED]
    data[LATEST]["target_commitish"] = "main"
    assert updater.update_candidate() == (VERSION, SHA)
    data[RUNS]["workflow_runs"][0]["conclusion"] = "failure"
    with pytest.raises(ValueError):
        updater.update_candidate()


@pytest.mark.parametrize("ref", ["main", "refs/heads/main", SHA])
def test_workflow_path_may_include_main_reference(github, ref):
    data, urls = github
    data[RUNS]["workflow_runs"][0]["path"] += "@" + ref
    assert updater.update_candidate() == (VERSION, SHA)


@pytest.mark.parametrize("changes", [
    {"draft": True}, {"prerelease": True}, {"published_at": None}, {"draft": None},
    {"tag_name": "v1.9.4-rc1"}, {"tag_name": "main"}, {"tag_name": "v1.09.4"},
    {"tag_name": "v1.9.٤"}, {"tag_name": "v1.9.4/../main"}, {"tag_name": []},
    {"target_commitish": "f" * 40}, {"target_commitish": "feature"},
])
def test_unpublished_or_ambiguous_release_is_not_offered(github, changes):
    data, urls = github
    data[LATEST].update(changes)
    with pytest.raises(ValueError):
        updater.latest_release()
    assert RUNS not in urls


@pytest.mark.parametrize("change", [
    {"event": "pull_request"}, {"head_sha": "f" * 40}, {"head_branch": "feature"},
    {"status": "in_progress"}, {"conclusion": "failure"}, {"conclusion": "skipped"},
    {"conclusion": "cancelled"}, {"conclusion": None}, {"path": ".github/workflows/other.yml"},
    {"path": ".github/workflows/tunnel-validation.yml@feature"},
])
def test_workflow_belongs_to_this_commit_and_completed(github, change):
    data, urls = github
    runs = data[RUNS]["workflow_runs"]
    runs.insert(0, {**deepcopy(runs[0]), **change})
    with pytest.raises(ValueError, match="workflow"):
        updater.latest_release()
    assert DECLARED not in urls


@pytest.mark.parametrize("url,bad", [
    (LATEST, []), (LATEST, b"{"), (TAG_REF, {}), (TAG_REF, {"object": "broken"}),
    (TAG_REF, {"ref": "refs/tags/" + TAG, "object": {"type": "commit", "sha": "short"}}),
    (RUNS, {"workflow_runs": []}), (RUNS, {"workflow_runs": {}}), (RUNS, http.client.IncompleteRead(b"")),
    (DECLARED, b"1.9.5"), (DECLARED, VERSION.encode() + b" " * 33),
])
def test_no_fallback_to_main(github, url, bad):
    data, urls = github
    data[url] = bad
    with pytest.raises(ValueError):
        updater.update_candidate()
    assert urls[-1] == url


def test_metadata_redirect_is_rejected(monkeypatch):
    response = BytesIO(b"{}")
    response.geturl = lambda: "https://example.org/other"
    monkeypatch.setattr(updater, "urlopen", lambda *a, **k: response)
    with pytest.raises(ValueError, match="origin"):
        updater.latest_release()


def test_no_software_write_when_validation_disappears(installation, github, monkeypatch):
    data, urls = github
    assert updater.latest_release() == VERSION
    data[RUNS] = {"workflow_runs": []}
    old = {path: path.read_bytes() for path in updater.FILES.values() if path.exists()}
    download = Mock(side_effect=AssertionError("unverified release downloaded"))
    monkeypatch.setattr(updater, "fetch_release", download)
    monkeypatch.setattr(sys, "argv", ["update_panel.py", "--online"])
    monkeypatch.setattr(updater.os, "geteuid", lambda: 0)
    with pytest.raises(ValueError, match="workflow"):
        updater.main()
    assert updater.read_status()["phase"] == "failed"
    download.assert_not_called()
    assert all(path.read_bytes() == value for path, value in old.items())


def test_node_cannot_install_an_unverified_tag(tmp_path, github, monkeypatch):
    data, urls = github
    data[LATEST]["prerelease"] = True
    monkeypatch.setattr(updater.os, "fchown", lambda *args: None)
    monkeypatch.setattr(updater, "NODE_INSTALL_LOCK", tmp_path / "lock")
    monkeypatch.setattr(updater, "NODE_STATE", tmp_path)
    monkeypatch.setattr(updater, "NODE_ROOT", tmp_path)
    (tmp_path / "current").mkdir()
    installed = tmp_path / "current" / "VERSION"
    installed.write_text("1.8.40")
    (tmp_path / "update-request.json").write_text(json.dumps({"id": "a" * 24, "version": VERSION}))
    with pytest.raises(ValueError, match="stable"):
        updater.update_node_online()
    assert json.loads((tmp_path / "update-status.json").read_text())["phase"] == "failed"
    assert urls == [LATEST] and installed.read_text() == "1.8.40"


def test_default_installer_pins_current_version():
    root = Path(__file__).resolve().parents[1]
    version = (root / "VERSION").read_text().strip()
    assert "USERRTM_INSTALL_REF:-v" + version + "}" in (root / "install.sh").read_text()
