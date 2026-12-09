"""Battery, charging and last-detection sensors."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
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
            SdCardSensor(c),
        ]
    )
    insight = [BatteryUseSensor(c), SolarChargeSensor(c), DaysLeftSensor(c)]
    async_add_entities(insight)
    if c.wifi_rssi is not None:
        async_add_entities([WifiSignalSensor(c)])
    if c.archiver is not None:
        async_add_entities([LastSavedClipSensor(c), SavedFootageSensor(c)])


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
            "labels": det.labels if det else None,
            "alarm_type": det.alarm_type if det else None,
            "events_1": det.events_1 if det else None,
            "unmapped_alarm_types": sorted(self.coordinator.unknown_alarm_types),
            "unmapped_event_bits": sorted(self.coordinator.unknown_event_bits),
        }


class SdCardSensor(TapoC460Entity, SensorEntity):
    """microSD card status. Detections and saved clips depend on it."""

    _attr_name = "microSD card"
    _attr_icon = "mdi:micro-sd"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "sd_card")

    @property
    def native_value(self) -> str | None:
        card = self.coordinator.sd_card
        if card is None:
            return None
        return str(card.get("status") or "no card")

    @property
    def extra_state_attributes(self) -> dict:
        card = self.coordinator.sd_card or {}
        keep = ("total_space", "free_space", "video_total_space", "video_free_space",
                "percent", "type", "loop_record_status", "record_duration")
        return {k: card[k] for k in keep if k in card}


class _ArchiveSensor(TapoC460Entity, SensorEntity):
    """Updates whenever a clip is copied or the folder is trimmed."""

    @property
    def available(self) -> bool:
        return True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self.coordinator.archiver.signal(), self.async_write_ha_state))


class LastSavedClipSensor(_ArchiveSensor):
    _attr_name = "Last saved clip"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:filmstrip"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "last_saved_clip")

    @property
    def native_value(self) -> datetime | None:
        clip = self.coordinator.archiver.last_clip
        return clip.start if clip else None

    @property
    def extra_state_attributes(self) -> dict:
        a = self.coordinator.archiver
        clip = a.last_clip
        data = {"waiting_to_copy": a.pending, "last_error": a.last_error}
        if clip:
            data.update({
                "path": str(clip.path),
                "media_content_id": media_content_id(self.hass, clip.path),
                "thumbnail": str(clip.thumbnail) if clip.thumbnail else None,
                "duration": clip.duration,
                "detection_type": clip.detection_type,
            })
        return data


class SavedFootageSensor(_ArchiveSensor):
    _attr_name = "Saved footage"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:harddisk"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "saved_footage")

    @property
    def native_value(self) -> float:
        return round(self.coordinator.archiver.stored_seconds / 60, 2)

    @property
    def extra_state_attributes(self) -> dict:
        a = self.coordinator.archiver
        return {"clips": a.stored_clips, "limit_minutes": round(a.settings.max_total / 60, 1),
                "folder": str(a.settings.folder)}


def media_content_id(hass, path) -> str | None:
    """media-source:// id for a file inside one of Home Assistant's media folders."""
    for key, base in hass.config.media_dirs.items():
        try:
            rel = path.relative_to(base)
        except ValueError:
            continue
        return f"media-source://media_source/{key}/{rel.as_posix()}"
    return None


class _InsightSensor(TapoC460Entity, SensorEntity):
    """Battery/solar rates from the stored battery history."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    field = ""

    @property
    def available(self) -> bool:
        return self.coordinator.battery_history is not None

    def _stats(self):
        return self.coordinator.battery_history.stats(self.coordinator.battery_percent)

    @property
    def native_value(self) -> float | None:
        return getattr(self._stats(), self.field)

    @property
    def extra_state_attributes(self) -> dict:
        stats = self._stats()
        return {"based_on_days": stats.span_days,
                "note": None if stats.use_per_day is not None
                else "Needs about 12 hours of battery readings"}


class BatteryUseSensor(_InsightSensor):
    _attr_name = "Battery use per day"
    _attr_icon = "mdi:battery-arrow-down"
    _attr_native_unit_of_measurement = "%/d"
    field = "use_per_day"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "battery_use_per_day")


class SolarChargeSensor(_InsightSensor):
    _attr_name = "Solar charge per day"
    _attr_icon = "mdi:solar-power-variant"
    _attr_native_unit_of_measurement = "%/d"
    field = "charge_per_day"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "solar_charge_per_day")

    @property
    def extra_state_attributes(self) -> dict:
        data = super().extra_state_attributes
        data["net_per_day"] = self._stats().net_per_day
        return data


class DaysLeftSensor(_InsightSensor):
    _attr_name = "Battery days left without sun"
    _attr_icon = "mdi:battery-clock"
    _attr_native_unit_of_measurement = UnitOfTime.DAYS
    _attr_device_class = SensorDeviceClass.DURATION
    field = "days_left"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "battery_days_left")


class WifiSignalSensor(TapoC460Entity, SensorEntity):
    _attr_name = "Wi-Fi signal"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator, "wifi_signal")

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> int | None:
        return self.coordinator.wifi_rssi
