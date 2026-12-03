"""Sensors for Grid Frequency Monitor."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfFrequency, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridFrequencyConfigEntry
from .const import (
    CONF_THRESHOLD_ALARM,
    CONF_THRESHOLD_CRITICAL,
    CONF_THRESHOLD_NOTICEABLE,
    CONF_THRESHOLD_WARNING,
    SOURCE_ENERGY_CHARTS,
    SOURCE_GRIDRADAR,
    STATUS_OPTIONS,
)
from .coordinator import GridFrequencyCoordinator, GridFrequencyData
from .entity import GridFrequencyEntity

MILLIHERTZ = "mHz"
MILLIHERTZ_PER_SECOND = "mHz/s"


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


@dataclass(frozen=True, kw_only=True)
class GridFrequencySensorDescription(SensorEntityDescription):
    """Describes a Grid Frequency sensor."""

    value_fn: Callable[[GridFrequencyData], Any]
    exists_fn: Callable[[GridFrequencyCoordinator], bool] = lambda _: True
    always_available: bool = False


SENSORS: tuple[GridFrequencySensorDescription, ...] = (
    GridFrequencySensorDescription(
        key="frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda d: _round(d.stats.frequency, 4) if d.stats else None,
    ),
    GridFrequencySensorDescription(
        key="deviation",
        native_unit_of_measurement=MILLIHERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: _round(d.stats.deviation_mhz, 1) if d.stats else None,
    ),
    GridFrequencySensorDescription(
        key="minimum",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda d: _round(d.stats.minimum, 4) if d.stats else None,
    ),
    GridFrequencySensorDescription(
        key="maximum",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda d: _round(d.stats.maximum, 4) if d.stats else None,
    ),
    GridFrequencySensorDescription(
        key="rocof",
        native_unit_of_measurement=MILLIHERTZ_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: _round(d.stats.max_rocof_mhz_s, 2) if d.stats else None,
    ),
    GridFrequencySensorDescription(
        key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUS_OPTIONS,
        value_fn=lambda d: d.status,
        always_available=True,
    ),
    GridFrequencySensorDescription(
        key="data_age",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value_fn=lambda d: _round(d.data_age_seconds, 0),
    ),
    GridFrequencySensorDescription(
        key="source_difference",
        native_unit_of_measurement=MILLIHERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
        value_fn=lambda d: _round(d.source_difference_mhz, 1),
        exists_fn=lambda c: (
            SOURCE_GRIDRADAR in c.sources and SOURCE_ENERGY_CHARTS in c.sources
        ),
    ),
    GridFrequencySensorDescription(
        key="local_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda d: _round(d.local_frequency, 4),
        exists_fn=lambda c: bool(c.local_sensors),
    ),
    GridFrequencySensorDescription(
        key="local_deviation",
        native_unit_of_measurement=MILLIHERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: _round(d.local_deviation_mhz, 1),
        exists_fn=lambda c: bool(c.local_sensors),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridFrequencyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        GridFrequencySensor(coordinator, description)
        for description in SENSORS
        if description.exists_fn(coordinator)
    )


class GridFrequencySensor(GridFrequencyEntity, SensorEntity):
    """A Grid Frequency sensor."""

    entity_description: GridFrequencySensorDescription

    def __init__(
        self,
        coordinator: GridFrequencyCoordinator,
        description: GridFrequencySensorDescription,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Entities without a value are unavailable, except the status."""
        if not super().available:
            return False
        if self.entity_description.always_available:
            return True
        return self.native_value is not None

    @property
    def native_value(self) -> Any:
        """Return the value."""
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Extra details on the status sensor."""
        if self.entity_description.key == "status":
            data = self.coordinator.data
            thresholds = self.coordinator.thresholds
            attrs: dict[str, Any] = {
                "raw_level": data.raw_level if data else None,
                "awaiting_confirmation": data.awaiting_confirmation if data else False,
                "reference_source": data.reference_source if data else None,
                "threshold_noticeable_mhz": thresholds[CONF_THRESHOLD_NOTICEABLE],
                "threshold_warning_mhz": thresholds[CONF_THRESHOLD_WARNING],
                "threshold_alarm_mhz": thresholds[CONF_THRESHOLD_ALARM],
                "threshold_critical_mhz": thresholds[CONF_THRESHOLD_CRITICAL],
            }
            if data and data.stats:
                attrs["worst_deviation_mhz"] = round(data.stats.worst_deviation_mhz, 1)
                attrs["sample_count"] = data.stats.sample_count
                attrs["last_sample"] = data.stats.newest.isoformat()
            if data and data.source_errors:
                attrs["source_errors"] = data.source_errors
            return attrs
        if self.entity_description.key == "local_frequency":
            data = self.coordinator.data
            return {
                "sensors_used": data.local_sensor_count if data else 0,
                "sensors_configured": len(self.coordinator.local_sensors),
            }
        return None
