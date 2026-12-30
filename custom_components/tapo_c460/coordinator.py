"""Camera connection, polling and event dispatch for the Tapo C460."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any

from pytapo import Tapo
from pytapo.media_stream.snapshot import getRecordingSnapshot, getSnapshot

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import controls as ctl
from .eventlog import EventLog
from .issues import ISSUE_LOCKED, ISSUE_SD_CARD, ISSUE_UNREACHABLE, set_issue
from .const import (
    ALARM_TYPE_MAP,
    EVENT_BIT_MAP,
    LABEL_PRIORITY,
    CONF_ARCHIVE_MAX_AGE_H,
    CONF_ARCHIVE_MAX_MIN,
    DEFAULTS,
    CONF_CLOUD_PASSWORD,
    CONF_EVENT_INTERVAL,
    CONF_EVENTLOG_ENABLED,
    CONF_EVENTLOG_FOLDER,
    CONF_EVENTLOG_KEEP_DAYS,
    CONF_MIN_BATTERY,
    CONF_NOTIFY_ACTIONS,
    CONF_NOTIFY_COOLDOWN,
    CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_PAUSED_UNTIL,
    CONF_NOTIFY_SERVICE,
    CONF_NOTIFY_TYPES,
    CONF_STREAM_QUALITY,
    CONF_SNAPSHOT_MAX_AGE,
    CONF_SNAPSHOT_ON_EVENT,
    CONF_STATUS_INTERVAL,
    DEFAULT_EVENT_INTERVAL,
    DEFAULT_MIN_BATTERY,
    DEFAULT_STREAM_QUALITY,
    DEFAULT_SNAPSHOT_MAX_AGE,
    DEFAULT_SNAPSHOT_ON_EVENT,
    DEFAULT_STATUS_INTERVAL,
    DOMAIN,
    EVENT_DETECTION,
    EVENT_DETECTION_GENERIC,
    EVENT_TYPES,
)

_LOGGER = logging.getLogger(__name__)

# How far back each event check looks, on top of the polling interval.
# Overlap is harmless: events are de-duplicated.
LOOKBACK_EXTRA = 300

# How long checks must keep failing before Repairs says the camera is unreachable.
UNREACHABLE_AFTER = 2 * 3600

SD_OK = {"normal", "full", "formatting", "recording"}

PERCENT_KEYS = ("percent", "battery_percent", "power_percent", "electricity", "battery")
CHARGING_KEYS = ("charging", "is_charging", "charge_status", "charging_status", "battery_charging")
SOURCE_KEYS = ("power_mode", "power_source", "power", "mode")


def create_client(hass: HomeAssistant | None, host: str, password: str) -> Tapo:
    """Log in to the camera. Blocking: run in an executor."""
    # Battery Tapo cameras have no camera account: the local API takes the
    # user "admin" and the TP-Link cloud password.
    return Tapo(host, "admin", password, password, hass=hass, printWarnInformation=False)


def find_value(data: Any, keys: tuple[str, ...]) -> Any:
    """Return the first value found under any of keys, searching nested dicts."""
    if isinstance(data, dict):
        for key in keys:
            if key in data and not isinstance(data[key], dict):
                return data[key]
        for value in data.values():
            found = find_value(value, keys)
            if found is not None:
                return found
    elif isinstance(data, list):
        for item in data:
            found = find_value(item, keys)
            if found is not None:
                return found
    return None


ACTION_PREFIX = "TAPO_C460"


def notification_actions(entry_id: str, camera_entity_id: str | None,
                         siren: bool) -> list[dict[str, str]]:
    """Buttons for the companion app notification."""
    actions = []
    if camera_entity_id:
        actions.append({"action": "URI", "title": "View live",
                        "uri": f"entityId:{camera_entity_id}"})
    if siren:
        actions.append({"action": f"{ACTION_PREFIX}_SIREN_{entry_id}", "title": "Sound siren"})
    actions.append({"action": f"{ACTION_PREFIX}_PAUSE_{entry_id}", "title": "Pause alerts 1 h"})
    return actions


def parse_sd_card(raw: Any) -> dict[str, Any]:
    """Flatten getSDCard's [{"hd_info_1": {...}}] reply into one dict."""
    items = raw if isinstance(raw, list) else [raw]
    for item in items:
        if not isinstance(item, dict):
            continue
        for value in item.values():
            if isinstance(value, dict):
                return dict(value)
        if "status" in item:
            return dict(item)
    return {}


