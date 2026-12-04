"""Constants for the Grid Frequency Monitor integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "grid_frequency"

NOMINAL_FREQUENCY: Final = 50.0

# Synchronous areas
AREA_CONTINENTAL_EUROPE: Final = "continental_europe"
AREA_GREAT_BRITAIN: Final = "great_britain"
AREAS: Final = [AREA_CONTINENTAL_EUROPE, AREA_GREAT_BRITAIN]

# Data sources
SOURCE_ENERGY_CHARTS: Final = "energy_charts"
SOURCE_GRIDRADAR: Final = "gridradar"
SOURCE_ELEXON: Final = "elexon"
SOURCE_NETZFREQUENZMESSUNG: Final = "netzfrequenzmessung"

SOURCE_NAMES: Final = {
    SOURCE_ENERGY_CHARTS: "Energy-Charts (Fraunhofer ISE)",
    SOURCE_GRIDRADAR: "Gridradar",
    SOURCE_ELEXON: "Elexon BMRS",
    SOURCE_NETZFREQUENZMESSUNG: "netzfrequenzmessung.de",
}

ATTRIBUTION: Final = {
    SOURCE_ENERGY_CHARTS: "Data: energy-charts.info, CC BY 4.0",
    SOURCE_GRIDRADAR: "Data: gridradar.net",
    SOURCE_ELEXON: "Data: Elexon BMRS (BMRS Data Licence)",
    SOURCE_NETZFREQUENZMESSUNG: "Data: netzfrequenzmessung.de (private use)",
}

# Config / options keys
CONF_AREA: Final = "area"
CONF_GRIDRADAR_TOKEN: Final = "gridradar_token"
CONF_USE_NETZFREQUENZMESSUNG: Final = "use_netzfrequenzmessung"
CONF_THRESHOLD_NOTICEABLE: Final = "threshold_noticeable"
CONF_THRESHOLD_WARNING: Final = "threshold_warning"
CONF_THRESHOLD_ALARM: Final = "threshold_alarm"
CONF_THRESHOLD_CRITICAL: Final = "threshold_critical"
CONF_HOLD_MINUTES: Final = "hold_minutes"
CONF_IGNORE_HOUR_CHANGE: Final = "ignore_hour_change"
CONF_LOCAL_SENSORS: Final = "local_sensors"
CONF_LOCAL_TOLERANCE: Final = "local_tolerance"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_CONFIRM_ALARM: Final = "confirm_alarm"

# Notification options
CONF_NOTIFY_MIN_LEVEL: Final = "notify_min_level"
CONF_NOTIFY_ON_CLEAR: Final = "notify_on_clear"
CONF_NOTIFY_LOCAL_MISMATCH: Final = "notify_local_mismatch"
CONF_NOTIFY_SOURCE_OUTAGE: Final = "notify_source_outage"
CONF_NOTIFY_SERVICES: Final = "notify_services"
CONF_NOTIFY_ENTITIES: Final = "notify_entities"
CONF_NOTIFY_PERSISTENT: Final = "notify_persistent"
CONF_NOTIFY_CRITICAL_PUSH: Final = "notify_critical_push"
CONF_TTS_ENTITY: Final = "tts_entity"
CONF_TTS_MEDIA_PLAYERS: Final = "tts_media_players"

NOTIFY_LEVEL_OFF: Final = "off"
NOTIFY_LEVEL_OPTIONS: Final = [
    NOTIFY_LEVEL_OFF,
    "noticeable",
    "warning",
    "alarm",
    "critical",
]
DEFAULT_NOTIFY_MIN_LEVEL: Final = "warning"

# Status levels, ordered from best to worst
STATUS_NO_DATA: Final = "no_data"
STATUS_NORMAL: Final = "normal"
STATUS_NOTICEABLE: Final = "noticeable"
STATUS_WARNING: Final = "warning"
STATUS_ALARM: Final = "alarm"
STATUS_CRITICAL: Final = "critical"

STATUS_LEVELS: Final = [
    STATUS_NORMAL,
    STATUS_NOTICEABLE,
    STATUS_WARNING,
    STATUS_ALARM,
    STATUS_CRITICAL,
]
STATUS_OPTIONS: Final = [STATUS_NO_DATA, *STATUS_LEVELS]

# Default thresholds as deviation from 50 Hz in mHz.
# Continental Europe: 49.9/50.1 noticeable, 49.8/50.2 end of the normal
# band held by reserves, 49.5 pump storage shedding, 49.0 first stage of
# automatic under-frequency load shedding.
# Great Britain: 49.8/50.2 operational band, 49.5/50.5 statutory limits,
# 49.2 frequency standard, 48.8 low frequency demand disconnection.
DEFAULT_THRESHOLDS: Final = {
    AREA_CONTINENTAL_EUROPE: {
        CONF_THRESHOLD_NOTICEABLE: 100,
        CONF_THRESHOLD_WARNING: 200,
        CONF_THRESHOLD_ALARM: 500,
        CONF_THRESHOLD_CRITICAL: 1000,
    },
    AREA_GREAT_BRITAIN: {
        CONF_THRESHOLD_NOTICEABLE: 200,
        CONF_THRESHOLD_WARNING: 500,
        CONF_THRESHOLD_ALARM: 800,
        CONF_THRESHOLD_CRITICAL: 1200,
    },
}

DEFAULT_IGNORE_HOUR_CHANGE: Final = {
    AREA_CONTINENTAL_EUROPE: True,
    AREA_GREAT_BRITAIN: False,
}

DEFAULT_HOLD_MINUTES: Final = 5
DEFAULT_LOCAL_TOLERANCE: Final = 300  # mHz, cheap meters are only ~±100 mHz accurate
DEFAULT_SCAN_INTERVAL: Final = 60  # seconds
MIN_SCAN_INTERVAL: Final = 60  # Energy-Charts allows about 2 requests/minute
# netzfrequenzmessung.de publishes a 3 s moving average every 3 s and asks
# for at most one request per second. We stay well below that.
FAST_SOURCE_INTERVAL: Final = 10  # seconds

# Evaluation windows
EVAL_WINDOW_SECONDS: Final = 60
# Long enough to overlap with delayed sources (free Gridradar data
# arrived about 15 minutes late in practice) for the source comparison.
BUFFER_SECONDS: Final = 30 * 60
# Energy-Charts sometimes publishes in batches several minutes late
FETCH_LOOKBACK_SECONDS: Final = 10 * 60
# A source only counts as unavailable after this many failed polls in a row,
# so a single timeout does not flip the sensor or send a notification.
SOURCE_FAILURES_BEFORE_UNAVAILABLE: Final = 3
STALE_AFTER_SECONDS: Final = 10 * 60
# A second source lags up to ~2 min, so it is checked over a longer window
CONFIRM_WINDOW_SECONDS: Final = 5 * 60
DEFAULT_CONFIRM_ALARM: Final = True
LOCAL_MISMATCH_SECONDS: Final = 120  # mismatch must persist this long

# Hour change: deterministic frequency deviations around the full hour
HOUR_CHANGE_MINUTES_BEFORE: Final = 3
HOUR_CHANGE_MINUTES_AFTER: Final = 3

# Event list: threshold and length of the electricity trading blocks.
# Great Britain swings much more (smaller grid, less inertia) and settles
# in 30 minute periods; Continental Europe trades in 15 minute blocks.
EVENT_THRESHOLD_MHZ: Final = {
    AREA_CONTINENTAL_EUROPE: 50.0,
    AREA_GREAT_BRITAIN: 100.0,
}
TRADING_BLOCK_MINUTES: Final = {
    AREA_CONTINENTAL_EUROPE: 15,
    AREA_GREAT_BRITAIN: 30,
}

# Events
EVENT_STATUS_CHANGED: Final = f"{DOMAIN}_status_changed"
EVENT_LOCAL_MISMATCH: Final = f"{DOMAIN}_local_mismatch"
EVENT_SOURCE_UNAVAILABLE: Final = f"{DOMAIN}_source_unavailable"
EVENT_SOURCE_RESTORED: Final = f"{DOMAIN}_source_restored"
