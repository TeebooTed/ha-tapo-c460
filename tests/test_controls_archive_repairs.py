"""Camera controls, microSD status, Repairs entries and saving detection clips."""

import asyncio
from pathlib import Path
import shutil
import time
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tapo_c460 import archive as archive_mod
from custom_components.tapo_c460 import coordinator as coord_mod
from custom_components.tapo_c460.archive import enforce_limits
from custom_components.tapo_c460.const import (
    CONF_CLOUD_PASSWORD, DOMAIN, EVENT_CLIP_SAVED,
)

from .test_integration import JPEG, FakeTapo, cam_now

SAMPLE_MP4 = Path(__file__).parent / "sample.mp4"


class ControlTapo(FakeTapo):
    """A camera that supports some controls, the microSD card and recordings."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.privacy = "off"
        self.sd = [{"hd_info_1": {"status": "normal", "total_space": "29.7GB",
                                  "free_space": "12.1GB"}}]
        self.fail = None

    def _maybe_fail(self):
        if self.fail:
            raise Exception(self.fail)

    def getBasicInfo(self):
        self._maybe_fail()
        return super().getBasicInfo()

    def getEvents(self, startTime=False, endTime=False):
        self._maybe_fail()
        return super().getEvents(startTime, endTime)

    def getPrivacyMode(self):
        return {"enabled": self.privacy}

    def setPrivacyMode(self, enabled):
        self.calls.append(("privacy", enabled))
        self.privacy = "on" if enabled else "off"

    def getForceWhitelampState(self):
        return None  # not supported: no entity

    def getAlarm(self):
        return {"enabled": "on"}

    def startManualAlarm(self):
        self.calls.append(("siren", True))

    def stopManualAlarm(self):
        self.calls.append(("siren", False))

    def getMotionDetection(self):
        return {"enabled": "on", "digital_sensitivity": "50"}

    def setMotionDetection(self, enabled):
        self.calls.append(("motion", enabled))

    def getPersonDetection(self):
        return {"enabled": "on"}

    def setPersonDetection(self, enabled):
        self.calls.append(("person", enabled))

    def getPirSensitivity(self):
        return {"pir": {"config": {"sensitivity": "50"}}}

    def setPirSensitivity(self, value):
        self.calls.append(("pir", value))

    def getNightVisionModeConfig(self):
        return {"image": {"switch": {"night_vision_mode": "md_night_vision"}}}

    def setNightVisionModeConfig(self, mode):
        self.calls.append(("night", mode))

    def getSDCard(self):
        return self.sd

    def getRecordings(self, date):
        return [{f"video_{i}": {"startTime": e["start_time"] - 2,
                                "endTime": e["start_time"] + 20}}
                for i, e in enumerate(self.events)]


class FakeDownloader:
    """Writes the sample clip where pytapo's Downloader would."""

    calls = []

    def __init__(self, tapo, start, end, correction, outputDirectory, fileName, overwriteFiles):
        FakeDownloader.calls.append((start, end))
        self.path = Path(outputDirectory) / fileName

    async def download(self):
        shutil.copy(SAMPLE_MP4, self.path)
        yield {"currentAction": "Converting", "fileName": str(self.path)}


@pytest.fixture
def fake():
    return ControlTapo()


@pytest.fixture
def patched(fake):
    FakeDownloader.calls.clear()
    with patch("custom_components.tapo_c460.create_client", return_value=fake), \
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


def _issue(hass, key, entry):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"{key}_{entry.entry_id}")


