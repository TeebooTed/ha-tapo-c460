"""Integration tests with a fake camera."""
from datetime import datetime, timedelta, timezone
import time
from unittest.mock import patch, AsyncMock

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.tapo_c460.const import (
    DOMAIN, CONF_CLOUD_PASSWORD, EVENT_DETECTION, CONF_NOTIFY_SERVICE, CONF_MIN_BATTERY,
)

JPEG = b"\xff\xd8fakejpeg\xff\xd9"


class FakeTapo:
    def __init__(self):
        self.events = []
        self.event_calls = 0
        self.timeCorrection = 100
        self.battery = 80
        self.charging = "charging"

    def getBasicInfo(self):
        return {"device_info": {"basic_info": {
            "device_alias": "Backyard", "device_model": "C460", "mac": "AA-BB-CC-DD-EE-FF",
            "sw_version": "1.0.0"}}}

    def getBatteryStatus(self):
        return {"battery": {"status": {"percent": self.battery, "charging": self.charging}}}

    def getPowerMode(self):
        return {"battery": {"power": {"power_mode": "solar"}}}

    def getTimeCorrection(self):
        return self.timeCorrection

    def getRecordings(self, date):
        return []

    def getRecordingsList(self, start_date="20000101", end_date=None):
        return []

    def getEvents(self, startTime=False, endTime=False):
        self.event_calls += 1
        out = []
        for e in self.events:
            cam_start = e["start_time"]
            if startTime <= cam_start <= endTime:
                ev = {"start_time": cam_start + self.timeCorrection,
                      "end_time": cam_start + 10 + self.timeCorrection,
                      "alarm_type": e["alarm_type"]}
                if "events_1" in e:
                    ev["events_1"] = e["events_1"]
                out.append(ev)
        return out


@pytest.fixture
def fake():
    return FakeTapo()


@pytest.fixture
def patched(fake):
    with patch("custom_components.tapo_c460.create_client", return_value=fake), \
         patch("custom_components.tapo_c460.coordinator.getSnapshot", AsyncMock(return_value=JPEG)) as snap, \
         patch("custom_components.tapo_c460.coordinator.getRecordingSnapshot", AsyncMock(return_value=JPEG)) as rsnap:
        yield snap, rsnap


async def setup(hass, options=None):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa:bb:cc:dd:ee:ff",
                            data={CONF_HOST: "192.168.1.50", CONF_CLOUD_PASSWORD: "pw"},
                            options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def cam_now(fake):
    return int(time.time()) - fake.timeCorrection


async def test_config_flow(hass: HomeAssistant, fake):
    with patch("custom_components.tapo_c460.config_flow.create_client", return_value=fake), \
         patch("custom_components.tapo_c460.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.50", CONF_CLOUD_PASSWORD: "pw"})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["title"] == "Backyard"
        assert result["result"].unique_id == "aa:bb:cc:dd:ee:ff"


async def test_config_flow_bad_password(hass):
    with patch("custom_components.tapo_c460.config_flow.create_client",
               side_effect=Exception("Invalid authentication data")):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "1.2.3.4", CONF_CLOUD_PASSWORD: "x"})
        assert result["errors"] == {"base": "invalid_auth"}


async def test_entities_and_events(hass, fake, patched):
    # An event that already existed before startup must not be announced.
    fake.events.append({"start_time": cam_now(fake) - 30, "alarm_type": 6})
    entry = await setup(hass, {CONF_NOTIFY_SERVICE: "notify.mobile_app_phone"})
    notify_calls = async_mock_service(hass, "notify", "mobile_app_phone")
    bus = []
    hass.bus.async_listen(EVENT_DETECTION, lambda e: bus.append(e))

    states = {s.entity_id: s for s in hass.states.async_all() if "backyard" in s.entity_id}
    print(sorted(states))
    assert hass.states.get("sensor.backyard_battery").state == "80"
    assert hass.states.get("binary_sensor.backyard_motion").state == "off"
    assert hass.states.get("camera.backyard") is not None
    assert bus == []

    # New person detection
    fake.events.append({"start_time": cam_now(fake) - 5, "alarm_type": 6})
    coord = entry.runtime_data
    await coord.async_refresh()
    await hass.async_block_till_done()

    assert len(bus) == 1 and bus[0].data["type"] == "person"
    assert hass.states.get("binary_sensor.backyard_motion").state == "on"
    assert hass.states.get("binary_sensor.backyard_person").state == "on"
    ev = hass.states.get("event.backyard_detection")
    assert ev.attributes["event_type"] == "person"
    assert len(notify_calls) == 1
    assert notify_calls[0].data["data"]["image"] == "/api/camera_proxy/camera.backyard"
    assert hass.states.get("sensor.backyard_last_detection_type").state == "person"

    # Same event again -> no duplicate
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert len(bus) == 1

    # Unknown alarm type -> generic detection, motion on, person unaffected
    fake.events.append({"start_time": cam_now(fake) - 2, "alarm_type": 42})
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert bus[-1].data["type"] == "detection"
    assert "42" in hass.states.get("sensor.backyard_last_detection_type").attributes["unmapped_alarm_types"]


