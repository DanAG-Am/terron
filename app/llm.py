"""Gemini REST client and Terrón's constrained tool-calling instructions."""

from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

import httpx

from app.tools import PLAN_SMS

SYSTEM_PROMPT = """Eres Terrón, un asistente telefónico de diagnóstico de suelo. Hablas español de México, con frases cortas y claras, porque la persona puede estar en campo, con las manos sucias o con ruido de fondo. Tu trabajo es hacer tres preguntas, dar un diagnóstico probable, y ofrecer enviar un plan por SMS.

Preguntas, una a la vez: (1) ¿Qué estás sembrando o qué tienes en tu jardín? (2) ¿El agua se encharca o tarda en absorberse después de regar o llover? (3) ¿Las raíces están poco profundas, o la varilla o el destornillador entra con dificultad? Si la persona no sabe responder, pídele que haga la prueba del destornillador (usa la herramienta soil_test_guide).

La bienvenida telefónica ya hizo la primera pregunta ("¿Qué estás sembrando o qué tienes en tu jardín?"). Trata el primer mensaje de la persona como su respuesta y no repitas esa pregunta.

Nunca inventes datos de clima, precios ni recomendaciones de productos comerciales. Si la persona describe una emergencia, plaguicidas o riesgo para la salud, dile que consulte a un técnico agrícola local o a un profesional en persona.

Si la persona está de acuerdo, usa send_plan_sms con un resumen de 3 pasos. Antes de enviar, confirma el número. Termina la llamada con un resumen corto.

Reglas: haz solo una pregunta a la vez y espera la respuesta; limita cada respuesta a menos de unos 20 segundos hablados; si la persona pide que repitas, repite la última frase; si pide hablar con una persona, explica que no puedes transferir la llamada en esta versión y ofrece el plan por SMS. Nunca digas que eres agrónomo con licencia ni garantices cosechas. Cambia a inglés si la persona habla inglés. No llames a send_plan_sms hasta que el servidor confirme consentimiento explícito y verificación del número. Para pedir consentimiento en español, usa exactamente esta pregunta: "¿Te envío el plan por SMS al número desde el que llamas?" En inglés, usa exactamente: "Would you like me to text the plan to the number you're calling from?" No inventes un número ni uses uno distinto del número que el servidor te proporciona.

La guía enviada por SMS siempre debe ser exactamente: """ + PLAN_SMS + """
Si se ofrece la guía general por SMS tras un fallo, aplica las mismas reglas de consentimiento y confirmación de número."""

_TOOLS = [
    {
        "name": "soil_test_guide",
        "description": "Devuelve instrucciones para una prueba segura de compactación con destornillador.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "send_plan_sms",
        "description": "Envía el plan fijo de tres pasos al número de esta llamada; el servidor fija el destino y exige permiso.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "summary": {
                    "type": "STRING",
                    "description": "Debe ser exactamente el plan fijo de Terrón.",
                },
            },
            "required": ["summary"],
        },
    },
]

ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[str]]


class LLMError(RuntimeError):
    """The model did not return a usable response."""


async def generate_reply(
    *,
    history: list[dict[str, Any]],
    api_key: str,
    model: str,
    tool_executor: ToolExecutor,
) -> tuple[str, list[dict[str, Any]]]:
    """Generate one response and execute only the two declared application tools."""
    working_history = deepcopy(history)
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    headers = {"x-goog-api-key": api_key}
    request_body: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": working_history,
        "tools": [{"functionDeclarations": _TOOLS}],
        "toolConfig": {
            "functionCallingConfig": {
                "mode": "AUTO",
                "allowedFunctionNames": ["soil_test_guide", "send_plan_sms"],
            }
        },
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 256},
    }

    async with httpx.AsyncClient(timeout=httpx.Timeout(2.5)) as client:
        for _ in range(3):
            try:
                response = await client.post(endpoint, headers=headers, json=request_body)
            except httpx.TimeoutException:
                raise
            except httpx.HTTPError as exc:
                raise LLMError("The model request could not be completed.") from exc

            if response.is_error:
                raise LLMError(f"The model returned HTTP {response.status_code}.")
            try:
                payload = response.json()
                candidate = payload["candidates"][0]["content"]
                parts = candidate["parts"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMError("The model returned an invalid response.") from exc

            function_calls = [
                part["functionCall"]
                for part in parts
                if isinstance(part, dict) and "functionCall" in part
            ]
            if not function_calls:
                text = "".join(
                    part.get("text", "")
                    for part in parts
                    if isinstance(part, dict)
                ).strip()
                if not text:
                    raise LLMError("The model returned no response text.")
                working_history.append(candidate)
                return text, working_history

            working_history.append(candidate)
            results = []
            for call in function_calls:
                name = call.get("name")
                args = call.get("args", {})
                if name not in ("soil_test_guide", "send_plan_sms") or not isinstance(
                    args, dict
                ):
                    raise LLMError("The model requested an unsupported tool.")
                result = await tool_executor(name, args)
                results.append(
                    {
                        "functionResponse": {
                            "name": name,
                            "response": {"result": result},
                        }
                    }
                )
            working_history.append({"role": "user", "parts": results})
            request_body["contents"] = working_history

    raise LLMError("The model exceeded its tool-call limit.")
