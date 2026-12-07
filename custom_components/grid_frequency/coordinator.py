"""Data update coordinator for Grid Frequency Monitor."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .api import (
    ElexonSource,
    EnergyChartsSource,
    FrequencySource,
    GridradarSource,
    NetzfrequenzmessungSource,
    SourceAuthError,
    SourceError,
    SourceRateLimited,
)
from .const import (
    AREA_CONTINENTAL_EUROPE,
    AREA_GREAT_BRITAIN,
    BUFFER_SECONDS,
    CONF_AREA,
    CONF_CONFIRM_ALARM,
    CONF_GRIDRADAR_TOKEN,
    CONF_HOLD_MINUTES,
    CONF_IGNORE_HOUR_CHANGE,
    CONF_LOCAL_SENSORS,
    CONF_LOCAL_TOLERANCE,
    CONF_SCAN_INTERVAL,
    CONF_THRESHOLD_ALARM,
    CONF_THRESHOLD_CRITICAL,
    CONF_THRESHOLD_NOTICEABLE,
    CONF_THRESHOLD_WARNING,
    CONF_USE_NETZFREQUENZMESSUNG,
    CONFIRM_WINDOW_SECONDS,
    DEFAULT_CONFIRM_ALARM,
    DEFAULT_HOLD_MINUTES,
    DEFAULT_IGNORE_HOUR_CHANGE,
    DEFAULT_LOCAL_TOLERANCE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_THRESHOLDS,
    DOMAIN,
    EVAL_WINDOW_SECONDS,
    EVENT_LOCAL_MISMATCH,
    EVENT_SOURCE_RESTORED,
    EVENT_SOURCE_UNAVAILABLE,
    EVENT_STATUS_CHANGED,
    EVENT_THRESHOLD_MHZ,
    FAST_SOURCE_INTERVAL,
    LOCAL_MISMATCH_SECONDS,
    MIN_SCAN_INTERVAL,
    SOURCE_ELEXON,
    SOURCE_ENERGY_CHARTS,
    SOURCE_FAILURES_BEFORE_UNAVAILABLE,
    SOURCE_GRIDRADAR,
    SOURCE_NETZFREQUENZMESSUNG,
    STALE_AFTER_SECONDS,
    STATUS_NO_DATA,
    STATUS_NORMAL,
    TRADING_BLOCK_MINUTES,
)
from .logic import (
    MismatchTracker,
    SampleBuffer,
    Stats,
    StatusTracker,
    compute_stats,
    confirm_level,
    evaluate_level,
    local_median,
    safe_text,
    severity,
    source_difference_mhz,
)
from .messages import build_event_log
from .notifier import Notifier
from .stats import GridStatistics

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass
class GridFrequencyData:
    """Snapshot handed to the entities."""

    status: str = STATUS_NO_DATA
    raw_level: str | None = None
    awaiting_confirmation: bool = False
    stats: Stats | None = None
    reference_source: str | None = None
    data_age_seconds: float | None = None
    # None = no answer yet (e.g. waiting because of a rate limit)
    sources_available: dict[str, bool | None] = field(default_factory=dict)
    source_errors: dict[str, str] = field(default_factory=dict)
    source_info: dict[str, dict[str, Any]] = field(default_factory=dict)
    source_difference_mhz: float | None = None
    local_frequency: float | None = None
    local_deviation_mhz: float | None = None
    local_sensor_count: int = 0
    local_mismatch: bool = False
    # Daily statistics and events
    today: dict[str, Any] | None = None
    yesterday: dict[str, Any] | None = None
    coverage_percent: float | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    open_event: dict[str, Any] | None = None


def thresholds_from_options(area: str, options: dict[str, Any]) -> dict[str, float]:
    """Return the thresholds for an entry, falling back to area defaults."""
    defaults = DEFAULT_THRESHOLDS[area]
    return {
        key: float(options.get(key, defaults[key]))
        for key in (
            CONF_THRESHOLD_NOTICEABLE,
            CONF_THRESHOLD_WARNING,
            CONF_THRESHOLD_ALARM,
            CONF_THRESHOLD_CRITICAL,
        )
    }


class GridFrequencyCoordinator(DataUpdateCoordinator[GridFrequencyData]):
    """Poll the sources and evaluate the grid frequency."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialise the coordinator."""
        options = entry.options
        scan = max(
            int(options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
            MIN_SCAN_INTERVAL,
        )
        area: str = entry.data[CONF_AREA]
        use_fast = area == AREA_CONTINENTAL_EUROPE and bool(
            options.get(CONF_USE_NETZFREQUENZMESSUNG, False)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {area}",
            update_interval=timedelta(
                seconds=FAST_SOURCE_INTERVAL if use_fast else scan
            ),
        )
        self.area = area
        session = async_get_clientsession(hass)

        # Each source keeps its own minimum interval; the coordinator ticks
        # at the fastest one and only polls sources that are due.
        self.sources: dict[str, FrequencySource] = {}
        if self.area == AREA_CONTINENTAL_EUROPE:
            token = (entry.data.get(CONF_GRIDRADAR_TOKEN) or "").strip()
            if token:
                self.sources[SOURCE_GRIDRADAR] = GridradarSource(session, token, scan)
            if use_fast:
                self.sources[SOURCE_NETZFREQUENZMESSUNG] = NetzfrequenzmessungSource(
                    session, FAST_SOURCE_INTERVAL
                )
            self.sources[SOURCE_ENERGY_CHARTS] = EnergyChartsSource(session, scan)
        elif self.area == AREA_GREAT_BRITAIN:
            self.sources[SOURCE_ELEXON] = ElexonSource(session, scan)

        self.buffers = {sid: SampleBuffer(BUFFER_SECONDS) for sid in self.sources}
        self._available: dict[str, bool | None] = dict.fromkeys(self.sources)
        self._errors: dict[str, str] = {}
        self._failures: dict[str, int] = dict.fromkeys(self.sources, 0)
        self._reauth_started = False

        self.thresholds = thresholds_from_options(self.area, options)
        self.ignore_hour_change = bool(
            options.get(CONF_IGNORE_HOUR_CHANGE, DEFAULT_IGNORE_HOUR_CHANGE[self.area])
        )
        self.local_sensors: list[str] = list(options.get(CONF_LOCAL_SENSORS, []))
        self.local_tolerance = float(
            options.get(CONF_LOCAL_TOLERANCE, DEFAULT_LOCAL_TOLERANCE)
        )
        self.confirm_alarm = bool(
            options.get(CONF_CONFIRM_ALARM, DEFAULT_CONFIRM_ALARM)
        )
        self._status_tracker = StatusTracker(
            float(options.get(CONF_HOLD_MINUTES, DEFAULT_HOLD_MINUTES))
        )
        self._mismatch = MismatchTracker(LOCAL_MISMATCH_SECONDS)
        self._last_status: str | None = None
        self.notifier = Notifier(hass, entry.entry_id, dict(options))
        self.statistics = GridStatistics(
            dt_util.get_default_time_zone(),
            self.thresholds,
            EVENT_THRESHOLD_MHZ[self.area],
            TRADING_BLOCK_MINUTES[self.area],
        )
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}"
        )

    # ------------------------------------------------------------------

    def _fire(self, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "entry_id": self.config_entry.entry_id,
            "name": self.config_entry.title,
            "area": self.area,
            **data,
        }
        self.hass.bus.async_fire(event_type, payload)
        return payload

    def _notify(self, coro: Any, name: str) -> None:
        """Send notifications in the background, never blocking the update."""
        self.config_entry.async_create_background_task(
            self.hass, coro, f"{DOMAIN} {name}"
        )

    def _set_available(self, source_id: str, available: bool, error: str = "") -> None:
        error = safe_text(error)
        previous = self._available.get(source_id)
        self._available[source_id] = available
        if available:
            self._errors.pop(source_id, None)
        else:
            self._errors[source_id] = error
        if previous is None or previous == available:
            return
        if available:
            _LOGGER.info("%s is available again", source_id)
            self._fire(EVENT_SOURCE_RESTORED, {"source": source_id})
        else:
            _LOGGER.warning("%s is unavailable: %s", source_id, error)
            self._fire(EVENT_SOURCE_UNAVAILABLE, {"source": source_id, "error": error})
        self._notify(
            self.notifier.async_source_changed(source_id, available, error),
            "source notification",
        )

    async def _async_poll_sources(self) -> None:
        now = datetime.now(tz=UTC)
        for source_id, source in self.sources.items():
            if not source.is_due(now):
                continue
            try:
                samples = await source.async_fetch()
            except SourceRateLimited:
                _LOGGER.debug("%s: rate limited, skipping this cycle", source_id)
                continue
            except SourceAuthError as err:
                self._set_available(source_id, False, f"authentication failed: {err}")
                if source_id == SOURCE_GRIDRADAR and not self._reauth_started:
                    # Ask once for a new token; Home Assistant shows the
                    # request under Settings until it is answered.
                    self._reauth_started = True
                    self.config_entry.async_start_reauth(self.hass)
                continue
            except SourceError as err:
                self._failures[source_id] += 1
                self._errors[source_id] = safe_text(err)
                _LOGGER.debug(
                    "%s failed (%s in a row): %s",
                    source_id,
                    self._failures[source_id],
                    err,
                )
                if self._failures[source_id] >= SOURCE_FAILURES_BEFORE_UNAVAILABLE:
                    self._set_available(source_id, False, safe_text(err))
                continue
            self._failures[source_id] = 0
            added = self.buffers[source_id].add(samples)
            _LOGGER.debug(
                "%s: %s samples, %s new, first %s, last %s",
                source_id,
                len(samples),
                added,
                samples[0][0].isoformat() if samples else None,
                samples[-1][0].isoformat() if samples else None,
            )
            self._set_available(source_id, True)

    def _pick_reference(self, now: datetime) -> str | None:
        """Use the source with the most recent sample that is not stale.

        Energy-Charts lags one to two minutes, netzfrequenzmessung.de only a
        few seconds, so the freshest source gives the quickest reaction.
        On equal age the order of ``self.sources`` decides.
        """
        best: str | None = None
        best_ts: datetime | None = None
        for source_id, buffer in self.buffers.items():
            newest = buffer.newest
            if newest is None:
                continue
            if (now - newest[0]).total_seconds() > STALE_AFTER_SECONDS:
                continue
            if best_ts is None or newest[0] > best_ts:
                best, best_ts = source_id, newest[0]
        return best

    def _other_levels(self, reference: str, now: datetime) -> list[str]:
        """Levels seen by the other fresh sources over a longer window."""
        levels: list[str] = []
        for source_id, buffer in self.buffers.items():
            newest = buffer.newest
            if source_id == reference or newest is None:
                continue
            if (now - newest[0]).total_seconds() > STALE_AFTER_SECONDS:
                continue
            other = compute_stats(buffer.window(CONFIRM_WINDOW_SECONDS))
            if other is not None:
                levels.append(evaluate_level(other, self.thresholds, False))
        return levels

    def _read_local(self) -> tuple[float | None, int]:
        values: list[float] = []
        for entity_id in self.local_sensors:
            state = self.hass.states.get(entity_id)
            if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
                continue
            try:
                value = float(state.state)
            except ValueError:
                continue
            unit = str(state.attributes.get("unit_of_measurement", "Hz"))
            if unit.lower() == "mhz" and unit != "MHz":
                value /= 1000.0
            elif unit == "kHz":
                value *= 1000.0
            values.append(value)
        return local_median(values), len(values)

    async def async_load_statistics(self) -> None:
        """Restore statistics and events from the last run."""
        self.statistics.load(await self._store.async_load())

    async def async_save_statistics(self) -> None:
        """Save statistics and events now (e.g. on unload)."""
        await self._store.async_save(self.statistics.to_dict())

    def _update_statistics(
        self, data: GridFrequencyData, reference: str | None, now: datetime
    ) -> None:
        if reference is not None:
            self.statistics.add(self.buffers[reference].window(BUFFER_SECONDS))
            self._store.async_delay_save(self.statistics.to_dict, 300)
        stats = self.statistics
        local_day = now.astimezone(stats.tz).date().isoformat()
        if stats.today is not None and stats.today.day == local_day:
            data.today = {
                **stats.today.summary(),
                "minimum_at": stats.today.minimum_at,
                "maximum_at": stats.today.maximum_at,
            }
            data.coverage_percent = stats.coverage_percent(now)
            data.yesterday = stats.yesterday
        elif stats.today is not None:
            # No sample yet today: yesterday is what we have
            data.yesterday = stats.today.summary()
        data.events = [event.as_dict() for event in stats.events]
        data.open_event = stats.open_event
        language = self.hass.config.language or "en"
        for event in stats.pop_finished():
            payload = self._fire(f"{DOMAIN}_event_recorded", event.as_dict())
            if self.hass.services.has_service("logbook", "log"):
                self._notify(
                    self.hass.services.async_call(
                        "logbook",
                        "log",
                        {
                            "name": self.config_entry.title,
                            "message": build_event_log(payload, language),
                            "domain": DOMAIN,
                        },
                    ),
                    "logbook entry",
                )

    async def _async_update_data(self) -> GridFrequencyData:
        await self._async_poll_sources()
        now = datetime.now(tz=UTC)
        data = GridFrequencyData(
            sources_available=dict(self._available),
            source_errors=dict(self._errors),
        )
        for source_id, buffer in self.buffers.items():
            newest = buffer.newest
            data.source_info[source_id] = {
                "last_sample": newest[0].isoformat() if newest else None,
                "last_value": newest[1] if newest else None,
                "age_seconds": round((now - newest[0]).total_seconds())
                if newest
                else None,
                "buffered_samples": len(buffer),
            }

        reference = self._pick_reference(now)
        stats: Stats | None = None
        if reference is not None:
            stats = compute_stats(self.buffers[reference].window(EVAL_WINDOW_SECONDS))

        if stats is None:
            data.status = STATUS_NO_DATA
        else:
            data.reference_source = reference
            data.stats = stats
            data.data_age_seconds = max(0.0, (now - stats.newest).total_seconds())
            data.raw_level = evaluate_level(
                stats, self.thresholds, self.ignore_hour_change
            )
            level = data.raw_level
            if self.confirm_alarm:
                level, data.awaiting_confirmation = confirm_level(
                    data.raw_level, self._other_levels(reference, now)
                )
            data.status = self._status_tracker.update(level, stats.newest)

        if SOURCE_GRIDRADAR in self.buffers and SOURCE_ENERGY_CHARTS in self.buffers:
            data.source_difference_mhz = source_difference_mhz(
                self.buffers[SOURCE_GRIDRADAR], self.buffers[SOURCE_ENERGY_CHARTS]
            )

        if self.local_sensors:
            local, count = self._read_local()
            data.local_frequency = local
            data.local_sensor_count = count
            if local is not None and stats is not None:
                data.local_deviation_mhz = (local - stats.frequency) * 1000.0
            was_active = self._mismatch.active
            data.local_mismatch = self._mismatch.update(
                data.local_deviation_mhz, self.local_tolerance, now
            )
            if data.local_mismatch and not was_active:
                payload = self._fire(
                    EVENT_LOCAL_MISMATCH,
                    {
                        "local_frequency": local,
                        "reference_frequency": stats.frequency if stats else None,
                        "deviation_mhz": round(data.local_deviation_mhz or 0.0, 1),
                        "sensor_count": count,
                    },
                )
                self._notify(
                    self.notifier.async_local_mismatch(payload), "local notification"
                )

        self._update_statistics(data, reference, now)
        self._fire_status_change(data)
        return data

    def _fire_status_change(self, data: GridFrequencyData) -> None:
        previous = self._last_status
        self._last_status = data.status
        if previous is None:
            # First evaluation after start: only report if something is wrong,
            # so a restart during an event is not silently swallowed.
            if severity(data.status) <= 0:
                return
            previous = STATUS_NORMAL
        if previous == data.status:
            return
        stats = data.stats
        both_levels = STATUS_NO_DATA not in (previous, data.status)
        payload = self._fire(
            EVENT_STATUS_CHANGED,
            {
                "old_status": previous,
                "new_status": data.status,
                "escalation": both_levels
                and severity(data.status) > severity(previous),
                "frequency": round(stats.frequency, 4) if stats else None,
                "minimum": round(stats.minimum, 4) if stats else None,
                "maximum": round(stats.maximum, 4) if stats else None,
                "worst_deviation_mhz": (
                    round(stats.worst_deviation_mhz, 1) if stats else None
                ),
                "source": data.reference_source,
            },
        )
        self._notify(self.notifier.async_status_changed(payload), "status notification")
