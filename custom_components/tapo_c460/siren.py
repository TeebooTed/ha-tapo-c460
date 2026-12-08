"""The camera's siren."""

from __future__ import annotations

from homeassistant.components.siren import SirenEntity, SirenEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from . import TapoC460ConfigEntry
from .controls import BY_KEY, SIREN
from .entity import TapoControlEntity

# The camera stops by itself after its configured alarm duration; assume it
# has stopped after this long if Home Assistant didn't turn it off.
ASSUME_OFF_AFTER = 60


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    c = entry.runtime_data
    async_add_entities(TapoSiren(c, BY_KEY[key]) for key in c.supported_controls
                       if BY_KEY[key].platform == SIREN)


class TapoSiren(TapoControlEntity, SirenEntity):
    """Sounds the camera's alarm. The camera doesn't report whether it's sounding."""

    _attr_supported_features = SirenEntityFeature.TURN_ON | SirenEntityFeature.TURN_OFF
    _attr_assumed_state = True

    def __init__(self, coordinator, control) -> None:
        super().__init__(coordinator, control)
        self._cancel = None

    async def async_will_remove_from_hass(self) -> None:
        if self._cancel:
            self._cancel()
        await super().async_will_remove_from_hass()

    @property
    def is_on(self) -> bool:
        return bool(self.control_value)

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_control(self.control.key, True)
        if self._cancel:
            self._cancel()
        self._cancel = async_call_later(self.hass, ASSUME_OFF_AFTER, self._assume_off)

    async def async_turn_off(self, **kwargs) -> None:
        if self._cancel:
            self._cancel()
            self._cancel = None
        await self.coordinator.async_set_control(self.control.key, False)

    @callback
    def _assume_off(self, _now) -> None:
        self._cancel = None
        self.coordinator.control_states[self.control.key] = False
        self.async_write_ha_state()
