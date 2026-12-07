"""Live view (native WebRTC over Tapo's own protocol) and still images."""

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
try:  # Home Assistant 2025.x moved this helper
    from homeassistant.components.web_rtc import async_get_ice_servers
except ImportError:  # pragma: no cover
    from homeassistant.components.camera.webrtc import async_get_ice_servers
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TapoC460ConfigEntry
from .const import CONF_STREAM_QUALITY, DEFAULT_STREAM_QUALITY
from .coordinator import TapoC460Coordinator
from .entity import TapoC460Entity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoC460ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([TapoC460Camera(entry.runtime_data)])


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


class TapoC460Camera(TapoC460Entity, Camera):
    """The camera. Live view wakes the camera; stills are cached."""

    _attr_name = None  # use the device name
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator: TapoC460Coordinator) -> None:
        TapoC460Entity.__init__(self, coordinator, "camera")
        Camera.__init__(self)
        self._sessions: dict[str, WebRTCSession] = {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.coordinator.camera_entity_id = self.entity_id
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.coordinator.signal("image"), self._image_updated
            )
        )

    async def async_will_remove_from_hass(self) -> None:
        sessions, self._sessions = self._sessions, {}
        for session in sessions.values():
            await session.close()
        await super().async_will_remove_from_hass()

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
    def extra_state_attributes(self) -> dict:
        return {"live_view": "native WebRTC (Tapo port 8800)"}

    # ---- still images --------------------------------------------------

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        return await self.coordinator.async_snapshot()

    # ---- live view -----------------------------------------------------

    async def async_handle_async_webrtc_offer(
        self, offer_sdp: str, session_id: str, send_message: WebRTCSendMessage
    ) -> None:
        quality = self.coordinator.options.get(CONF_STREAM_QUALITY, DEFAULT_STREAM_QUALITY)

        def on_error(err: Exception) -> None:
            _LOGGER.warning("Live view of %s failed: %s", self.coordinator.host, err)

        def on_close(*_args) -> None:
            self._sessions.pop(session_id, None)

        session = WebRTCSession(
            self.coordinator.tapo,
            quality=quality,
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
