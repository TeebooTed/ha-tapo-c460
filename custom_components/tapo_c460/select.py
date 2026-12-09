"""Dashboard control for live-view quality."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .controls import BY_KEY, SELECT
from .const import CONF_STREAM_QUALITY, MODES, STREAM_QUALITIES
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity, TapoControlEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    c = entry.runtime_data
    entities: list[SelectEntity] = [StreamQualitySelect(c), ModeSelect(c)]
    entities += [ControlSelect(c, BY_KEY[key]) for key in c.supported_controls
                 if BY_KEY[key].platform == SELECT]
    async_add_entities(entities)


class StreamQualitySelect(TapoC460Entity, SelectEntity):
    """HD or VGA for live view; applies to the next stream opened."""

    _attr_name = "Live view quality"
    _attr_icon = "mdi:quality-high"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = STREAM_QUALITIES

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "stream_quality")

    @property
    def available(self) -> bool:
        return True

    @property
    def current_option(self) -> str:
        return self.coordinator.stream_quality

    async def async_select_option(self, option: str) -> None:
        self.set_option(CONF_STREAM_QUALITY, option)


class ControlSelect(TapoControlEntity, SelectEntity):
    """A camera setting with fixed choices (night vision mode)."""

    def __init__(self, coordinator: TapoC460Coordinator, control) -> None:
        super().__init__(coordinator, control)
        self._attr_translation_key = control.key

    @property
    def options(self) -> list[str]:
        options = list(self.control.options)
        current = self.control_value
        if current and current not in options:
            options.append(current)  # a mode this firmware has that we don't know
        return options

    @property
    def current_option(self) -> str | None:
        return self.control_value

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_control(self.control.key, option)


class ModeSelect(TapoC460Entity, SelectEntity):
    """Home / Away / Night: applies that mode's alerts, privacy and check interval."""

    _attr_name = "Mode"
    _attr_icon = "mdi:home-switch"
    _attr_options = MODES
    _attr_translation_key = "mode"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "mode")

    @property
    def available(self) -> bool:
        return True

    @property
    def current_option(self) -> str:
        return self.coordinator.modes.current

    @property
    def extra_state_attributes(self) -> dict:
        modes = self.coordinator.modes
        return {"follows": modes.presence_entities or None}

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.modes.async_set_mode(option)
