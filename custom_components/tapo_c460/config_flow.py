"""Config and options flow for the Tapo C460."""

from __future__ import annotations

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
from homeassistant.helpers import selector

from .const import (
    CONF_CLOUD_PASSWORD,
    CONF_EVENT_INTERVAL,
    CONF_MIN_BATTERY,
    CONF_MOTION_RESET,
    CONF_NOTIFY_SERVICE,
    CONF_NOTIFY_TYPES,
    CONF_SNAPSHOT_MAX_AGE,
    CONF_SNAPSHOT_ON_EVENT,
    CONF_STATUS_INTERVAL,
    CONF_STREAM_QUALITY,
    DEFAULT_EVENT_INTERVAL,
    DEFAULT_MIN_BATTERY,
    DEFAULT_MOTION_RESET,
    DEFAULT_NOTIFY_SERVICE,
    DEFAULT_SNAPSHOT_MAX_AGE,
    DEFAULT_SNAPSHOT_ON_EVENT,
    DEFAULT_STATUS_INTERVAL,
    DEFAULT_STREAM_QUALITY,
    DOMAIN,
    EVENT_TYPES,
    MIN_EVENT_INTERVAL,
)
from .coordinator import basic_info_of, create_client

_LOGGER = logging.getLogger(__name__)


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


class TapoC460ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the camera's address and the TP-Link cloud password."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                info = await self.hass.async_add_executor_job(
                    _probe, host, user_input[CONF_CLOUD_PASSWORD]
                )
            except Exception as err:  # noqa: BLE001 - pytapo raises bare Exception
                _LOGGER.debug("Login to %s failed: %s", host, err)
                errors["base"] = _error_key(err)
            else:
                mac = (info.get("mac") or "").replace("-", ":").lower()
                await self.async_set_unique_id(mac or host)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title=info.get("device_alias") or f"Tapo C460 ({host})",
                    data={CONF_HOST: host, CONF_CLOUD_PASSWORD: user_input[CONF_CLOUD_PASSWORD]},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
                vol.Required(CONF_CLOUD_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self.hass.async_add_executor_job(
                    _probe, entry.data[CONF_HOST], user_input[CONF_CLOUD_PASSWORD]
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = _error_key(err)
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_CLOUD_PASSWORD: user_input[CONF_CLOUD_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CLOUD_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                    )
                }
            ),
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


class TapoC460OptionsFlow(OptionsFlow):
    """Polling, battery and notification settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in (CONF_EVENT_INTERVAL, CONF_STATUS_INTERVAL, CONF_SNAPSHOT_MAX_AGE,
                        CONF_MIN_BATTERY, CONF_MOTION_RESET):
                user_input[key] = int(user_input[key])
            user_input.setdefault(CONF_NOTIFY_SERVICE, "")
            return self.async_create_entry(data=user_input)

        o = self.config_entry.options
        notify_services = sorted(
            f"notify.{name}" for name in self.hass.services.async_services_for_domain("notify")
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_EVENT_INTERVAL, default=o.get(CONF_EVENT_INTERVAL, DEFAULT_EVENT_INTERVAL)):
                    _seconds(MIN_EVENT_INTERVAL, 3600),
                vol.Required(CONF_STATUS_INTERVAL, default=o.get(CONF_STATUS_INTERVAL, DEFAULT_STATUS_INTERVAL)):
                    _seconds(60, 86400, 60),
                vol.Required(CONF_SNAPSHOT_MAX_AGE, default=o.get(CONF_SNAPSHOT_MAX_AGE, DEFAULT_SNAPSHOT_MAX_AGE)):
                    _seconds(10, 86400),
                vol.Required(CONF_MIN_BATTERY, default=o.get(CONF_MIN_BATTERY, DEFAULT_MIN_BATTERY)):
                    selector.NumberSelector(selector.NumberSelectorConfig(
                        min=0, max=100, step=1, unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.SLIDER)),
                vol.Required(CONF_MOTION_RESET, default=o.get(CONF_MOTION_RESET, DEFAULT_MOTION_RESET)):
                    _seconds(5, 3600),
                vol.Required(CONF_SNAPSHOT_ON_EVENT, default=o.get(CONF_SNAPSHOT_ON_EVENT, DEFAULT_SNAPSHOT_ON_EVENT)):
                    bool,
                vol.Required(CONF_STREAM_QUALITY, default=o.get(CONF_STREAM_QUALITY, DEFAULT_STREAM_QUALITY)):
                    selector.SelectSelector(selector.SelectSelectorConfig(options=["HD", "VGA"])),
                vol.Optional(
                    CONF_NOTIFY_SERVICE,
                    description={"suggested_value": o.get(CONF_NOTIFY_SERVICE, DEFAULT_NOTIFY_SERVICE)},
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=notify_services, custom_value=True)
                ),
                vol.Required(CONF_NOTIFY_TYPES, default=o.get(CONF_NOTIFY_TYPES, EVENT_TYPES)):
                    selector.SelectSelector(selector.SelectSelectorConfig(
                        options=EVENT_TYPES, multiple=True)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
