"""Config, reconfigure and options flows for the Tapo C460."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .archive import check_folder
from .const import (
    CONF_ARCHIVE_ENABLED,
    CONF_ARCHIVE_FOLDER,
    CONF_ARCHIVE_MAX_AGE_H,
    CONF_ARCHIVE_MAX_MIN,
    CONF_CLOUD_PASSWORD,
    CONF_EVENT_INTERVAL,
    CONF_EVENTLOG_ENABLED,
    CONF_EVENTLOG_FOLDER,
    CONF_EVENTLOG_KEEP_DAYS,
    CONF_LIVE_VIEW,
    CONF_LOCAL_FEED,
    CONF_MIN_BATTERY,
    CONF_MODE,
    CONF_MODE_PRESENCE,
    CONF_MOTION_RESET,
    CONF_NIGHT_END,
    CONF_NIGHT_START,
    CONF_NOTIFY_ACTIONS,
    CONF_NOTIFY_COOLDOWN,
    CONF_NOTIFY_PAUSED_UNTIL,
    CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_SERVICE,
    CONF_NOTIFY_TYPES,
    CONF_SNAPSHOT_MAX_AGE,
    CONF_SNAPSHOT_ON_EVENT,
    CONF_STATUS_INTERVAL,
    CONF_STREAM_QUALITY,
    DEFAULTS,
    DOMAIN,
    EVENT_TYPES,
    LIVE_VIEW_MODES,
    MIN_EVENT_INTERVAL,
    OPTION_SECTIONS,
    PROFILE_MODES,
    STREAM_QUALITIES,
    mode_key,
)
from .coordinator import basic_info_of, create_client

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


def _probe(host: str, password: str) -> dict:
    """Log in and read basic info. Blocking."""
    tapo = create_client(None, host, password)
    return basic_info_of(tapo.getBasicInfo())


def _error_key(err: Exception) -> str:
    text = str(err).lower()
    if "suspension" in text or "temporary" in text:
        return "locked_out"
    if "auth" in text or "password" in text or "-40401" in text:
        return "invalid_auth"
    return "cannot_connect"


TAPO_MEDIA_PORT = 8800


async def _port_open(host: str, port: int, timeout: float = 3) -> bool:
    try:
        _reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, asyncio.TimeoutError):
        return False
    writer.close()
    return True


def _mac(info: dict) -> str:
    return (info.get("mac") or "").replace("-", ":").lower()


class TapoC460ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the camera's address and the TP-Link cloud password."""

    VERSION = 1

    async def _try_login(self, host: str, password: str) -> tuple[dict | None, dict[str, str]]:
        try:
            info = await self.hass.async_add_executor_job(_probe, host, password)
        except Exception as err:  # noqa: BLE001 - pytapo raises bare Exception
            _LOGGER.debug("Login to %s failed: %s", host, err)
            return None, {"base": _error_key(err)}
        return info, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            info, errors = await self._try_login(host, user_input[CONF_CLOUD_PASSWORD])
            if info is not None:
                await self.async_set_unique_id(_mac(info) or host)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title=info.get("device_alias") or f"Tapo C460 ({host})",
                    data={CONF_HOST: host, CONF_CLOUD_PASSWORD: user_input[CONF_CLOUD_PASSWORD]},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
                vol.Required(CONF_CLOUD_PASSWORD): PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """A TP-Link device appeared on the network (or changed IP address)."""
        host = discovery_info.ip
        mac = format_mac(discovery_info.macaddress)
        await self.async_set_unique_id(mac)
        # A camera that's already set up: just follow its new address.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        for entry in self._async_current_entries():
            if entry.data.get(CONF_HOST) == host:
                return self.async_abort(reason="already_configured")
        # Many TP-Link devices match; only Tapo cameras have their media port open.
        if not await _port_open(host, TAPO_MEDIA_PORT):
            return self.async_abort(reason="not_tapo_camera")
        self._discovered_host = host
        self.context["title_placeholders"] = {"host": host}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        host = self._discovered_host
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._try_login(host, user_input[CONF_CLOUD_PASSWORD])
            if info is not None:
                return self.async_create_entry(
                    title=info.get("device_alias") or f"Tapo C460 ({host})",
                    data={CONF_HOST: host, CONF_CLOUD_PASSWORD: user_input[CONF_CLOUD_PASSWORD]},
                )
        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=vol.Schema({vol.Required(CONF_CLOUD_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": host},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the IP address or password without removing the camera."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            info, errors = await self._try_login(host, user_input[CONF_CLOUD_PASSWORD])
            if info is not None:
                await self.async_set_unique_id(_mac(info) or host)
                self._abort_if_unique_id_mismatch(reason="wrong_camera")
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={CONF_HOST: host,
                                  CONF_CLOUD_PASSWORD: user_input[CONF_CLOUD_PASSWORD]},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                vol.Required(CONF_CLOUD_PASSWORD): PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._try_login(
                entry.data[CONF_HOST], user_input[CONF_CLOUD_PASSWORD]
            )
            if info is not None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_CLOUD_PASSWORD: user_input[CONF_CLOUD_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_CLOUD_PASSWORD): PASSWORD_SELECTOR}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TapoC460OptionsFlow()


def _seconds(minimum: int, maximum: int, step: int = 1) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum, max=maximum, step=step, unit_of_measurement="s",
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _field_selectors(notify_services: list[str]) -> dict[str, Any]:
    return {
        CONF_EVENT_INTERVAL: _seconds(MIN_EVENT_INTERVAL, 3600),
        CONF_MOTION_RESET: _seconds(5, 3600),
        CONF_SNAPSHOT_ON_EVENT: selector.BooleanSelector(),
        CONF_NOTIFY_ENABLED: selector.BooleanSelector(),
        CONF_NOTIFY_SERVICE: selector.SelectSelector(
            selector.SelectSelectorConfig(options=notify_services, custom_value=True)
        ),
        CONF_NOTIFY_TYPES: selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=EVENT_TYPES, multiple=True, translation_key="detection_type"
            )
        ),
        CONF_LIVE_VIEW: selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=LIVE_VIEW_MODES, translation_key="live_view",
                mode=selector.SelectSelectorMode.LIST,
            )
        ),
        CONF_STREAM_QUALITY: selector.SelectSelector(
            selector.SelectSelectorConfig(options=STREAM_QUALITIES)
        ),
        CONF_LOCAL_FEED: selector.BooleanSelector(),
        CONF_STATUS_INTERVAL: _seconds(60, 86400, 60),
        CONF_MIN_BATTERY: selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100, step=5, unit_of_measurement="%",
                mode=selector.NumberSelectorMode.SLIDER,
            )
        ),
        CONF_SNAPSHOT_MAX_AGE: _seconds(10, 86400),
        CONF_NOTIFY_COOLDOWN: _seconds(0, 3600),
        CONF_NOTIFY_ACTIONS: selector.BooleanSelector(),
        CONF_MODE_PRESENCE: selector.EntitySelector(selector.EntitySelectorConfig(
            domain=["person", "device_tracker", "zone", "group", "binary_sensor",
                    "input_boolean"], multiple=True)),
        CONF_NIGHT_START: selector.TimeSelector(),
        CONF_NIGHT_END: selector.TimeSelector(),
        **{mode_key(m, "notify"): selector.BooleanSelector() for m in PROFILE_MODES},
        **{mode_key(m, "privacy"): selector.BooleanSelector() for m in PROFILE_MODES},
        **{mode_key(m, "interval"): _seconds(MIN_EVENT_INTERVAL, 3600) for m in PROFILE_MODES},
        CONF_ARCHIVE_ENABLED: selector.BooleanSelector(),
        CONF_ARCHIVE_FOLDER: selector.TextSelector(),
        CONF_ARCHIVE_MAX_MIN: selector.NumberSelector(selector.NumberSelectorConfig(
            min=1, max=10080, step=1, unit_of_measurement="min",
            mode=selector.NumberSelectorMode.BOX)),
        CONF_ARCHIVE_MAX_AGE_H: selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=8760, step=1, unit_of_measurement="h",
            mode=selector.NumberSelectorMode.BOX)),
        CONF_EVENTLOG_ENABLED: selector.BooleanSelector(),
        CONF_EVENTLOG_FOLDER: selector.TextSelector(),
        CONF_EVENTLOG_KEEP_DAYS: selector.NumberSelector(selector.NumberSelectorConfig(
            min=1, max=365, step=1, unit_of_measurement="d",
            mode=selector.NumberSelectorMode.BOX)),
    }


