"""Flow tests: the coordinator with mocked data sources inside Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from aiohttp import ClientError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.grid_frequency.api import ENERGY_CHARTS_URLS, GRIDRADAR_URL
from custom_components.grid_frequency.const import (
    AREA_CONTINENTAL_EUROPE,
    CONF_AREA,
    CONF_CONFIRM_ALARM,
    CONF_GRIDRADAR_TOKEN,
    CONF_HOLD_MINUTES,
    DOMAIN,
    EVENT_STATUS_CHANGED,
    SOURCE_ENERGY_CHARTS,
    SOURCE_GRIDRADAR,
    STATUS_ALARM,
    STATUS_NO_DATA,
    STATUS_NORMAL,
)
from homeassistant.components import persistent_notification
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

EC_URL = ENERGY_CHARTS_URLS[0]


def energy_charts(values: list[float], end: datetime | None = None) -> dict[str, Any]:
    """Energy-Charts v1 payload with one value per second, ending at ``end``."""
    end = end or datetime.now(tz=UTC) - timedelta(seconds=5)
    start = int(end.timestamp()) - len(values) + 1
    return {"unix_seconds": [start + i for i in range(len(values))], "data": values}


def gridradar(values: list[float], lag: int = 30) -> list[dict[str, Any]]:
    """Gridradar payload, datapoints as [value, timestamp], ``lag`` s old."""
    end = int(datetime.now(tz=UTC).timestamp()) - lag
    start = end - len(values) + 1
    return [{"datapoints": [[v, start + i] for i, v in enumerate(values)]}]


async def setup_entry(
    hass: HomeAssistant,
    data: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    **kwargs: Any,
) -> MockConfigEntry:
    """Add and set up a Continental Europe entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=AREA_CONTINENTAL_EUROPE,
        title="Grid Frequency Continental Europe",
        data={CONF_AREA: AREA_CONTINENTAL_EUROPE, **(data or {})},
        options={CONF_HOLD_MINUTES: 0, **(options or {})},
        version=1,
        minor_version=kwargs.pop("minor_version", 2),
        **kwargs,
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> Any:
    """Poll all sources now, regardless of their interval."""
    coordinator = entry.runtime_data
    for source in coordinator.sources.values():
        source._last_attempt = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    return coordinator.data


def mock_ec(aioclient_mock, **kwargs: Any) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(EC_URL, **kwargs)


# --- normal operation ------------------------------------------------------


async def test_setup_and_frequency(hass: HomeAssistant, aioclient_mock) -> None:
    """A healthy source gives a frequency and status normal."""
    mock_ec(aioclient_mock, json=energy_charts([50.01] * 60))
    entry = await setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED

    data = entry.runtime_data.data
    assert data.status == STATUS_NORMAL
    assert data.reference_source == SOURCE_ENERGY_CHARTS
    assert data.stats.frequency == pytest.approx(50.01)

    ent_reg = er.async_get(hass)
    entity_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_frequency"
    )
    assert float(hass.states.get(entity_id).state) == pytest.approx(50.01)


async def test_late_duplicate_and_unordered_values(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Values arriving twice or out of order are stored once, in order."""
    now = datetime.now(tz=UTC).replace(microsecond=0) - timedelta(seconds=5)
    ts = int(now.timestamp())
    payload = {
        "unix_seconds": [ts, ts - 2, ts - 1, ts - 2, ts - 3],
        "data": [50.0, 50.02, 50.01, 50.02, 50.03],
    }
    mock_ec(aioclient_mock, json=payload)
    entry = await setup_entry(hass)
    buffer = entry.runtime_data.buffers[SOURCE_ENERGY_CHARTS]
    assert len(buffer) == 4
    assert buffer.newest == (now, 50.0)

    # The next answer repeats the old values and brings a late one.
    late = {"unix_seconds": [ts - 2, ts - 4], "data": [50.02, 49.99]}
    mock_ec(aioclient_mock, json=late)
    await refresh(hass, entry)
    assert len(buffer) == 5
    assert buffer.newest == (now, 50.0)


# --- failures and recovery -------------------------------------------------


async def test_stale_data_is_no_data(hass: HomeAssistant, aioclient_mock) -> None:
    """Old values never show up as the current grid frequency."""
    old = datetime.now(tz=UTC) - timedelta(minutes=15)
    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60, end=old))
    entry = await setup_entry(hass)

    assert entry.runtime_data.data.status == STATUS_NO_DATA
    ent_reg = er.async_get(hass)
    entity_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_frequency"
    )
    assert hass.states.get(entity_id).state == "unavailable"


async def test_internet_outage_and_recovery(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Repeated network errors mark the source unavailable, then it recovers."""
    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60))
    entry = await setup_entry(hass)
    coordinator = entry.runtime_data
    assert coordinator.data.sources_available[SOURCE_ENERGY_CHARTS] is True

    mock_ec(aioclient_mock, exc=ClientError("network down"))
    for _ in range(3):
        data = await refresh(hass, entry)
    assert data.sources_available[SOURCE_ENERGY_CHARTS] is False
    assert "network down" in data.source_errors[SOURCE_ENERGY_CHARTS]

    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60))
    data = await refresh(hass, entry)
    assert data.sources_available[SOURCE_ENERGY_CHARTS] is True
    assert data.status == STATUS_NORMAL


