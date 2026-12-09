"""Saved detection clips in the Media panel, by day and by detection type.

Appears as "Tapo C460 clips" under Media. Only clips in a folder inside one
of Home Assistant's media folders (such as /media) can be played.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

from homeassistant.components.http.auth import async_sign_path
from homeassistant.components.media_player import MediaClass
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.core import HomeAssistant

from .archive import list_clips
from .const import DOMAIN

TYPE_TITLES = {"person": "People", "vehicle": "Vehicles", "pet": "Pets",
               "motion": "Motion", "detection": "Other detections"}
TYPE_LABELS = {"person": "Person", "vehicle": "Vehicle", "pet": "Pet",
               "motion": "Motion", "detection": "Detection"}


async def async_get_media_source(hass: HomeAssistant) -> MediaSource:
    return TapoClipsSource(hass)


def _media_url(hass: HomeAssistant, path: Path) -> str | None:
    for key, base in hass.config.media_dirs.items():
        try:
            rel = path.relative_to(base)
        except ValueError:
            continue
        return f"/media/{key}/{rel.as_posix()}"
    return None


class TapoClipsSource(MediaSource):
    name = "Tapo C460 clips"

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    def _cameras(self) -> dict[str, Any]:
        cams = {}
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            archiver = getattr(entry.runtime_data, "archiver", None)
            if archiver is not None:
                cams[entry.entry_id] = (entry, archiver.settings.folder)
        return cams

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        parts = item.identifier.split("/")
        cams = self._cameras()
        if len(parts) != 4 or parts[1] != "clip" or parts[0] not in cams:
            raise Unresolvable(f"Unknown clip {item.identifier}")
        folder = cams[parts[0]][1]
        path = (folder / parts[2] / parts[3]).resolve()
        if folder.resolve() not in path.parents or not path.name.endswith(".mp4"):
            raise Unresolvable("Not a saved clip")
        url = _media_url(self.hass, path)
        if url is None:
            raise Unresolvable("The clip folder isn't inside a Home Assistant media folder")
        return PlayMedia(url, "video/mp4")

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        cams = self._cameras()
        ident = item.identifier or ""
        if not ident:
            return self._folder("", self.name, [
                self._folder(entry_id, entry.title, None)
                for entry_id, (entry, _f) in cams.items()
            ])
        parts = ident.split("/")
        if parts[0] not in cams:
            raise Unresolvable("That camera isn't saving clips")
        entry, folder = cams[parts[0]]
        clips = await self.hass.async_add_executor_job(list_clips, folder)
        if len(parts) == 1:
            return self._folder(ident, entry.title, [
                self._folder(f"{ident}/day", "By day", None),
                self._folder(f"{ident}/type", "By type", None),
            ])
        if parts[1] == "day" and len(parts) == 2:
            days = sorted({c["day"] for c in clips}, reverse=True)
            return self._folder(ident, "By day", [
                self._folder(f"{ident}/{d}", d, None) for d in days])
        if parts[1] == "day" and len(parts) == 3:
            return self._folder(ident, parts[2], [
                self._clip(parts[0], c, with_day=False) for c in clips if c["day"] == parts[2]])
        if parts[1] == "type" and len(parts) == 2:
            types = sorted({c["type"] for c in clips})
            return self._folder(ident, "By type", [
                self._folder(f"{ident}/{t}", TYPE_TITLES.get(t, t.capitalize()), None)
                for t in types])
        if parts[1] == "type" and len(parts) == 3:
            title = TYPE_TITLES.get(parts[2], parts[2].capitalize())
            return self._folder(ident, title, [
                self._clip(parts[0], c, with_day=True) for c in clips if c["type"] == parts[2]])
        raise Unresolvable(f"Unknown item {ident}")

    def _folder(self, ident: str, title: str, children) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN, identifier=ident, media_class=MediaClass.DIRECTORY,
            media_content_type="", title=title, can_play=False, can_expand=True,
            children=children, children_media_class=MediaClass.VIDEO,
        )

    def _clip(self, entry_id: str, clip: dict, with_day: bool) -> BrowseMediaSource:
        label = TYPE_LABELS.get(clip["type"], clip["type"].capitalize())
        title = f"{clip['day']} " if with_day else ""
        title += f"{clip['time']} · {label}"
        if clip["duration"]:
            title += f" · {round(clip['duration'])} s"
        thumb = None
        if clip["thumbnail"] is not None:
            url = _media_url(self.hass, clip["thumbnail"])
            if url:
                thumb = async_sign_path(self.hass, url, timedelta(days=1))
        return BrowseMediaSource(
            domain=DOMAIN, identifier=f"{entry_id}/clip/{clip['day']}/{clip['path'].name}",
            media_class=MediaClass.VIDEO, media_content_type="video/mp4", title=title,
            can_play=True, can_expand=False, thumbnail=thumb,
        )
