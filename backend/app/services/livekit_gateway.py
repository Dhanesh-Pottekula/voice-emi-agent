import json
import logging
from typing import Any

from livekit import api

from app.config import Settings, get_settings
from app.domain.enums import LanguageCode
from app.domain.exceptions import LiveKitDispatchError

logger = logging.getLogger(__name__)

_SARVAM_SPEAKER_BY_LANG = {
    LanguageCode.EN_IN: ("en-IN", "ritu"),
    LanguageCode.HI_IN: ("hi-IN", "ritu"),
}


class LiveKitGateway:
    """Encapsulates all LiveKit Server API interactions (dispatch, tokens, room cleanup, TTS)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _create_api(self) -> api.LiveKitAPI:
        return api.LiveKitAPI(
            url=self._settings.livekit_url,
            api_key=self._settings.livekit_api_key,
            api_secret=self._settings.livekit_api_secret,
        )

    async def dispatch_agent(self, room_name: str, metadata: dict[str, Any]) -> None:
        """Dispatch the Lumen voice worker to the given LiveKit room."""
        lk = self._create_api()
        try:
            await lk.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(
                    agent_name="lumen-emi-agent",
                    room=room_name,
                    metadata=json.dumps(metadata),
                )
            )
        except Exception as exc:
            logger.exception("LiveKit agent dispatch failed for room %s", room_name)
            raise LiveKitDispatchError(
                message=f"Failed to dispatch voice agent to room '{room_name}'.",
                details={"room_name": room_name, "error": str(exc)},
            ) from exc
        finally:
            await lk.aclose()

    def mint_browser_token(
        self,
        room_name: str,
        identity: str,
        dispatch_metadata: dict[str, Any] | None = None,
    ) -> str:
        """Mint a short-lived JWT for the browser participant, optionally embedding agent dispatch."""
        token = (
            api.AccessToken(
                api_key=self._settings.livekit_api_key,
                api_secret=self._settings.livekit_api_secret,
            )
            .with_identity(identity)
            .with_name(identity)
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
        )
        if dispatch_metadata is not None:
            token = token.with_room_config(
                api.RoomConfiguration(
                    agents=[
                        api.RoomAgentDispatch(
                            agent_name="lumen-emi-agent",
                            metadata=json.dumps(dispatch_metadata),
                        )
                    ]
                )
            )
        return token.to_jwt()

    async def delete_room_safe(self, room_name: str) -> None:
        """Delete a LiveKit room, ignoring NOT_FOUND errors."""
        lk = self._create_api()
        try:
            await lk.room.delete_room(api.DeleteRoomRequest(room=room_name))
        except Exception as exc:
            msg = str(exc).lower()
            if "not_found" in msg or "not found" in msg or "404" in msg:
                logger.debug("Room %s already deleted.", room_name)
            else:
                logger.warning("Failed to delete room %s: %s", room_name, exc)
        finally:
            await lk.aclose()

    @staticmethod
    def apply_tts_language(tts_plugin: Any, language: LanguageCode) -> None:
        """Update TTS plugin language settings in a provider-agnostic way."""
        if tts_plugin is None:
            return
        target_lang, speaker = _SARVAM_SPEAKER_BY_LANG.get(
            language, ("en-IN", "ritu")
        )
        update_fn = getattr(tts_plugin, "update_options", None)
        if callable(update_fn):
            update_fn(target_language_code=target_lang, speaker=speaker)
        elif hasattr(tts_plugin, "target_language_code"):
            tts_plugin.target_language_code = target_lang
