"""Install the bundled notification blueprint into the user's config.

Home Assistant only lists blueprints from ``<config>/blueprints``, so the
integration copies its own blueprint there. A file is only written when it
is missing or still carries our "managed" header, so a user who replaced
the file with their own version keeps it.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

BUNDLED_DIR = Path(__file__).parent / "blueprints"
TARGET_SUBDIR = Path("blueprints") / "automation" / DOMAIN
MANAGED_MARKER = "# Managed by Grid Frequency Monitor"


def _install(config_dir: Path) -> list[str]:
    """Copy bundled blueprints, return the names of updated existing files."""
    target_dir = config_dir / TARGET_SUBDIR
    target_dir.mkdir(parents=True, exist_ok=True)
    updated: list[str] = []
    for source in sorted(BUNDLED_DIR.glob("*.yaml")):
        bundled = source.read_text(encoding="utf-8")
        target = target_dir / source.name
        if target.exists():
            current = target.read_text(encoding="utf-8")
            if current == bundled:
                continue
            if not current.startswith(MANAGED_MARKER):
                _LOGGER.info(
                    "Blueprint %s was changed by the user, not overwriting", target
                )
                continue
            updated.append(source.name)
        target.write_text(bundled, encoding="utf-8")
        _LOGGER.info("Installed blueprint %s", target)
    return updated


async def async_install_blueprints(hass: HomeAssistant) -> None:
    """Install or update the bundled blueprints (once per start)."""
    flag = f"{DOMAIN}_blueprints_installed"
    if hass.data.get(flag):
        return
    hass.data[flag] = True
    try:
        updated = await hass.async_add_executor_job(
            _install, Path(hass.config.config_dir)
        )
    except OSError as err:
        _LOGGER.warning("Could not install the Grid Frequency blueprint: %s", err)
        return
    if updated and hass.services.has_service("automation", "reload"):
        # Automations based on an updated blueprint pick up the new version.
        await hass.services.async_call("automation", "reload", blocking=False)
