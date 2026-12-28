"""Mobile node activation and read-only stream measurements in an isolated panel."""
from unittest.mock import Mock

import pytest

from test_tunnel_policy import call, hub, customer, installed
from test_node_access74 import enroll
from test_engine_comparison75 import report
from test_engine_agent75 import agent
from test_node_alignment75 import idle_report

PRIOR = dict(build='mobile-recovery', version='1.6.1', digest='a' * 64)
VIDEO = dict(build='mobile-adaptive', version='1.6.1', digest='b' * 64)


def test_separate_video_opt_in_prevents_replay_and_stale_changes(hub):
    h = hub
    n = enroll(h, 'test')
    h.running_ocserv_engine = Mock(return_value=PRIOR)
    report(h, n, PRIOR, engine_platform='ubuntu22')
    node = call(h, 'nodes')['nodes'][0]
    assert node['engine_sync'] == {'phase':'', 'profile':'video', 'available':False}
    for bad in ({}, {'profile':'restore'}, {'profile':'mobile-adaptive'}, {'profile':'video', 'wait':True}):
        with pytest.raises(ValueError):
            call(h, 'node_align_engine', id=n['id'], **bad)
    assert call(h, 'node_align_engine', id=n['id'], profile='video')['phase'] == 'queued'
    # A replaced build invalidates the operator's selection.
    assert not idle_report(h, n, engine=dict(PRIOR, digest='c' * 64)).get('engine_job')
    assert call(h, 'nodes')['nodes'][0]['engine_sync']['phase'] == 'expired'
    report(h, n, PRIOR, engine_platform='ubuntu22')
    call(h, 'node_align_engine', id=n['id'], profile='video')
    job = idle_report(h, n, engine=PRIOR)['engine_job']
    assert job['build'] == 'mobile-adaptive'
    assert not idle_report(h, n, engine=PRIOR).get('engine_job')


def test_reverse_requires_prior_verified_pair(hub):
    h = hub
    n = enroll(h, 'test')
    h.running_ocserv_engine = Mock(return_value=PRIOR)
    report(h, n, VIDEO, engine_platform='ubuntu24')
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=n['id'], profile='restore')
    report(h, n, VIDEO, engine_platform='ubuntu24', video_return=True)
    assert call(h, 'nodes')['nodes'][0]['engine_sync']['profile'] == 'restore'
    call(h, 'node_align_engine', id=n['id'], profile='restore')
    assert idle_report(h, n, engine=VIDEO)['engine_job']['build'] == 'mobile-recovery'


def test_video_signal_needs_recent_burst_and_continuous_demand(agent):
    window = agent.VideoWindow()
    def sample(t, down, up, index=2):
        return window.advance(t, {index:(down,up)})
    for t in range(3):
        assert sample(t, t*90000, t*100)['events'] == 0
    assert sample(3,180000,300)['events'] == 0
    state = sample(4,180000,400)
    assert state == dict(at=4, seconds=4, events=1, active=1, links=1)
    assert sample(5,180000,500)['events'] == 1
    assert sample(6,250000,600)['active'] == 0
    assert sample(7,350000,700)['events'] == 1
    # Intentionally idle player, no upload.
    sample(8,350000,700)
    assert sample(9,350000,700)['events'] == 1
    sample(10,450000,800)
    sample(11,550000,900)
    sample(12,550000,1000)
    assert sample(13,550000,1200,3)['active'] == 0
    for t in range(14,68):
        end = sample(t,10,20,3)
    assert end['seconds'] == 60 and end['events'] == end['active'] == 0
    assert sample(120,10,20,3)['seconds'] == 0


def test_tun_filter_restart_missing_or_stale_sample(agent, tmp_path):
    agent.RUNTIME = tmp_path
    agent.command = Mock()
    agent.boot_seconds = lambda: 60
    net = tmp_path / 'vpns15'
    (net/'statistics').mkdir(parents=True)
    (net/'ifindex').write_text('123')
    (net/'tun_flags').touch()
    (net/'statistics/tx_bytes').write_text('123456')
    (net/'statistics/rx_bytes').write_text('789')
    assert agent.tunnel_sample([(123,'vpns15'),(123,'eth0')],tmp_path) == {123:(123456,789)}
    assert agent.tunnel_sample([(1,'vpns15'),(123,'../vpns15'),(1,'vpns4')],tmp_path) == {}
    agent.video_report({'engine':PRIOR}, {'sessions':2})
    agent.command.assert_not_called()
    report_data = {'engine': VIDEO}
    agent.video_report(report_data, {'sessions':1})
    assert agent.command.call_args.args[-1] == 'observe-video'
    assert '-p' in agent.command.call_args.args and 'NoNewPrivileges=yes' in agent.command.call_args.args
    sample = dict(at=59,seconds=28,events=2,links=6,active=1,private='not sent')
    agent.write_json(tmp_path/'video/window',sample)
    agent.video_report(report_data, {'sessions':2})
    assert report_data['video'] == dict(seconds=28,events=2,links=6,active=1)
    assert agent.command.call_count == 1
    agent.video_report(report_data, {'sessions':0})
    assert not (tmp_path/'video/lease').exists()
    agent.boot_seconds = lambda: 90
    report_data = {'engine':VIDEO}
    agent.video_report(report_data, {'sessions':5})
    assert 'video' not in report_data and agent.command.call_count == 2


def test_only_verified_bounded_aggregate_is_reported(installed):
    valid = dict(seconds=60, links=2, events=9, active=2)
    def admit(sample, engine=VIDEO):
        return installed.node_report({'checks': dict(video=sample,engine=engine)})[1].get('video')
    assert admit(valid) == valid
    assert admit(valid,PRIOR) is None
    for alteration in [dict(user='foreign'),dict(active=4),dict(links=True),dict(events=-1),
                       dict(seconds=61),dict(seconds=2),dict(events='2')]:
        assert admit({**valid, **alteration}) is None