async def test_controls(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)
    states = hass.states
    assert states.get("switch.backyard_privacy_mode").state == "off"
    assert states.get("switch.backyard_motion_detection").state == "on"
    assert states.get("switch.backyard_person_detection").state == "on"
    assert states.get("switch.backyard_spotlight") is None  # unsupported
    assert states.get("switch.backyard_vehicle_detection") is None  # unsupported
    assert states.get("number.backyard_motion_sensor_sensitivity").state == "50"
    assert states.get("select.backyard_night_vision").state == "md_night_vision"
    assert states.get("siren.backyard_siren") is not None

    await hass.services.async_call("switch", "turn_on",
                                   {"entity_id": "switch.backyard_privacy_mode"}, blocking=True)
    await hass.services.async_call("select", "select_option",
                                   {"entity_id": "select.backyard_night_vision",
                                    "option": "inf_night_vision"}, blocking=True)
    await hass.services.async_call("number", "set_value",
                                   {"entity_id": "number.backyard_motion_sensor_sensitivity",
                                    "value": 80}, blocking=True)
    await hass.services.async_call("siren", "turn_on",
                                   {"entity_id": "siren.backyard_siren"}, blocking=True)
    assert states.get("siren.backyard_siren").state == "on"
    await hass.services.async_call("siren", "turn_off",
                                   {"entity_id": "siren.backyard_siren"}, blocking=True)
    await hass.async_block_till_done()
    assert fake.calls == [("privacy", True), ("night", "inf_night_vision"), ("pir", 80),
                          ("siren", True), ("siren", False)]
    assert states.get("switch.backyard_privacy_mode").state == "on"
    assert states.get("select.backyard_night_vision").state == "inf_night_vision"
    assert states.get("siren.backyard_siren").state == "off"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_sd_card_sensor_and_repair(hass: HomeAssistant, fake, patched):
    fake.sd = [{"hd_info_1": {"status": "offline"}}]
    entry = await setup(hass)
    assert hass.states.get("sensor.backyard_microsd_card").state == "offline"
    issue = _issue(hass, "sd_card_problem", entry)
    assert issue is not None and issue.translation_placeholders["status"] == "offline"

    fake.sd = [{"hd_info_1": {"status": "normal", "free_space": "12.1GB"}}]
    await entry.runtime_data.async_check_now()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.backyard_microsd_card").state == "normal"
    assert hass.states.get("sensor.backyard_microsd_card").attributes["free_space"] == "12.1GB"
    assert _issue(hass, "sd_card_problem", entry) is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unreachable_and_locked_repairs(hass: HomeAssistant, fake, patched):
    entry = await setup(hass)
    coordinator = entry.runtime_data
    with patch.object(coord_mod, "UNREACHABLE_AFTER", 0):
        fake.fail = "Temporary Suspension: try again in 1800 seconds"
        coordinator._last_status = 0
        await coordinator.async_refresh()
        assert _issue(hass, "camera_locked", entry) is not None
        assert _issue(hass, "camera_unreachable", entry) is not None
        fake.fail = None
        await coordinator.async_refresh()
        assert _issue(hass, "camera_locked", entry) is None
        assert _issue(hass, "camera_unreachable", entry) is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_detection_clip_saved(hass: HomeAssistant, fake, patched, tmp_path):
    folder = tmp_path / "media" / "tapo"
    hass.config.media_dirs = {"local": str(tmp_path / "media")}
    saved = []
    hass.bus.async_listen(EVENT_CLIP_SAVED, saved.append)
    entry = await setup(hass, {"archive_enabled": True, "archive_folder": str(folder)})
    coordinator = entry.runtime_data
    assert coordinator.archiver is not None

    fake.events.append({"start_time": cam_now(fake) - 5, "alarm_type": 6})
    await coordinator.async_refresh()
    for _ in range(50):
        if saved:
            break
        await asyncio.sleep(0.05)
    await hass.async_block_till_done()
    assert saved, "clip was not saved"
    clip = Path(saved[0].data["path"])
    assert clip.exists() and clip.parent.parent == folder
    assert clip.with_suffix(".jpg").read_bytes() == JPEG
    assert saved[0].data["detection_type"] == "person"
    assert FakeDownloader.calls == [(fake.events[0]["start_time"] - 2,
                                     fake.events[0]["start_time"] + 20)]
    for _ in range(50):  # the copy loop runs as a background task
        state = hass.states.get("sensor.backyard_last_saved_clip")
        if "media_content_id" in state.attributes:
            break
        await asyncio.sleep(0.05)
    assert state.attributes["media_content_id"].startswith("media-source://media_source/local/tapo/")
    assert float(hass.states.get("sensor.backyard_saved_footage").state) > 0
    assert not list(folder.rglob(".*.tmp.mp4"))
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_archive_folder_problem_is_reported(hass: HomeAssistant, fake, patched):
    entry = await setup(hass, {"archive_enabled": True, "archive_folder": "not/absolute"})
    assert entry.runtime_data.archiver is None  # detections still work
    issue = _issue(hass, "archive_folder_not_writable", entry)
    assert issue is not None and issue.translation_placeholders["folder"] == "not/absolute"
    assert hass.states.get("sensor.backyard_battery").state == "80"
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_archive_loop_keeps_foreign_files(tmp_path):
    folder = tmp_path / "clips"
    now = time.time()
    clips = []
    for i in range(4):  # 5 s each
        day = folder / "2026-12-08"
        day.mkdir(parents=True, exist_ok=True)
        clip = day / f"10-00-0{i}.mp4"
        shutil.copy(SAMPLE_MP4, clip)
        clip.with_suffix(".jpg").write_bytes(b"x")
        import os
        os.utime(clip, (now - (10 - i) * 60, now - (10 - i) * 60))
        clips.append(clip)
    foreign = folder / "2026-12-08" / "holiday.mp4"
    shutil.copy(SAMPLE_MP4, foreign)
    total, count = enforce_limits(folder, max_total=11, max_age=0)
    assert count == 2 and total <= 11
    assert [c.exists() for c in clips] == [False, False, True, True]
    assert foreign.exists()
