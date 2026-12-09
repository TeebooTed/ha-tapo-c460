"""Constants for the Tapo C460 integration."""

from __future__ import annotations

DOMAIN = "tapo_c460"
MANUFACTURER = "TP-Link"

# Bus event fired for every new detection. Use it in automations.
EVENT_DETECTION = f"{DOMAIN}_event"
# Bus event fired when a detection's clip has been copied to the clip folder.
EVENT_CLIP_SAVED = f"{DOMAIN}_clip_saved"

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
CONF_NOTIFY_ENABLED = "notify_enabled"
CONF_LIVE_VIEW = "live_view"
CONF_LOCAL_FEED = "local_feed"
CONF_ARCHIVE_ENABLED = "archive_enabled"
CONF_ARCHIVE_FOLDER = "archive_folder"
CONF_ARCHIVE_MAX_MIN = "archive_max_minutes"
CONF_ARCHIVE_MAX_AGE_H = "archive_max_age_hours"
CONF_NOTIFY_COOLDOWN = "notify_cooldown"
CONF_NOTIFY_ACTIONS = "notify_actions"
CONF_NOTIFY_PAUSED_UNTIL = "notify_paused_until"  # set by "Pause alerts"; not on the form
CONF_MODE = "mode"  # current mode; set by the Mode entity, not on the form
CONF_MODE_PRESENCE = "mode_presence"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_EVENTLOG_ENABLED = "eventlog_enabled"
CONF_EVENTLOG_FOLDER = "eventlog_folder"
CONF_EVENTLOG_KEEP_DAYS = "eventlog_keep_days"

MODE_OFF = "off"
MODE_HOME = "home"
MODE_AWAY = "away"
MODE_NIGHT = "night"
MODES = [MODE_OFF, MODE_HOME, MODE_AWAY, MODE_NIGHT]
PROFILE_MODES = [MODE_HOME, MODE_AWAY, MODE_NIGHT]


def mode_key(mode: str, setting: str) -> str:
    """Option key for one mode's setting, e.g. away_interval."""
    return f"{mode}_{setting}"


MODE_SETTINGS = ("notify", "privacy", "interval")
PAUSE_SECONDS = 3600

LIVE_VIEW_DIRECT = "direct"  # pytapo answers the browser's WebRTC offer itself
LIVE_VIEW_HA = "home_assistant"  # go2rtc/HLS read the local feed
LIVE_VIEW_MODES = [LIVE_VIEW_DIRECT, LIVE_VIEW_HA]
STREAM_QUALITIES = ["HD", "VGA"]

DEFAULT_EVENT_INTERVAL = 60  # seconds between event-list checks
DEFAULT_STATUS_INTERVAL = 900  # seconds between battery/status reads
DEFAULT_SNAPSHOT_MAX_AGE = 600  # seconds a cached still stays fresh
DEFAULT_MIN_BATTERY = 20  # % below which background camera wake-ups stop
DEFAULT_MOTION_RESET = 60  # seconds a motion binary sensor stays on
DEFAULT_SNAPSHOT_ON_EVENT = True
DEFAULT_NOTIFY_SERVICE = ""
DEFAULT_STREAM_QUALITY = "HD"
DEFAULT_NOTIFY_ENABLED = True
DEFAULT_LIVE_VIEW = LIVE_VIEW_DIRECT
DEFAULT_LOCAL_FEED = True

DEFAULTS = {
    CONF_EVENT_INTERVAL: DEFAULT_EVENT_INTERVAL,
    CONF_MOTION_RESET: DEFAULT_MOTION_RESET,
    CONF_SNAPSHOT_ON_EVENT: DEFAULT_SNAPSHOT_ON_EVENT,
    CONF_STATUS_INTERVAL: DEFAULT_STATUS_INTERVAL,
    CONF_MIN_BATTERY: DEFAULT_MIN_BATTERY,
    CONF_SNAPSHOT_MAX_AGE: DEFAULT_SNAPSHOT_MAX_AGE,
    CONF_LIVE_VIEW: DEFAULT_LIVE_VIEW,
    CONF_STREAM_QUALITY: DEFAULT_STREAM_QUALITY,
    CONF_LOCAL_FEED: DEFAULT_LOCAL_FEED,
    CONF_NOTIFY_ENABLED: DEFAULT_NOTIFY_ENABLED,
    CONF_NOTIFY_SERVICE: DEFAULT_NOTIFY_SERVICE,
    CONF_ARCHIVE_ENABLED: False,
    CONF_ARCHIVE_FOLDER: "/media/tapo_c460",
    CONF_ARCHIVE_MAX_MIN: 60,
    CONF_ARCHIVE_MAX_AGE_H: 0,
    CONF_NOTIFY_COOLDOWN: 60,
    CONF_NOTIFY_ACTIONS: True,
    CONF_NOTIFY_PAUSED_UNTIL: 0,
    CONF_MODE: MODE_OFF,
    CONF_MODE_PRESENCE: [],
    CONF_NIGHT_START: "22:00:00",
    CONF_NIGHT_END: "06:00:00",
    CONF_EVENTLOG_ENABLED: False,
    CONF_EVENTLOG_FOLDER: "/media/tapo_c460_logs",
    CONF_EVENTLOG_KEEP_DAYS: 14,
    "home_notify": False, "home_privacy": False, "home_interval": 120,
    "away_notify": True, "away_privacy": False, "away_interval": 120,
    "night_notify": True, "night_privacy": False, "night_interval": 60,
}

