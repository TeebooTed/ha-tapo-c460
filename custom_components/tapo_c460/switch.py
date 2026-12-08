"""Dashboard toggle for phone notifications."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .controls import BY_KEY, SWITCH
from .const import CONF_NOTIFY_ENABLED, CONF_NOTIFY_SERVICE, DEFAULT_NOTIFY_ENABLED
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity, TapoControlEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    c = entry.runtime_data
    entities: list[SwitchEntity] = [NotificationsSwitch(c)]
    entities += [ControlSwitch(c, BY_KEY[key]) for key in c.supported_controls
                 if BY_KEY[key].platform == SWITCH]
    async_add_entities(entities)


class NotificationsSwitch(TapoC460Entity, SwitchEntity):
    """Pause or resume the integration's own phone notifications."""

    _attr_name = "Notifications"
    _attr_icon = "mdi:bell-ring"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "notifications")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.options.get(CONF_NOTIFY_ENABLED, DEFAULT_NOTIFY_ENABLED))

    @property
    def extra_state_attributes(self) -> dict:
        service = self.coordinator.options.get(CONF_NOTIFY_SERVICE) or None
        return {"notify_service": service,
                "note": None if service else "Choose a notify service in the integration's settings"}

    async def async_turn_on(self, **kwargs) -> None:
        self.set_option(CONF_NOTIFY_ENABLED, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.set_option(CONF_NOTIFY_ENABLED, False)


class ControlSwitch(TapoControlEntity, SwitchEntity):
    """A camera on/off setting (privacy mode, spotlight, detection types)."""

    @property
    def is_on(self) -> bool | None:
        value = self.control_value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_control(self.control.key, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_control(self.control.key, False)