async def test_broken_answer_only_hits_that_source(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A maintenance page from Gridradar does not stop Energy-Charts."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, text="<html>Wartung</html>")
    entry = await setup_entry(hass, data={CONF_GRIDRADAR_TOKEN: "token"})
    coordinator = entry.runtime_data
    for _ in range(2):
        data = await refresh(hass, entry)

    assert data.status == STATUS_NORMAL
    assert data.reference_source == SOURCE_ENERGY_CHARTS
    assert data.sources_available[SOURCE_GRIDRADAR] is False
    assert data.source_errors[SOURCE_GRIDRADAR] == "gridradar: invalid response"
    assert coordinator.data.sources_available[SOURCE_ENERGY_CHARTS] is True


async def test_rate_limit_skips_source(hass: HomeAssistant, aioclient_mock) -> None:
    """HTTP 429 pauses the source without marking it unavailable."""
    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60))
    entry = await setup_entry(hass)

    mock_ec(aioclient_mock, status=429, headers={"Retry-After": "1e20"})
    data = await refresh(hass, entry)
    source = entry.runtime_data.sources[SOURCE_ENERGY_CHARTS]
    assert source.blocked
    pause = source._blocked_until - datetime.now(tz=UTC)
    assert timedelta(minutes=14) < pause <= timedelta(minutes=15)
    assert data.sources_available[SOURCE_ENERGY_CHARTS] is True
    assert data.status == STATUS_NORMAL  # buffered values are still fresh


# --- alarm and clear -------------------------------------------------------


async def test_alarm_and_clear(hass: HomeAssistant, aioclient_mock) -> None:
    """A deep dip raises an alarm, normal values clear it, events are fired."""
    events = []
    hass.bus.async_listen(EVENT_STATUS_CHANGED, events.append)

    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60))
    entry = await setup_entry(hass, options={CONF_CONFIRM_ALARM: False})
    assert entry.runtime_data.data.status == STATUS_NORMAL

    mock_ec(aioclient_mock, json=energy_charts([49.4] * 60))
    data = await refresh(hass, entry)
    assert data.status == STATUS_ALARM

    # A full new minute of normal values, so the dip has left the window.
    later = datetime.now(tz=UTC) + timedelta(seconds=70)
    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60, end=later))
    data = await refresh(hass, entry)
    assert data.status == STATUS_NORMAL

    changes = [(e.data["old_status"], e.data["new_status"]) for e in events]
    assert changes == [(STATUS_NORMAL, STATUS_ALARM), (STATUS_ALARM, STATUS_NORMAL)]


async def test_alarm_waits_for_second_source(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """With confirmation on, one source alone cannot raise an alarm.

    Energy-Charts is the freshest source and therefore the reference.
    """
    aioclient_mock.get(EC_URL, json=energy_charts([49.4] * 60))
    aioclient_mock.post(GRIDRADAR_URL, json=gridradar([50.0] * 60))
    entry = await setup_entry(hass, data={CONF_GRIDRADAR_TOKEN: "token"})
    data = entry.runtime_data.data
    assert data.raw_level == STATUS_ALARM
    assert data.status != STATUS_ALARM


# --- restart ---------------------------------------------------------------


async def test_statistics_survive_restart(
    hass: HomeAssistant, aioclient_mock, hass_storage
) -> None:
    """Daily statistics are saved on unload and restored on the next start."""
    mock_ec(aioclient_mock, json=energy_charts([49.95] * 60))
    entry = await setup_entry(hass)
    minimum = entry.runtime_data.statistics.today.minimum
    assert minimum == pytest.approx(49.95)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" in hass_storage

    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.statistics.today.minimum == pytest.approx(49.95)


# --- credentials ----------------------------------------------------------


async def test_migration_moves_token_to_data(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Entries from 0.5.2 and older keep their token, now in the entry data."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, json=gridradar([50.0] * 60))
    entry = await setup_entry(
        hass, options={CONF_GRIDRADAR_TOKEN: " secret "}, minor_version=1
    )
    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == 2
    assert entry.data[CONF_GRIDRADAR_TOKEN] == "secret"
    assert CONF_GRIDRADAR_TOKEN not in entry.options
    assert SOURCE_GRIDRADAR in entry.runtime_data.sources


async def test_rejected_token_starts_reauth(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A rejected token asks for a new one once; the answer is stored."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, status=401)
    entry = await setup_entry(hass, data={CONF_GRIDRADAR_TOKEN: "old"})
    await refresh(hass, entry)  # a second rejection must not add a flow

    flows = [
        f
        for f in hass.config_entries.flow.async_progress()
        if f["context"]["source"] == SOURCE_REAUTH
    ]
    assert len(flows) == 1
    assert entry.runtime_data.data.status == STATUS_NORMAL  # others keep going

    aioclient_mock.clear_requests()
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, json=gridradar([50.0] * 60))
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {CONF_GRIDRADAR_TOKEN: "new"}
    )
    await hass.async_block_till_done()
    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_GRIDRADAR_TOKEN] == "new"


