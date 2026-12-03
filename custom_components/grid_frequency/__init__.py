"""Grid Frequency Monitor integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .blueprint_installer import async_install_blueprints
from .coordinator import GridFrequencyCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

type GridFrequencyConfigEntry = ConfigEntry[GridFrequencyCoordinator]


async def async_setup_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> bool:
    """Set up Grid Frequency Monitor from a config entry."""
    await async_install_blueprints(hass)
    coordinator = GridFrequencyCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(
    hass: HomeAssistant, entry: GridFrequencyConfigEntry
) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)
