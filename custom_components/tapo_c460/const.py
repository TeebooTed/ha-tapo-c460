"""Constants for the Tapo C460 integration."""

from __future__ import annotations

DOMAIN = "tapo_c460"
MANUFACTURER = "TP-Link"

# Bus event fired for every new detection. Use it in automations.
EVENT_DETECTION = f"{DOMAIN}_event"

CONF_CLOUD_PASSWORD = "cloud_password"

# Options
CONF_EVENT_INTERVAL = "event_interval"
CONF_STATUS_INTERVAL = "status_interval"
CONF_SNAPSHOT_MAX_AGE = "snapshot_max_age"
CONF_MIN_BATTERY = "min_battery"
CONF_MOTION_RESET = "motion_reset"
CONF_SNAPSHOT_ON_EVENT = "snapshot_on_event"
CONF_NOTIFY_SERVICE = "notify_service"
CONF_NOTIFY_TYPES = "notify_types"
CONF_STREAM_QUALITY = "stream_quality"

DEFAULT_EVENT_INTERVAL = 60  # seconds between event-list checks
DEFAULT_STATUS_INTERVAL = 900  # seconds between battery/status reads
DEFAULT_SNAPSHOT_MAX_AGE = 600  # seconds a cached still stays fresh
DEFAULT_MIN_BATTERY = 20  # % below which background camera wake-ups stop
DEFAULT_MOTION_RESET = 60  # seconds a motion binary sensor stays on
DEFAULT_SNAPSHOT_ON_EVENT = True
DEFAULT_NOTIFY_SERVICE = ""
DEFAULT_STREAM_QUALITY = "HD"

MIN_EVENT_INTERVAL = 15

# Detection types. alarm_type numbers come from the camera's
# searchDetectionList response. Only "6 = person" is confirmed by other
# users; anything unknown is still reported, as "detection", with the raw
# number attached so the mapping can be extended (see README).
EVENT_MOTION = "motion"
EVENT_PERSON = "person"
EVENT_VEHICLE = "vehicle"
EVENT_PET = "pet"
EVENT_DETECTION_GENERIC = "detection"

EVENT_TYPES = [
    EVENT_MOTION,
    EVENT_PERSON,
    EVENT_VEHICLE,
    EVENT_PET,
    EVENT_DETECTION_GENERIC,
]

ALARM_TYPE_MAP: dict[int, str] = {
    2: EVENT_MOTION,  # unconfirmed on the C460: check the log and adjust
    6: EVENT_PERSON,  # reported by other Tapo users
}

PLATFORMS = ["camera", "event", "binary_sensor", "sensor", "button"]