INT_OPTIONS = (CONF_EVENT_INTERVAL, CONF_MOTION_RESET, CONF_STATUS_INTERVAL,
               CONF_MIN_BATTERY, CONF_SNAPSHOT_MAX_AGE, CONF_ARCHIVE_MAX_MIN,
               CONF_ARCHIVE_MAX_AGE_H, CONF_NOTIFY_COOLDOWN, CONF_EVENTLOG_KEEP_DAYS,
               *(mode_key(m, "interval") for m in PROFILE_MODES))
# Kept from the current options: set by entities, not on the form.
INTERNAL_OPTIONS = (CONF_MODE, CONF_NOTIFY_PAUSED_UNTIL)


class TapoC460OptionsFlow(OptionsFlow):
    """All settings, grouped into sections."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**DEFAULTS, CONF_NOTIFY_TYPES: EVENT_TYPES, **self.config_entry.options}
        if user_input is not None:
            flat: dict[str, Any] = {}
            for values in user_input.values():
                if isinstance(values, dict):
                    flat.update(values)
            for key in INT_OPTIONS:
                if key in flat:
                    flat[key] = int(flat[key])
            flat[CONF_NOTIFY_SERVICE] = (flat.get(CONF_NOTIFY_SERVICE) or "").strip()
            flat.setdefault(CONF_NOTIFY_TYPES, EVENT_TYPES)
            if CONF_ARCHIVE_FOLDER in flat:
                flat[CONF_ARCHIVE_FOLDER] = str(flat[CONF_ARCHIVE_FOLDER]).strip()
            if CONF_EVENTLOG_FOLDER in flat:
                flat[CONF_EVENTLOG_FOLDER] = str(flat[CONF_EVENTLOG_FOLDER]).strip()
            if flat.get(CONF_ARCHIVE_ENABLED):
                try:
                    await self.hass.async_add_executor_job(
                        check_folder, flat.get(CONF_ARCHIVE_FOLDER, ""))
                except (OSError, ValueError):
                    errors["base"] = "folder_not_writable"
            if flat.get(CONF_EVENTLOG_ENABLED):
                try:
                    await self.hass.async_add_executor_job(
                        check_folder, flat.get(CONF_EVENTLOG_FOLDER, ""))
                except (OSError, ValueError):
                    errors["base"] = "log_folder_not_writable"
            if not errors:
                for key in INTERNAL_OPTIONS:
                    if key in self.config_entry.options:
                        flat[key] = self.config_entry.options[key]
                return self.async_create_entry(data=flat)
            current.update(flat)

        notify_services = sorted(
            f"notify.{name}" for name in self.hass.services.async_services_for_domain("notify")
        )
        selectors = _field_selectors(notify_services)
        schema: dict[Any, Any] = {}
        for name, keys in OPTION_SECTIONS.items():
            fields: dict[Any, Any] = {}
            for key in keys:
                if key == CONF_NOTIFY_SERVICE:
                    marker = vol.Optional(key, description={"suggested_value": current.get(key) or None})
                else:
                    marker = vol.Required(key, default=current[key])
                fields[marker] = selectors[key]
            collapsed = name in ("battery", "modes") or (
                name == "clip_copies" and not current[CONF_ARCHIVE_ENABLED] and not errors) or (
                name == "logging" and not current[CONF_EVENTLOG_ENABLED] and not errors)
            schema[vol.Required(name)] = section(vol.Schema(fields), {"collapsed": collapsed})
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema),
                                    errors=errors)
