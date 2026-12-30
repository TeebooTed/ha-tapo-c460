"""Camera entity: live view, still images, and a local feed for HA streaming.

Two live-view modes (Settings > Live view):

* Direct (default): pytapo answers the browser's WebRTC offer itself.
* Home Assistant streaming: the camera has no WebRTC code of its own, so
  Home Assistant's go2rtc (or HLS) plays the local feed instead. This tends
  to cope better with remote access and works in every HA frontend.

In both modes the local feed is also the entity's stream source (unless
turned off), so ``camera.record``, HLS and other stream users work.
"""

from __future__ import annotations

import logging

from pytapo.media_stream.webrtc import WebRTCSession
from webrtc_models import RTCIceCandidateInit

from homeassistant.components.camera import (
    Camera,
    CameraEntityFeature,
    WebRTCAnswer,
    WebRTCError,
    WebRTCSendMessage,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

try:  # Home Assistant 2025.x moved this helper
    from homeassistant.components.web_rtc import async_get_ice_servers
except ImportError:  # pragma: no cover
    from homeassistant.components.camera.webrtc import async_get_ice_servers

from . import TapoC460ConfigEntry
from .const import (
    CONF_LIVE_VIEW,
    CONF_LOCAL_FEED,
    DEFAULT_LIVE_VIEW,
    DEFAULT_LOCAL_FEED,
    LIVE_VIEW_HA,
)
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    mode = coordinator.options.get(CONF_LIVE_VIEW, DEFAULT_LIVE_VIEW)
    cls = TapoC460StreamCamera if mode == LIVE_VIEW_HA else TapoC460Camera
    async_add_entities([cls(coordinator)])


def _ice_servers(hass: HomeAssistant) -> list[dict]:
    """Home Assistant's STUN/TURN servers, in the form aiortc expects."""
    servers = []
    for server in async_get_ice_servers(hass):
        item = {"urls": server.urls}
        if server.username:
            item["username"] = server.username
        if server.credential:
            item["credential"] = server.credential
        servers.append(item)
    return servers


class TapoC460StreamCamera(TapoC460Entity, Camera):
    """Live view through Home Assistant's own streaming (go2rtc/HLS)."""

    _attr_name = None  # use the device name
    _attr_supported_features = CameraEntityFeature.STREAM
    _attr_brand = "TP-Link Tapo"
    _attr_model = "C460"
    live_view_mode = LIVE_VIEW_HA

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        TapoC460Entity.__init__(self, coordinator, "camera")
        Camera.__init__(self)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.coordinator.camera_entity_id = self.entity_id
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.coordinator.signal("image"), self._image_updated
            )
        )

    @callback
    def _image_updated(self) -> None:
        # Refreshes the picture token so dashboards fetch the new still.
        self.async_update_token()
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        # Keep the camera usable even if a background poll failed: the
        # camera may only have been asleep.
        return True

    @property
    def is_streaming(self) -> bool:
        feed = self.coordinator.live_feed
        return bool(feed and feed.active)

    @property
    def extra_state_attributes(self) -> dict:
        feed = self.coordinator.live_feed
        return {
            "live_view": self.live_view_mode,
            "local_feed": self._local_feed_enabled,
            "live_feed_readers": feed.readers if feed else 0,
            "stream_quality": self.coordinator.stream_quality,
            "snapshot_source": (
                "recording" if self.coordinator.last_recording_start is not None else None
            ),
            "snapshot_time": self.coordinator.last_recording_time,
        }

    @property
    def _local_feed_enabled(self) -> bool:
        if self.live_view_mode == LIVE_VIEW_HA:
            return True  # this mode plays the local feed
        return bool(self.coordinator.options.get(CONF_LOCAL_FEED, DEFAULT_LOCAL_FEED))

    async def stream_source(self) -> str | None:
        feed = self.coordinator.live_feed
        if feed is None or not self._local_feed_enabled:
            return None
        return feed.signed_url()

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        return await self.coordinator.async_snapshot()


class TapoC460Camera(TapoC460StreamCamera):
    """Direct live view: native WebRTC over Tapo's own protocol."""

    live_view_mode = "direct"

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        super().__init__(coordinator)
        self._sessions: dict[str, WebRTCSession] = {}

    async def async_will_remove_from_hass(self) -> None:
        sessions, self._sessions = self._sessions, {}
        for session in sessions.values():
            await session.close()
        await super().async_will_remove_from_hass()

    @property
    def is_streaming(self) -> bool:
        return bool(self._sessions) or super().is_streaming

    async def async_handle_async_webrtc_offer(
        self, offer_sdp: str, session_id: str, send_message: WebRTCSendMessage
    ) -> None:
        def on_error(err: Exception) -> None:
            _LOGGER.warning("Live view of %s failed: %s", self.coordinator.host, err)

        def on_close(*_args) -> None:
            self._sessions.pop(session_id, None)

        session = WebRTCSession(
            self.coordinator.tapo,
            quality=self.coordinator.stream_quality,
            ice_servers=_ice_servers(self.hass),
            on_error=on_error,
            on_close=on_close,
        )
        # Register first so ICE candidates that arrive meanwhile are queued.
        self._sessions[session_id] = session
        try:
            answer = await session.answer(offer_sdp)
        except Exception as err:  # noqa: BLE001
            self._sessions.pop(session_id, None)
            _LOGGER.warning("Could not start live view of %s: %s", self.coordinator.host, err)
            send_message(
                WebRTCError(
                    "tapo_c460_stream_failed",
                    f"Could not start the stream (is the camera awake and ffmpeg installed?): {err}",
                )
            )
            return
        send_message(WebRTCAnswer(answer))

    async def async_on_webrtc_candidate(
        self, session_id: str, candidate: RTCIceCandidateInit
    ) -> None:
        if (session := self._sessions.get(session_id)) is None:
            return
        await session.add_candidate(
            {
                "candidate": candidate.candidate,
                "sdpMid": candidate.sdp_mid,
                "sdpMLineIndex": candidate.sdp_m_line_index,
            }
        )

    @callback
    def close_webrtc_session(self, session_id: str) -> None:
        if (session := self._sessions.pop(session_id, None)) is not None:
            self.hass.async_create_task(session.close(), eager_start=False)
