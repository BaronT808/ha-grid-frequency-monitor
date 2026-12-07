"""Tests for the pure evaluation logic."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.grid_frequency.const import (
    AREA_CONTINENTAL_EUROPE,
    AREA_GREAT_BRITAIN,
    DEFAULT_THRESHOLDS,
)
from custom_components.grid_frequency.logic import (
    MismatchTracker,
    ParseError,
    SampleBuffer,
    StatusTracker,
    compute_stats,
    evaluate_level,
    is_hour_change,
    level_for_deviation,
    local_median,
    parse_elexon,
    parse_energy_charts,
    parse_gridradar,
    parse_netzfrequenzmessung,
    source_difference_mhz,
)

CE = DEFAULT_THRESHOLDS[AREA_CONTINENTAL_EUROPE]
GB = DEFAULT_THRESHOLDS[AREA_GREAT_BRITAIN]
T0 = datetime(2026, 12, 3, 12, 30, 0, tzinfo=UTC)


def series(values, start=T0, step=1):
    return [(start + timedelta(seconds=i * step), v) for i, v in enumerate(values)]


# --- parsers -------------------------------------------------------------


def test_energy_charts_v2():
    payload = {
        "series": [{"id": "frequency", "name": "Frequency"}],
        "data": [
            {"timestamp": "2026-12-03T13:30:01+01:00", "values": {"frequency": 49.98}},
            {"timestamp": "2026-12-03T13:30:00+01:00", "values": {"frequency": 50.01}},
            {"timestamp": "2026-12-03T13:30:02+01:00", "values": {"frequency": None}},
        ],
    }
    samples = parse_energy_charts(payload)
    assert [v for _, v in samples] == [50.01, 49.98]  # sorted, null dropped
    assert samples[0][0] == T0


def test_energy_charts_v1():
    payload = {"unix_seconds": [1796301000, 1796301001], "data": [50.0, 0]}
    samples = parse_energy_charts(payload)
    assert len(samples) == 1  # 0 Hz is implausible and dropped


def test_energy_charts_bad():
    with pytest.raises(ParseError):
        parse_energy_charts([1, 2])


def test_gridradar():
    payload = [
        {
            "target": "x",
            "datapoints": [
                [49.995, "2026-12-03T12:30:00Z"],
                [50.001, "2026-12-03T12:30:01Z"],
            ],
        }
    ]
    samples = parse_gridradar(payload)
    assert samples[0] == (T0, 49.995)
    assert len(samples) == 2


def test_gridradar_empty_series_is_ok():
    assert parse_gridradar([{"datapoints": []}]) == []
    with pytest.raises(ParseError):
        parse_gridradar([{"foo": 1}])


def test_elexon():
    payload = [{"measurementTime": "2026-12-03T12:30:00Z", "frequency": 49.912}]
    assert parse_elexon(payload) == [(T0, 49.912)]
    assert parse_elexon({"data": payload}) == [(T0, 49.912)]


def test_netzfrequenzmessung():
    text = "<r><f>49.976</f><z>2025-09-30T16:37:41+00:00</z></r>"
    ts, value = parse_netzfrequenzmessung(text)[0]
    assert value == 49.976
    assert ts == datetime(2025, 9, 30, 16, 37, 41, tzinfo=UTC)
    with pytest.raises(ParseError):
        parse_netzfrequenzmessung("<r></r>")


# --- buffer and stats ----------------------------------------------------


def test_buffer_dedup_and_trim():
    buf = SampleBuffer(max_age_seconds=10)
    assert buf.add(series([50.0] * 5)) == 5
    assert buf.add(series([50.0] * 5)) == 0
    buf.add(series([50.0], start=T0 + timedelta(seconds=30)))
    assert len(buf) == 1  # everything older than 10 s trimmed


def test_stats():
    stats = compute_stats(series([50.0, 49.9, 49.95]))
    assert stats.minimum == 49.9
    assert stats.maximum == 50.0
    assert stats.frequency == 49.95
    assert stats.worst_deviation_mhz == pytest.approx(100)
    assert stats.max_rocof_mhz_s == pytest.approx(100)
    assert stats.deviation_mhz == pytest.approx(-50)


def test_source_difference():
    a, b = SampleBuffer(900), SampleBuffer(900)
    a.add(series([50.010, 50.020]))
    b.add(series([50.000, 50.000]))
    assert source_difference_mhz(a, b) == pytest.approx(15)
    assert source_difference_mhz(a, SampleBuffer(900)) is None


# --- status ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("dev", "thresholds", "level"),
    [
        (50, CE, "normal"),
        (100, CE, "noticeable"),
        (-210, CE, "warning"),
        (600, CE, "alarm"),
        (-1000, CE, "critical"),
        (150, GB, "normal"),
        (-500, GB, "warning"),
        (-1250, GB, "critical"),
    ],
)
def test_levels(dev, thresholds, level):
    assert level_for_deviation(dev, thresholds) == level


def test_hour_change_suppresses_only_noticeable():
    at_hour = datetime(2026, 12, 3, 13, 1, tzinfo=UTC)
    assert is_hour_change(at_hour)
    assert is_hour_change(datetime(2026, 12, 3, 12, 58, tzinfo=UTC))
    assert not is_hour_change(datetime(2026, 12, 3, 12, 30, tzinfo=UTC))
    noticeable = compute_stats(series([49.88], start=at_hour))
    warning = compute_stats(series([49.75], start=at_hour))
    assert evaluate_level(noticeable, CE, True) == "normal"
    assert evaluate_level(noticeable, CE, False) == "noticeable"
    assert evaluate_level(warning, CE, True) == "warning"


def test_status_tracker_hold():
    tracker = StatusTracker(hold_minutes=5)
    assert tracker.update("warning", T0) == "warning"
    assert tracker.update("normal", T0 + timedelta(minutes=1)) == "warning"
    assert tracker.update("alarm", T0 + timedelta(minutes=2)) == "alarm"
    assert tracker.update("normal", T0 + timedelta(minutes=6)) == "alarm"
    # warning last seen at T0 (>5 min ago), alarm at +2 min (<5 min)
    assert tracker.update("normal", T0 + timedelta(minutes=7, seconds=1)) == "normal"


def test_status_tracker_steps_down_to_recent_level():
    tracker = StatusTracker(hold_minutes=5)
    tracker.update("alarm", T0)
    tracker.update("noticeable", T0 + timedelta(minutes=4))
    assert tracker.update("normal", T0 + timedelta(minutes=6)) == "noticeable"
    assert tracker.update("normal", T0 + timedelta(minutes=10)) == "normal"


# --- local ----------------------------------------------------------------


def test_local_median():
    assert local_median(["49.9", 50.05, "unavailable", 49.93, None]) == pytest.approx(
        49.93
    )
    assert local_median([]) is None


def test_mismatch_needs_duration():
    tracker = MismatchTracker(min_seconds=120)
    assert not tracker.update(400, 300, T0)
    assert not tracker.update(400, 300, T0 + timedelta(seconds=60))
    assert tracker.update(-400, 300, T0 + timedelta(seconds=120))
    assert not tracker.update(100, 300, T0 + timedelta(seconds=130))
    assert not tracker.update(None, 300, T0 + timedelta(seconds=140))


# --- confirmation by a second source -----------------------------------------

from custom_components.grid_frequency.logic import confirm_level  # noqa: E402


@pytest.mark.parametrize(
    ("raw", "others", "expected"),
    [
        ("warning", ["normal"], ("warning", False)),  # below alarm: unchanged
        ("alarm", [], ("alarm", False)),  # no second source: trust it
        ("alarm", ["normal"], ("warning", True)),  # not confirmed yet
        ("alarm", ["alarm"], ("alarm", False)),
        ("critical", ["alarm"], ("alarm", True)),
        ("critical", ["normal", "critical"], ("critical", False)),
    ],
)
def test_confirm_level(raw, others, expected):
    assert confirm_level(raw, others) == expected


def test_gridradar_timestamp_without_timezone():
    # Format from the Gridradar documentation example
    payload = [{"target": "x", "datapoints": [[49.9897, "2021-05-26 02:36:17.300"]]}]
    ts, value = parse_gridradar(payload)[0]
    assert value == 49.9897
    assert ts.isoformat() == "2021-05-26T02:36:17.300000+00:00"


# --- untrusted source data -------------------------------------------------


def test_future_timestamps_are_dropped():
    from custom_components.grid_frequency.logic import _clean

    now = T0
    samples = _clean(
        [
            (now.timestamp(), 50.0),
            ((now + timedelta(minutes=4)).timestamp(), 50.01),
            ((now + timedelta(minutes=6)).timestamp(), 50.02),
            ("9999-12-31T23:59:59Z", 50.03),
        ],
        now=now,
    )
    assert [v for _, v in samples] == [50.0, 50.01]


def test_parsers_drop_far_future_samples():
    payload = [{"measurementTime": "9999-12-31T23:59:59Z", "frequency": 50.0}]
    assert parse_elexon(payload) == []


@pytest.mark.parametrize("raw", [1e20, -1e20, float("nan"), float("inf"), 9e15])
def test_absurd_timestamps_do_not_raise(raw):
    payload = {"unix_seconds": [raw], "data": [50.0]}
    assert parse_energy_charts(payload) == []


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("30", 30.0),
        ("0", 0.0),
        ("1e20", 900.0),
        ("86400", 900.0),
        ("nan", None),
        ("inf", None),
        ("-5", None),
        ("Wed, 21 Oct 2026 07:28:00 GMT", None),
        (None, None),
    ],
)
def test_parse_retry_after(header, expected):
    from custom_components.grid_frequency.logic import parse_retry_after

    assert parse_retry_after(header) == expected


def test_safe_text_removes_markup_and_shortens():
    from custom_components.grid_frequency.logic import safe_text

    text = safe_text("bad ![x](https://evil.example/a.png) <img src=x>\n\tok")
    assert "[" not in text and "<" not in text and "\n" not in text
    assert text.startswith("bad !")
    assert text.endswith("ok")
    long = safe_text("x" * 500)
    assert len(long) == 200 and long.endswith("…")
    assert safe_text("HTTP 503 (Service Unavailable)") == (
        "HTTP 503 (Service Unavailable)"
    )


@pytest.mark.parametrize(
    "raw",
    [
        "Details: https://evil.example/login",
        "see http://1.2.3.4:8080/x?y=1 now",
        "visit www.evil.example today",
        "go to evil.example/login please",
        "HXXP hxxps://evil.example/a",
    ],
)
def test_safe_text_removes_links(raw):
    from custom_components.grid_frequency.logic import safe_text

    text = safe_text(raw)
    assert "evil" not in text and "1.2.3.4" not in text
    assert "(link removed)" in text


def test_safe_text_keeps_normal_errors():
    from custom_components.grid_frequency.logic import safe_text

    for msg in (
        "HTTP 503",
        "gridradar: invalid response",
        "energy_charts: timeout",
        "Gridradar: 429 Limitation: minimum request interval",
        "authentication failed: HTTP 401",
        "value 50.01 Hz out of range",
    ):
        assert safe_text(msg) == msg
