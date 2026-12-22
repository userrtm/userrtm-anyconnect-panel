"""Exercise the actual health database and delivery state without external traffic."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed


DOMAIN = 'entry.example.test'
GOOD = dict(gateway='one', domain=DOMAIN, error=None, attempts=1, ms=50)
BAD = dict(GOOD, error='public_timeout', local='tls_timeout', attempts=2, ms=10500)


@pytest.fixture
def monitor(installed):
    h = installed
    h.now = 1796000300
    h.time = SimpleNamespace(time=lambda: h.now)
    h.load_tunnels = lambda: {'gateways': {'one': {'hub_key': 'fixture', 'desired': {'domain': DOMAIN}}}}
    h.health_metrics = lambda: dict(queue=0, limit=100, sessions=12, other=0, service=True)
    h.health_host_usage = lambda previous: (15, 25, None)
    h.save_telegram_settings({'token': '123456:' + 'T' * 33, 'chat_id': '-77', 'interval_hours': 'off'})
    h.send_health_alerts = Mock(return_value=True)
    return h


def report(h):
    return h.locked_action({'op': 'vpn_health'})


def enable(h, enabled=True):
    return h.locked_action({'op': 'vpn_health_telegram', 'enabled': enabled})


def tick(h, sample, seconds=45):
    h.now += seconds
    h.record_vpn_health([sample] if sample else [])
    return report(h)


def batches(h):
    return [[event['state'] for event in call.args[1]] for call in h.send_health_alerts.call_args_list]


def test_opt_in_and_two_confirmations_for_failure_and_recovery(monitor):
    h = monitor
    initial = report(h)
    assert initial['configured'] and not initial['enabled']
    assert enable(h)['enabled']
    assert not tick(h, BAD)['alerts']
    h.send_health_alerts.assert_not_called()
    current = tick(h, BAD)
    assert current['delivery'] == 'ok'
    assert current['alerts'] == [{'kind': 'gateway', 'domain': DOMAIN, 'since': h.now}]
    assert batches(h) == [['open']]
    destination, events = h.send_health_alerts.call_args.args
    assert destination == h.health_destination()
    assert events[0]['reason'] == 'public_timeout' and events[0]['local'] == 'tls_timeout'
    assert events[0]['sessions'] == 12 and events[0]['queue'] == 0
    assert tick(h, BAD)['alerts']
    assert tick(h, GOOD)['alerts']
    assert batches(h) == [['open']]
    assert not tick(h, GOOD)['alerts']
    assert batches(h) == [['open'], ['resolved']]
    assert not enable(h, False)['enabled']
    tick(h, BAD, seconds=901)
    assert tick(h, BAD)['alerts']
    tick(h, GOOD)
    assert not tick(h, GOOD)['alerts']
    assert batches(h) == [['open'], ['resolved']]


def test_flapping_suppresses_both_outage_and_unpaired_recovery(monitor):
    h = monitor
    enable(h)
    tick(h, BAD)
    tick(h, BAD)
    first = h.now
    for sample in (GOOD, GOOD, BAD, BAD, GOOD, GOOD):
        tick(h, sample)
    assert batches(h) == [['open'], ['resolved']]
    assert [row['state'] for row in report(h)['events']].count('open') == 2
    tick(h, BAD, seconds=first + 855 - h.now)
    tick(h, BAD)
    assert h.now == first + 900
    assert batches(h) == [['open'], ['resolved'], ['open']]


def test_failed_send_retries_in_order_after_backoff(monitor):
    h = monitor
    h.send_health_alerts.side_effect = [False, True]
    enable(h)
    tick(h, BAD)
    assert tick(h, BAD)['delivery'] == 'failed'
    assert enable(h)['delivery'] == 'failed'
    tick(h, GOOD)
    assert not tick(h, GOOD)['alerts']
    assert tick(h, None, seconds=209)['delivery'] == 'failed'
    assert batches(h) == [['open']]
    assert tick(h, None, seconds=1)['delivery'] == 'ok'
    assert batches(h) == [['open'], ['open', 'resolved']]
    assert tick(h, None, seconds=301)['delivery'] == 'ok'
    assert h.send_health_alerts.call_count == 2


@pytest.mark.parametrize('change', ['disable', 'rotate', 'remove'])
def test_disable_or_destination_change_discards_queue_and_pairing(monitor, change):
    h = monitor
    enable(h)
    tick(h, BAD)
    h.send_health_alerts.return_value = False
    assert tick(h, BAD)['delivery'] == 'failed'
    if change == 'rotate':
        h.save_telegram_settings({**h.telegram_settings(), 'chat_id': '-88'})
    elif change == 'remove':
        h.TELEGRAM_BACKUP.unlink()
    else:
        enable(h, False)
    assert not report(h)['enabled'] and report(h)['delivery'] is None
    assert not tick(h, None, seconds=301)['enabled']
    if change != 'remove':
        assert enable(h)['enabled']
    tick(h, GOOD)
    assert not tick(h, GOOD)['alerts']
    assert batches(h) == [['open']]


def test_no_bot_never_enables_or_replays_existing_incident(monitor):
    h = monitor
    settings = h.telegram_settings()
    h.TELEGRAM_BACKUP.unlink()
    assert not report(h)['configured']
    with pytest.raises(ValueError, match='health_telegram_required'):
        enable(h)
    tick(h, BAD)
    assert tick(h, BAD)['alerts']
    h.save_telegram_settings(settings)
    assert enable(h)['enabled']
    tick(h, GOOD)
    assert not tick(h, GOOD)['alerts']
    h.send_health_alerts.assert_not_called()


def test_expired_undelivered_open_cannot_generate_an_orphan_recovery(monitor):
    h = monitor
    enable(h)
    h.send_health_alerts.side_effect = [False, True]
    tick(h, BAD)
    assert tick(h, BAD)['delivery'] == 'failed'
    tick(h, GOOD, seconds=86401)
    assert not tick(h, GOOD)['alerts']
    assert batches(h) == [['open']]


def test_removed_gateway_pending_alert_is_never_retried(monitor):
    h = monitor
    enable(h)
    h.send_health_alerts.side_effect = [False, True]
    tick(h, BAD)
    assert tick(h, BAD)['delivery'] == 'failed'
    h.load_tunnels = lambda: {'gateways': {}}
    status = tick(h, None, seconds=301)
    assert not status['alerts'] and not status['gateways']
    assert status['delivery'] not in ('failed', 'pending')
    assert batches(h) == [['open']]


def test_flapping_reopen_still_active_after_cooldown_notifies_once(monitor):
    h = monitor
    enable(h)
    tick(h, BAD)
    tick(h, BAD)
    first = h.now
    tick(h, GOOD)
    tick(h, GOOD)
    tick(h, BAD)
    assert tick(h, BAD)['alerts']
    while h.now < first + 855:
        tick(h, BAD)
    assert batches(h) == [['open'], ['resolved']]
    assert tick(h, BAD, seconds=46)['alerts']
    assert h.now == first + 901
    assert batches(h) == [['open'], ['resolved'], ['open']]
    assert tick(h, GOOD)['alerts']
    assert not tick(h, GOOD)['alerts']
    assert batches(h) == [['open'], ['resolved'], ['open'], ['resolved']]
