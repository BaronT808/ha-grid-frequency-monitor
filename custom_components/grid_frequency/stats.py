"""Daily statistics and the event list.

Pure module without Home Assistant imports, so it can be unit tested.
Samples are fed in time order; older or duplicate samples are ignored,
so the coordinator can pass whatever the reference source delivered.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

from .const import NOMINAL_FREQUENCY, STATUS_LEVELS, STATUS_NORMAL, STATUS_WARNING
from .logic import Sample, level_for_deviation

# A sample stands for the time since the previous one, but not more than
# this: longer gaps count as missing data.
MAX_SAMPLE_GAP = timedelta(seconds=30)
BANDS_MHZ = (20, 50, 100)

DEFAULT_EVENT_THRESHOLD_MHZ = 50.0
EVENT_MERGE = timedelta(seconds=30)
MAX_EVENTS = 50
LEVEL_MINOR = "minor"  # outside ±50 mHz but below "noticeable"

# Electricity is traded in fixed blocks (15 min in Continental Europe,
# 30 min in Great Britain); changes at the block boundaries cause regular,
# harmless frequency jumps.
DEFAULT_TRADING_BLOCK_MINUTES = 15
TRADING_WINDOW = timedelta(minutes=3)


def is_trading_change(
    ts: datetime, block_minutes: int = DEFAULT_TRADING_BLOCK_MINUTES
) -> bool:
    """Return True if ``ts`` lies within ±3 min of a trading block boundary."""
    seconds = ts.minute * 60 + ts.second
    block = block_minutes * 60
    offset = seconds % block
    distance = min(offset, block - offset)
    return distance <= TRADING_WINDOW.total_seconds()


@dataclass
class DayStats:
    """Statistics of one local calendar day."""

    day: str
    minimum: float | None = None
    minimum_at: str | None = None
    maximum: float | None = None
    maximum_at: str | None = None
    covered_seconds: float = 0.0
    seconds_outside: dict[str, float] = field(
        default_factory=lambda: {str(b): 0.0 for b in BANDS_MHZ}
    )
    events: int = 0

    @property
    def max_deviation_mhz(self) -> float | None:
        """Largest absolute deviation from 50 Hz today, in mHz."""
        values = [v for v in (self.minimum, self.maximum) if v is not None]
        if not values:
            return None
        return max(abs(v - NOMINAL_FREQUENCY) for v in values) * 1000.0

    def minutes_outside(self, band: int) -> float:
        """Minutes outside ±band mHz."""
        return self.seconds_outside.get(str(band), 0.0) / 60.0

    def summary(self) -> dict[str, Any]:
        """Compact summary, e.g. for 'yesterday'."""
        return {
            "day": self.day,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "max_deviation_mhz": _round(self.max_deviation_mhz, 1),
            **{
                f"minutes_outside_{b}_mhz": round(self.minutes_outside(b), 1)
                for b in BANDS_MHZ
            },
            "events": self.events,
        }


@dataclass
class GridEvent:
    """A period with the frequency outside ±50 mHz."""

    start: str
    end: str
    duration_s: float
    extreme: float
    deviation_mhz: float
    level: str
    trading_change: bool

    def as_dict(self) -> dict[str, Any]:
        """Serialisable form."""
        return asdict(self)


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


class GridStatistics:
    """Keeps the daily statistics and the event list."""

    def __init__(
        self,
        tz: tzinfo,
        thresholds: dict[str, float],
        event_threshold_mhz: float = DEFAULT_EVENT_THRESHOLD_MHZ,
        trading_block_minutes: int = DEFAULT_TRADING_BLOCK_MINUTES,
    ) -> None:
        """Initialise with time zone, status thresholds and area settings."""
        self.tz = tz
        self.thresholds = thresholds
        self.event_threshold_mhz = event_threshold_mhz
        self.trading_block_minutes = trading_block_minutes
        self.today: DayStats | None = None
        self.yesterday: dict[str, Any] | None = None
        self.events: list[GridEvent] = []  # newest first
        self._last_ts: datetime | None = None
        self._open: dict[str, Any] | None = None
        self.finished: list[GridEvent] = []  # since the last call to pop

    # -- persistence ------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Serialise the state for storage."""
        return {
            "today": asdict(self.today) if self.today else None,
            "yesterday": self.yesterday,
            "events": [e.as_dict() for e in self.events],
            "last_ts": self._last_ts.isoformat() if self._last_ts else None,
        }

    def load(self, data: dict[str, Any] | None) -> None:
        """Restore a stored state; unknown or broken data is ignored."""
        if not data:
            return
        try:
            if data.get("today"):
                self.today = DayStats(**data["today"])
            self.yesterday = data.get("yesterday")
            self.events = [GridEvent(**e) for e in data.get("events", [])][:MAX_EVENTS]
            if data.get("last_ts"):
                last_ts = datetime.fromisoformat(data["last_ts"])
                # Ignore a stored timestamp from the future (left by a bogus
                # sample of an older version), it would block all new samples.
                if last_ts.tzinfo is not None and last_ts <= datetime.now(
                    tz=UTC
                ) + timedelta(minutes=5):
                    self._last_ts = last_ts
        except (TypeError, ValueError, KeyError):
            self.today, self.yesterday, self.events, self._last_ts = (
                None,
                None,
                [],
                None,
            )

    # -- feeding ----------------------------------------------------------

    def add(self, samples: list[Sample]) -> None:
        """Feed samples (sorted by time) from the reference source."""
        for ts, value in samples:
            if self._last_ts is not None and ts <= self._last_ts:
                continue
            self._add_one(ts, value)

    def _add_one(self, ts: datetime, value: float) -> None:
        local = ts.astimezone(self.tz)
        day = local.date().isoformat()
        if self.today is None or self.today.day != day:
            if self.today is not None:
                self.yesterday = self.today.summary()
            self.today = DayStats(day=day)
            # do not count the gap across midnight / downtime
            self._last_ts = None

        stats = self.today
        deviation = (value - NOMINAL_FREQUENCY) * 1000.0
        if self._last_ts is not None:
            gap = ts - self._last_ts
            if gap <= MAX_SAMPLE_GAP:
                seconds = gap.total_seconds()
                stats.covered_seconds += seconds
                for band in BANDS_MHZ:
                    if abs(deviation) > band:
                        stats.seconds_outside[str(band)] += seconds
        self._last_ts = ts

        stamp = local.isoformat(timespec="seconds")
        if stats.minimum is None or value < stats.minimum:
            stats.minimum, stats.minimum_at = value, stamp
        if stats.maximum is None or value > stats.maximum:
            stats.maximum, stats.maximum_at = value, stamp

        self._track_event(ts, local, value, deviation)

    def _track_event(
        self, ts: datetime, local: datetime, value: float, deviation: float
    ) -> None:
        outside = abs(deviation) >= self.event_threshold_mhz
        if outside:
            if self._open is None:
                self._open = {
                    "start": ts,
                    "last": ts,
                    "extreme": value,
                    "deviation": deviation,
                }
            else:
                self._open["last"] = ts
                if abs(deviation) > abs(self._open["deviation"]):
                    self._open["extreme"] = value
                    self._open["deviation"] = deviation
            return
        if self._open is not None and ts - self._open["last"] >= EVENT_MERGE:
            self._close_event()

    def _close_event(self) -> None:
        assert self._open is not None
        start: datetime = self._open["start"]
        end: datetime = self._open["last"]
        deviation: float = self._open["deviation"]
        level = level_for_deviation(deviation, self.thresholds)
        if level == STATUS_NORMAL:
            level = LEVEL_MINOR
        below_warning = level == LEVEL_MINOR or (
            level in STATUS_LEVELS
            and STATUS_LEVELS.index(level) < STATUS_LEVELS.index(STATUS_WARNING)
        )
        local_start = start.astimezone(self.tz)
        event = GridEvent(
            start=local_start.isoformat(timespec="seconds"),
            end=end.astimezone(self.tz).isoformat(timespec="seconds"),
            # a single sample stands for about one second
            duration_s=max(1.0, (end - start).total_seconds()),
            extreme=round(self._open["extreme"], 4),
            deviation_mhz=round(deviation, 1),
            level=level,
            trading_change=below_warning
            and is_trading_change(local_start, self.trading_block_minutes),
        )
        self._open = None
        self.events.insert(0, event)
        del self.events[MAX_EVENTS:]
        if self.today is not None:
            self.today.events += 1
        self.finished.append(event)

    def pop_finished(self) -> list[GridEvent]:
        """Return and clear events finished since the last call."""
        finished, self.finished = self.finished, []
        return finished

    @property
    def open_event(self) -> dict[str, Any] | None:
        """The event currently in progress, if any."""
        if self._open is None:
            return None
        return {
            "start": self._open["start"]
            .astimezone(self.tz)
            .isoformat(timespec="seconds"),
            "extreme": round(self._open["extreme"], 4),
            "deviation_mhz": round(self._open["deviation"], 1),
        }

    def coverage_percent(self, now: datetime) -> float | None:
        """Share of today with data, in percent."""
        if self.today is None:
            return None
        local_now = now.astimezone(self.tz)
        midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        elapsed = (local_now - midnight).total_seconds()
        if elapsed <= 0 or self.today.day != local_now.date().isoformat():
            return None
        return min(100.0, self.today.covered_seconds / elapsed * 100.0)
