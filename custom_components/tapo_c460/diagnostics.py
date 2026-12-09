"""Diagnostics download (Settings > Devices & services > ... > Download diagnostics)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import TapoC460ConfigEntry
from .const import CONF_CLOUD_PASSWORD

TO_REDACT = {CONF_CLOUD_PASSWORD, "mac", "ip", "ssid", "bssid", "dev_id", "hw_id",
             "oem_id", "longitude", "latitude", "public_ip"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TapoC460ConfigEntry
) -> dict[str, Any]:
    c = entry.runtime_data
    det = c.last_detection
    feed = c.live_feed
    return {
        "entry": {"data": async_redact_data(dict(entry.data), TO_REDACT),
                  "options": dict(entry.options)},
        "basic_info": async_redact_data(c.basic_info, TO_REDACT),
        "status_raw": async_redact_data(c.status_raw, TO_REDACT),
        "battery_percent": c.battery_percent,
        "charging": c.charging,
        "battery_saver_active": c.battery_low,
        "last_update_success": c.last_update_success,
        "last_detection": None if det is None else {
            "type": det.type, "labels": det.labels, "alarm_type": det.alarm_type,
            "events_1": det.events_1, "start": det.start.isoformat(), "raw": det.raw},
        "unmapped_alarm_types": sorted(c.unknown_alarm_types),
        "unmapped_event_bits": sorted(c.unknown_event_bits),
        "live_feed": None if feed is None else {"active": feed.active, "readers": feed.readers},
        "camera_entity_id": c.camera_entity_id,
        "controls": {"supported": c.supported_controls, "states": c.control_states},
        "sd_card": c.sd_card,
        "clip_copies": None if c.archiver is None else {
            "folder": str(c.archiver.settings.folder),
            "stored_seconds": c.archiver.stored_seconds,
            "stored_clips": c.archiver.stored_clips,
            "waiting": c.archiver.pending,
            "last_error": c.archiver.last_error,
        },
    }
