"""Detection event entity: every detection lands in the logbook/history."""

from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .const import EVENT_TYPES
from .coordinator import Detection, TapoC460Coordinator
from .entity import TapoC460Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([TapoC460DetectionEvent(entry.runtime_data)])


class TapoC460DetectionEvent(TapoC460Entity, EventEntity):
    """Fires once per detection the camera records."""

    _attr_name = "Detection"
    _attr_event_types = EVENT_TYPES
    _attr_device_class = EventDeviceClass.MOTION
    _attr_icon = "mdi:cctv"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "detection")

    @property
    def available(self) -> bool:
        return True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.coordinator.signal("detection"), self._on_detection
            )
        )

    @callback
    def _on_detection(self, det: Detection) -> None:
        self._trigger_event(
            det.type,
            {
                "labels": det.labels,
                "alarm_type": det.alarm_type,
                "events_1": det.events_1,
                "start": det.start.isoformat(),
                "end": det.end.isoformat() if det.end else None,
            },
        )
        self.async_write_ha_state()
