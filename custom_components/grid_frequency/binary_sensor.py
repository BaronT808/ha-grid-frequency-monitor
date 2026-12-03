"""Binary sensors for Grid Frequency Monitor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridFrequencyConfigEntry
from .coordinator import GridFrequencyCoordinator
from .entity import GridFrequencyEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridFrequencyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        SourceConnectivitySensor(coordinator, source_id)
        for source_id in coordinator.sources
    ]
    if coordinator.local_sensors:
        entities.append(LocalMismatchSensor(coordinator))
    async_add_entities(entities)


class SourceConnectivitySensor(GridFrequencyEntity, BinarySensorEntity):
    """Whether a data source answers."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: GridFrequencyCoordinator, source_id: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, f"source_{source_id}")
        self._source_id = source_id

    @property
    def is_on(self) -> bool | None:
        """Return True if the source answered on the last poll."""
        data = self.coordinator.data
        if data is None:
            return None
        return data.sources_available.get(self._source_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return details about the last data of this source."""
        data = self.coordinator.data
        if data is None:
            return None
        attrs: dict[str, Any] = dict(data.source_info.get(self._source_id, {}))
        if self._source_id in data.source_errors:
            attrs["last_error"] = data.source_errors[self._source_id]
        return attrs or None


class LocalMismatchSensor(GridFrequencyEntity, BinarySensorEntity):
    """On when local meters disagree with the reference frequency."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: GridFrequencyCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, "local_mismatch")

    @property
    def is_on(self) -> bool | None:
        """Return True on a sustained mismatch."""
        data = self.coordinator.data
        return None if data is None else data.local_mismatch
