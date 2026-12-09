"""Tests for the local video feed, live-view modes and the settings screens."""

import asyncio
from pathlib import Path
import subprocess
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components.camera import StreamType, get_camera_from_entity_id
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.tapo_c460 import live as live_mod
from custom_components.tapo_c460.const import (
    CONF_CLOUD_PASSWORD, CONF_EVENT_INTERVAL, CONF_LIVE_VIEW, CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_SERVICE, CONF_STREAM_QUALITY, DOMAIN, LIVE_VIEW_HA,
)

from .test_integration import JPEG, FakeTapo, cam_now

SAMPLE = (Path(__file__).parent / "sample.ts").read_bytes()


class FakeStreamer:
    """Stands in for pytapo's Streamer: serves a real MPEG-TS file."""

    instances: list["FakeStreamer"] = []

    def __init__(self, tapo, **kwargs):
        self.kwargs = kwargs
        self.stopped = False
        FakeStreamer.instances.append(self)

    async def start(self, stdout=None):
        reader = asyncio.StreamReader()

        async def feed():
            for i in range(0, len(SAMPLE), 4096):
                if self.stopped:
                    return
                reader.feed_data(SAMPLE[i:i + 4096])
                await asyncio.sleep(0.005)
            reader.feed_eof()

        self._task = asyncio.get_running_loop().create_task(feed())

        class Proc:
            pass

        proc = Proc()
        proc.stdout = reader
        return {"ffmpegProcess": proc}

    async def stop(self):
        self.stopped = True


@pytest.fixture
def fake():
    return FakeTapo()


@pytest.fixture
def patched(fake):
    FakeStreamer.instances.clear()
    with patch("custom_components.tapo_c460.create_client", return_value=fake), \
         patch("custom_components.tapo_c460.coordinator.getSnapshot", AsyncMock(return_value=JPEG)), \
         patch("custom_components.tapo_c460.coordinator.getRecordingSnapshot", AsyncMock(return_value=JPEG)), \
         patch("custom_components.tapo_c460.live.Streamer", FakeStreamer), \
         patch.object(live_mod, "IDLE_GRACE", 0.2):
        yield


async def setup(hass, options=None):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa:bb:cc:dd:ee:ff",
                            data={CONF_HOST: "192.168.1.50", CONF_CLOUD_PASSWORD: "pw"},
                            options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _read(resp, minimum):
    data = b""
    while len(data) < minimum:
        chunk = await asyncio.wait_for(resp.content.read(8192), 5)
        if not chunk:
            break
        data += chunk
    return data


