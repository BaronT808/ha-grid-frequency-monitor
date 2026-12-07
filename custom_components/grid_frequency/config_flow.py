"""Config flow for Grid Frequency Monitor."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ElexonSource,
    EnergyChartsSource,
    GridradarSource,
    SourceAuthError,
    SourceError,
    SourceRateLimited,
)
from .const import (
    AREA_CONTINENTAL_EUROPE,
    AREA_GREAT_BRITAIN,
    AREAS,
    CONF_AREA,
    CONF_CONFIRM_ALARM,
    CONF_GRIDRADAR_TOKEN,
    CONF_HOLD_MINUTES,
    CONF_IGNORE_HOUR_CHANGE,
    CONF_LOCAL_SENSORS,
    CONF_LOCAL_TOLERANCE,
    CONF_NOTIFY_CRITICAL_PUSH,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_LOCAL_MISMATCH,
    CONF_NOTIFY_MIN_LEVEL,
    CONF_NOTIFY_ON_CLEAR,
    CONF_NOTIFY_PERSISTENT,
    CONF_NOTIFY_SERVICES,
    CONF_NOTIFY_SOURCE_OUTAGE,
    CONF_SCAN_INTERVAL,
    CONF_THRESHOLD_ALARM,
    CONF_THRESHOLD_CRITICAL,
    CONF_THRESHOLD_NOTICEABLE,
    CONF_THRESHOLD_WARNING,
    CONF_TTS_ENTITY,
    CONF_TTS_MEDIA_PLAYERS,
    CONF_USE_NETZFREQUENZMESSUNG,
    DEFAULT_CONFIRM_ALARM,
    DEFAULT_HOLD_MINUTES,
    DEFAULT_IGNORE_HOUR_CHANGE,
    DEFAULT_LOCAL_TOLERANCE,
    DEFAULT_NOTIFY_MIN_LEVEL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_THRESHOLDS,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    NOTIFY_LEVEL_OPTIONS,
)

_LOGGER = logging.getLogger(__name__)

AREA_TITLES = {
    AREA_CONTINENTAL_EUROPE: "Continental Europe",
    AREA_GREAT_BRITAIN: "Great Britain",
}

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


async def _validate_gridradar(hass, token: str) -> str | None:
    """Return an error key, or None if the token works."""
    source = GridradarSource(async_get_clientsession(hass), token)
    try:
        await source.async_fetch()
    except SourceAuthError:
        return "invalid_auth"
    except SourceRateLimited:
        return None  # token accepted, just too many requests right now
    except SourceError as err:
        _LOGGER.debug("Gridradar validation failed: %s", err)
        return "cannot_connect"
    return None


async def _validate_public_source(hass, area: str) -> str | None:
    """Check that the token-free source of an area answers."""
    session = async_get_clientsession(hass)
    source = (
        EnergyChartsSource(session)
        if area == AREA_CONTINENTAL_EUROPE
        else ElexonSource(session)
    )
    try:
        await source.async_fetch()
    except SourceRateLimited:
        return None
    except SourceError as err:
        _LOGGER.debug("Source validation for %s failed: %s", area, err)
        return "cannot_connect"
    return None


def _validate_notify(user_input: dict[str, Any]) -> str | None:
    """Return an error key for an incomplete notification setup."""
    if bool(user_input.get(CONF_TTS_ENTITY)) != bool(
        user_input.get(CONF_TTS_MEDIA_PLAYERS)
    ):
        return "tts_incomplete"
    return None


def _notify_schema(hass, options: dict[str, Any]) -> vol.Schema:
    """Schema of the notification page, used by setup and options."""
    notify_services = sorted(
        name
        for name in hass.services.async_services_for_domain("notify")
        if name not in ("send_message", "persistent_notification")
    )
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_NOTIFY_MIN_LEVEL,
            default=options.get(CONF_NOTIFY_MIN_LEVEL, DEFAULT_NOTIFY_MIN_LEVEL),
        ): SelectSelector(
            SelectSelectorConfig(
                options=NOTIFY_LEVEL_OPTIONS,
                translation_key=CONF_NOTIFY_MIN_LEVEL,
                mode=SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Required(
            CONF_NOTIFY_ON_CLEAR, default=options.get(CONF_NOTIFY_ON_CLEAR, True)
        ): BooleanSelector(),
        vol.Required(
            CONF_NOTIFY_LOCAL_MISMATCH,
            default=options.get(CONF_NOTIFY_LOCAL_MISMATCH, False),
        ): BooleanSelector(),
        vol.Required(
            CONF_NOTIFY_SOURCE_OUTAGE,
            default=options.get(CONF_NOTIFY_SOURCE_OUTAGE, False),
        ): BooleanSelector(),
        vol.Required(
            CONF_NOTIFY_PERSISTENT,
            default=options.get(CONF_NOTIFY_PERSISTENT, True),
        ): BooleanSelector(),
    }
    if notify_services:
        current = [
            name
            for name in options.get(CONF_NOTIFY_SERVICES, [])
            if name in notify_services
        ]
        fields[vol.Optional(CONF_NOTIFY_SERVICES, default=current)] = SelectSelector(
            SelectSelectorConfig(
                options=notify_services,
                multiple=True,
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    fields[
        vol.Optional(
            CONF_NOTIFY_ENTITIES, default=options.get(CONF_NOTIFY_ENTITIES, [])
        )
    ] = EntitySelector(EntitySelectorConfig(domain="notify", multiple=True))
    fields[
        vol.Required(
            CONF_NOTIFY_CRITICAL_PUSH,
            default=options.get(CONF_NOTIFY_CRITICAL_PUSH, False),
        )
    ] = BooleanSelector()
    fields[
        vol.Optional(
            CONF_TTS_ENTITY,
            description={"suggested_value": options.get(CONF_TTS_ENTITY)},
        )
    ] = EntitySelector(EntitySelectorConfig(domain="tts"))
    fields[
        vol.Optional(
            CONF_TTS_MEDIA_PLAYERS,
            default=options.get(CONF_TTS_MEDIA_PLAYERS, []),
        )
    ] = EntitySelector(EntitySelectorConfig(domain="media_player", multiple=True))

    return vol.Schema(fields)


class GridFrequencyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup."""

    VERSION = 1
    # 1.2: the Gridradar token moved from the options to the entry data.
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialise the flow."""
        self._area: str | None = None
        self._token: str = ""
        self._options: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the synchronous area."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._area = user_input[CONF_AREA]
            await self.async_set_unique_id(self._area)
            self._abort_if_unique_id_configured()
            if error := await _validate_public_source(self.hass, self._area):
                errors["base"] = error
            elif self._area == AREA_CONTINENTAL_EUROPE:
                return await self.async_step_gridradar()
            else:
                return await self.async_step_notify()

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_AREA, default=AREA_CONTINENTAL_EUROPE
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=AREAS,
                        translation_key=CONF_AREA,
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_gridradar(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional extra sources for Continental Europe."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = (user_input.get(CONF_GRIDRADAR_TOKEN) or "").strip()
            options: dict[str, Any] = {
                CONF_USE_NETZFREQUENZMESSUNG: bool(
                    user_input.get(CONF_USE_NETZFREQUENZMESSUNG, False)
                )
            }
            if token and (error := await _validate_gridradar(self.hass, token)):
                errors["base"] = error
            if not errors:
                self._token = token
                self._options = options
                return await self.async_step_notify()

        schema = vol.Schema(
            {
                vol.Optional(CONF_GRIDRADAR_TOKEN): TOKEN_SELECTOR,
                vol.Required(
                    CONF_USE_NETZFREQUENZMESSUNG, default=False
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="gridradar", data_schema=schema, errors=errors
        )

    async def async_step_notify(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Notifications, can be changed later in the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := _validate_notify(user_input):
                errors["base"] = error
            else:
                assert self._area is not None
                data: dict[str, Any] = {CONF_AREA: self._area}
                if self._token:
                    data[CONF_GRIDRADAR_TOKEN] = self._token
                return self.async_create_entry(
                    title=f"Grid Frequency {AREA_TITLES[self._area]}",
                    data=data,
                    options={**self._options, **user_input},
                )
        return self.async_show_form(
            step_id="notify",
            data_schema=_notify_schema(self.hass, self._options),
            errors=errors,
        )

    # -- credentials: reconfigure and re-authentication --------------------

    async def _async_token_step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Ask for a new Gridradar token; an empty field removes Gridradar."""
        entry = (
            self._get_reauth_entry()
            if self.source == SOURCE_REAUTH
            else self._get_reconfigure_entry()
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            token = (user_input.get(CONF_GRIDRADAR_TOKEN) or "").strip()
            if token and (error := await _validate_gridradar(self.hass, token)):
                errors["base"] = error
            else:
                data = {
                    k: v for k, v in entry.data.items() if k != CONF_GRIDRADAR_TOKEN
                }
                if token:
                    data[CONF_GRIDRADAR_TOKEN] = token
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {vol.Optional(CONF_GRIDRADAR_TOKEN): TOKEN_SELECTOR}
            ),
            errors=errors,
            description_placeholders={"title": entry.title},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Gridradar rejected the stored token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter a new token or leave it empty to stop using Gridradar."""
        return await self._async_token_step("reauth_confirm", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change or remove the Gridradar token."""
        if self._get_reconfigure_entry().data[CONF_AREA] != AREA_CONTINENTAL_EUROPE:
            return self.async_abort(reason="reconfigure_not_supported")
        return await self._async_token_step("reconfigure", user_input)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return GridFrequencyOptionsFlow()


