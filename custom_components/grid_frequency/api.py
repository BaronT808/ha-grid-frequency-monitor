"""API clients for the grid frequency data sources."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import logging
from typing import Any

import aiohttp

from .const import FETCH_LOOKBACK_SECONDS
from .logic import (
    ParseError,
    Sample,
    parse_elexon,
    parse_energy_charts,
    parse_gridradar,
    parse_netzfrequenzmessung,
    parse_retry_after,
    safe_text,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
USER_AGENT = "HomeAssistant-GridFrequencyMonitor/0.5 (+https://github.com/BaronT808/ha-grid-frequency-monitor)"

ENERGY_CHARTS_URLS = (
    "https://api.energy-charts.info/v2/frequency",
    "https://api.energy-charts.info/frequency",
)
GRIDRADAR_URL = "https://api.gridradar.net/query"
GRIDRADAR_METRIC = "frequency-ucte-median-1s"
ELEXON_URL = "https://data.elexon.co.uk/bmrs/api/v1/system/frequency/stream"
NETZFREQUENZMESSUNG_URL = "https://dat.netzfrequenzmessung.de:9080/frequenz.xml"

# Largest response we read. A normal answer is well below 1 MB.
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
# Pause when a source asks us to slow down without saying how long.
DEFAULT_RETRY_AFTER = 120


class SourceError(Exception):
    """Base error for a data source."""


class SourceAuthError(SourceError):
    """Authentication failed (invalid or expired token)."""


class SourceRateLimited(SourceError):
    """The source asked us to slow down."""

    def __init__(self, retry_after: float | None) -> None:
        """Store the retry delay."""
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class FrequencySource:
    """Base class for a frequency source."""

    source_id: str = ""

    def __init__(
        self, session: aiohttp.ClientSession, min_interval: float = 60
    ) -> None:
        """Initialise the source."""
        self._session = session
        self._blocked_until: datetime | None = None
        self.min_interval = timedelta(seconds=min_interval)
        self._last_attempt: datetime | None = None

    def is_due(self, now: datetime) -> bool:
        """Return True if this source should be polled now.

        A small tolerance keeps a 60 s source from being skipped when the
        coordinator fires a few milliseconds early.
        """
        if self._last_attempt is None:
            return True
        return now - self._last_attempt >= self.min_interval - timedelta(seconds=2)

    @property
    def blocked(self) -> bool:
        """Return True while we respect a Retry-After delay."""
        return (
            self._blocked_until is not None
            and datetime.now(tz=UTC) < self._blocked_until
        )

    async def async_fetch(self) -> list[Sample]:
        """Fetch new samples."""
        if self.blocked:
            raise SourceRateLimited(None)
        self._last_attempt = datetime.now(tz=UTC)
        try:
            return await self._async_fetch()
        except SourceRateLimited as err:
            delay = err.retry_after if err.retry_after else DEFAULT_RETRY_AFTER
            self._blocked_until = datetime.now(tz=UTC) + timedelta(seconds=delay)
            raise
        except ParseError as err:
            raise SourceError(str(err)) from err
        except TimeoutError as err:
            raise SourceError(f"{self.source_id}: timeout") from err
        except aiohttp.ClientError as err:
            raise SourceError(f"{self.source_id}: {err}") from err
        except (ValueError, TypeError, KeyError, IndexError) as err:
            # Not JSON, wrong encoding or an unexpected structure: an error
            # of this source only, never of the whole update.
            raise SourceError(f"{self.source_id}: invalid response") from err

    async def _async_fetch(self) -> list[Sample]:
        raise NotImplementedError

    @staticmethod
    def _check_status(response: aiohttp.ClientResponse) -> None:
        if response.status in (401, 403):
            raise SourceAuthError(f"HTTP {response.status}")
        if response.status == 429:
            raise SourceRateLimited(
                parse_retry_after(response.headers.get("Retry-After"))
            )
        if response.status >= 400:
            raise SourceError(f"HTTP {response.status}")

    @staticmethod
    async def _read_body(response: aiohttp.ClientResponse) -> bytes:
        """Read the body, refusing answers larger than MAX_RESPONSE_BYTES."""
        if (
            response.content_length is not None
            and response.content_length > MAX_RESPONSE_BYTES
        ):
            raise SourceError("response too large")
        body = bytearray()
        async for chunk in response.content.iter_chunked(64 * 1024):
            body.extend(chunk)
            if len(body) > MAX_RESPONSE_BYTES:
                raise SourceError("response too large")
        return bytes(body)

    async def _read_json(self, response: aiohttp.ClientResponse) -> Any:
        """Read and decode a JSON body with the size limit."""
        return json.loads(await self._read_body(response))


class EnergyChartsSource(FrequencySource):
    """Energy-Charts (Fraunhofer ISE), Continental Europe, 1 s values."""

    source_id = "energy_charts"

    def __init__(
        self, session: aiohttp.ClientSession, min_interval: float = 60
    ) -> None:
        """Initialise the source."""
        super().__init__(session, min_interval)
        self._url_index = 0

    async def _async_fetch(self) -> list[Sample]:
        now = datetime.now(tz=UTC)
        params = {
            "start": str(
                int((now - timedelta(seconds=FETCH_LOOKBACK_SECONDS)).timestamp())
            ),
            "end": str(int(now.timestamp())),
        }
        last_error: SourceError | None = None
        for index in range(self._url_index, len(ENERGY_CHARTS_URLS)):
            url = ENERGY_CHARTS_URLS[index]
            async with self._session.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            ) as response:
                if response.status == 404:
                    if index + 1 < len(ENERGY_CHARTS_URLS):
                        _LOGGER.debug(
                            "Energy-Charts %s returned 404, trying fallback", url
                        )
                        last_error = SourceError("HTTP 404")
                        continue
                    # Energy-Charts answers 404 when the requested window
                    # holds no data yet: no new values, not an outage.
                    _LOGGER.debug("Energy-Charts: no data in the requested window")
                    return []
                self._check_status(response)
                payload: Any = await self._read_json(response)
            self._url_index = index
            return parse_energy_charts(payload)
        raise last_error or SourceError("Energy-Charts: no endpoint available")


class GridradarSource(FrequencySource):
    """Gridradar, Continental Europe median, needs a (free) token.

    Free accounts cannot set a time range: each response starts after the
    last value of the previous one (max. one hour), so polling once a
    minute yields a gapless 1 s series.
    """

    source_id = "gridradar"

    def __init__(
        self, session: aiohttp.ClientSession, token: str, min_interval: float = 60
    ) -> None:
        """Initialise the source."""
        super().__init__(session, min_interval)
        token = token.strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        self._token = token

    async def _async_fetch(self) -> list[Sample]:
        body = {"metric": GRIDRADAR_METRIC, "format": "json", "ts": "rfc3339"}
        async with self._session.post(
            GRIDRADAR_URL,
            json=body,
            timeout=REQUEST_TIMEOUT,
            headers={
                "Authorization": f"Bearer {self._token}",
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
        ) as response:
            self._check_status(response)
            payload: Any = await self._read_json(response)
        # Errors may also come as a table: {"columns": ["code", "msg"],
        # "data": [[429, "Limitation: minimum request interval"]]}
        if isinstance(payload, dict) and payload.get("columns") == ["code", "msg"]:
            rows = payload.get("data") or [[None, ""]]
            code, message = (list(rows[0]) + [None, ""])[:2]
            if code == 429:
                raise SourceRateLimited(None)
            if code in (401, 403):
                raise SourceAuthError(safe_text(message))
            raise SourceError(safe_text(f"Gridradar: {code} {message}"))
        if isinstance(payload, dict) and payload.get("error"):
            message = safe_text(payload.get("error"))
            if "token" in message.lower() or "auth" in message.lower():
                raise SourceAuthError(message)
            raise SourceError(f"Gridradar: {message}")
        return parse_gridradar(payload)


class ElexonSource(FrequencySource):
    """Elexon BMRS, Great Britain, values every 15 s, no key required."""

    source_id = "elexon"

    async def _async_fetch(self) -> list[Sample]:
        now = datetime.now(tz=UTC)
        start = now - timedelta(seconds=FETCH_LOOKBACK_SECONDS)
        params = {
            "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "to": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        async with self._session.get(
            ELEXON_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        ) as response:
            self._check_status(response)
            payload: Any = await self._read_json(response)
        return parse_elexon(payload)


class NetzfrequenzmessungSource(FrequencySource):
    """netzfrequenzmessung.de, Continental Europe, 3 s moving average.

    Offered by a private operator for private use. Returns only the latest
    value, so it is polled more often than the other sources (but far
    below the requested maximum of one request per second).
    """

    source_id = "netzfrequenzmessung"

    async def _async_fetch(self) -> list[Sample]:
        async with self._session.get(
            NETZFREQUENZMESSUNG_URL,
            timeout=aiohttp.ClientTimeout(total=8),
            headers={"User-Agent": USER_AGENT, "Accept": "application/xml,text/xml"},
        ) as response:
            self._check_status(response)
            text = (await self._read_body(response)).decode("utf-8", "replace")
        return parse_netzfrequenzmessung(text)
