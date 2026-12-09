"""Notification cooldown and buttons, modes, battery insight, Wi-Fi, discovery, media browser."""

import asyncio
from datetime import time as dt_time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components.media_source import (
    async_browse_media, async_resolve_media,
)
from homeassistant.config_entries import SOURCE_DHCP
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.tapo_c460 import archive as archive_mod
from custom_components.tapo_c460.const import (
    CONF_CLOUD_PASSWORD, CONF_NOTIFY_SERVICE, DOMAIN, EVENT_CLIP_SAVED,
)
from custom_components.tapo_c460.insight import compute
from custom_components.tapo_c460.modes import in_night

from .test_controls_archive_repairs import JPEG, ControlTapo, FakeDownloader
from .test_integration import cam_now


class WifiTapo(ControlTapo):
    def executeFunction(self, method, params):
        if method == "getConnectionType":
            return {"network": {"get_connection_type": {"link_type": "wifi", "rssi": "3",
                                                        "rssiValue": -61}}}
        raise Exception("unsupported")


@pytest.fixture
def fake():
    return WifiTapo()


@pytest.fixture
def patched(fake):
    FakeDownloader.calls.clear()
    with patch("custom_components.tapo_c460.create_client", return_value=fake), \
         patch("custom_components.tapo_c460.config_flow.create_client", return_value=fake), \
         patch("custom_components.tapo_c460.coordinator.getSnapshot", AsyncMock(return_value=JPEG)), \
         patch("custom_components.tapo_c460.coordinator.getRecordingSnapshot", AsyncMock(return_value=JPEG)), \
         patch("custom_components.tapo_c460.archive.Downloader", FakeDownloader), \
         patch.object(archive_mod, "ATTEMPTS", (0, 0)):
        yield


