"""Motion / person binary sensors that turn on for each detection."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from . import TapoC460ConfigEntry
from .const import CONF_MOTION_RESET, DEFAULT_MOTION_RESET, EVENT_PERSON
from .coordinator import Detection, TapoC460Coordinator
from .entity import TapoC460Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            TapoC460DetectionSensor(coordinator, "motion", "Motion", None),
            TapoC460DetectionSensor(coordinator, "person", "Person", {EVENT_PERSON}),
        ]
    )


class TapoC460DetectionSensor(TapoC460Entity, BinarySensorEntity):
    """On for a while after a matching detection."""

    _attr_is_on = False

    def __init__(
        self,
        coordinator: TapoC460Coordinator,
        key: str,
        name: str,
        types: set[str] | None,
    ) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._types = types
        self._attr_device_class = (
            BinarySensorDeviceClass.OCCUPANCY if types else BinarySensorDeviceClass.MOTION
        )
        self._cancel_off = None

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
        self.async_on_remove(self._cancel)

    @callback
    def _cancel(self) -> None:
        if self._cancel_off:
            self._cancel_off()
            self._cancel_off = None

    @callback
    def _on_detection(self, det: Detection) -> None:
        if self._types is not None and det.type not in self._types:
            return
        self._cancel()
        self._attr_is_on = True
        self._attr_extra_state_attributes = {
            "detection_type": det.type,
            "alarm_type": det.alarm_type,
            "detected_at": det.start.isoformat(),
        }
        self.async_write_ha_state()
        delay = self.coordinator.options.get(CONF_MOTION_RESET, DEFAULT_MOTION_RESET)
        self._cancel_off = async_call_later(self.hass, delay, self._turn_off)

    @callback
    def _turn_off(self, _now) -> None:
        self._cancel_off = None
        self._attr_is_on = False
        self.async_write_ha_state()
