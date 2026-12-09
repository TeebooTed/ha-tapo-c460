"""Local MPEG-TS feed of the camera, used as the camera entity's stream source.

Home Assistant's own streaming (go2rtc/WebRTC, HLS, ``camera.record``) reads
this feed instead of talking to the camera. The feed is opened only while
something is reading it, and several readers share one camera session, so
the camera wakes once per viewing.

pytapo's ``Streamer`` does the camera side: it opens a media session on port
8800 and runs ffmpeg to produce MPEG-TS with the camera's H.264 copied as-is
and its G.711 audio converted to AAC.

The view requires Home Assistant authentication. Home Assistant's stream
reader opens the URL without an auth header, so the camera entity hands it a
URL signed by Home Assistant (see ``LiveFeed.signed_url``).
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import secrets

from aiohttp import web
from pytapo.media_stream.streamer import Streamer

from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import get_url

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

READ_SIZE = 64 * 1024
CLIENT_QUEUE = 512  # chunks; a reader this far behind is dropped
IDLE_GRACE = 10  # seconds the camera session stays open after the last reader
NO_DATA_TIMEOUT = 20
SIGNED_URL_EXPIRY = timedelta(days=1)


class LiveFeed:
    """One shared camera session, fanned out to any number of readers."""

    def __init__(self, hass: HomeAssistant, coordinator) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.token = secrets.token_urlsafe(24)
        self._clients: set[asyncio.Queue[bytes | None]] = set()
        self._task: asyncio.Task | None = None
        self._streamer: Streamer | None = None
        self._stop_handle: asyncio.TimerHandle | None = None

    @property
    def path(self) -> str:
        return f"/api/{DOMAIN}/live/{self.token}"

    def signed_url(self) -> str:
        """URL Home Assistant's stream reader can open without logging in."""
        path = async_sign_path(self.hass, self.path, SIGNED_URL_EXPIRY)
        api = self.hass.config.api
        if api is not None and not api.use_ssl:
            return f"http://127.0.0.1:{api.port}{path}"
        return f"{get_url(self.hass, allow_external=False)}{path}"

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def readers(self) -> int:
        return len(self._clients)

    def add_client(self) -> asyncio.Queue[bytes | None]:
        q: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=CLIENT_QUEUE)
        self._clients.add(q)
        if self._stop_handle:
            self._stop_handle.cancel()
            self._stop_handle = None
        if not self.active:
            self._task = self.hass.async_create_background_task(
                self._run(), f"{DOMAIN} live feed {self.coordinator.host}"
            )
        return q

    def remove_client(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)
        if not self._clients and self.active and self._stop_handle is None:
            self._stop_handle = self.hass.loop.call_later(IDLE_GRACE, self._idle_stop)

    def _idle_stop(self) -> None:
        self._stop_handle = None
        if not self._clients and self._task:
            self._task.cancel()

    async def async_stop(self) -> None:
        if self._stop_handle:
            self._stop_handle.cancel()
            self._stop_handle = None
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._end_clients()

    def _broadcast(self, data: bytes | None) -> None:
        for q in list(self._clients):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                _LOGGER.debug("Dropping a live-feed reader that fell behind")
                self._clients.discard(q)
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)

    def _end_clients(self) -> None:
        clients, self._clients = self._clients, set()
        for q in clients:
            try:
                q.put_nowait(None)
            except asyncio.QueueFull:
                pass

    async def _run(self) -> None:
        quality = self.coordinator.stream_quality
        streamer = Streamer(
            self.coordinator.tapo,
            quality=quality,
            includeAudio=True,
            logFunction=lambda msg: _LOGGER.debug("%s", msg),
            no_data_timeout=NO_DATA_TIMEOUT,
        )
        self._streamer = streamer
        _LOGGER.debug("Opening live feed from %s (%s)", self.coordinator.host, quality)
        try:
            info = await streamer.start()
            stdout = info["ffmpegProcess"].stdout
            while True:
                data = await asyncio.wait_for(stdout.read(READ_SIZE), NO_DATA_TIMEOUT)
                if not data:
                    break
                self._broadcast(data)
        except asyncio.CancelledError:
            pass
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Live feed from %s stopped: %s", self.coordinator.host, err)
        finally:
            try:
                await streamer.stop()
            except Exception:  # noqa: BLE001
                pass
            self._streamer = None
            self._end_clients()
            _LOGGER.debug("Live feed from %s closed", self.coordinator.host)


class LiveFeedView(HomeAssistantView):
    """Serves /api/tapo_c460/live/<token>."""

    url = f"/api/{DOMAIN}/live/{{token}}"
    name = f"api:{DOMAIN}:live"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, token: str) -> web.StreamResponse:
        feeds = self.hass.data.get(DOMAIN, {}).get("feeds", {})
        feed: LiveFeed | None = next((f for f in feeds.values() if f.token == token), None)
        if feed is None:
            raise web.HTTPNotFound

        response = web.StreamResponse(
            headers={"Content-Type": "video/mp2t", "Cache-Control": "no-cache"}
        )
        await response.prepare(request)
        q = feed.add_client()
        try:
            while True:
                data = await q.get()
                if data is None:
                    break
                await response.write(data)
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            feed.remove_client(q)
        return response
