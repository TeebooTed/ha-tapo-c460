"""On-demand buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    c = entry.runtime_data
    async_add_entities([SnapshotButton(c), CheckEventsButton(c)])


class SnapshotButton(TapoC460Entity, ButtonEntity):
    _attr_name = "Refresh snapshot"
    _attr_icon = "mdi:camera-retake"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "refresh_snapshot")

    async def async_press(self) -> None:
        self.coordinator.last_image_time = 0
        await self.coordinator.async_snapshot(force=True)


class CheckEventsButton(TapoC460Entity, ButtonEntity):
    _attr_name = "Check for detections"
    _attr_icon = "mdi:magnify-scan"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "check_events")

    async def async_press(self) -> None:
        await self.coordinator.async_check_now()
