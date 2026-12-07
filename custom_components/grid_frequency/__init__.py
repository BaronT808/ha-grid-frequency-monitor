"""Grid Frequency Monitor integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_GRIDRADAR_TOKEN
from .coordinator import GridFrequencyCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

type GridFrequencyConfigEntry = ConfigEntry[GridFrequencyCoordinator]


async def async_setup_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> bool:
    """Set up Grid Frequency Monitor from a config entry."""
    coordinator = GridFrequencyCoordinator(hass, entry)
    await coordinator.async_load_statistics()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_migrate_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> bool:
    """Migrate old entries."""
    if entry.version > 1:
        return False  # created by a newer version, cannot downgrade
    if entry.minor_version < 2:
        # 1.2: the Gridradar token belongs to the credentials (entry data),
        # not to the options that are shown in the options dialog.
        options = dict(entry.options)
        data = dict(entry.data)
        token = (options.pop(CONF_GRIDRADAR_TOKEN, None) or "").strip()
        if token:
            data[CONF_GRIDRADAR_TOKEN] = token
        hass.config_entries.async_update_entry(
            entry, data=data, options=options, minor_version=2
        )
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> bool:
    """Unload a config entry."""
    await entry.runtime_data.async_save_statistics()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)