async def setup(hass, options=None):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa:bb:cc:dd:ee:ff", title="Backyard",
                            data={CONF_HOST: "192.168.1.50", CONF_CLOUD_PASSWORD: "pw"},
                            options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _detect(hass, fake, entry, alarm_type=6):
    fake.events.append({"start_time": cam_now(fake) - 3 - len(fake.events), "alarm_type": alarm_type})
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_cooldown_and_buttons(hass: HomeAssistant, fake, patched):
    calls = async_mock_service(hass, "notify", "phone")
    entry = await setup(hass, {CONF_NOTIFY_SERVICE: "notify.phone"})
    await _detect(hass, fake, entry)
    await _detect(hass, fake, entry)
    assert len(calls) == 1  # second one within the 60 s cooldown
    actions = calls[0].data["data"]["actions"]
    assert [a["title"] for a in actions] == ["View live", "Sound siren", "Pause alerts 1 h"]
    assert actions[0]["uri"] == "entityId:camera.backyard"

    hass.config_entries.async_update_entry(entry, options={**entry.options, "notify_cooldown": 0})
    await hass.async_block_till_done()
    await _detect(hass, fake, entry)
    assert len(calls) == 2
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_pause_and_siren_buttons(hass: HomeAssistant, fake, patched):
    calls = async_mock_service(hass, "notify", "phone")
    entry = await setup(hass, {CONF_NOTIFY_SERVICE: "notify.phone", "notify_cooldown": 0})
    hass.bus.async_fire("mobile_app_notification_action",
                        {"action": f"TAPO_C460_PAUSE_{entry.entry_id}"})
    await hass.async_block_till_done()
    assert entry.options["notify_paused_until"] > 0
    assert hass.states.get("switch.backyard_notifications").attributes["paused_until"]
    await _detect(hass, fake, entry)
    assert calls == []  # paused

    await hass.services.async_call("switch", "turn_on",
                                   {"entity_id": "switch.backyard_notifications"}, blocking=True)
    await hass.async_block_till_done()
    await _detect(hass, fake, entry)
    assert len(calls) == 1  # resumed

    hass.bus.async_fire("mobile_app_notification_action",
                        {"action": f"TAPO_C460_SIREN_{entry.entry_id}"})
    await hass.async_block_till_done()
    assert ("siren", True) in fake.calls
    hass.bus.async_fire("mobile_app_notification_action", {"action": "SOMETHING_ELSE"})
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_modes_manual(hass: HomeAssistant, fake, patched):
    entry = await setup(hass, {"home_privacy": True})
    coordinator = entry.runtime_data
    assert hass.states.get("select.backyard_mode").state == "off"

    await hass.services.async_call("select", "select_option",
                                   {"entity_id": "select.backyard_mode", "option": "away"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert entry.options["mode"] == "away"
    assert entry.options["notify_enabled"] is True
    assert coordinator.update_interval.total_seconds() == 120
    assert entry.runtime_data is coordinator  # no reload

    await hass.services.async_call("select", "select_option",
                                   {"entity_id": "select.backyard_mode", "option": "home"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert entry.options["notify_enabled"] is False
    assert coordinator.update_interval.total_seconds() == 300
    assert ("privacy", True) in fake.calls
    assert hass.states.get("switch.backyard_privacy_mode").state == "on"
    assert hass.states.get("select.backyard_mode").state == "home"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_modes_follow_presence(hass: HomeAssistant, fake, patched):
    hass.states.async_set("person.matt", "home")
    entry = await setup(hass, {"mode_presence": ["person.matt"],
                               "night_start": "00:00:00", "night_end": "00:00:00"})
    coordinator = entry.runtime_data
    hass.states.async_set("person.matt", "not_home")
    await hass.async_block_till_done()
    assert entry.options["mode"] == "away"
    assert coordinator.update_interval.total_seconds() == 120
    hass.states.async_set("person.matt", "home")
    await hass.async_block_till_done()
    assert entry.options["mode"] == "home"
    assert hass.states.get("select.backyard_mode").attributes["follows"] == ["person.matt"]
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_night_window():
    assert in_night(dt_time(23, 0), dt_time(22, 0), dt_time(6, 0))
    assert in_night(dt_time(5, 59), dt_time(22, 0), dt_time(6, 0))
    assert not in_night(dt_time(12, 0), dt_time(22, 0), dt_time(6, 0))
    assert in_night(dt_time(13, 0), dt_time(12, 0), dt_time(14, 0))
    assert not in_night(dt_time(13, 0), dt_time(0, 0), dt_time(0, 0))


def test_battery_insight():
    day = 86400
    t0 = 1_700_000_000
    # Two days: loses 10 %/day overnight, gains 6 %/day from the sun.
    samples = []
    pct = 80
    for d in range(2):
        for h in range(24):
            t = t0 + d * day + h * 3600
            if h < 12:
                pct -= 10 / 12
            else:
                pct += 6 / 12
            samples.append((t, round(pct)))
    stats = compute(samples, t0 + 2 * day, 72)
    assert 8 <= stats.use_per_day <= 12
    assert 4 <= stats.charge_per_day <= 8
    assert stats.days_left == pytest.approx(72 / stats.use_per_day, rel=0.01)
    short = compute(samples[:5], t0 + 5 * 3600, 70)
    assert short.use_per_day is None and short.days_left is None


async def test_insight_and_wifi_sensors(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)
    assert hass.states.get("sensor.backyard_wi_fi_signal").state == "-61"
    state = hass.states.get("sensor.backyard_battery_use_per_day")
    assert state is not None and state.state == "unknown"
    assert "12 hours" in state.attributes["note"]
    history = entry.runtime_data.battery_history
    assert history.samples and history.samples[-1][1] == 80
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_dhcp_updates_known_camera(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)
    with patch("custom_components.tapo_c460.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip="192.168.1.99", hostname="c460", macaddress="aabbccddeeff"))
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert entry.data[CONF_HOST] == "192.168.1.99"


async def test_dhcp_new_camera_and_other_devices(hass: HomeAssistant, fake, patched):
    with patch("custom_components.tapo_c460.config_flow._port_open", AsyncMock(return_value=False)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip="192.168.1.60", hostname="p110", macaddress="112233445566"))
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_tapo_camera"

    with patch("custom_components.tapo_c460.config_flow._port_open", AsyncMock(return_value=True)), \
         patch("custom_components.tapo_c460.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip="192.168.1.61", hostname="c460", macaddress="aabbccddeeff"))
        assert result["type"] is FlowResultType.FORM and result["step_id"] == "discovery_confirm"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_CLOUD_PASSWORD: "pw"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.61"
    assert result["result"].unique_id == "aa:bb:cc:dd:ee:ff"


async def test_media_browser(hass: HomeAssistant, fake, patched, tmp_path):
    media = tmp_path / "media"
    hass.config.media_dirs = {"local": str(media)}
    assert await async_setup_component(hass, "media_source", {})
    saved = []
    hass.bus.async_listen(EVENT_CLIP_SAVED, saved.append)
    entry = await setup(hass, {"archive_enabled": True, "archive_folder": str(media / "tapo")})
    await _detect(hass, fake, entry, alarm_type=6)
    for _ in range(50):
        if saved:
            break
        await asyncio.sleep(0.05)
    assert saved
    clip = Path(saved[0].data["path"])
    assert clip.with_suffix(".json").exists()

    root = await async_browse_media(hass, f"media-source://{DOMAIN}")
    assert [c.title for c in root.children] == ["Backyard"]
    cam = await async_browse_media(hass, f"media-source://{DOMAIN}/{entry.entry_id}")
    assert [c.title for c in cam.children] == ["By day", "By type"]
    types = await async_browse_media(hass, f"media-source://{DOMAIN}/{entry.entry_id}/type")
    assert [c.title for c in types.children] == ["People"]
    people = await async_browse_media(hass, f"media-source://{DOMAIN}/{entry.entry_id}/type/person")
    item = people.children[0]
    assert item.can_play and "Person" in item.title and item.thumbnail
    played = await async_resolve_media(hass, item.media_content_id, None)
    assert played.mime_type == "video/mp4"
    assert played.url.split("?")[0] == f"/media/local/tapo/{clip.parent.name}/{clip.name}"
    assert await hass.config_entries.async_unload(entry.entry_id)
