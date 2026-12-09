"""C460 detection labels derived from the camera's events_1 bitfield."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tapo_c460.const import CONF_CLOUD_PASSWORD, DOMAIN

from .test_integration import JPEG, FakeTapo, cam_now


@pytest.fixture
def fake():
    return FakeTapo()


@pytest.fixture
def patched(fake):
    with patch("custom_components.tapo_c460.create_client", return_value=fake), \
         patch("custom_components.tapo_c460.coordinator.getSnapshot", AsyncMock(return_value=JPEG)), \
         patch("custom_components.tapo_c460.coordinator.getRecordingSnapshot", AsyncMock(return_value=JPEG)):
        yield


async def setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa:bb:cc:dd:ee:ff", title="Backyard",
                            data={CONF_HOST: "192.168.1.50", CONF_CLOUD_PASSWORD: "pw"}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def detect(hass, fake, entry, **ev):
    ev.setdefault("start_time", cam_now(fake) - 3 - len(fake.events))
    fake.events.append(ev)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def ev_attrs(hass):
    return hass.states.get("event.backyard_detection").attributes


async def test_bitfield_motion_person_both(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)

    await detect(hass, fake, entry, alarm_type=2, events_1=2)
    a = ev_attrs(hass)
    assert a["event_type"] == "motion" and a["labels"] == ["motion"] and a["events_1"] == 2

    await detect(hass, fake, entry, alarm_type=6, events_1=32)
    a = ev_attrs(hass)
    assert a["event_type"] == "person" and a["labels"] == ["person"]

    # 34 = motion + person: primary label is the more specific "person",
    # but both binary sensors turn on and both labels are recorded.
    await detect(hass, fake, entry, alarm_type=6, events_1=34)
    a = ev_attrs(hass)
    assert a["event_type"] == "person" and a["labels"] == ["motion", "person"] and a["events_1"] == 34
    assert hass.states.get("binary_sensor.backyard_person").state == "on"
    assert hass.states.get("binary_sensor.backyard_motion").state == "on"
    s = hass.states.get("sensor.backyard_last_detection_type")
    assert s.state == "person" and s.attributes["labels"] == ["motion", "person"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_bitfield_motion_vehicle_130(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)

    # 130 = 128 + 2 = vehicle + motion (Frontyard_East vehicle event, Dec 9 2026)
    await detect(hass, fake, entry, alarm_type=8, events_1=130)
    a = ev_attrs(hass)
    assert a["event_type"] == "vehicle" and a["labels"] == ["motion", "vehicle"]
    assert a["events_1"] == 130
    assert hass.states.get("binary_sensor.backyard_motion").state == "on"
    s = hass.states.get("sensor.backyard_last_detection_type")
    assert s.state == "vehicle" and s.attributes["unmapped_event_bits"] == []
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unknown_bit_is_logged_for_discovery(hass: HomeAssistant, fake, patched):
    # 36 = person (32) + an unknown bit (4), e.g. a future vehicle/pet bit.
    entry = await setup(hass)
    await detect(hass, fake, entry, alarm_type=6, events_1=36)
    s = hass.states.get("sensor.backyard_last_detection_type")
    assert s.state == "person"  # known bit still classifies
    assert s.attributes["labels"] == ["person"]
    assert 4 in s.attributes["unmapped_event_bits"]  # the new bit is captured
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_fallback_to_alarm_type_without_events1(hass: HomeAssistant, fake, patched):
    # Firmware/response without events_1: classification falls back to alarm_type.
    entry = await setup(hass)
    await detect(hass, fake, entry, alarm_type=6)  # no events_1
    a = ev_attrs(hass)
    assert a["event_type"] == "person" and a["labels"] == [] and a["events_1"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_events1_zero_or_unknown_only_falls_back_to_alarm_type(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)
    await detect(hass, fake, entry, alarm_type=6, events_1=0)
    a = ev_attrs(hass)
    assert a["event_type"] == "person" and a["labels"] == [] and a["events_1"] == 0
    # Only an unknown bit set: no known label, so alarm_type decides.
    await detect(hass, fake, entry, alarm_type=2, events_1=4)
    a = ev_attrs(hass)
    assert a["event_type"] == "motion" and a["labels"] == []
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_parse_events_1_is_tolerant():
    from custom_components.tapo_c460.coordinator import labels_from_events1, parse_events_1

    assert parse_events_1(34) == 34
    assert parse_events_1("34") == 34
    assert parse_events_1(None) is None
    assert parse_events_1(True) is None
    assert parse_events_1(-1) is None
    assert parse_events_1("abc") is None
    assert labels_from_events1(34) == (["motion", "person"], 0)
    assert labels_from_events1(36) == (["person"], 4)


async def test_event_log_writes_detection_row(hass: HomeAssistant, fake, patched, tmp_path):
    import csv as _csv

    entry = await setup(hass)
    folder = tmp_path / "logs"
    entry.runtime_data.event_log.configure(True, str(folder), 14)

    await detect(hass, fake, entry, alarm_type=6, events_1=34)
    await hass.async_block_till_done()

    files = list(folder.glob("tapo_c460_events_*.csv"))
    assert len(files) == 1
    rows = list(_csv.DictReader(files[0].open()))
    row = next(r for r in rows if r["event_kind"] == "detection")
    assert row["model"] == "C460"
    assert row["camera"] == "Backyard"
    assert row["alarm_type"] == "6"
    assert row["labels"] == "motion+person"
    assert row["events_1"] == "34"
    assert row["raw"]  # the raw camera event is captured
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_event_log_off_writes_nothing(hass: HomeAssistant, fake, patched, tmp_path):
    entry = await setup(hass)
    entry.runtime_data.event_log.configure(False, str(tmp_path / "logs"), 14)
    await detect(hass, fake, entry, alarm_type=2, events_1=2)
    await hass.async_block_till_done()
    assert not list((tmp_path / "logs").glob("*.csv"))
    assert await hass.config_entries.async_unload(entry.entry_id)