# Settings screen layout: section -> option keys, in display order.
OPTION_SECTIONS = {
    "detections": [CONF_EVENT_INTERVAL, CONF_MOTION_RESET, CONF_SNAPSHOT_ON_EVENT],
    "notifications": [CONF_NOTIFY_ENABLED, CONF_NOTIFY_SERVICE, CONF_NOTIFY_TYPES,
                      CONF_NOTIFY_COOLDOWN, CONF_NOTIFY_ACTIONS],
    "modes": [CONF_MODE_PRESENCE, CONF_NIGHT_START, CONF_NIGHT_END,
              "home_notify", "home_privacy", "home_interval",
              "away_notify", "away_privacy", "away_interval",
              "night_notify", "night_privacy", "night_interval"],
    "live_view": [CONF_LIVE_VIEW, CONF_STREAM_QUALITY, CONF_LOCAL_FEED],
    "clip_copies": [CONF_ARCHIVE_ENABLED, CONF_ARCHIVE_FOLDER, CONF_ARCHIVE_MAX_MIN,
                    CONF_ARCHIVE_MAX_AGE_H],
    "battery": [CONF_STATUS_INTERVAL, CONF_MIN_BATTERY, CONF_SNAPSHOT_MAX_AGE],
    "logging": [CONF_EVENTLOG_ENABLED, CONF_EVENTLOG_FOLDER, CONF_EVENTLOG_KEEP_DAYS],
}

# Options applied on the fly. Changing any other option reloads the integration.
LIVE_OPTIONS = {
    CONF_EVENT_INTERVAL, CONF_MOTION_RESET, CONF_SNAPSHOT_ON_EVENT,
    CONF_STATUS_INTERVAL, CONF_MIN_BATTERY, CONF_SNAPSHOT_MAX_AGE,
    CONF_STREAM_QUALITY, CONF_NOTIFY_ENABLED, CONF_NOTIFY_SERVICE, CONF_NOTIFY_TYPES,
    CONF_ARCHIVE_MAX_MIN, CONF_ARCHIVE_MAX_AGE_H,
    CONF_NOTIFY_COOLDOWN, CONF_NOTIFY_ACTIONS, CONF_NOTIFY_PAUSED_UNTIL,
    CONF_MODE, CONF_MODE_PRESENCE, CONF_NIGHT_START, CONF_NIGHT_END,
    *(f"{m}_{k}" for m in ("home", "away", "night") for k in ("notify", "privacy", "interval")),
    CONF_EVENTLOG_ENABLED, CONF_EVENTLOG_FOLDER, CONF_EVENTLOG_KEEP_DAYS,
}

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

# alarm_type is the coarse per-detection class. Confirmed on the C460 from a
# real capture: 2 = motion, 6 = person. Used as a fallback when the finer
# events_1 bitfield (below) is absent.
ALARM_TYPE_MAP: dict[int, str] = {
    2: EVENT_MOTION,
    6: EVENT_PERSON,
}

# events_1 is a bitfield on each detection, finer than alarm_type: several bits
# can be set at once (e.g. 34 = motion + person). Confirmed on the C460:
#   2  = motion
#   32 = person   (so 34 = 32 + 2 = person while moving)
# Vehicle and pet live on other bits whose values aren't known yet; any
# unrecognised bit is logged (see the coordinator) so it can be added here.
EVENT_BIT_MAP: dict[int, str] = {
    2: EVENT_MOTION,
    32: EVENT_PERSON,
    # 4: EVENT_VEHICLE,   # TODO: confirm from the log once vehicle fires
    # 8: EVENT_PET,       # TODO: confirm from the log once pet fires
}

# When several bits are set, the primary label is the most specific one.
LABEL_PRIORITY = [EVENT_PERSON, EVENT_VEHICLE, EVENT_PET, EVENT_MOTION,
                  EVENT_DETECTION_GENERIC]

PLATFORMS = ["camera", "event", "binary_sensor", "sensor", "button", "switch", "select", "number", "siren"]
