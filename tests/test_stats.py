"""Tests for daily statistics and the event list."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.grid_frequency.const import (
    AREA_CONTINENTAL_EUROPE,
    DEFAULT_THRESHOLDS,
)
from custom_components.grid_frequency.stats import (
    MAX_EVENTS,
    GridStatistics,
    is_trading_change,
)

BERLIN = ZoneInfo("Europe/Berlin")
CE = DEFAULT_THRESHOLDS[AREA_CONTINENTAL_EUROPE]


def feed(stats, start, values, step=1):
    stats.add([(start + timedelta(seconds=i * step), v) for i, v in enumerate(values)])


def test_trading_change_window():
    assert is_trading_change(datetime(2026, 12, 4, 18, 0, 30, tzinfo=BERLIN))
    assert is_trading_change(datetime(2026, 12, 4, 18, 17, 59, tzinfo=BERLIN))
    assert is_trading_change(datetime(2026, 12, 4, 18, 42, 0, tzinfo=BERLIN))
    assert not is_trading_change(datetime(2026, 12, 4, 18, 22, 30, tzinfo=BERLIN))
    assert not is_trading_change(datetime(2026, 12, 4, 18, 7, 31, tzinfo=BERLIN))


def test_daily_min_max_and_bands():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 10, 7, 0, tzinfo=UTC)  # 11:07 local
    # 10 s normal, 10 s at -30 mHz, 10 s at -60 mHz, 10 s at +120 mHz
    feed(stats, start, [50.0] * 10 + [49.97] * 10 + [49.94] * 10 + [50.12] * 10)
    day = stats.today
    assert day.day == "2026-12-04"
    assert day.minimum == 49.94
    assert day.maximum == 50.12
    assert day.maximum_at.startswith("2026-12-04T11:07:3")
    assert day.max_deviation_mhz == pytest.approx(120)
    assert day.seconds_outside["20"] == pytest.approx(30)
    assert day.seconds_outside["50"] == pytest.approx(20)
    assert day.seconds_outside["100"] == pytest.approx(10)
    assert day.covered_seconds == pytest.approx(39)


def test_gaps_are_not_counted():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC)
    stats.add([(start, 50.0), (start + timedelta(minutes=10), 49.9)])
    assert stats.today.covered_seconds == 0
    assert stats.today.seconds_outside["50"] == 0


def test_old_and_duplicate_samples_ignored():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC)
    feed(stats, start, [50.0] * 5)
    covered = stats.today.covered_seconds
    feed(stats, start, [49.0] * 5)  # same timestamps again, e.g. other source
    assert stats.today.covered_seconds == covered
    assert stats.today.minimum == 50.0


def test_event_with_merge_and_trading_flag():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 17, 0, 5, tzinfo=UTC)  # 18:00:05 local
    # outside, short dip back inside (<30 s), outside again, then 40 s normal
    feed(stats, start, [49.93] * 10 + [49.99] * 5 + [49.90] * 10 + [50.0] * 40)
    events = stats.pop_finished()
    assert len(events) == 1
    event = events[0]
    assert event.extreme == 49.90
    assert event.deviation_mhz == pytest.approx(-100)
    assert event.level == "noticeable"
    assert event.trading_change
    assert event.duration_s == pytest.approx(24)
    assert stats.today.events == 1
    assert stats.pop_finished() == []


def test_serious_event_never_marked_as_trading():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 17, 0, 5, tzinfo=UTC)  # at the full hour
    feed(stats, start, [49.75] * 5 + [50.0] * 40)
    event = stats.pop_finished()[0]
    assert event.level == "warning"
    assert not event.trading_change


def test_minor_event_outside_trading_time():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 17, 22, 0, tzinfo=UTC)
    feed(stats, start, [50.06] * 3 + [50.0] * 40)
    event = stats.pop_finished()[0]
    assert event.level == "minor"
    assert not event.trading_change
    assert stats.open_event is None


def test_event_list_is_capped_and_newest_first():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 10, 5, 0, tzinfo=UTC)
    values = []
    for _ in range(MAX_EVENTS + 5):
        values += [49.9] + [50.0] * 31
    feed(stats, start, values)
    assert len(stats.events) == MAX_EVENTS
    assert stats.events[0].start > stats.events[-1].start


def test_day_rollover_keeps_yesterday():
    stats = GridStatistics(BERLIN, CE)
    feed(
        stats, datetime(2026, 12, 4, 22, 59, 50, tzinfo=UTC), [49.95] * 5
    )  # 23:59 local
    feed(
        stats, datetime(2026, 12, 4, 23, 0, 5, tzinfo=UTC), [50.01] * 5
    )  # 00:00 next day
    assert stats.today.day == "2026-12-05"
    assert stats.today.minimum == 50.01
    assert stats.yesterday["day"] == "2026-12-04"
    assert stats.yesterday["minimum"] == 49.95


def test_persistence_roundtrip_and_broken_data():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 17, 22, 0, tzinfo=UTC)
    feed(stats, start, [50.06] * 3 + [50.0] * 40)
    restored = GridStatistics(BERLIN, CE)
    restored.load(stats.to_dict())
    assert restored.today.minimum == stats.today.minimum
    assert restored.events[0].extreme == 50.06
    feed(restored, start, [49.0] * 3)  # already seen, ignored after restore
    assert restored.today.minimum == 50.0

    broken = GridStatistics(BERLIN, CE)
    broken.load({"today": {"nonsense": 1}})
    assert broken.today is None


def test_coverage_percent():
    stats = GridStatistics(BERLIN, CE)
    start = datetime(2026, 12, 4, 23, 0, 0, tzinfo=UTC)  # local midnight Dec 5
    feed(stats, start, [50.0] * 61)  # 60 s covered
    now = start + timedelta(seconds=120)
    assert stats.coverage_percent(now) == pytest.approx(50)


def test_great_britain_settings():
    from custom_components.grid_frequency.const import AREA_GREAT_BRITAIN

    gb = DEFAULT_THRESHOLDS[AREA_GREAT_BRITAIN]
    stats = GridStatistics(ZoneInfo("Europe/London"), gb, 100.0, 30)
    start = datetime(2026, 12, 4, 18, 15, 0, tzinfo=UTC)  # :15 is no GB boundary
    # 80 mHz is no event in GB, 150 mHz is
    feed(stats, start, [50.08] * 5 + [50.0] * 40 + [50.15] * 5 + [50.0] * 40)
    events = stats.pop_finished()
    assert len(events) == 1
    assert events[0].extreme == 50.15
    assert events[0].level == "minor"  # below GB "noticeable" (200 mHz)
    assert not events[0].trading_change
    assert is_trading_change(datetime(2026, 12, 4, 18, 31, tzinfo=UTC), 30)
    assert not is_trading_change(datetime(2026, 12, 4, 18, 15, tzinfo=UTC), 30)


def test_load_ignores_future_last_ts():
    stats = GridStatistics(BERLIN, CE)
    stats.load({"last_ts": "9999-12-31T23:59:59+00:00"})
    assert stats._last_ts is None
    past = "2026-12-01T10:00:00+00:00"
    stats.load({"last_ts": past})
    assert stats._last_ts == datetime.fromisoformat(past)
