"""Battery, charging and last-detection sensors."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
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
    async_add_entities(
        [
            BatterySensor(c),
            ChargingSensor(c),
            LastDetectionSensor(c),
            LastDetectionTypeSensor(c),
        ]
    )


class BatterySensor(TapoC460Entity, SensorEntity):
    _attr_name = "Battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "battery")

    @property
    def native_value(self) -> int | None:
        return self.coordinator.battery_percent

    @property
    def extra_state_attributes(self) -> dict:
        # Raw replies, so unexpected firmware field names are visible.
        return {"raw_status": self.coordinator.status_raw}


class ChargingSensor(TapoC460Entity, SensorEntity):
    _attr_name = "Charging"
    _attr_icon = "mdi:solar-power"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "charging")

    @property
    def native_value(self) -> str | None:
        value = self.coordinator.charging
        return None if value is None else str(value)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "power_source": self.coordinator.power_source,
            "background_polling_paused": self.coordinator.battery_low,
        }


class LastDetectionSensor(TapoC460Entity, SensorEntity):
    _attr_name = "Last detection"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "last_detection")

    @property
    def native_value(self) -> datetime | None:
        det = self.coordinator.last_detection
        return det.start if det else None


class LastDetectionTypeSensor(TapoC460Entity, SensorEntity):
    _attr_name = "Last detection type"
    _attr_icon = "mdi:motion-sensor"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "last_detection_type")

    @property
    def native_value(self) -> str | None:
        det = self.coordinator.last_detection
        return det.type if det else None

    @property
    def extra_state_attributes(self) -> dict:
        det = self.coordinator.last_detection
        return {
            "alarm_type": det.alarm_type if det else None,
            "unmapped_alarm_types": sorted(self.coordinator.unknown_alarm_types),
        }
