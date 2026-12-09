"""Tapo C460 battery/solar camera: live view, detections and notifications."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from .archive import ArchiveSettings, ClipArchiver, check_folder
from .const import (
    CONF_ARCHIVE_ENABLED,
    CONF_ARCHIVE_FOLDER,
    CONF_ARCHIVE_MAX_AGE_H,
    CONF_ARCHIVE_MAX_MIN,
    CONF_CLOUD_PASSWORD,
    CONF_NOTIFY_PAUSED_UNTIL,
    DEFAULTS,
    PAUSE_SECONDS,
    DOMAIN,
    LIVE_OPTIONS,
    MANUFACTURER,
    PLATFORMS,
)
from .issues import ISSUE_ARCHIVE, clear_all, set_issue
from .coordinator import ACTION_PREFIX, TapoC460Coordinator, create_client
from .insight import BatteryHistory
from .modes import ModeManager
from .live import LiveFeed, LiveFeedView

type TapoC460ConfigEntry = ConfigEntry[TapoC460Coordinator]


async def async_setup_entry(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> bool:
    """Connect to the camera and set up entities."""
    domain_data = hass.data.setdefault(DOMAIN, {"feeds": {}})
    if not domain_data.get("view"):
        hass.http.register_view(LiveFeedView(hass))
        domain_data["view"] = True

    try:
        tapo = await hass.async_add_executor_job(
            create_client, hass, entry.data[CONF_HOST], entry.data[CONF_CLOUD_PASSWORD]
        )
    except Exception as err:
        if "auth" in str(err).lower():
            raise ConfigEntryAuthFailed(str(err)) from err
        raise ConfigEntryNotReady(
            f"Camera at {entry.data[CONF_HOST]} is not reachable (it may be asleep): {err}"
        ) from err

    coordinator = TapoC460Coordinator(hass, entry, tapo)
    coordinator.battery_history = BatteryHistory(hass, entry.entry_id)
    await coordinator.battery_history.async_load()
    await coordinator.async_config_entry_first_refresh()

    info = coordinator.basic_info
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
        manufacturer=MANUFACTURER,
        name=info.get("device_alias") or "Tapo C460",
        model=info.get("device_model") or "C460",
        hw_version=info.get("hw_version"),
        sw_version=info.get("sw_version"),
    )
    coordinator.device_id = device.id

    await _async_setup_archive(hass, entry, coordinator)

    coordinator.live_feed = LiveFeed(hass, coordinator)
    domain_data["feeds"][entry.entry_id] = coordinator.live_feed

    coordinator.modes = ModeManager(hass, coordinator)
    coordinator.modes.start()
    _ensure_action_listener(hass)

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_setup_archive(hass: HomeAssistant, entry: TapoC460ConfigEntry,
                               coordinator: TapoC460Coordinator) -> None:
    o = {**DEFAULTS, **entry.options}
    if not o[CONF_ARCHIVE_ENABLED]:
        set_issue(hass, entry, ISSUE_ARCHIVE, False)
        return
    folder = str(o[CONF_ARCHIVE_FOLDER])
    try:
        await hass.async_add_executor_job(check_folder, folder)
    except (OSError, ValueError) as err:
        # Network storage may be offline; detections still work without copies.
        set_issue(hass, entry, ISSUE_ARCHIVE, True, {"folder": folder, "error": str(err)})
        return
    set_issue(hass, entry, ISSUE_ARCHIVE, False)
    coordinator.archiver = ClipArchiver(hass, coordinator, ArchiveSettings(
        folder=Path(folder),
        max_total=float(o[CONF_ARCHIVE_MAX_MIN]) * 60,
        max_age=float(o[CONF_ARCHIVE_MAX_AGE_H]) * 3600,
    ))
    coordinator.archiver.start()


def _ensure_action_listener(hass: HomeAssistant) -> None:
    """Handle the buttons on our phone notifications (one listener for all cameras)."""
    data = hass.data[DOMAIN]
    if data.get("action_listener"):
        return

    async def handle(event: Event) -> None:
        action = str(event.data.get("action") or "")
        if not action.startswith(ACTION_PREFIX + "_"):
            return
        verb, _, entry_id = action[len(ACTION_PREFIX) + 1:].partition("_")
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or not hasattr(entry, "runtime_data"):
            return
        coordinator: TapoC460Coordinator = entry.runtime_data
        if verb == "PAUSE":
            hass.config_entries.async_update_entry(entry, options={
                **entry.options, CONF_NOTIFY_PAUSED_UNTIL: time.time() + PAUSE_SECONDS})
        elif verb == "SIREN" and "siren" in coordinator.supported_controls:
            await coordinator.async_set_control("siren", True)

    data["action_listener"] = hass.bus.async_listen("mobile_app_notification_action", handle)


def changed_options(old: dict[str, Any], new: dict[str, Any]) -> set[str]:
    old, new = {**DEFAULTS, **old}, {**DEFAULTS, **new}
    return {k for k in set(old) | set(new) if old.get(k) != new.get(k)}


async def _async_options_updated(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> None:
    coordinator = entry.runtime_data
    changed = changed_options(coordinator.options, dict(entry.options))
    if changed and changed <= LIVE_OPTIONS:
        coordinator.apply_options(dict(entry.options))
        return
    if changed:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> bool:
    """Unload a config entry."""
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        feed = hass.data[DOMAIN]["feeds"].pop(entry.entry_id, None)
        if feed is not None:
            await feed.async_stop()
        if entry.runtime_data.archiver is not None:
            await entry.runtime_data.archiver.async_stop()
        if entry.runtime_data.modes is not None:
            entry.runtime_data.modes.stop()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> None:
    """Clear this camera's Repairs entries and battery history when it is removed."""
    clear_all(hass, entry)
    await BatteryHistory(hass, entry.entry_id).async_remove()
