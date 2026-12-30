"""FastAPI webhooks and the Twilio Conversation Relay WebSocket."""

import asyncio
from collections import defaultdict, deque
import logging
import re
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import requests
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse, Response
from twilio.request_validator import RequestValidator
from twilio.rest import Client
from twilio.twiml.voice_response import Connect, ConversationRelay, VoiceResponse
from twilio.base.exceptions import TwilioRestException
from twilio.http.http_client import TwilioHttpClient

from app.config import Settings
from app.llm import LLMError, generate_reply
from app.tools import PLAN_SMS, is_e164_number, send_plan_sms, soil_test_guide

logger = logging.getLogger("terron")
_YES_PATTERN = re.compile(
    r"^\s*(?:sí|si|claro|correcto|confirmo|de acuerdo|está bien|ok|okay|yes|yeah|yep)"
    r"(?:\s+(?:por favor|adelante|eso es|ese mismo|así es|please|that's right))?"
    r"\s*[.!]*\s*$",
    re.IGNORECASE,
)
_NO_PATTERN = re.compile(
    r"^\s*(?:no|ahora no|mejor no|no gracias|cancelar)\s*[.!]*\s*$",
    re.IGNORECASE,
)


class VoiceRateLimiter:
    """Small in-process rate limiter keyed by the request source address."""

    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._requests: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        timestamp = time.monotonic() if now is None else now
        bucket = self._requests[key]
        while bucket and timestamp - bucket[0] >= self.window_seconds:
            bucket.popleft()
        if len(bucket) >= self.limit:
            return False
        bucket.append(timestamp)
        if len(self._requests) > 2048:
            expired_keys = [
                address
                for address, entries in self._requests.items()
                if not entries or timestamp - entries[-1] >= self.window_seconds
            ]
            for address in expired_keys:
                self._requests.pop(address, None)
        return True


class CallState:
    def __init__(self, caller_number: str) -> None:
        self.caller_number = caller_number
        self.history: list[dict[str, Any]] = []
        self.last_reply = ""
        self.awaiting_sms_consent = False
        self.awaiting_number_confirmation = False
        self.sms_consented = False
        self.number_confirmed = False
        self.sms_attempted = False
        self.sms_sent = False
        self.language = "es-MX"
        self.reply_task: asyncio.Task[None] | None = None


def _voice_signature_url(settings: Settings, request: Request) -> str:
    base_url = settings.require_public_base_url()
    query = request.url.query
    return f"{base_url}{request.url.path}" + (f"?{query}" if query else "")


def _websocket_signature_url(settings: Settings, websocket: WebSocket) -> str:
    base_url = settings.require_public_base_url()
    websocket_origin = base_url.replace("https://", "wss://", 1)
    query = urlencode(list(websocket.query_params.multi_items()))
    return f"{websocket_origin}{websocket.url.path}" + (f"?{query}" if query else "")


def _is_affirmative(text: str) -> bool:
    return bool(_YES_PATTERN.fullmatch(text))


def _is_negative(text: str) -> bool:
    return bool(_NO_PATTERN.fullmatch(text))


def _tts_language(detected: str | None) -> str:
    if detected and detected.lower().startswith("en"):
        return "en-US"
    return "es-MX"


