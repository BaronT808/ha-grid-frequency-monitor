"""Send the notifications configured in the integration options."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_NOTIFY_CRITICAL_PUSH,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_LOCAL_MISMATCH,
    CONF_NOTIFY_MIN_LEVEL,
    CONF_NOTIFY_ON_CLEAR,
    CONF_NOTIFY_PERSISTENT,
    CONF_NOTIFY_SERVICES,
    CONF_NOTIFY_SOURCE_OUTAGE,
    CONF_TTS_ENTITY,
    CONF_TTS_MEDIA_PLAYERS,
    DEFAULT_NOTIFY_MIN_LEVEL,
    DOMAIN,
    SOURCE_NAMES,
)
from .messages import (
    KIND_ALERT,
    KIND_CLEAR,
    KIND_SOURCE_OUTAGE,
    KIND_SOURCE_RESTORED,
    Message,
    StatusNotificationTracker,
    build_local_message,
    build_source_message,
    build_status_message,
)

_LOGGER = logging.getLogger(__name__)

# Makes alarm/critical pushes break through "do not disturb" on phones
# using the Home Assistant Companion app (Android and iOS keys).
CRITICAL_PUSH_DATA: dict[str, Any] = {
    "ttl": 0,
    "priority": "high",
    "channel": "alarm_stream",
    "push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}},
}


class Notifier:
    """Turns coordinator events into notifications."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, options: dict[str, Any]
    ) -> None:
        """Read the notification options."""
        self.hass = hass
        self.entry_id = entry_id
        self.min_level: str = options.get(
            CONF_NOTIFY_MIN_LEVEL, DEFAULT_NOTIFY_MIN_LEVEL
        )
        self.on_clear = bool(options.get(CONF_NOTIFY_ON_CLEAR, True))
        self.local_mismatch = bool(options.get(CONF_NOTIFY_LOCAL_MISMATCH, False))
        self.source_outage = bool(options.get(CONF_NOTIFY_SOURCE_OUTAGE, False))
        self.services: list[str] = list(options.get(CONF_NOTIFY_SERVICES, []))
        self.entities: list[str] = list(options.get(CONF_NOTIFY_ENTITIES, []))
        self.persistent = bool(options.get(CONF_NOTIFY_PERSISTENT, True))
        self.critical_push = bool(options.get(CONF_NOTIFY_CRITICAL_PUSH, False))
        self.tts_entity: str | None = options.get(CONF_TTS_ENTITY) or None
        self.media_players: list[str] = list(options.get(CONF_TTS_MEDIA_PLAYERS, []))
        self._status = StatusNotificationTracker()

    @property
    def language(self) -> str:
        """Language for the texts, following the Home Assistant setting."""
        return self.hass.config.language or "en"

    # -- entry points -----------------------------------------------------

    async def async_status_changed(self, payload: dict[str, Any]) -> None:
        """Handle a status change."""
        kind = self._status.kind(
            payload.get("old_status", ""), payload.get("new_status", ""), self.min_level
        )
        if kind is None or (kind == KIND_CLEAR and not self.on_clear):
            return
        await self._async_send(build_status_message(kind, payload, self.language))

    async def async_local_mismatch(self, payload: dict[str, Any]) -> None:
        """Handle a local mismatch."""
        if self.local_mismatch:
            await self._async_send(build_local_message(payload, self.language))

    async def async_source_changed(
        self, source_id: str, available: bool, error: str
    ) -> None:
        """Handle a source outage or recovery."""
        if not self.source_outage:
            return
        kind = KIND_SOURCE_RESTORED if available else KIND_SOURCE_OUTAGE
        name = SOURCE_NAMES.get(source_id, source_id)
        await self._async_send(build_source_message(kind, name, error, self.language))

    # -- sending ----------------------------------------------------------

    async def _async_send(self, message: Message) -> None:
        if self.persistent:
            persistent_notification.async_create(
                self.hass,
                message.text,
                title=message.title,
                notification_id=f"{DOMAIN}_{self.entry_id}_{message.kind}",
            )
            if message.kind == KIND_CLEAR:
                persistent_notification.async_dismiss(
                    self.hass, f"{DOMAIN}_{self.entry_id}_{KIND_ALERT}"
                )

        for service in self.services:
            data: dict[str, Any] = {"title": message.title, "message": message.text}
            if (
                self.critical_push
                and message.urgent
                and service.startswith("mobile_app_")
            ):
                data["data"] = CRITICAL_PUSH_DATA
            await self._async_call("notify", service, data)

        if self.entities:
            await self._async_call(
                "notify",
                "send_message",
                {"title": message.title, "message": message.text},
                target={"entity_id": self.entities},
            )

        if self.tts_entity and self.media_players:
            await self._async_call(
                "tts",
                "speak",
                {
                    "media_player_entity_id": self.media_players,
                    "message": message.speech,
                    "cache": False,
                },
                target={"entity_id": self.tts_entity},
            )

    async def _async_call(
        self,
        domain: str,
        service: str,
        data: dict[str, Any],
        target: dict[str, Any] | None = None,
    ) -> None:
        if not self.hass.services.has_service(domain, service):
            _LOGGER.warning("Notification target %s.%s does not exist", domain, service)
            return
        try:
            await self.hass.services.async_call(
                domain, service, data, target=target, blocking=True
            )
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning(
                "Sending notification via %s.%s failed: %s", domain, service, err
            )
