"""Dashboard controls for how often the camera is checked."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .controls import BY_KEY, NUMBER
from .const import (
    CONF_EVENT_INTERVAL,
    CONF_MIN_BATTERY,
    DEFAULT_EVENT_INTERVAL,
    DEFAULT_MIN_BATTERY,
    MIN_EVENT_INTERVAL,
)
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity, TapoControlEntity


@dataclass(frozen=True)
class _Spec:
    key: str
    option: str
    name: str
    icon: str
    default: int
    minimum: int
    maximum: int
    step: int
    unit: str
    mode: NumberMode


SPECS = (
    _Spec("detection_check_interval", CONF_EVENT_INTERVAL, "Detection check interval",
          "mdi:timer-sync", DEFAULT_EVENT_INTERVAL, MIN_EVENT_INTERVAL, 3600, 5,
          UnitOfTime.SECONDS, NumberMode.BOX),
    _Spec("battery_saver_level", CONF_MIN_BATTERY, "Battery saver below",
          "mdi:battery-heart-variant", DEFAULT_MIN_BATTERY, 0, 100, 5,
          PERCENTAGE, NumberMode.SLIDER),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    c = entry.runtime_data
    entities: list[NumberEntity] = [OptionNumber(c, spec) for spec in SPECS]
    entities += [ControlNumber(c, BY_KEY[key]) for key in c.supported_controls
                 if BY_KEY[key].platform == NUMBER]
    async_add_entities(entities)


class OptionNumber(TapoC460Entity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: TapoC460Coordinator, spec: _Spec) -> None:
        super().__init__(coordinator, spec.key)
        self._spec = spec
        self._attr_name = spec.name
        self._attr_icon = spec.icon
        self._attr_native_min_value = spec.minimum
        self._attr_native_max_value = spec.maximum
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_mode = spec.mode

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> float:
        return self.coordinator.options.get(self._spec.option, self._spec.default)

    async def async_set_native_value(self, value: float) -> None:
        self.set_option(self._spec.option, int(value))


class ControlNumber(TapoControlEntity, NumberEntity):
    """A numeric camera setting (motion sensor sensitivity)."""

    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: TapoC460Coordinator, control) -> None:
        super().__init__(coordinator, control)
        self._attr_native_min_value = control.minimum
        self._attr_native_max_value = control.maximum
        self._attr_native_step = control.step

    @property
    def native_value(self) -> float | None:
        return self.control_value

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_control(self.control.key, int(value))
