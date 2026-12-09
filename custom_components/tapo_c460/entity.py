"""Base entity for the Tapo C460."""

from __future__ import annotations

from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TapoC460Coordinator


class TapoC460Entity(CoordinatorEntity[TapoC460Coordinator]):
    """Common device info and naming."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TapoC460Coordinator, key: str) -> None:
        super().__init__(coordinator)
        base = coordinator.config_entry.unique_id or coordinator.config_entry.entry_id
        self._attr_unique_id = f"{base}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, base)})

    def set_option(self, key: str, value: Any) -> None:
        """Save one setting; it is applied at once, without a reload."""
        entry = self.coordinator.config_entry
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, key: value}
        )


class TapoControlEntity(TapoC460Entity):
    """Base for entities backed by a camera setting from controls.py."""

    def __init__(self, coordinator, control) -> None:
        super().__init__(coordinator, control.key)
        self.control = control
        self._attr_name = control.name
        self._attr_icon = control.icon
        if control.config:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def available(self) -> bool:
        return self.control.key in self.coordinator.control_states

    @property
    def control_value(self):
        return self.coordinator.control_states.get(self.control.key)
