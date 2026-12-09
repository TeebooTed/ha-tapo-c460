"""Copy each detection's recording from the camera's microSD card to a folder.

The camera records a clip to its card for every detection. After a detection
arrives, the clip is downloaded with pytapo's Downloader (the same request the
Tapo app uses, about 10x real time) and saved as
``<folder>/YYYY-MM-DD/HH-MM-SS.mp4`` next to the detection's picture. The
folder works as a loop: once it holds more footage than the limit, the oldest
copies are deleted. Only files this integration wrote are ever deleted.

A clip only becomes downloadable once the camera has finished it, which can
take a minute or two, so each download is retried a few times.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import time
from typing import TYPE_CHECKING, Any

from pytapo.media_stream.downloader import Downloader

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import EVENT_CLIP_SAVED
from .issues import ISSUE_ARCHIVE, set_issue

if TYPE_CHECKING:
    from .coordinator import Detection, TapoC460Coordinator

_LOGGER = logging.getLogger(__name__)

# Seconds after the detection for each download attempt.
ATTEMPTS = (90, 240, 600, 1800)
MAX_QUEUE = 50


@dataclass
class ArchiveSettings:
    folder: Path
    max_total: float = 3600.0  # seconds of footage kept
    max_age: float = 0.0  # 0 = off


@dataclass
class SavedClip:
    path: Path
    thumbnail: Path | None
    start: datetime
    duration: float
    detection_type: str


def check_folder(folder: str) -> None:
    """Raise unless Home Assistant can write to the folder. Blocking."""
    path = Path(folder)
    if not path.is_absolute():
        raise ValueError("not absolute")
    path.mkdir(parents=True, exist_ok=True)
    test = path / ".tapo_c460_write_test"
    test.write_text("ok")
    test.unlink()


class ClipArchiver:
    """Downloads detection clips one at a time in the background."""

    def __init__(self, hass: HomeAssistant, coordinator: TapoC460Coordinator,
                 settings: ArchiveSettings) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.settings = settings
        self._queue: asyncio.Queue[Detection] = asyncio.Queue(maxsize=MAX_QUEUE)
        self._task: asyncio.Task | None = None
        self.last_clip: SavedClip | None = None
        self.stored_seconds = 0.0
        self.stored_clips = 0
        self.pending = 0
        self.last_error: str | None = None

    def signal(self) -> str:
        return self.coordinator.signal("archive")

    def start(self) -> None:
        self._task = self.coordinator.config_entry.async_create_background_task(
            self.hass, self._run(), "tapo_c460 clip copies"
        )
        self.hass.async_create_task(self.async_enforce_limits())

    async def async_stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def enqueue(self, det: Detection) -> None:
        try:
            self._queue.put_nowait(det)
            self.pending = self._queue.qsize()
        except asyncio.QueueFull:
            _LOGGER.warning("Too many clips waiting to be copied; skipping one")

    async def _run(self) -> None:
        while True:
            det = await self._queue.get()
            try:
                await self._archive(det)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - keep the loop alive
                _LOGGER.exception("Copying the clip for %s failed", det.start)
            self.pending = self._queue.qsize()
            async_dispatcher_send(self.hass, self.signal())

    async def _archive(self, det: Detection) -> None:
        for delay in ATTEMPTS:
            wait = det.start.timestamp() + delay - time.time()
            if wait > 0:
                await asyncio.sleep(wait)
            if self.coordinator.battery_low:
                _LOGGER.debug("Battery saver on: not copying the clip for %s", det.start)
                return
            try:
                if await self._try_download(det):
                    return
            except OSError as err:
                self._folder_problem(err)
                return
            except Exception as err:  # noqa: BLE001
                self.last_error = str(err)
                _LOGGER.debug("Clip for %s not copied yet: %s", det.start, err)
        _LOGGER.info("Gave up copying the clip for the detection at %s", det.start)

    def _find_recording(self, recordings: Any, camera_start: int) -> tuple[int, int] | None:
        best = None
        for item in recordings or []:
            values = item.values() if isinstance(item, dict) else []
            for rec in values:
                if not isinstance(rec, dict):
                    continue
                try:
                    start, end = int(rec["startTime"]), int(rec["endTime"])
                except (KeyError, TypeError, ValueError):
                    continue
                if start - 10 <= camera_start <= end + 5:
                    if best is None or abs(start - camera_start) < abs(best[0] - camera_start):
                        best = (start, end)
        return best

    async def _try_download(self, det: Detection) -> bool:
        tapo = self.coordinator.tapo
        local = det.start.astimezone()
        dates = {local.strftime("%Y%m%d")}
        if local.hour == 0 and local.minute < 10:
            dates.add(datetime.fromtimestamp(local.timestamp() - 3600).strftime("%Y%m%d"))
        recording = None
        for date in sorted(dates):
            recordings = await self.coordinator.call(tapo.getRecordings, date)
            recording = self._find_recording(recordings, det.camera_start_time)
            if recording:
                break
        if recording is None:
            _LOGGER.debug("No recording on the card yet for %s", det.start)
            return False

        day = self.settings.folder / local.strftime("%Y-%m-%d")
        name = local.strftime("%H-%M-%S")
        final, tmp = await self.hass.async_add_executor_job(_reserve_names, day, name)

        correction = getattr(tapo, "timeCorrection", None) or 0
        downloader = Downloader(
            tapo, recording[0], recording[1], correction,
            outputDirectory=str(day), fileName=tmp.name, overwriteFiles=True,
        )
        last: dict[str, Any] = {}
        async for status in downloader.download():
            last = status if isinstance(status, dict) else last
        action = str(last.get("currentAction", ""))
        if action == "Recording in progress":
            await self.hass.async_add_executor_job(_remove, tmp)
            return False
        ok = await self.hass.async_add_executor_job(_finish, tmp, final)
        if not ok:
            raise RuntimeError(f"download ended with '{action}'")

        thumb = None
        if det.image:
            thumb = final.with_suffix(".jpg")
            await self.hass.async_add_executor_job(thumb.write_bytes, det.image)
        duration = float(recording[1] - recording[0])
        meta = {"type": det.type, "alarm_type": det.alarm_type, "duration": duration,
                "start": det.start.isoformat()}
        await self.hass.async_add_executor_job(
            final.with_suffix(".json").write_text, json.dumps(meta))
        self.last_clip = SavedClip(final, thumb, det.start, duration, det.type)
        self.last_error = None
        set_issue(self.hass, self.coordinator.config_entry, ISSUE_ARCHIVE, False)
        _LOGGER.debug("Copied the clip for %s to %s", det.start, final)
        self.hass.bus.async_fire(EVENT_CLIP_SAVED, {
            "path": str(final),
            "thumbnail": str(thumb) if thumb else None,
            "detection_type": det.type,
            "start": det.start.isoformat(),
            "duration": duration,
            "device_id": self.coordinator.device_id,
            "camera_entity_id": self.coordinator.camera_entity_id,
        })
        await self.coordinator.event_log.log(
            "clip_saved", start=det.start, camera=self.coordinator.config_entry.title,
            alarm_type=det.alarm_type, labels=det.labels, events_1=det.events_1,
            clip_file=final.name, clip_duration_s=duration,
        )
        await self.async_enforce_limits()
        return True

    def _folder_problem(self, err: OSError) -> None:
        self.last_error = str(err)
        _LOGGER.error("Cannot save clips to %s: %s", self.settings.folder, err)
        set_issue(self.hass, self.coordinator.config_entry, ISSUE_ARCHIVE, True,
                  {"folder": str(self.settings.folder), "error": str(err)})

    async def async_enforce_limits(self) -> None:
        try:
            total, count = await self.hass.async_add_executor_job(
                enforce_limits, self.settings.folder, self.settings.max_total,
                self.settings.max_age,
            )
        except OSError as err:
            self._folder_problem(err)
            return
        self.stored_seconds, self.stored_clips = total, count
        async_dispatcher_send(self.hass, self.signal())


def _reserve_names(day: Path, name: str) -> tuple[Path, Path]:
    day.mkdir(parents=True, exist_ok=True)
    final = day / f"{name}.mp4"
    n = 1
    while final.exists():
        final = day / f"{name}_{n}.mp4"
        n += 1
    tmp = day / f".{final.stem}.tmp.mp4"
    tmp.unlink(missing_ok=True)
    return final, tmp


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)


def _finish(tmp: Path, final: Path) -> bool:
    if not tmp.exists() or tmp.stat().st_size < 1024:
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, final)
    return True


# ---- storage limits (same rules as the Kasa EC70 integration) -------------

_DAY_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CLIP_RE = re.compile(r"^\d{2}-\d{2}-\d{2}(?:_\d+)?\.mp4$")
_TMP_RE = re.compile(r"^\.\d{2}-\d{2}-\d{2}(?:_\d+)?\.tmp\.mp4$")
_duration_cache: dict[str, tuple[float, float]] = {}


def clip_duration(path: Path) -> float:
    """Seconds of video in a clip (cached by modification time)."""
    key = str(path)
    mtime = path.stat().st_mtime
    cached = _duration_cache.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    duration = 0.0
    try:
        import av  # noqa: PLC0415 - installed with pytapo[webrtc]

        with av.open(key) as container:
            duration = (container.duration or 0) / 1_000_000
    except Exception:  # noqa: BLE001
        duration = 0.0
    _duration_cache[key] = (mtime, duration)
    return duration


def list_clips(folder: Path) -> list[dict[str, Any]]:
    """Saved clips, newest first, with their metadata. Blocking."""
    if not folder.exists():
        return []
    clips = []
    for path in _own_files(folder, _CLIP_RE):
        meta: dict[str, Any] = {}
        sidecar = path.with_suffix(".json")
        if sidecar.exists():
            try:
                meta = json.loads(sidecar.read_text())
            except (OSError, ValueError):
                meta = {}
        thumb = path.with_suffix(".jpg")
        clips.append({
            "path": path,
            "day": path.parent.name,
            "time": path.stem[:8].replace("-", ":"),
            "type": meta.get("type") or "detection",
            "duration": meta.get("duration"),
            "thumbnail": thumb if thumb.exists() else None,
        })
    clips.sort(key=lambda c: (c["day"], c["path"].name), reverse=True)
    return clips


def _own_files(folder: Path, pattern: re.Pattern[str]) -> list[Path]:
    found: list[Path] = []
    for day in folder.iterdir():
        if not _DAY_DIR_RE.match(day.name) or not day.is_dir() or day.is_symlink():
            continue
        for path in day.iterdir():
            if pattern.match(path.name) and path.is_file() and not path.is_symlink():
                found.append(path)
    return found


def enforce_limits(folder: Path, max_total: float, max_age: float) -> tuple[float, int]:
    """Delete the oldest copies beyond the footage limit. Blocking.

    Returns (seconds of footage kept, number of clips kept).
    """
    if not folder.exists():
        return 0.0, 0
    now = time.time()
    for tmp in _own_files(folder, _TMP_RE):
        if now - tmp.stat().st_mtime > 3600:
            tmp.unlink(missing_ok=True)

    clips = sorted(_own_files(folder, _CLIP_RE), key=lambda p: (p.stat().st_mtime, str(p)))
    keep: list[tuple[Path, float]] = []
    for path in clips:
        if max_age and now - path.stat().st_mtime > max_age:
            _delete_clip(path)
        else:
            keep.append((path, clip_duration(path)))

    total = sum(d for _, d in keep)
    while keep and total > max_total:
        path, duration = keep.pop(0)  # oldest first
        _delete_clip(path)
        total -= duration

    for day in sorted(folder.iterdir(), reverse=True):
        if _DAY_DIR_RE.match(day.name) and day.is_dir() and not day.is_symlink():
            try:
                day.rmdir()  # only succeeds when empty
            except OSError:
                pass
    return round(max(total, 0.0), 1), len(keep)


def _delete_clip(path: Path) -> None:
    path.unlink(missing_ok=True)
    path.with_suffix(".jpg").unlink(missing_ok=True)
    path.with_suffix(".json").unlink(missing_ok=True)
    _duration_cache.pop(str(path), None)
    _LOGGER.debug("Deleted %s", path)