def _sms_consent_question(language: str) -> str:
    if language == "en-US":
        return "Would you like me to text the plan to the number you're calling from?"
    return "¿Te envío el plan por SMS al número desde el que llamas?"


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()
    app = FastAPI(title="Terrón", docs_url=None, redoc_url=None)
    rate_limiter = VoiceRateLimiter(config.voice_rate_limit_per_minute)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/voice")
    async def voice(request: Request) -> Response:
        if not config.twilio_auth_token:
            return PlainTextResponse("Twilio authentication is not configured.", status_code=503)
        signature = request.headers.get("X-Twilio-Signature", "")
        validator = RequestValidator(config.twilio_auth_token)
        try:
            signature_valid = validator.validate(
                _voice_signature_url(config, request), await request.form(), signature
            )
        except ValueError:
            return PlainTextResponse("Twilio webhook configuration is invalid.", status_code=503)
        if not signature_valid:
            return PlainTextResponse("Invalid Twilio signature.", status_code=403)
        source = request.client.host if request.client else "unknown"
        if not rate_limiter.allow(source):
            return PlainTextResponse("Call rate limit reached.", status_code=429)

        relay_url = config.require_public_base_url().replace("https://", "wss://", 1) + "/ws"
        response = VoiceResponse()
        connect = Connect()
        relay = ConversationRelay(
            url=relay_url,
            language="es-MX",
            transcriptionLanguage="multi",
            ttsLanguage="es-MX",
            interruptible="any",
            welcomeGreeting=(
                "Hola, soy Terrón, un asistente de IA. Tus respuestas se procesan "
                "con IA externa; esta app no guarda la conversación. "
                "¿Qué estás sembrando o qué tienes en tu jardín?"
            ),
            welcomeGreetingInterruptible="any",
        )
        connect.append(relay)
        response.append(connect)
        return Response(content=str(response), media_type="application/xml")

    @app.websocket("/ws")
    async def conversation_relay(websocket: WebSocket) -> None:
        if not config.twilio_auth_token:
            await websocket.close(code=1011, reason="Twilio authentication is not configured.")
            return
        signature = websocket.headers.get("x-twilio-signature", "")
        validator = RequestValidator(config.twilio_auth_token)
        try:
            signature_valid = validator.validate(
                _websocket_signature_url(config, websocket),
                dict(websocket.query_params),
                signature,
            )
        except ValueError:
            await websocket.close(code=1011, reason="Twilio webhook configuration is invalid.")
            return
        if not signature_valid:
            await websocket.close(code=1008, reason="Invalid Twilio signature.")
            return

        await websocket.accept()
        state: CallState | None = None

        async def send_text(
            text: str,
            *,
            last: bool = True,
            language: str | None = None,
        ) -> None:
            message: dict[str, Any] = {
                "type": "text",
                "token": text,
                "last": last,
                "interruptible": True,
            }
            if state is not None:
                message["lang"] = language or state.language
            await websocket.send_json(message)

        async def execute_tool(name: str, args: dict[str, Any]) -> str:
            if name == "soil_test_guide":
                await send_text(
                    "Un momento; te explico la prueba."
                    if state and state.language == "es-MX"
                    else "One moment; I'll explain the test.",
                    last=False,
                )
                return soil_test_guide()
            if state is None:
                return "No hay una llamada activa; no se envió ningún SMS."
            if not (state.sms_consented and state.number_confirmed):
                await send_text(
                    "No enviaré un SMS sin tu permiso y la confirmación del número."
                    if state.language == "es-MX"
                    else "I won't send a text without your permission and number confirmation.",
                    last=False,
                )
                return (
                    "No se envió ningún SMS. Primero solicita permiso explícito y "
                    "confirma el número del llamante."
                )
            if state.sms_attempted:
                if state.sms_sent:
                    return "El SMS ya se envió durante esta llamada; no lo envíes de nuevo."
                return (
                    "Ya hubo un intento de SMS durante esta llamada. No lo repitas para "
                    "evitar mensajes duplicados; la entrega no está confirmada."
                )
            await send_text(
                "Un momento, reviso el envío del SMS."
                if state.language == "es-MX"
                else "One moment; I'm checking the text message.",
                last=False,
            )
            try:
                account_sid, auth_token, from_number = config.require_twilio_messaging()
            except ValueError:
                return (
                    "El envío de SMS no está configurado. No afirmes que se envió; "
                    "resume el plan por voz."
                )
            if (
                not is_e164_number(state.caller_number)
                or not is_e164_number(from_number)
                or str(args.get("summary", "")) != PLAN_SMS
            ):
                return (
                    "No se envió ningún SMS: solo puedes usar el número verificado "
                    "de esta llamada y el plan fijo de Terrón."
                )
            twilio_client = Client(
                account_sid,
                auth_token,
                http_client=TwilioHttpClient(timeout=3),
            )
            state.sms_attempted = True
            try:
                result = await asyncio.to_thread(
                    send_plan_sms,
                    state.caller_number,
                    str(args.get("summary", "")),
                    caller_number=state.caller_number,
                    authorized=True,
                    client=twilio_client,
                    from_number=from_number,
                )
            except (PermissionError, ValueError):
                return (
                    "No se envió ningún SMS: solo puedes usar el número verificado "
                    "de esta llamada y el plan fijo de Terrón."
                )
            except (TwilioRestException, requests.RequestException) as exc:
                code = exc.code if isinstance(exc, TwilioRestException) else "network"
                logger.warning("Twilio SMS request failed (code=%s).", code)
                return (
                    "No se pudo enviar el SMS desde esta cuenta. "
                    "Dilo con claridad y resume el plan por voz."
                )
            state.sms_sent = True
            return result

        async def process_prompt(text: str, detected_language: str | None) -> None:
            nonlocal state
            if state is None:
                await send_text("Lo siento, no pude iniciar la llamada. Intenta de nuevo.")
                return

            state.language = _tts_language(detected_language)
            if text.strip().lower() in {"repite", "repítelo", "repeat"} and state.last_reply:
                await send_text(state.last_reply)
                return

            if state.awaiting_sms_consent:
                state.awaiting_sms_consent = False
                if _is_affirmative(text):
                    if is_e164_number(state.caller_number):
                        state.sms_consented = True
                        state.awaiting_number_confirmation = True
                        if state.language == "en-US":
                            await send_text(
                                "I see you're calling from "
                                f"{state.caller_number}. Is that the number you want "
                                "the text sent to?"
                            )
                        else:
                            await send_text(
                                "Veo que llamas desde el número "
                                f"{state.caller_number}. ¿Confirmas que ese es el "
                                "número al que quieres recibir el SMS?"
                            )
                    else:
                        if state.language == "en-US":
                            await send_text(
                                "I can't verify this call's number, so I won't send a "
                                "text. I can summarize the plan aloud."
                            )
                        else:
                            await send_text(
                                "No puedo verificar el número de esta llamada, así que "
                                "no enviaré un SMS. Puedo resumir el plan por voz."
                            )
                    return
                if _is_negative(text):
                    if state.language == "en-US":
                        await send_text(
                            "Okay, I won't send a text. Let's continue with the diagnosis."
                        )
                    else:
                        await send_text(
                            "De acuerdo, no enviaré un SMS. Sigamos con el diagnóstico."
                        )
                    return
                state.awaiting_sms_consent = True
                await send_text(_sms_consent_question(state.language))
                return

            if state.awaiting_number_confirmation:
                state.awaiting_number_confirmation = False
                if not _is_affirmative(text):
                    state.sms_consented = False
                    state.number_confirmed = False
                    await send_text(
                        "Okay, I won't send a text."
                        if state.language == "en-US"
                        else "De acuerdo, no enviaré ningún SMS."
                    )
                    return
                state.number_confirmed = True

            try:
                api_key, model = config.require_gemini()
            except ValueError:
                await send_text(
                    "El servicio de diagnóstico aún no está configurado. "
                    "Intenta llamar más tarde."
                )
                await websocket.send_json({"type": "end"})
                return

            state.history.append({"role": "user", "parts": [{"text": text}]})
            try:
                reply, updated_history = await generate_reply(
                    history=state.history,
                    api_key=api_key,
                    model=model,
                    tool_executor=execute_tool,
                )
            except asyncio.CancelledError:
                raise
            except (LLMError, httpx.TimeoutException):
                await send_text("Dame un momento, por favor.", language="es-MX")
                try:
                    reply, updated_history = await generate_reply(
                        history=state.history,
                        api_key=api_key,
                        model=model,
                        tool_executor=execute_tool,
                    )
                except asyncio.CancelledError:
                    raise
                except (LLMError, httpx.TimeoutException):
                    logger.warning("Gemini failed twice during a call.")
                    if state.language == "en-US":
                        await send_text(
                            "I can't connect right now. I can text you a general guide "
                            "if you authorize it and confirm the number. Please call "
                            "again when service is available. Thank you for calling Terrón."
                        )
                    else:
                        await send_text(
                            "No logro conectar ahora. Puedo enviarte una guía general "
                            "por SMS si me autorizas y confirmas el número. Para hacerlo, "
                            "vuelve a llamar cuando el servicio esté disponible. Gracias "
                            "por llamar a Terrón."
                        )
                    await websocket.send_json({"type": "end"})
                    return

            state.history = updated_history
            state.last_reply = reply
            if _sms_consent_question(state.language).lower() in reply.lower():
                state.awaiting_sms_consent = True
            await send_text(reply)

        while True:
            try:
                raw_message = await websocket.receive_json()
            except WebSocketDisconnect:
                if state and state.reply_task and not state.reply_task.done():
                    state.reply_task.cancel()
                break
            if not isinstance(raw_message, dict):
                continue

            message_type = raw_message.get("type")
            if message_type == "setup":
                state = CallState(str(raw_message.get("from", "")))
            elif message_type == "interrupt":
                if state and state.reply_task and not state.reply_task.done():
                    state.reply_task.cancel()
                state.reply_task = None
            elif message_type == "prompt" and raw_message.get("last") is True:
                if state and state.reply_task and not state.reply_task.done():
                    state.reply_task.cancel()
                voice_prompt = raw_message.get("voicePrompt")
                if isinstance(voice_prompt, str) and voice_prompt.strip():
                    language = raw_message.get("lang")
                    state.reply_task = asyncio.create_task(
                        process_prompt(
                            voice_prompt.strip(),
                            language if isinstance(language, str) else None,
                        )
                    )
            elif message_type == "error":
                logger.warning("Conversation Relay reported an error.")

    return app


app = create_app()
