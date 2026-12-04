"""Tests for notification decisions and texts."""

import pytest

from custom_components.grid_frequency.messages import (
    KIND_ALERT,
    KIND_CLEAR,
    KIND_SOURCE_OUTAGE,
    build_local_message,
    build_source_message,
    build_status_message,
    status_notification_kind,
)


@pytest.mark.parametrize(
    ("old", "new", "min_level", "expected"),
    [
        ("normal", "warning", "warning", KIND_ALERT),
        ("normal", "noticeable", "warning", None),
        ("warning", "alarm", "warning", KIND_ALERT),  # escalation is reported
        ("alarm", "warning", "warning", None),  # still above, no new message
        ("warning", "normal", "warning", KIND_CLEAR),
        ("alarm", "noticeable", "warning", KIND_CLEAR),
        ("noticeable", "normal", "warning", None),
        ("normal", "critical", "off", None),
        ("no_data", "alarm", "warning", None),
        ("alarm", "no_data", "warning", None),
    ],
)
def test_status_notification_kind(old, new, min_level, expected):
    assert status_notification_kind(old, new, min_level) == expected


PAYLOAD = {
    "area": "continental_europe",
    "old_status": "normal",
    "new_status": "alarm",
    "frequency": 49.4567,
    "minimum": 49.401,
    "maximum": 49.89,
}


def test_alert_message_german():
    msg = build_status_message(KIND_ALERT, PAYLOAD, "de")
    assert msg.title == "🚨 Netzfrequenz: Alarm"
    assert "Kontinentaleuropa: 49,457 Hz (−543 mHz)" in msg.text
    assert "49,401–49,890 Hz" in msg.text
    assert "Vorher: Normal" in msg.text
    assert msg.speech == "Achtung. Netzfrequenz Alarm. Aktuell 49,46 Hertz."
    assert msg.urgent


def test_alert_message_english_and_fallback():
    msg = build_status_message(
        KIND_ALERT, {**PAYLOAD, "new_status": "warning"}, "en-GB"
    )
    assert msg.title == "⚠️ Grid frequency: warning"
    assert "49.457 Hz (−543 mHz)" in msg.text
    assert not msg.urgent
    assert build_status_message(KIND_ALERT, PAYLOAD, "fr").title.startswith("🚨 Grid")


def test_clear_message():
    msg = build_status_message(
        KIND_CLEAR,
        {**PAYLOAD, "old_status": "alarm", "new_status": "normal", "frequency": 50.012},
        "de",
    )
    assert msg.title == "✅ Netzfrequenz wieder Normal"
    assert "jetzt 50,012 Hz (+12 mHz)" in msg.text
    assert not msg.urgent


def test_local_and_source_messages():
    local = build_local_message(
        {
            "local_frequency": 49.52,
            "reference_frequency": 49.99,
            "deviation_mhz": -470.0,
        },
        "de",
    )
    assert "Eigene Geräte: 49,520 Hz, Referenz: 49,990 Hz (−470 mHz)" in local.text
    src = build_source_message(KIND_SOURCE_OUTAGE, "Energy-Charts", "timeout", "de")
    assert src.text == "Energy-Charts antwortet nicht: timeout"


def test_event_log_line():
    from custom_components.grid_frequency.messages import build_event_log

    event = {
        "extreme": 49.8931,
        "deviation_mhz": -106.9,
        "duration_s": 48.0,
        "level": "noticeable",
        "trading_change": True,
    }
    assert (
        build_event_log(event, "de")
        == "Ereignis: 49,893 Hz (−107 mHz), 48 s, Auffällig (Handelswechsel)"
    )
    minor = {**event, "level": "minor", "trading_change": False, "duration_s": 130}
    assert build_event_log(minor, "en") == (
        "Event: 49.893 Hz (−107 mHz), 2 min 10 s, left standard range"
    )
