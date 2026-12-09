"""Dashboard control for live-view quality."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .const import CONF_STREAM_QUALITY, STREAM_QUALITIES
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([StreamQualitySelect(entry.runtime_data)])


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