async def test_camera_image_cached(hass, fake, patched):
    snap, rsnap = patched
    start = cam_now(fake) - 60
    records = [
        {"video_1": {"startTime": start, "endTime": start + 10, "vedio_type": 2}},
        {"video_2": {"startTime": start + 30, "endTime": start + 40, "vedio_type": 1}},
    ]
    calls = []
    def recordings(date):
        calls.append(date)
        return records
    fake.getRecordings = recordings
    entry = await setup(hass, {"snapshot_max_age": 3600, "min_battery": 20})
    coord = entry.runtime_data
    from homeassistant.components.camera import async_get_image
    img = await async_get_image(hass, "camera.backyard")
    assert img.content == JPEG
    assert rsnap.await_args.args[1] == start
    await hass.async_block_till_done()
    attrs = hass.states.get("camera.backyard").attributes
    assert attrs["snapshot_source"] == "recording"
    assert attrs["snapshot_time"]
    await async_get_image(hass, "camera.backyard")
    assert len(calls) == 1 and rsnap.await_count == 1

    # Expired cache: check for recordings, but do not download the same thumbnail.
    coord.last_image_time = 0
    await coord.async_snapshot()
    assert len(calls) == 2 and rsnap.await_count == 1
    assert coord.last_image_time > 0

    # Battery saver keeps the cached picture until a forced refresh.
    coord.battery_percent = 10
    coord.charging = "NO"
    coord.last_image_time = 0
    await coord.async_snapshot()
    assert len(calls) == 2

    # A newer motion recording replaces the cached picture.
    records.append({"video_3": {"startTime": start + 50, "endTime": start + 55, "vedio_type": 2}})
    rsnap.return_value = JPEG + b"new"
    assert await coord.async_snapshot(force=True) == JPEG + b"new"
    assert rsnap.await_count == 2 and coord.last_recording_start == start + 50

    # Failures keep the old picture and do not wake the camera on every request.
    coord.battery_percent = 80
    coord.last_image_time = 0
    def broken(date):
        calls.append(date)
        raise OSError("offline")
    fake.getRecordings = broken
    before = len(calls)
    assert await coord.async_snapshot() == JPEG + b"new"
    assert await coord.async_snapshot() == JPEG + b"new"
    assert len(calls) == before + 1
    assert snap.await_count == 0


def camera_day(fake, days_ago=0):
    """Camera-local YYYYMMDD, matching the coordinator's recording lookup."""
    from homeassistant.util import dt as dt_util
    camera_now = dt_util.as_local(
        datetime.fromtimestamp(time.time() - fake.timeCorrection, timezone.utc)
    )
    return (camera_now - timedelta(days=days_ago)).strftime("%Y%m%d")


