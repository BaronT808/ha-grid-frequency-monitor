"""Decide when to notify and build the notification texts.

Pure module without Home Assistant imports, so it can be unit tested.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .const import (
    AREA_CONTINENTAL_EUROPE,
    NOTIFY_LEVEL_OFF,
    STATUS_LEVELS,
    STATUS_NO_DATA,
    STATUS_NORMAL,
)

KIND_ALERT = "alert"
KIND_CLEAR = "clear"
KIND_LOCAL_MISMATCH = "local_mismatch"
KIND_SOURCE_OUTAGE = "source_outage"
KIND_SOURCE_RESTORED = "source_restored"


@dataclass(frozen=True)
class Message:
    """A ready-to-send notification."""

    kind: str
    title: str
    text: str
    speech: str
    urgent: bool = False


def _index(level: str) -> int:
    return STATUS_LEVELS.index(level) if level in STATUS_LEVELS else -1


def status_notification_kind(old: str, new: str, min_level: str) -> str | None:
    """Return KIND_ALERT, KIND_CLEAR or None for a status change."""
    if min_level == NOTIFY_LEVEL_OFF or min_level not in STATUS_LEVELS:
        return None
    if STATUS_NO_DATA in (old, new):
        return None
    threshold = _index(min_level)
    old_i, new_i = _index(old), _index(new)
    if new_i >= threshold and new_i > old_i:
        return KIND_ALERT
    if old_i >= threshold > new_i:
        return KIND_CLEAR
    return None


class StatusNotificationTracker:
    """Decide status notifications across gaps without data.

    "No data" itself is never notified, but it must not hide a real change
    either: after a gap the new status is compared with the last real one.
    So "no data -> alarm" alerts (unless the alarm was already reported
    before the gap) and "alarm -> no data -> normal" gives the all-clear.
    """

    def __init__(self) -> None:
        """Start without a known status."""
        self._last_level: str | None = None

    def kind(self, old: str, new: str, min_level: str) -> str | None:
        """Return KIND_ALERT, KIND_CLEAR or None for a status change."""
        if new == STATUS_NO_DATA:
            if old in STATUS_LEVELS:
                self._last_level = old
            return None
        if old == STATUS_NO_DATA:
            old = self._last_level or STATUS_NORMAL
        self._last_level = new
        return status_notification_kind(old, new, min_level)


# ---------------------------------------------------------------------------
# Texts
# ---------------------------------------------------------------------------

TEXTS: dict[str, dict[str, Any]] = {
    "de": {
        "levels": {
            "normal": "Normal",
            "noticeable": "Auffällig",
            "warning": "Warnung",
            "alarm": "Alarm",
            "critical": "Kritisch",
            "no_data": "Keine Daten",
        },
        "areas": {
            AREA_CONTINENTAL_EUROPE: "Kontinentaleuropa",
            "great_britain": "Großbritannien",
        },
        "alert_title": "{icon} Netzfrequenz: {level}",
        "alert_text": (
            "{area}: {freq} Hz ({dev} mHz), Bereich der letzten Minute "
            "{minimum}–{maximum} Hz. Vorher: {old}."
        ),
        "alert_speech": "Achtung. Netzfrequenz {level}. Aktuell {freq_speech} Hertz.",
        "clear_title": "✅ Netzfrequenz wieder {level}",
        "clear_text": "{area}: jetzt {freq} Hz ({dev} mHz). Vorher: {old}.",
        "clear_speech": "Entwarnung. Die Netzfrequenz ist wieder {level}.",
        "local_title": "🏠 Eigene Messung weicht ab",
        "local_text": (
            "Eigene Geräte: {local} Hz, Referenz: {ref} Hz ({dev} mHz). "
            "Möglich: Netzauftrennung oder ein lokales Problem."
        ),
        "local_speech": "Achtung. Die eigene Frequenzmessung weicht deutlich vom europäischen Wert ab.",
        "outage_title": "📡 Netzfrequenz: Datenquelle ausgefallen",
        "outage_text": "{source} antwortet nicht: {error}",
        "outage_speech": "Hinweis. Eine Datenquelle der Netzfrequenz ist ausgefallen.",
        "restored_title": "📡 Netzfrequenz: Datenquelle wieder da",
        "restored_text": "{source} liefert wieder Daten.",
        "restored_speech": "Die Datenquelle der Netzfrequenz liefert wieder Daten.",
        "event_log": "Ereignis: {extreme} Hz ({dev} mHz), {duration}, {level}{trading}",
        "trading": " (Handelswechsel)",
        "minor": "Standardbereich verlassen",
        "decimal": ",",
    },
    "en": {
        "levels": {
            "normal": "normal",
            "noticeable": "noticeable",
            "warning": "warning",
            "alarm": "alarm",
            "critical": "critical",
            "no_data": "no data",
        },
        "areas": {
            AREA_CONTINENTAL_EUROPE: "Continental Europe",
            "great_britain": "Great Britain",
        },
        "alert_title": "{icon} Grid frequency: {level}",
        "alert_text": (
            "{area}: {freq} Hz ({dev} mHz), last minute range "
            "{minimum}–{maximum} Hz. Before: {old}."
        ),
        "alert_speech": "Attention. Grid frequency {level}. Currently {freq_speech} hertz.",
        "clear_title": "✅ Grid frequency back to {level}",
        "clear_text": "{area}: now {freq} Hz ({dev} mHz). Before: {old}.",
        "clear_speech": "All clear. The grid frequency is {level} again.",
        "local_title": "🏠 Local measurement differs",
        "local_text": (
            "Own devices: {local} Hz, reference: {ref} Hz ({dev} mHz). "
            "Possible system split or a local problem."
        ),
        "local_speech": "Attention. Your own frequency measurement differs clearly from the grid value.",
        "outage_title": "📡 Grid frequency: data source down",
        "outage_text": "{source} does not respond: {error}",
        "outage_speech": "Note. A grid frequency data source is down.",
        "restored_title": "📡 Grid frequency: data source back",
        "restored_text": "{source} delivers data again.",
        "restored_speech": "The grid frequency data source delivers data again.",
        "event_log": "Event: {extreme} Hz ({dev} mHz), {duration}, {level}{trading}",
        "trading": " (trading block change)",
        "minor": "left standard range",
        "decimal": ".",
    },
}

ICONS = {"noticeable": "ℹ️", "warning": "⚠️", "alarm": "🚨", "critical": "🆘"}


def _texts(language: str) -> dict[str, Any]:
    return TEXTS.get((language or "en").split("-")[0].lower(), TEXTS["en"])


def _num(
    value: float | None, digits: int, t: dict[str, Any], signed: bool = False
) -> str:
    if value is None:
        return "–"
    text = f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"
    return text.replace(".", t["decimal"]).replace("-", "−")


def build_status_message(kind: str, data: dict[str, Any], language: str) -> Message:
    """Build an alert or all-clear message from a status event payload."""
    t = _texts(language)
    new = data.get("new_status", "")
    old = data.get("old_status", "")
    freq = data.get("frequency")
    deviation = None if freq is None else (freq - 50.0) * 1000.0
    fields = {
        "icon": ICONS.get(new, "⚠️"),
        "level": t["levels"].get(new, new),
        "old": t["levels"].get(old, old),
        "area": t["areas"].get(data.get("area", ""), data.get("area", "")),
        "freq": _num(freq, 3, t),
        "freq_speech": _num(freq, 2, t),
        "dev": _num(deviation, 0, t, signed=True),
        "minimum": _num(data.get("minimum"), 3, t),
        "maximum": _num(data.get("maximum"), 3, t),
    }
    if kind == KIND_CLEAR:
        return Message(
            kind=kind,
            title=t["clear_title"].format(**fields),
            text=t["clear_text"].format(**fields),
            speech=t["clear_speech"].format(**fields),
        )
    return Message(
        kind=KIND_ALERT,
        title=t["alert_title"].format(**fields),
        text=t["alert_text"].format(**fields),
        speech=t["alert_speech"].format(**fields),
        urgent=new in ("alarm", "critical"),
    )


def build_local_message(data: dict[str, Any], language: str) -> Message:
    """Build the local mismatch message."""
    t = _texts(language)
    fields = {
        "local": _num(data.get("local_frequency"), 3, t),
        "ref": _num(data.get("reference_frequency"), 3, t),
        "dev": _num(data.get("deviation_mhz"), 0, t, signed=True),
    }
    return Message(
        kind=KIND_LOCAL_MISMATCH,
        title=t["local_title"],
        text=t["local_text"].format(**fields),
        speech=t["local_speech"],
    )


def build_source_message(
    kind: str, source_name: str, error: str, language: str
) -> Message:
    """Build a data source outage / restored message."""
    t = _texts(language)
    prefix = "outage" if kind == KIND_SOURCE_OUTAGE else "restored"
    fields = {"source": source_name, "error": error or "–"}
    return Message(
        kind=kind,
        title=t[f"{prefix}_title"],
        text=t[f"{prefix}_text"].format(**fields),
        speech=t[f"{prefix}_speech"],
    )


def _duration(seconds: float) -> str:
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, rest = divmod(seconds, 60)
    return f"{minutes} min {rest} s" if rest else f"{minutes} min"


def build_event_log(event: dict[str, Any], language: str) -> str:
    """One line for the logbook about a finished event."""
    t = _texts(language)
    level = event.get("level", "")
    label = t["minor"] if level == "minor" else t["levels"].get(level, level)
    return t["event_log"].format(
        extreme=_num(event.get("extreme"), 3, t),
        dev=_num(event.get("deviation_mhz"), 0, t, signed=True),
        duration=_duration(float(event.get("duration_s", 0))),
        level=label,
        trading=t["trading"] if event.get("trading_change") else "",
    )