async def test_local_feed_auth_and_sharing(hass: HomeAssistant, hass_client,
                                          hass_client_no_auth, patched, tmp_path):
    entry = await setup(hass)
    cam = get_camera_from_entity_id(hass, "camera.backyard")
    url = await cam.stream_source()
    path = url[url.index("/api/"):]
    assert path.startswith(f"/api/{DOMAIN}/live/") and "authSig=" in path
    plain = path.split("?")[0]

    anon = await hass_client_no_auth()
    resp = await anon.get(plain)
    assert resp.status == 401  # the token alone is not enough
    resp.close()

    # Two readers at once share one camera session.
    r1 = await anon.get(path)
    client = await hass_client()
    r2 = await client.get(plain)
    assert r1.status == 200 and r2.status == 200
    d1 = await _read(r1, 60000)
    d2 = await _read(r2, 20000)
    assert d1[0] == 0x47 and len(d2) > 0
    assert len(FakeStreamer.instances) == 1
    assert FakeStreamer.instances[0].kwargs["quality"] == "HD"
    r1.close()
    r2.close()

    ts = tmp_path / "feed.ts"
    ts.write_bytes(d1)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(ts)], capture_output=True, text=True).stdout
    assert set(probe.split()) == {"h264", "aac"}

    # Once the readers are gone the camera session closes.
    feed = entry.runtime_data.live_feed
    for _ in range(50):
        if not feed.active:
            break
        await asyncio.sleep(0.1)
    assert not feed.active and FakeStreamer.instances[0].stopped
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_live_view_modes(hass: HomeAssistant, patched):
    entry = await setup(hass)
    cam = get_camera_from_entity_id(hass, "camera.backyard")
    assert cam.camera_capabilities.frontend_stream_types == {StreamType.WEB_RTC}
    assert cam.extra_state_attributes["live_view"] == "direct"

    # Switching to Home Assistant streaming reloads with a camera that has no
    # WebRTC code of its own, and keeps the stream source.
    hass.config_entries.async_update_entry(entry, options={CONF_LIVE_VIEW: LIVE_VIEW_HA})
    await hass.async_block_till_done()
    cam = get_camera_from_entity_id(hass, "camera.backyard")
    assert cam.extra_state_attributes["live_view"] == LIVE_VIEW_HA
    assert type(cam).__name__ == "TapoC460StreamCamera"
    assert (await cam.stream_source()).count("/api/tapo_c460/live/") == 1
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_local_feed_can_be_turned_off(hass: HomeAssistant, patched):
    entry = await setup(hass, {"local_feed": False})
    cam = get_camera_from_entity_id(hass, "camera.backyard")
    assert await cam.stream_source() is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_options_flow_sections_and_live_apply(hass: HomeAssistant, patched):
    entry = await setup(hass)
    coordinator = entry.runtime_data
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    sections = [str(k) for k in result["data_schema"].schema]
    assert sections == ["detections", "notifications", "modes", "live_view", "clip_copies",
                        "battery", "logging"]

    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        "detections": {CONF_EVENT_INTERVAL: 30, "motion_reset": 45, "snapshot_on_event": True},
        "notifications": {CONF_NOTIFY_ENABLED: True, CONF_NOTIFY_SERVICE: "notify.phone",
                          "notify_types": ["person"]},
        "live_view": {CONF_LIVE_VIEW: "direct", CONF_STREAM_QUALITY: "VGA", "local_feed": True},
        "modes": {},
        "clip_copies": {"archive_enabled": False, "archive_folder": "/media/tapo_c460",
                        "archive_max_minutes": 60, "archive_max_age_hours": 0},
        "battery": {"status_interval": 600, "min_battery": 25, "snapshot_max_age": 300},
        "logging": {"eventlog_enabled": False, "eventlog_folder": "/media/tapo_c460_logs",
                    "eventlog_keep_days": 14},
    })
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_EVENT_INTERVAL] == 30
    assert entry.options[CONF_NOTIFY_SERVICE] == "notify.phone"
    # Applied in place: same coordinator, new interval, no reload.
    assert entry.runtime_data is coordinator
    assert coordinator.update_interval.total_seconds() == 30
    assert coordinator.stream_quality == "VGA"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_dashboard_controls(hass: HomeAssistant, fake, patched):
    entry = await setup(hass, {CONF_NOTIFY_SERVICE: "notify.phone"})
    coordinator = entry.runtime_data
    calls = async_mock_service(hass, "notify", "phone")

    await hass.services.async_call("switch", "turn_off",
                                   {"entity_id": "switch.backyard_notifications"}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options[CONF_NOTIFY_ENABLED] is False
    assert hass.states.get("switch.backyard_notifications").state == "off"
    fake.events.append({"start_time": cam_now(fake) - 5, "alarm_type": 6})
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert calls == []  # paused

    await hass.services.async_call("select", "select_option",
                                   {"entity_id": "select.backyard_live_view_quality",
                                    "option": "VGA"}, blocking=True)
    await hass.services.async_call("number", "set_value",
                                   {"entity_id": "number.backyard_detection_check_interval",
                                    "value": 120}, blocking=True)
    await hass.async_block_till_done()
    assert coordinator.stream_quality == "VGA"
    assert coordinator.update_interval.total_seconds() == 120
    assert entry.runtime_data is coordinator  # no reload
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reconfigure(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)
    with patch("custom_components.tapo_c460.config_flow.create_client", return_value=fake):
        result = await entry.start_reconfigure_flow(hass)
        assert result["step_id"] == "reconfigure"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.77", CONF_CLOUD_PASSWORD: "new"})
        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_HOST] == "192.168.1.77"
    assert entry.data[CONF_CLOUD_PASSWORD] == "new"

    other = FakeTapo()
    other.getBasicInfo = lambda: {"device_info": {"basic_info": {"mac": "11-22-33-44-55-66"}}}
    with patch("custom_components.tapo_c460.config_flow.create_client", return_value=other):
        result = await entry.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.78", CONF_CLOUD_PASSWORD: "new"})
        assert result["reason"] == "wrong_camera"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics(hass: HomeAssistant, patched):
    from custom_components.tapo_c460.diagnostics import async_get_config_entry_diagnostics
    entry = await setup(hass)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["data"][CONF_CLOUD_PASSWORD] == "**REDACTED**"
    assert diag["basic_info"]["mac"] == "**REDACTED**"
    assert diag["battery_percent"] == 80
    assert await hass.config_entries.async_unload(entry.entry_id)