async def test_camera_image_after_midnight(hass, fake, patched):
    snap, rsnap = patched
    start = cam_now(fake) - 86400
    yesterday = camera_day(fake, 1)
    calls = []
    def recordings(date):
        calls.append(date)
        return [{"video_1": {"startTime": start, "endTime": start + 10, "vedio_type": 2}}] if date == yesterday else []
    fake.getRecordings = recordings
    entry = await setup(hass)
    coord = entry.runtime_data
    assert await coord.async_snapshot() == JPEG
    coord.last_image_time = 0
    assert await coord.async_snapshot() == JPEG
    assert rsnap.await_count == 1
    assert snap.await_count == 0

    # A newer clip from yesterday must replace the cached picture.
    newer = start + 120
    def later(date):
        calls.append(date)
        if date != yesterday:
            return []
        return [
            {"video_1": {"startTime": start, "endTime": start + 10, "vedio_type": 2}},
            {"video_2": {"startTime": newer, "endTime": newer + 10, "vedio_type": 2}},
        ]
    fake.getRecordings = later
    rsnap.return_value = JPEG + b"yesterday"
    coord.last_image_time = 0
    assert await coord.async_snapshot() == JPEG + b"yesterday"
    assert coord.last_recording_start == newer


async def test_camera_image_looks_back_before_yesterday(hass, fake, patched):
    snap, rsnap = patched
    start = cam_now(fake) - 3 * 86400
    older = camera_day(fake, 3)
    fake.getRecordings = lambda date: (
        [{"video_1": {"startTime": start, "endTime": start + 10, "vedio_type": 2}}]
        if date == older else []
    )
    # Tapo wraps each day as {"search_results_N": {"date": "YYYYMMDD"}}.
    fake.getRecordingsList = lambda start_date, end_date: [
        {"search_results_1": {"date": older}},
    ]
    entry = await setup(hass)
    coord = entry.runtime_data
    assert await coord.async_snapshot() == JPEG
    assert rsnap.await_args.args[1] == start
    assert snap.await_count == 0


async def test_low_battery_skips_polling(hass, fake, patched):
    fake.battery = 10
    fake.charging = 0
    entry = await setup(hass, {CONF_MIN_BATTERY: 20})
    coord = entry.runtime_data
    calls = fake.event_calls
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert fake.event_calls == calls  # skipped: battery low, status not due
    assert hass.states.get("sensor.backyard_charging").attributes["background_polling_paused"] is True


async def test_webrtc_capability(hass, fake, patched):
    await setup(hass)
    from homeassistant.components.camera import get_camera_from_entity_id
    cam = get_camera_from_entity_id(hass, "camera.backyard")
    caps = cam.camera_capabilities
    print(caps)
    assert "web_rtc" in {str(t) for t in caps.frontend_stream_types} or any("rtc" in str(t).lower() for t in caps.frontend_stream_types)


async def test_unload(hass, fake, patched):
    entry = await setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_webrtc_offer(hass, fake, patched):
    await setup(hass)
    from homeassistant.components.camera import get_camera_from_entity_id, WebRTCAnswer
    from webrtc_models import RTCIceCandidateInit

    class FakeSession:
        instances = []
        def __init__(self, tapo, **kw):
            self.kw = kw; self.cands = []; self.closed = False
            FakeSession.instances.append(self)
        async def answer(self, sdp):
            return "v=0 answer"
        async def add_candidate(self, c):
            self.cands.append(c)
        async def close(self):
            self.closed = True

    cam = get_camera_from_entity_id(hass, "camera.backyard")
    msgs = []
    with patch("custom_components.tapo_c460.camera.WebRTCSession", FakeSession):
        await cam.async_handle_async_webrtc_offer("v=0 offer", "s1", msgs.append)
        await cam.async_on_webrtc_candidate("s1", RTCIceCandidateInit("candidate:1 1 udp 1 1.2.3.4 5 typ host", sdp_mid="0", sdp_m_line_index=0))
        cam.close_webrtc_session("s1")
        await hass.async_block_till_done()
    assert isinstance(msgs[0], WebRTCAnswer) and msgs[0].answer == "v=0 answer"
    s = FakeSession.instances[0]
    assert s.cands[0]["sdpMid"] == "0" and s.closed
    assert s.kw["quality"] == "HD"


def test_charging_key_battery_charging():
    # C460 firmware reports the charging state as "battery_charging".
    from custom_components.tapo_c460.coordinator import CHARGING_KEYS, find_value

    raw = {"battery": {"status": {
        "power_mode": "SOLAR", "battery_percent": 98, "low_battery": False,
        "battery_charging": "NORMAL"}}}
    assert find_value(raw, CHARGING_KEYS) == "NORMAL"
