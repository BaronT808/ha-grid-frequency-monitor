"""Base entity for Grid Frequency Monitor."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN, SOURCE_NAMES
from .coordinator import GridFrequencyCoordinator


class GridFrequencyEntity(CoordinatorEntity[GridFrequencyCoordinator]):
    """Common device info, naming and attribution."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GridFrequencyCoordinator, key: str) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_attribution = " · ".join(
            ATTRIBUTION[source] for source in coordinator.sources
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Grid Frequency Monitor",
            model=", ".join(SOURCE_NAMES[source] for source in coordinator.sources),
            entry_type=DeviceEntryType.SERVICE,
        )
