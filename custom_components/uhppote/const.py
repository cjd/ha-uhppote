"""Constants for the UHPPOTE Access Control integration."""

from __future__ import annotations

DOMAIN = "uhppote"
INTEGRATION_VERSION = "0.2.0"
FRONTEND_URL_BASE = "/uhppote"
CARD_JS_FILENAME = "uhppote-card.js"
MANUFACTURER = "UHPPOTE / WGACCESS"
MODEL_CONTROLLER = "UT0311-L04 (4-Door)"
MODEL_DOOR = "Door Channel"

DEFAULT_PORT = 60000
DEFAULT_POLL_INTERVAL = 2.5
DEFAULT_CLOCK_DRIFT_THRESHOLD = 30
CLOCK_SYNC_COOLDOWN_SECONDS = 300
DOOR_CONFIG_REFRESH_SECONDS = 60.0
MAX_EVENTS_PER_POLL = 50
MAX_EVENT_GAP_JUMP = 500
DEFAULT_PIN = 0
DEFAULT_CARD_END_DATE = "2029-12-31"
CARDS_YAML_FILENAME = "uhppote_cards.yaml"
BUS_EVENT_SWIPE = "uhppote_swipe"
BUS_EVENT_ACTIVITY = "uhppote_activity"
MAX_ACTIVITY_ENTRIES = 500

CONF_HOST = "host"
CONF_PORT = "port"
CONF_SERIAL = "serial"
CONF_NAME = "name"
CONF_ENABLED_DOORS = "enabled_doors"
CONF_DOOR_NAMES = "door_names"
CONF_POLL_INTERVAL = "poll_interval"
CONF_AUTO_CLOCK_SYNC = "auto_clock_sync"
CONF_CLOCK_DRIFT_THRESHOLD = "clock_drift_threshold"

DOOR_COUNT = 4
ALL_DOORS = (1, 2, 3, 4)

DOOR_MODE_NORMALLY_OPEN = 1
DOOR_MODE_NORMALLY_CLOSED = 2
DOOR_MODE_CONTROLLED = 3

DOOR_MODE_TO_NAME: dict[int, str] = {
    DOOR_MODE_NORMALLY_OPEN: "normally_open",
    DOOR_MODE_NORMALLY_CLOSED: "normally_closed",
    DOOR_MODE_CONTROLLED: "controlled",
}

NAME_TO_DOOR_MODE: dict[str, int] = {v: k for k, v in DOOR_MODE_TO_NAME.items()}

DOOR_MODE_OPTIONS = ["controlled", "normally_open", "normally_closed"]

SYSTEM_ERROR_RTC_FAULT = 0x04

EVENT_TYPE_MAP: dict[int, str] = {
    0: "none",
    1: "card_swipe",
    2: "door",
    3: "alarm",
}

DIRECTION_MAP: dict[int, str] = {
    1: "in",
    2: "out",
}

EVENT_REASON_MAP: dict[int, str] = {
    1: "swipe",
    5: "denied_pc_control",
    6: "denied_no_privilege",
    7: "denied_wrong_password",
    8: "denied_anti_passback",
    9: "denied_more_cards",
    10: "denied_first_card_open",
    11: "denied_door_normally_closed",
    12: "denied_interlock",
    13: "denied_limited_times",
    15: "denied_invalid_timezone",
    18: "denied_invalid_date_or_access",
    20: "push_button",
    23: "door_opened",
    24: "door_closed",
    25: "supervisor_open",
    28: "power_on",
    29: "reset",
    31: "push_button_forced_lock",
    32: "push_button_offline",
    33: "push_button_interlock",
    34: "threat",
    37: "open_too_long",
    38: "forced_open",
    39: "fire",
    40: "forced_close",
    41: "theft_guard",
    42: "24h_zone",
    43: "emergency_call",
    44: "remote_open",
    45: "remote_open_usb",
}


def reason_code_to_name(code: int) -> str:
    """Return a human-readable reason identifier for a UHPPOTE reason byte."""
    return EVENT_REASON_MAP.get(code, f"unknown_{code}")
