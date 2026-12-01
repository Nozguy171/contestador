from __future__ import annotations

import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from google import genai
from google.genai import types

from app.services.voice_runtime import VoiceRuntimeConfig

logger = logging.getLogger(__name__)

# 1011 internal error, 1012 restart, 1013 try again later, 1014 bad gateway.
_TRANSIENT_CLOSE_CODES = {1011, 1012, 1013, 1014}


def is_transient_connect_error(exc: BaseException) -> bool:
    """Errors worth a quick retry when opening the Live session: rate limit, server errors, network."""
    if isinstance(exc, (ConnectionError, TimeoutError, asyncio.TimeoutError, OSError)):
        return True
    status = getattr(exc, "code", None)
    if not isinstance(status, int):
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if isinstance(status, int) and (status == 429 or 500 <= status < 600):
        return True
    close_frame = getattr(exc, "rcvd", None)
    return close_frame is not None and getattr(close_frame, "code", None) in _TRANSIENT_CLOSE_CODES


@dataclass(frozen=True)
class GeminiLiveEvent:
    kind: str
    value: Any = None
    details: dict[str, Any] = field(default_factory=dict)
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class GeminiLiveProvider:
    def __init__(
        self,
        *,
        runtime: VoiceRuntimeConfig,
        system_prompt: str,
        function_declarations: list[dict[str, Any]],
        adaptation_phrases: list[str] | None = None,
    ) -> None:
        self.runtime = runtime
        self.system_prompt = system_prompt
        self.function_declarations = function_declarations
        self.resumption_handle: str | None = None
        self.adaptation_phrases = list(adaptation_phrases or [])

    def _config(self) -> dict[str, Any]:
        config: dict[str, Any] = {
            "response_modalities": ["AUDIO"],
            "system_instruction": self.system_prompt,
            "speech_config": {
                "language_code": self.runtime.gemini_language_code,
                "voice_config": {
                    "prebuilt_voice_config": {"voice_name": self.runtime.gemini_voice_name}
                },
            },
            # Without a language hint the phone ASR drifts into other languages on noisy audio.
            "input_audio_transcription": {
                "language_hints": {"language_codes": [self.runtime.gemini_language_code]},
                **({"adaptation_phrases": self.adaptation_phrases} if self.adaptation_phrases else {}),
            },
            "output_audio_transcription": {},
            "realtime_input_config": {
                "automatic_activity_detection": {
                    "disabled": False,
                    "start_of_speech_sensitivity": self.runtime.voice_start_of_speech_sensitivity,
                    "end_of_speech_sensitivity": self.runtime.voice_end_of_speech_sensitivity,
                    "prefix_padding_ms": self.runtime.voice_prefix_padding_ms,
                    "silence_duration_ms": self.runtime.voice_silence_duration_ms,
                },
                # Background voices (TV, radio) were cutting the bot mid-answer and leaving it stuck;
                # replies are one short sentence, so not being able to talk over it costs little.
                "activity_handling": self.runtime.voice_activity_handling,
            },
            "tools": [{
                "function_declarations": [
                    {**declaration, "behavior": "BLOCKING"}
                    for declaration in self.function_declarations
                ]
            }],
            # Live re-reads the whole conversation (audio included) every turn; cap it so long calls stay cheap.
            # Cart, address and name live server-side, so dropping old turns loses no order data.
            "context_window_compression": {
                "trigger_tokens": self.runtime.voice_context_trigger_tokens,
                "sliding_window": {"target_tokens": self.runtime.voice_context_target_tokens},
            },
            "session_resumption": (
                {"handle": self.resumption_handle}
                if self.resumption_handle
                else {}
            ),
        }
        if self.runtime.gemini_model.startswith("gemini-3.1"):
            # Low gives the live model a little more room to resolve quantities,
            # addresses, and tool order without the latency of medium/high.
            config["thinking_config"] = {"thinking_level": "low"}
        return config

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[Any]:
        client = genai.Client(
            api_key=self.runtime.gemini_api_key,
            http_options={"api_version": self.runtime.gemini_http_api_version},
        )
        try:
            async with AsyncExitStack() as stack:
                session = await self._open_with_retry(stack, client)
                yield session
        finally:
            await client.aio.aclose()

    async def _open_with_retry(self, stack: AsyncExitStack, client: Any) -> Any:
        retries = max(int(self.runtime.gemini_connect_retries), 0)
        for attempt in range(retries + 1):
            try:
                return await stack.enter_async_context(
                    client.aio.live.connect(model=self.runtime.gemini_model, config=self._config())
                )
            except Exception as exc:
                if attempt >= retries or not is_transient_connect_error(exc):
                    raise
                # The caller hears silence meanwhile, so keep the backoff short.
                delay = 0.4 * (2 ** attempt)
                logger.warning(
                    "Gemini Live connect failed (%s), retry %s/%s in %.1fs",
                    type(exc).__name__, attempt + 1, retries, delay,
                )
                await asyncio.sleep(delay)
        raise RuntimeError("unreachable")

    async def send_audio(self, session: Any, pcm_16k: bytes) -> None:
        await session.send_realtime_input(
            audio=types.Blob(data=pcm_16k, mime_type="audio/pcm;rate=16000")
        )

    async def start_greeting(self, session: Any, welcome_message: str, customer_name: str | None = None) -> None:
        instruction = (
            "La llamada acaba de conectarse. Saluda ahora al cliente en voz alta y abre la conversación. "
            f"Usa este mensaje como base: {welcome_message} "
            "Menciona en pocas palabras que te atiende el asistente virtual."
        )
        if customer_name and customer_name != "Cliente telefónico":
            # Returning caller: greet by name (another person may use the phone, so keep it light).
            instruction += f" Ya nos ha llamado y se llama {customer_name}: salúdalo por su nombre, por ejemplo \"¡Hola, {customer_name}!\"."
        await session.send_client_content(
            turns={"role": "user", "parts": [{"text": instruction}]},
            turn_complete=True,
        )

    async def events(self, session: Any) -> AsyncIterator[GeminiLiveEvent]:
        while True:
            async for response in session.receive():
                if response.tool_call:
                    yield GeminiLiveEvent("tool_call", response.tool_call.function_calls)
                cancellation = getattr(response, "tool_call_cancellation", None)
                if cancellation:
                    yield GeminiLiveEvent(
                        "tool_call_cancellation",
                        details={"ids": list(getattr(cancellation, "ids", []) or [])[:20]},
                    )
                go_away = getattr(response, "go_away", None)
                if go_away:
                    yield GeminiLiveEvent(
                        "go_away",
                        details={"time_left": str(getattr(go_away, "time_left", "") or "")[:40]},
                    )
                resumption = getattr(response, "session_resumption_update", None)
                if resumption:
                    new_handle = getattr(resumption, "new_handle", None)
                    resumable = bool(getattr(resumption, "resumable", False) and new_handle)
                    if resumable:
                        self.resumption_handle = str(new_handle)
                    yield GeminiLiveEvent(
                        "session_resumption_update",
                        details={"resumable": resumable, "handle_saved": resumable},
                    )

                usage = getattr(response, "usage_metadata", None)
                if usage:
                    details: dict[str, int] = {}
                    for prefix, rows in (("in", usage.prompt_tokens_details), ("out", usage.response_tokens_details)):
                        for row in rows or []:
                            modality = str(getattr(row.modality, "value", row.modality) or "TEXT").lower()
                            key = f"{prefix}_{'audio' if 'audio' in modality else 'text'}"
                            details[key] = details.get(key, 0) + int(row.token_count or 0)
                    details["in_total"] = int(usage.prompt_token_count or 0)
                    details["out_total"] = int(usage.response_token_count or 0) + int(usage.thoughts_token_count or 0)
                    yield GeminiLiveEvent("usage", details=details)

                server_content = getattr(response, "server_content", None)
                if not server_content:
                    continue
                if getattr(server_content, "interrupted", False):
                    yield GeminiLiveEvent("interrupted")

                input_transcription = getattr(server_content, "input_transcription", None)
                if input_transcription and input_transcription.text:
                    yield GeminiLiveEvent(
                        "input_transcript",
                        input_transcription.text,
                        details={"finality": "final"},
                    )

                interim_transcription = getattr(server_content, "interim_input_transcription", None)
                if interim_transcription and interim_transcription.text:
                    yield GeminiLiveEvent(
                        "input_transcript_interim",
                        interim_transcription.text,
                        details={"finality": "interim"},
                    )

                output_transcription = getattr(server_content, "output_transcription", None)
                if output_transcription and output_transcription.text:
                    yield GeminiLiveEvent(
                        "output_transcript",
                        output_transcription.text,
                        details={"finality": "final"},
                    )

                model_turn = getattr(server_content, "model_turn", None)
                if model_turn:
                    for part in model_turn.parts:
                        inline_data = getattr(part, "inline_data", None)
                        if inline_data and inline_data.data:
                            yield GeminiLiveEvent("audio", inline_data.data)

                if getattr(server_content, "turn_complete", False):
                    yield GeminiLiveEvent("turn_complete")
