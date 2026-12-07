"""Tapo C460 battery/solar camera: live view, detections and notifications."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from .const import CONF_CLOUD_PASSWORD, DOMAIN, MANUFACTURER, PLATFORMS
from .coordinator import TapoC460Coordinator, create_client

type TapoC460ConfigEntry = ConfigEntry[TapoC460Coordinator]


async def async_setup_entry(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> bool:
    """Connect to the camera and set up entities."""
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
        configuration_url=None,
    )
    coordinator.device_id = device.id

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TapoC460ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
