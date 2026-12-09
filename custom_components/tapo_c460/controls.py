"""Camera settings and actions exposed as entities (privacy, siren, light, ...).

Battery firmware doesn't support every command pytapo knows, so each control
is probed at start-up: only controls the camera answers become entities.
States are re-read together with the battery status, so these reads don't
wake the camera any more often than before.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import logging
from typing import Any

from pytapo import Tapo

_LOGGER = logging.getLogger(__name__)

SWITCH = "switch"
SELECT = "select"
NUMBER = "number"
SIREN = "siren"

NIGHT_VISION_MODES = ["inf_night_vision", "wtl_night_vision", "md_night_vision"]


def _on(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() == "on"
    return None


def _find(data: Any, key: str) -> Any:
    if isinstance(data, dict):
        if key in data and not isinstance(data[key], dict):
            return data[key]
        for value in data.values():
            found = _find(value, key)
            if found is not None:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _find(item, key)
            if found is not None:
                return found
    return None


def _read_pir(tapo: Tapo) -> int | None:
    value = _find(tapo.getPirSensitivity(), "sensitivity")
    return int(value) if value is not None else None


def _read_night_vision(tapo: Tapo) -> str | None:
    return _find(tapo.getNightVisionModeConfig(), "night_vision_mode")


def _read_siren(tapo: Tapo) -> bool | None:
    tapo.getAlarm()  # only checks that alarm commands are answered
    return False


@dataclass(frozen=True)
class Control:
    """One camera setting or action."""

    key: str
    platform: str
    name: str
    icon: str
    read: Callable[[Tapo], Any]
    write: Callable[[Tapo, Any], Any] | None = None
    config: bool = False  # shown under Configuration on the device page
    options: list[str] = field(default_factory=list)
    minimum: int = 0
    maximum: int = 100
    step: int = 1


CONTROLS: tuple[Control, ...] = (
    Control("privacy_mode", SWITCH, "Privacy mode", "mdi:eye-off",
            lambda t: _on(t.getPrivacyMode().get("enabled")),
            lambda t, v: t.setPrivacyMode(bool(v))),
    Control("spotlight", SWITCH, "Spotlight", "mdi:spotlight-beam",
            lambda t: t.getForceWhitelampState(),
            lambda t, v: t.setForceWhitelampState(bool(v))),
    Control("siren", SIREN, "Siren", "mdi:alarm-light",
            _read_siren,
            lambda t, v: t.startManualAlarm() if v else t.stopManualAlarm()),
    Control("motion_detection", SWITCH, "Motion detection", "mdi:motion-sensor",
            lambda t: _on(t.getMotionDetection().get("enabled")),
            lambda t, v: t.setMotionDetection(bool(v)), config=True),
    Control("person_detection", SWITCH, "Person detection", "mdi:account-search",
            lambda t: _on(t.getPersonDetection().get("enabled")),
            lambda t, v: t.setPersonDetection(bool(v)), config=True),
    Control("vehicle_detection", SWITCH, "Vehicle detection", "mdi:car-search",
            lambda t: _on(t.getVehicleDetection().get("enabled")),
            lambda t, v: t.setVehicleDetection(bool(v)), config=True),
    Control("pet_detection", SWITCH, "Pet detection", "mdi:paw",
            lambda t: _on(t.getPetDetection().get("enabled")),
            lambda t, v: t.setPetDetection(bool(v)), config=True),
    Control("pir_sensitivity", NUMBER, "Motion sensor sensitivity", "mdi:tune-variant",
            _read_pir, lambda t, v: t.setPirSensitivity(int(v)), config=True,
            minimum=10, maximum=100, step=10),
    Control("night_vision", SELECT, "Night vision", "mdi:weather-night",
            _read_night_vision, lambda t, v: t.setNightVisionModeConfig(v), config=True,
            options=NIGHT_VISION_MODES),
)

BY_KEY = {c.key: c for c in CONTROLS}


def probe(tapo: Tapo) -> dict[str, Any]:
    """Read every control once. Blocking. Returns {key: value} for supported ones."""
    found: dict[str, Any] = {}
    for control in CONTROLS:
        try:
            value = control.read(tapo)
        except Exception as err:  # noqa: BLE001 - unsupported commands raise
            _LOGGER.debug("Control %s not supported: %s", control.key, err)
            continue
        if value is None:
            _LOGGER.debug("Control %s answered without a value", control.key)
            continue
        found[control.key] = value
    return found


def read_states(tapo: Tapo, keys: list[str]) -> dict[str, Any]:
    """Re-read supported controls. Blocking. Failures keep the old value."""
    states: dict[str, Any] = {}
    for key in keys:
        control = BY_KEY[key]
        if control.platform == SIREN:
            continue  # no readable state
        try:
            value = control.read(tapo)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Reading %s failed: %s", key, err)
            continue
        if value is not None:
            states[key] = value
    return states
