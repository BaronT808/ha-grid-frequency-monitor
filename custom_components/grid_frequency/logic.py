"""Pure evaluation logic for Grid Frequency Monitor.

Nothing in this module depends on Home Assistant, so it can be unit tested
on its own. It parses the source payloads, keeps a rolling buffer of
samples and turns them into statistics and a status level.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import math
import re
import statistics
from typing import Any

from .const import (
    CONF_THRESHOLD_ALARM,
    CONF_THRESHOLD_CRITICAL,
    CONF_THRESHOLD_NOTICEABLE,
    CONF_THRESHOLD_WARNING,
    HOUR_CHANGE_MINUTES_AFTER,
    HOUR_CHANGE_MINUTES_BEFORE,
    NOMINAL_FREQUENCY,
    STATUS_ALARM,
    STATUS_CRITICAL,
    STATUS_LEVELS,
    STATUS_NORMAL,
    STATUS_NOTICEABLE,
    STATUS_WARNING,
)

Sample = tuple[datetime, float]

# Values outside this range are treated as measurement errors, not as
# real grid states (some public feeds send 0 or 49.0 as a placeholder).
PLAUSIBLE_MIN_HZ = 45.0
PLAUSIBLE_MAX_HZ = 55.0

# Samples stamped further ahead than this are dropped: a single bogus
# timestamp (e.g. year 9999) would otherwise empty the buffer and block
# the statistics, which only accept newer samples.
MAX_FUTURE_SECONDS = 5 * 60

# Upper bound for a server's Retry-After request.
MAX_RETRY_AFTER_SECONDS = 15 * 60

# Text that comes from a source (error messages) is shortened to this.
MAX_EXTERNAL_TEXT = 200


class ParseError(ValueError):
    """Raised when a source payload has an unexpected structure."""


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _to_datetime(value: Any) -> datetime | None:
    """Convert a unix timestamp or ISO string to an aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        seconds = float(value)
        if math.isnan(seconds) or math.isinf(seconds):
            return None
        if seconds > 1e11:  # milliseconds
            seconds /= 1000.0
        try:
            return datetime.fromtimestamp(seconds, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    return None


def _to_frequency(value: Any) -> float | None:
    """Convert a value to a plausible frequency in Hz, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    if not PLAUSIBLE_MIN_HZ <= number <= PLAUSIBLE_MAX_HZ:
        return None
    return number


def _clean(
    pairs: Iterable[tuple[Any, Any]], now: datetime | None = None
) -> list[Sample]:
    """Turn raw (timestamp, value) pairs into sorted, valid samples."""
    latest = (now or datetime.now(tz=UTC)) + timedelta(seconds=MAX_FUTURE_SECONDS)
    samples: list[Sample] = []
    for raw_ts, raw_value in pairs:
        ts = _to_datetime(raw_ts)
        freq = _to_frequency(raw_value)
        if ts is not None and freq is not None and ts <= latest:
            samples.append((ts, freq))
    samples.sort(key=lambda item: item[0])
    return samples


def parse_energy_charts(payload: Any) -> list[Sample]:
    """Parse an Energy-Charts frequency response.

    Supports the v2 envelope (``data: [{timestamp, values: {...}}]``) and
    the older v1 layout (``unix_seconds: [...], data: [...]``).
    """
    if not isinstance(payload, dict):
        raise ParseError("Energy-Charts: response is not an object")

    # v1 layout
    if isinstance(payload.get("unix_seconds"), list):
        values = payload.get("data")
        if not isinstance(values, list):
            raise ParseError("Energy-Charts: 'data' missing in v1 response")
        return _clean(zip(payload["unix_seconds"], values, strict=False))

    # v2 layout
    data = payload.get("data")
    if not isinstance(data, list):
        raise ParseError("Energy-Charts: 'data' missing")

    series_ids: list[str] = []
    for series in payload.get("series") or []:
        if isinstance(series, dict) and series.get("id") is not None:
            series_ids.append(str(series["id"]))

    pairs: list[tuple[Any, Any]] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        values = row.get("values")
        value: Any = None
        if isinstance(values, dict):
            for key in series_ids:
                if values.get(key) is not None:
                    value = values[key]
                    break
            else:
                value = next((v for v in values.values() if v is not None), None)
        elif "value" in row:
            value = row.get("value")
        pairs.append((row.get("timestamp"), value))
    return _clean(pairs)


def parse_gridradar(payload: Any) -> list[Sample]:
    """Parse a Gridradar /query response.

    The API returns a list of series, each with ``datapoints`` as
    ``[value, timestamp]`` pairs.
    """
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        raise ParseError("Gridradar: response is not a list")
    pairs: list[tuple[Any, Any]] = []
    for series in payload:
        if not isinstance(series, dict):
            continue
        points = series.get("datapoints")
        if not isinstance(points, list):
            continue
        for point in points:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                pairs.append((point[1], point[0]))
    if not pairs and not any(
        isinstance(s, dict) and "datapoints" in s for s in payload
    ):
        raise ParseError("Gridradar: no 'datapoints' in response")
    return _clean(pairs)


def parse_elexon(payload: Any) -> list[Sample]:
    """Parse an Elexon /system/frequency(/stream) response."""
    if isinstance(payload, dict):
        payload = payload.get("data")
    if not isinstance(payload, list):
        raise ParseError("Elexon: response is not a list")
    pairs = [
        (row.get("measurementTime"), row.get("frequency"))
        for row in payload
        if isinstance(row, dict)
    ]
    return _clean(pairs)


_XML_F = re.compile(r"<f>\s*([^<]+?)\s*</f>")
_XML_Z = re.compile(r"<z>\s*([^<]+?)\s*</z>")


def parse_netzfrequenzmessung(text: Any) -> list[Sample]:
    """Parse the netzfrequenzmessung.de XML (``<r><f>..</f><z>..</z></r>``).

    Parsed with plain regular expressions on purpose: the document is tiny
    and this avoids feeding remote XML into an XML parser.
    """
    if not isinstance(text, str):
        raise ParseError("netzfrequenzmessung: response is not text")
    freq = _XML_F.search(text)
    stamp = _XML_Z.search(text)
    if freq is None or stamp is None:
        raise ParseError("netzfrequenzmessung: <f> or <z> missing")
    return _clean([(stamp.group(1), freq.group(1))])


# ---------------------------------------------------------------------------
# Untrusted values from the sources
# ---------------------------------------------------------------------------


def parse_retry_after(value: Any) -> float | None:
    """Return the Retry-After delay in seconds, capped, or None.

    Only the numeric form is supported; dates, negative, NaN and infinite
    values are ignored so the caller falls back to its default.
    """
    if value is None:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(seconds) or math.isinf(seconds) or seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER_SECONDS)


# Web addresses, with or without scheme (``https://x.y/z``, ``www.x.y``,
# ``x.y/z``): Home Assistant turns them into clickable links.
_URLS = re.compile(
    r"(?:\b[a-z][a-z0-9+.-]*://|\bwww\.)\S+|\b[\w-]+(?:\.[\w-]+)+/\S*",
    re.IGNORECASE,
)
_UNSAFE_TEXT = re.compile(r"[\x00-\x1f\x7f<>\[\]`]")
_SPACES = re.compile(r"\s+")


def safe_text(value: Any, limit: int = MAX_EXTERNAL_TEXT) -> str:
    """Make text from a source safe for logs, attributes and notifications.

    Removes web addresses, control characters and the characters that
    Markdown and HTML use for links, images and tags, and shortens the text.
    """
    text = _URLS.sub("(link removed)", str(value))
    text = _SPACES.sub(" ", _UNSAFE_TEXT.sub(" ", text)).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


# ---------------------------------------------------------------------------
# Rolling buffer and statistics
# ---------------------------------------------------------------------------


class SampleBuffer:
    """Rolling, de-duplicated buffer of samples for one source."""

    def __init__(self, max_age_seconds: int) -> None:
        """Initialise the buffer."""
        self._max_age = timedelta(seconds=max_age_seconds)
        self._samples: dict[datetime, float] = {}

    def add(self, samples: Iterable[Sample]) -> int:
        """Add samples, return how many were new."""
        added = 0
        for ts, value in samples:
            if ts not in self._samples:
                added += 1
            self._samples[ts] = value
        self._trim()
        return added

    def _trim(self) -> None:
        if not self._samples:
            return
        newest = max(self._samples)
        cutoff = newest - self._max_age
        for ts in [ts for ts in self._samples if ts < cutoff]:
            del self._samples[ts]

    @property
    def newest(self) -> Sample | None:
        """Return the newest sample."""
        if not self._samples:
            return None
        ts = max(self._samples)
        return ts, self._samples[ts]

    def window(self, seconds: int) -> list[Sample]:
        """Return samples within ``seconds`` before the newest sample."""
        newest = self.newest
        if newest is None:
            return []
        cutoff = newest[0] - timedelta(seconds=seconds)
        return sorted(
            (ts, value) for ts, value in self._samples.items() if ts >= cutoff
        )

    def by_second(self) -> dict[int, float]:
        """Return samples keyed by whole unix second."""
        return {int(ts.timestamp()): value for ts, value in self._samples.items()}

    def __len__(self) -> int:
        """Return the number of buffered samples."""
        return len(self._samples)


@dataclass(frozen=True)
class Stats:
    """Statistics over the evaluation window."""

    frequency: float
    minimum: float
    maximum: float
    mean: float
    max_rocof_mhz_s: float | None
    newest: datetime
    sample_count: int

    @property
    def deviation_mhz(self) -> float:
        """Deviation of the current value from 50 Hz in mHz."""
        return (self.frequency - NOMINAL_FREQUENCY) * 1000.0

    @property
    def worst_deviation_mhz(self) -> float:
        """Largest absolute deviation from 50 Hz in the window, in mHz."""
        return (
            max(
                abs(self.minimum - NOMINAL_FREQUENCY),
                abs(self.maximum - NOMINAL_FREQUENCY),
            )
            * 1000.0
        )


def compute_stats(window: list[Sample]) -> Stats | None:
    """Compute statistics for a list of samples (sorted by time)."""
    if not window:
        return None
    values = [value for _, value in window]
    rocof: float | None = None
    for (ts_a, val_a), (ts_b, val_b) in zip(window, window[1:], strict=False):
        seconds = (ts_b - ts_a).total_seconds()
        if seconds <= 0:
            continue
        slope = abs(val_b - val_a) / seconds * 1000.0
        rocof = slope if rocof is None else max(rocof, slope)
    return Stats(
        frequency=window[-1][1],
        minimum=min(values),
        maximum=max(values),
        mean=statistics.fmean(values),
        max_rocof_mhz_s=rocof,
        newest=window[-1][0],
        sample_count=len(window),
    )


def source_difference_mhz(a: SampleBuffer, b: SampleBuffer) -> float | None:
    """Mean difference a - b over common whole seconds, in mHz."""
    first = a.by_second()
    second = b.by_second()
    common = sorted(set(first) & set(second))
    if not common:
        return None
    common = common[-60:]
    return statistics.fmean(first[s] - second[s] for s in common) * 1000.0


# ---------------------------------------------------------------------------
# Status evaluation
# ---------------------------------------------------------------------------


def level_for_deviation(deviation_mhz: float, thresholds: dict[str, float]) -> str:
    """Return the status level for an absolute deviation in mHz."""
    deviation = abs(deviation_mhz)
    if deviation >= thresholds[CONF_THRESHOLD_CRITICAL]:
        return STATUS_CRITICAL
    if deviation >= thresholds[CONF_THRESHOLD_ALARM]:
        return STATUS_ALARM
    if deviation >= thresholds[CONF_THRESHOLD_WARNING]:
        return STATUS_WARNING
    if deviation >= thresholds[CONF_THRESHOLD_NOTICEABLE]:
        return STATUS_NOTICEABLE
    return STATUS_NORMAL


def is_hour_change(ts: datetime) -> bool:
    """Return True if ``ts`` lies in the window around a full hour."""
    minute = ts.astimezone(UTC).minute
    return (
        minute >= 60 - HOUR_CHANGE_MINUTES_BEFORE or minute < HOUR_CHANGE_MINUTES_AFTER
    )


def severity(level: str) -> int:
    """Return the numeric severity of a level (higher is worse)."""
    try:
        return STATUS_LEVELS.index(level)
    except ValueError:
        return -1


def evaluate_level(
    stats: Stats, thresholds: dict[str, float], ignore_hour_change: bool
) -> str:
    """Evaluate the raw status level for the current window."""
    level = level_for_deviation(stats.worst_deviation_mhz, thresholds)
    if (
        ignore_hour_change
        and level == STATUS_NOTICEABLE
        and is_hour_change(stats.newest)
    ):
        return STATUS_NORMAL
    return level


def confirm_level(raw_level: str, other_levels: list[str]) -> tuple[str, bool]:
    """Require a second source before reporting alarm or critical.

    Returns the level to report and whether a confirmation is pending.
    Below alarm nothing changes. Without another fresh source the raw
    level stands, because missing a real event is worse than a false one.
    An unconfirmed alarm is reported as warning until a second source
    sees at least alarm as well.
    """
    if severity(raw_level) < severity(STATUS_ALARM) or not other_levels:
        return raw_level, False
    confirmed = max(other_levels, key=severity)
    if severity(confirmed) >= severity(raw_level):
        return raw_level, False
    if severity(confirmed) >= severity(STATUS_ALARM):
        return confirmed, True
    return STATUS_WARNING, True


class StatusTracker:
    """Escalate immediately, de-escalate only after a hold time."""

    def __init__(self, hold_minutes: float) -> None:
        """Initialise the tracker."""
        self.hold = timedelta(minutes=hold_minutes)
        self.level: str = STATUS_NORMAL
        self._last_seen: dict[str, datetime] = {}

    def update(self, raw_level: str, now: datetime) -> str:
        """Feed the raw level and return the held level."""
        self._last_seen[raw_level] = now
        if severity(raw_level) >= severity(self.level):
            self.level = raw_level
            return self.level
        # Raw level is better than the held one: step down only to the worst
        # level still seen within the hold time.
        candidate = raw_level
        for level in STATUS_LEVELS:
            seen = self._last_seen.get(level)
            if (
                seen is not None
                and now - seen < self.hold
                and severity(level) > severity(candidate)
            ):
                candidate = level
        self.level = candidate
        return self.level


# ---------------------------------------------------------------------------
# Local measurements
# ---------------------------------------------------------------------------


def local_median(values: Iterable[Any]) -> float | None:
    """Median of plausible local frequency readings in Hz."""
    cleaned = [v for v in (_to_frequency(x) for x in values) if v is not None]
    if not cleaned:
        return None
    return statistics.median(cleaned)


class MismatchTracker:
    """Report a mismatch only once it has persisted for a minimum time."""

    def __init__(self, min_seconds: float) -> None:
        """Initialise the tracker."""
        self.min_duration = timedelta(seconds=min_seconds)
        self._since: datetime | None = None
        self.active = False

    def update(
        self, deviation_mhz: float | None, tolerance_mhz: float, now: datetime
    ) -> bool:
        """Update with the local-vs-reference deviation, return state."""
        if deviation_mhz is None or abs(deviation_mhz) <= tolerance_mhz:
            self._since = None
            self.active = False
            return self.active
        if self._since is None:
            self._since = now
        self.active = now - self._since >= self.min_duration
        return self.active