def _number(minimum: float, maximum: float, step: float, unit: str) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=NumberSelectorMode.BOX,
        )
    )


SETTINGS_KEYS = (
    CONF_USE_NETZFREQUENZMESSUNG,
    CONF_THRESHOLD_NOTICEABLE,
    CONF_THRESHOLD_WARNING,
    CONF_THRESHOLD_ALARM,
    CONF_THRESHOLD_CRITICAL,
    CONF_IGNORE_HOUR_CHANGE,
    CONF_CONFIRM_ALARM,
    CONF_HOLD_MINUTES,
    CONF_LOCAL_SENSORS,
    CONF_LOCAL_TOLERANCE,
    CONF_SCAN_INTERVAL,
)
NOTIFY_KEYS = (
    CONF_NOTIFY_MIN_LEVEL,
    CONF_NOTIFY_ON_CLEAR,
    CONF_NOTIFY_LOCAL_MISMATCH,
    CONF_NOTIFY_SOURCE_OUTAGE,
    CONF_NOTIFY_PERSISTENT,
    CONF_NOTIFY_SERVICES,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_CRITICAL_PUSH,
    CONF_TTS_ENTITY,
    CONF_TTS_MEDIA_PLAYERS,
)


class GridFrequencyOptionsFlow(OptionsFlow):
    """Options menu: thresholds and sources, or notifications."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options menu."""
        return self.async_show_menu(step_id="init", menu_options=["settings", "notify"])

    def _save(self, keys: tuple[str, ...], new: dict[str, Any]) -> ConfigFlowResult:
        """Replace one group of options, keep the others."""
        kept = {k: v for k, v in self.config_entry.options.items() if k not in keys}
        return self.async_create_entry(data={**kept, **new})

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Thresholds, sources and local sensors."""
        area = self.config_entry.data[CONF_AREA]
        options = dict(self.config_entry.options)
        errors: dict[str, str] = {}

        if user_input is not None:
            levels = [
                user_input[CONF_THRESHOLD_NOTICEABLE],
                user_input[CONF_THRESHOLD_WARNING],
                user_input[CONF_THRESHOLD_ALARM],
                user_input[CONF_THRESHOLD_CRITICAL],
            ]
            if levels != sorted(levels) or len(set(levels)) != len(levels):
                errors["base"] = "thresholds_order"
            if not errors:
                return self._save(SETTINGS_KEYS, user_input)

        defaults = DEFAULT_THRESHOLDS[area]
        current = {**defaults, **options}
        fields: dict[Any, Any] = {}
        if area == AREA_CONTINENTAL_EUROPE:
            fields[
                vol.Required(
                    CONF_USE_NETZFREQUENZMESSUNG,
                    default=options.get(CONF_USE_NETZFREQUENZMESSUNG, False),
                )
            ] = BooleanSelector()
        for key in (
            CONF_THRESHOLD_NOTICEABLE,
            CONF_THRESHOLD_WARNING,
            CONF_THRESHOLD_ALARM,
            CONF_THRESHOLD_CRITICAL,
        ):
            fields[vol.Required(key, default=current[key])] = _number(
                10, 2500, 10, "mHz"
            )
        fields[
            vol.Required(
                CONF_IGNORE_HOUR_CHANGE,
                default=options.get(
                    CONF_IGNORE_HOUR_CHANGE, DEFAULT_IGNORE_HOUR_CHANGE[area]
                ),
            )
        ] = BooleanSelector()
        fields[
            vol.Required(
                CONF_CONFIRM_ALARM,
                default=options.get(CONF_CONFIRM_ALARM, DEFAULT_CONFIRM_ALARM),
            )
        ] = BooleanSelector()
        fields[
            vol.Required(
                CONF_HOLD_MINUTES,
                default=options.get(CONF_HOLD_MINUTES, DEFAULT_HOLD_MINUTES),
            )
        ] = _number(0, 60, 1, "min")
        fields[
            vol.Optional(
                CONF_LOCAL_SENSORS,
                default=options.get(CONF_LOCAL_SENSORS, []),
            )
        ] = EntitySelector(
            EntitySelectorConfig(
                domain="sensor", device_class="frequency", multiple=True
            )
        )
        fields[
            vol.Required(
                CONF_LOCAL_TOLERANCE,
                default=options.get(CONF_LOCAL_TOLERANCE, DEFAULT_LOCAL_TOLERANCE),
            )
        ] = _number(50, 2000, 10, "mHz")
        fields[
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            )
        ] = _number(MIN_SCAN_INTERVAL, 600, 10, "s")

        return self.async_show_form(
            step_id="settings", data_schema=vol.Schema(fields), errors=errors
        )

    async def async_step_notify(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Where and when to send notifications."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := _validate_notify(user_input):
                errors["base"] = error
            else:
                return self._save(NOTIFY_KEYS, user_input)
        return self.async_show_form(
            step_id="notify",
            data_schema=_notify_schema(self.hass, dict(self.config_entry.options)),
            errors=errors,
        )