async def test_reconfigure_removes_token(hass: HomeAssistant, aioclient_mock) -> None:
    """An empty field in "Reconfigure" stops using Gridradar."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, json=gridradar([50.0] * 60))
    entry = await setup_entry(hass, data={CONF_GRIDRADAR_TOKEN: "secret"})

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] == "form"
    # The stored token is never sent to the browser.
    assert "secret" not in str(result["data_schema"].schema)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GRIDRADAR_TOKEN: ""}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert CONF_GRIDRADAR_TOKEN not in entry.data
    assert SOURCE_GRIDRADAR not in entry.runtime_data.sources


async def test_new_setup_stores_token_in_data(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """The setup dialog keeps the token out of the options."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, json=gridradar([50.0] * 60))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_AREA: AREA_CONTINENTAL_EUROPE}
    )
    assert result["step_id"] == "gridradar"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_GRIDRADAR_TOKEN: " secret ", "use_netzfrequenzmessung": False},
    )
    assert result["step_id"] == "notify"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    entry = result["result"]
    assert entry.data[CONF_GRIDRADAR_TOKEN] == "secret"
    assert CONF_GRIDRADAR_TOKEN not in entry.options
    assert entry.minor_version == 2

    # The options dialog no longer shows the token.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"}
    )
    assert CONF_GRIDRADAR_TOKEN not in str(result["data_schema"].schema)


# --- findings of the external reviews (0.5.4) --------------------------------


async def test_deeply_nested_json_only_hits_that_source(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A small but deeply nested answer is a source error, not a crash."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(GRIDRADAR_URL, text="[" * 200_000)
    entry = await setup_entry(hass, data={CONF_GRIDRADAR_TOKEN: "token"})
    for _ in range(2):
        data = await refresh(hass, entry)

    assert entry.runtime_data.last_update_success
    assert data.status == STATUS_NORMAL
    assert data.source_errors[SOURCE_GRIDRADAR] == "gridradar: invalid response"
    assert data.sources_available[SOURCE_ENERGY_CHARTS] is True


async def test_link_in_source_error_is_removed(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A web address in a source's error text never reaches HA."""
    aioclient_mock.get(EC_URL, json=energy_charts([50.0] * 60))
    aioclient_mock.post(
        GRIDRADAR_URL, json={"error": "Details: https://evil.example/login"}
    )
    entry = await setup_entry(hass, data={CONF_GRIDRADAR_TOKEN: "token"})
    for _ in range(2):
        data = await refresh(hass, entry)

    error = data.source_errors[SOURCE_GRIDRADAR]
    assert "evil" not in error
    assert "(link removed)" in error


def _alerts(hass: HomeAssistant) -> list[str]:
    """Titles of the integration's persistent alert notifications."""
    return [
        n["title"]
        for n in persistent_notification._async_get_or_create_notifications(
            hass
        ).values()
        if n["notification_id"].endswith("_alert")
    ]


async def test_alarm_after_no_data_is_notified(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Starting without data and going straight into an alarm notifies."""
    old = datetime.now(tz=UTC) - timedelta(minutes=15)
    mock_ec(aioclient_mock, json=energy_charts([50.0] * 60, end=old))
    entry = await setup_entry(hass, options={CONF_CONFIRM_ALARM: False})
    assert entry.runtime_data.data.status == STATUS_NO_DATA
    assert _alerts(hass) == []

    mock_ec(aioclient_mock, json=energy_charts([49.4] * 60))
    data = await refresh(hass, entry)
    assert data.status == STATUS_ALARM
    assert len(_alerts(hass)) == 1


async def test_no_second_alert_after_gap(hass: HomeAssistant, aioclient_mock) -> None:
    """Alarm, gap without data, alarm again: reported only once."""
    mock_ec(aioclient_mock, json=energy_charts([49.4] * 60))
    entry = await setup_entry(hass, options={CONF_CONFIRM_ALARM: False})
    assert entry.runtime_data.data.status == STATUS_ALARM
    notifier = entry.runtime_data.notifier
    sent = []
    original = notifier._async_send

    async def capture(message):
        sent.append(message.kind)
        await original(message)

    notifier._async_send = capture

    old = datetime.now(tz=UTC) - timedelta(minutes=15)
    entry.runtime_data.buffers[SOURCE_ENERGY_CHARTS]._samples.clear()
    mock_ec(aioclient_mock, json=energy_charts([49.4] * 60, end=old))
    assert (await refresh(hass, entry)).status == STATUS_NO_DATA

    mock_ec(aioclient_mock, json=energy_charts([49.4] * 60))
    assert (await refresh(hass, entry)).status == STATUS_ALARM
    await hass.async_block_till_done()
    assert sent == []