def basic_info_of(response: dict) -> dict:
    """Unwrap getBasicInfo's response."""
    return response.get("device_info", {}).get("basic_info", response) or {}


def detection_type(alarm_type: Any) -> str:
    """Map a camera alarm_type to one of EVENT_TYPES."""
    try:
        return ALARM_TYPE_MAP.get(int(alarm_type), EVENT_DETECTION_GENERIC)
    except (TypeError, ValueError):
        return EVENT_DETECTION_GENERIC


def parse_events_1(value: Any) -> int | None:
    """events_1 as a non-negative int, or None when missing or not numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def labels_from_events1(value: int) -> tuple[list[str], int]:
    """Return (matched labels, leftover unknown bits) for an events_1 bitfield."""
    labels: list[str] = []
    known = 0
    for bit, label in EVENT_BIT_MAP.items():
        if value & bit:
            labels.append(label)
            known |= bit
    return labels, value & ~known


def primary_label(labels: list[str], alarm_type: Any) -> str:
    """The single most specific label, falling back to the alarm_type map."""
    for label in LABEL_PRIORITY:
        if label in labels:
            return label
    return detection_type(alarm_type)


@dataclass
class Detection:
    """One detection read from the camera."""

    type: str
    alarm_type: Any
    start: datetime
    end: datetime | None
    camera_start_time: int  # start time on the camera's own clock
    raw: dict = field(repr=False, default_factory=dict)
    image: bytes | None = field(repr=False, default=None)  # picture taken for it
    events_1: int | None = None  # raw camera bitfield, finer than alarm_type
    labels: list[str] = field(default_factory=list)  # all detection types in this event

    @property
    def key(self) -> tuple:
        return (self.camera_start_time, str(self.alarm_type))

    def as_event_data(self, device_id: str | None, camera_entity: str | None) -> dict:
        return {
            "type": self.type,
            "labels": self.labels,
            "alarm_type": self.alarm_type,
            "events_1": self.events_1,
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "device_id": device_id,
            "camera_entity_id": camera_entity,
        }


class TapoC460Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the camera for detections and battery status."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, tapo: Tapo) -> None:
        self.options = {**entry.options}
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_HOST]}",
            update_interval=timedelta(
                seconds=self.options.get(CONF_EVENT_INTERVAL, DEFAULT_EVENT_INTERVAL)
            ),
        )
        self.tapo = tapo
        self.host: str = entry.data[CONF_HOST]
        self._password: str = entry.data[CONF_CLOUD_PASSWORD]
        self._api_lock = asyncio.Lock()
        self._snapshot_lock = asyncio.Lock()

        self.basic_info: dict = {}
        self.status_raw: dict = {}
        self.battery_percent: int | None = None
        self.charging: Any = None
        self.power_source: Any = None
        self._last_status = 0.0

        self._seen: dict[tuple, float] = {}
        self._primed = False
        self.last_detection: Detection | None = None
        self.unknown_alarm_types: set[str] = set()
        self.unknown_event_bits: set[int] = set()

        self.last_image: bytes | None = None
        self.last_image_time = 0.0
        self.last_recording_start: int | None = None
        self.last_recording_time: str | None = None
        self._last_snapshot_failure: float | None = None

        self.device_id: str | None = None  # set by __init__ after device registry
        self.camera_entity_id: str | None = None  # set by the camera entity
        self.live_feed = None  # LiveFeed, set by __init__
        self.archiver = None  # ClipArchiver, set by __init__

        self.control_states: dict[str, Any] = {}
        self.supported_controls: list[str] = []
        self._controls_probed = False

        self.sd_card: dict[str, Any] | None = None  # None = not read / not supported
        self.wifi_rssi: int | None = None
        self._wifi_supported: bool | None = None
        self._last_notified = 0.0
        self.battery_history = None  # BatteryHistory, set by __init__
        self.modes = None  # ModeManager, set by __init__
        self.event_log = EventLog(hass, "tapo_c460", "C460")
        self._configure_event_log()
        self._failing_since: float | None = None

    # ---- settings ------------------------------------------------------

    @property
    def stream_quality(self) -> str:
        return self.options.get(CONF_STREAM_QUALITY, DEFAULT_STREAM_QUALITY)

    def _configure_event_log(self) -> None:
        o = {**DEFAULTS, **self.options}
        self.event_log.configure(o[CONF_EVENTLOG_ENABLED], o[CONF_EVENTLOG_FOLDER],
                                 o[CONF_EVENTLOG_KEEP_DAYS])

    def apply_options(self, options: dict[str, Any]) -> None:
        """Take changed settings into use without restarting anything."""
        self.options = {**options}
        self._configure_event_log()
        self.update_interval = timedelta(
            seconds=self.options.get(CONF_EVENT_INTERVAL, DEFAULT_EVENT_INTERVAL)
        )
        if self.modes is not None:
            self.modes.start()  # presence entities or night times may have changed
        if self.archiver is not None:
            o = {**DEFAULTS, **self.options}
            self.archiver.settings.max_total = float(o[CONF_ARCHIVE_MAX_MIN]) * 60
            self.archiver.settings.max_age = float(o[CONF_ARCHIVE_MAX_AGE_H]) * 3600
            self.hass.async_create_task(self.archiver.async_enforce_limits())
        self.async_update_listeners()

    # ---- helpers -------------------------------------------------------

    def signal(self, name: str) -> str:
        return f"{DOMAIN}_{self.config_entry.entry_id}_{name}"

    async def call(self, func, *args):
        """Run a blocking pytapo call, one at a time."""
        async with self._api_lock:
            return await self.hass.async_add_executor_job(func, *args)

    @property
    def battery_low(self) -> bool:
        """True when background wake-ups should stop to save the battery."""
        if self.battery_percent is None:
            return False
        if self.charging_active:
            return False
        return self.battery_percent < self.options.get(CONF_MIN_BATTERY, DEFAULT_MIN_BATTERY)

    @property
    def charging_active(self) -> bool:
        value = self.charging
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value > 0
        if isinstance(value, str):
            return value.lower() in ("1", "true", "charging", "on", "yes")
        return False

    # ---- polling -------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        now = time.monotonic()
        status_due = now - self._last_status >= self.options.get(
            CONF_STATUS_INTERVAL, DEFAULT_STATUS_INTERVAL
        )
        try:
            if status_due or not self.basic_info:
                await self._refresh_status()
                self._last_status = now
            # When the battery is low, only look for events along with the
            # (rare) status read, so the camera is woken less often.
            if not self.battery_low or status_due:
                await self._check_events()
        except Exception as err:  # pytapo raises bare Exceptions
            self._record_failure(err)
            raise UpdateFailed(f"Camera at {self.host} did not answer: {err}") from err
        self._record_success()
        return {
            "battery": self.battery_percent,
            "charging": self.charging,
            "last_detection": self.last_detection,
        }

    def _record_failure(self, err: Exception) -> None:
        text = str(err).lower()
        locked = "suspension" in text or "temporary" in text
        set_issue(self.hass, self.config_entry, ISSUE_LOCKED, locked)
        now = time.monotonic()
        if self._failing_since is None:
            self._failing_since = now
        if now - self._failing_since >= UNREACHABLE_AFTER:
            hours = round((now - self._failing_since) / 3600, 1)
            set_issue(self.hass, self.config_entry, ISSUE_UNREACHABLE, True,
                      {"host": self.host, "hours": str(hours)})

    def _record_success(self) -> None:
        if self._failing_since is not None:
            self._failing_since = None
            set_issue(self.hass, self.config_entry, ISSUE_UNREACHABLE, False)
            set_issue(self.hass, self.config_entry, ISSUE_LOCKED, False)

    async def async_check_now(self) -> None:
        """Read status and detections right away, even on low battery."""
        await self._refresh_status()
        self._last_status = time.monotonic()
        await self._check_events()
        self.async_update_listeners()

    async def _refresh_status(self) -> None:
        info = await self.call(self.tapo.getBasicInfo)
        self.basic_info = basic_info_of(info)
        status: dict[str, Any] = {}
        for name in ("getBatteryStatus", "getPowerMode"):
            func = getattr(self.tapo, name, None)
            if func is None:
                continue
            try:
                status[name] = await self.call(func)
            except Exception as err:  # noqa: BLE001 - optional on some firmware
                _LOGGER.debug("%s not supported: %s", name, err)
        self.status_raw = status
        percent = find_value(status.get("getBatteryStatus"), PERCENT_KEYS)
        if percent is None:
            percent = find_value(self.basic_info, PERCENT_KEYS)
        try:
            self.battery_percent = int(percent) if percent is not None else None
        except (TypeError, ValueError):
            self.battery_percent = None
        self.charging = find_value(status.get("getBatteryStatus"), CHARGING_KEYS)
        self.power_source = find_value(status.get("getPowerMode"), SOURCE_KEYS)
        await self._refresh_sd_card()
        await self._refresh_controls()
        await self._refresh_wifi()
        if self.battery_history is not None and self.battery_percent is not None:
            self.battery_history.add(self.battery_percent, self.charging_active)

    async def _refresh_wifi(self) -> None:
        if self._wifi_supported is False:
            return

        def read():
            return self.tapo.executeFunction(
                "getConnectionType", {"network": {"get_connection_type": {}}})

        try:
            raw = await self.call(read)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Wi-Fi signal not available: %s", err)
            if self._wifi_supported is None:
                self._wifi_supported = False
            return
        value = find_value(raw, ("rssiValue", "rssi_value", "signal_level_dbm"))
        if value is None:
            value = find_value(raw, ("rssi",))
        try:
            rssi = int(value)
        except (TypeError, ValueError):
            rssi = None
        if rssi is not None and rssi > 0:
            rssi = None  # a 0-4 "bars" value, not dBm
        self._wifi_supported = rssi is not None
        self.wifi_rssi = rssi

    async def _refresh_sd_card(self) -> None:
        try:
            raw = await self.call(self.tapo.getSDCard)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("microSD status not available: %s", err)
            return
        info = parse_sd_card(raw)
        self.sd_card = info
        status = info.get("status")
        problem = status is None or str(status).lower() not in SD_OK
        set_issue(self.hass, self.config_entry, ISSUE_SD_CARD, problem,
                  {"status": str(status or "no card")})

    async def _refresh_controls(self) -> None:
        if not self._controls_probed:
            states = await self.call(ctl.probe, self.tapo)
            self.supported_controls = list(states)
            self._controls_probed = True
            _LOGGER.debug("Supported controls on %s: %s", self.host, self.supported_controls)
        else:
            states = await self.call(ctl.read_states, self.tapo, self.supported_controls)
        self.control_states.update(states)

    async def async_set_control(self, key: str, value: Any) -> None:
        """Change a camera setting (wakes the camera)."""
        control = ctl.BY_KEY[key]
        try:
            await self.call(control.write, self.tapo, value)
        except Exception as err:
            raise HomeAssistantError(f"The camera did not accept the change: {err}") from err
        self.control_states[key] = value
        self.async_update_listeners()

    async def _check_events(self) -> None:
        interval = self.options.get(CONF_EVENT_INTERVAL, DEFAULT_EVENT_INTERVAL)
        lookback = interval * 3 + LOOKBACK_EXTRA

        def fetch():
            correction = self.tapo.getTimeCorrection() or 0
            camera_now = int(time.time()) - correction
            events = self.tapo.getEvents(
                startTime=camera_now - lookback, endTime=camera_now + 60
            )
            return events, correction

        events, correction = await self.call(fetch)

        new: list[Detection] = []
        for raw in events or []:
            start = int(raw.get("start_time", 0))
            end = raw.get("end_time")
            alarm_type = raw.get("alarm_type", raw.get("event_type"))
            events_1 = parse_events_1(raw.get("events_1"))
            labels, unknown_bits = (
                labels_from_events1(events_1) if events_1 is not None else ([], 0)
            )
            det = Detection(
                type=primary_label(labels, alarm_type),
                alarm_type=alarm_type,
                start=datetime.fromtimestamp(start, timezone.utc),
                end=datetime.fromtimestamp(int(end), timezone.utc) if end else None,
                camera_start_time=start - correction,
                raw=raw,
                events_1=events_1,
                labels=labels,
            )
            if det.key in self._seen:
                continue
            self._seen[det.key] = time.time()
            new.append(det)
            if unknown_bits and unknown_bits not in self.unknown_event_bits:
                self.unknown_event_bits.add(unknown_bits)
                _LOGGER.info(
                    "Unmapped events_1 bit(s) %s (events_1=%s); primary label "
                    "'%s'. Add the bit to EVENT_BIT_MAP in const.py once you know what "
                    "it is - this is how vehicle/pet get labelled (raw event: %s)",
                    unknown_bits, events_1, det.type, raw,
                )
            if det.type == EVENT_DETECTION_GENERIC \
                    and str(alarm_type) not in self.unknown_alarm_types:
                self.unknown_alarm_types.add(str(alarm_type))
                _LOGGER.info(
                    "Unmapped alarm_type %s from %s (raw event: %s). Add it to "
                    "ALARM_TYPE_MAP in const.py once you know what it is",
                    alarm_type, self.host, raw,
                )

        # Forget keys well outside the lookback window.
        cutoff = time.time() - lookback * 4
        self._seen = {k: t for k, t in self._seen.items() if t >= cutoff}

        if not self._primed:
            # First check after start-up: remember what is already there
            # without announcing old events again.
            self._primed = True
            if new:
                self.last_detection = max(new, key=lambda d: d.start)
            return

        for det in sorted(new, key=lambda d: d.start):
            await self._dispatch(det)

    # ---- event handling ------------------------------------------------

    async def _dispatch(self, det: Detection) -> None:
        self.last_detection = det
        _LOGGER.debug("New %s detection on %s: %s", det.type, self.host, det.raw)

        if self.options.get(CONF_SNAPSHOT_ON_EVENT, DEFAULT_SNAPSHOT_ON_EVENT):
            await self.async_event_snapshot(det)
            det.image = self.last_image
        if self.archiver is not None:
            self.archiver.enqueue(det)

        async_dispatcher_send(self.hass, self.signal("detection"), det)
        self.hass.bus.async_fire(
            EVENT_DETECTION, det.as_event_data(self.device_id, self.camera_entity_id)
        )
        await self.event_log.log(
            "detection", start=det.start, camera=self.config_entry.title,
            alarm_type=det.alarm_type, labels=det.labels, events_1=det.events_1, raw=det.raw,
        )
        await self._notify(det)

    @property
    def notify_paused_until(self) -> float:
        return float(self.options.get(CONF_NOTIFY_PAUSED_UNTIL) or 0)

    async def _notify(self, det: Detection) -> None:
        o = {**DEFAULTS, **self.options}
        if not o[CONF_NOTIFY_ENABLED]:
            return
        service = (o.get(CONF_NOTIFY_SERVICE) or "").strip()
        if not service:
            return
        types = o.get(CONF_NOTIFY_TYPES) or EVENT_TYPES
        if det.type not in types:
            return
        now = time.time()
        if now < self.notify_paused_until:
            _LOGGER.debug("Alerts paused; not notifying about %s", det.type)
            return
        cooldown = float(o[CONF_NOTIFY_COOLDOWN] or 0)
        if cooldown and now - self._last_notified < cooldown:
            _LOGGER.debug("Within the %s s notification cooldown; skipping", cooldown)
            return
        self._last_notified = now

        domain, _, name = service.partition(".")
        if not name:
            domain, name = "notify", domain
        camera_name = self.basic_info.get("device_alias") or "Tapo C460"
        local = det.start.astimezone()
        data: dict[str, Any] = {
            "title": f"{camera_name}: {det.type}",
            "message": f"{det.type.capitalize()} detected at {local:%H:%M:%S}",
        }
        extra: dict[str, Any] = {"tag": f"{DOMAIN}_{self.config_entry.entry_id}"}
        if self.camera_entity_id:
            extra["image"] = f"/api/camera_proxy/{self.camera_entity_id}"
            extra["entity_id"] = self.camera_entity_id
        if o[CONF_NOTIFY_ACTIONS]:
            extra["actions"] = notification_actions(
                self.config_entry.entry_id, self.camera_entity_id,
                siren="siren" in self.supported_controls,
            )
        data["data"] = extra
        try:
            await self.hass.services.async_call(domain, name, data, blocking=False)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Could not send notification via %s: %s", service, err)

    # ---- images --------------------------------------------------------

    async def async_event_snapshot(self, det: Detection) -> None:
        """Store the camera's thumbnail for this detection, or a live still."""
        async with self._snapshot_lock:
            image = None
            try:
                image = await getRecordingSnapshot(self.tapo, det.camera_start_time)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("No recording thumbnail: %s", err)
            if image is None:
                try:
                    image = await getSnapshot(self.tapo)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.debug("Live snapshot failed: %s", err)
                if image:
                    self._store_image(image)
            else:
                self._store_image(image, recording_start=det.camera_start_time)

    async def async_snapshot(self, force: bool = False) -> bytes | None:
        """Return the latest motion recording's thumbnail, waking the camera only when needed.

        The C460 acknowledges the live-still request but sends no image, so
        only the thumbnails saved on the SD card are used here.
        """
        max_age = float(self.options.get(CONF_SNAPSHOT_MAX_AGE, DEFAULT_SNAPSHOT_MAX_AGE))

        def cached() -> bool:
            now = time.time()
            if self.last_image and not force:
                if now - self.last_image_time < max_age or self.battery_low:
                    return True
            if (
                not force
                and self._last_snapshot_failure is not None
                and now - self._last_snapshot_failure < min(max_age, 300)
            ):
                return True
            return False

        if cached():
            return self.last_image
        if self._snapshot_lock.locked() and self.last_image and not force:
            return self.last_image
        async with self._snapshot_lock:
            # Another request may have fetched the picture while this one waited.
            if cached():
                return self.last_image
            try:
                latest = await self._latest_motion_recordings()
                if not latest:
                    if self.last_image:
                        self.last_image_time = time.time()
                        return self.last_image
                    _LOGGER.warning("No motion recording found on %s for a snapshot", self.host)
                    self._last_snapshot_failure = time.time()
                    return self.last_image
                if (
                    self.last_image
                    and self.last_recording_start is not None
                    and latest[0] <= self.last_recording_start
                ):
                    # Nothing newer: keep the picture and start a new cache period.
                    self.last_image_time = time.time()
                    self._last_snapshot_failure = None
                    return self.last_image
                # The newest clip may not have its thumbnail yet; try one older clip.
                for attempt, recording_start in enumerate(latest[:2]):
                    if (
                        self.last_image
                        and self.last_recording_start is not None
                        and recording_start <= self.last_recording_start
                    ):
                        break
                    image = await getRecordingSnapshot(
                        self.tapo, recording_start, timeout=8 if attempt == 0 else 4
                    )
                    if image:
                        self._store_image(image, recording_start=recording_start)
                        self._last_snapshot_failure = None
                        return self.last_image
                _LOGGER.warning("No recording thumbnail returned by %s", self.host)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Snapshot from %s failed: %s", self.host, err)
            self._last_snapshot_failure = time.time()
        return self.last_image

    async def _motion_recordings_on(self, day: str) -> list[int]:
        recordings = await self.call(self.tapo.getRecordings, day)
        if not recordings:
            return []
        if isinstance(recordings, dict):
            recordings = [recordings]
        starts: set[int] = set()
        for item in recordings:
            if not isinstance(item, dict):
                continue
            values = [item] if ("startTime" in item or "start_time" in item) else item.values()
            for rec in values:
                if not isinstance(rec, dict):
                    continue
                video_type = rec.get("vedio_type", rec.get("video_type", 2))
                # Continuous recordings have no thumbnail.
                if str(video_type) == "1":
                    continue
                try:
                    starts.add(int(rec.get("startTime", rec.get("start_time"))))
                except (TypeError, ValueError):
                    continue
        return sorted(starts, reverse=True)

    async def _latest_motion_recordings(self) -> list[int]:
        """Start times of the newest motion recordings, newest first."""
        correction = getattr(self.tapo, "timeCorrection", 0) or 0
        today = dt_util.as_local(
            datetime.fromtimestamp(time.time() - correction, timezone.utc)
        )
        latest = await self._motion_recordings_on(today.strftime("%Y%m%d"))
        if latest:
            return latest
        # Shortly after midnight, or on a quiet day, use the most recent earlier day.
        yesterday = today - timedelta(days=1)
        latest = await self._motion_recordings_on(yesterday.strftime("%Y%m%d"))
        if latest:
            return latest
        try:
            days = await self.call(
                self.tapo.getRecordingsList,
                (today - timedelta(days=60)).strftime("%Y%m%d"),
                (today - timedelta(days=2)).strftime("%Y%m%d"),
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not list recording days on %s: %s", self.host, err)
            return []
        found = _recording_days(days)
        upper = (today - timedelta(days=2)).strftime("%Y%m%d")
        for day in sorted((d for d in found if d <= upper), reverse=True)[:3]:
            latest = await self._motion_recordings_on(day)
            if latest:
                return latest
        return []

    def _store_image(self, image: bytes, recording_start: int | None = None) -> None:
        self.last_image = image
        self.last_image_time = time.time()
        self.last_recording_start = recording_start
        if recording_start is None:
            self.last_recording_time = None
        else:
            correction = getattr(self.tapo, "timeCorrection", 0) or 0
            self.last_recording_time = dt_util.as_local(
                datetime.fromtimestamp(recording_start + correction, timezone.utc)
            ).isoformat()
        async_dispatcher_send(self.hass, self.signal("image"))


def _recording_days(days: Any) -> set[str]:
    """Collect YYYYMMDD dates from a getRecordingsList reply."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if "date" in value:
                walk(value["date"])
            else:
                for item in value.values():
                    walk(item)
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
            return
        text = str(value).replace("-", "")
        if len(text) == 8 and text.isdigit():
            found.add(text)

    walk(days)
    return found
