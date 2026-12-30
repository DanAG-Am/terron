"""Tests for Gemini tool-call conversation history."""

import asyncio
import json

import httpx

from app import llm


def test_tool_response_is_kept_in_the_call_history(monkeypatch) -> None:
    requests: list[dict] = []
    responses = [
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "soil_test_guide",
                                    "args": {},
                                }
                            }
                        ],
                    }
                }
            ]
        },
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [{"text": "Haz la prueba con cuidado."}],
                    }
                }
            ]
        },
    ]

    def handle_request(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 2:
            function_responses = [
                part
                for content in body["contents"]
                for part in content.get("parts", [])
                if "functionResponse" in part
            ]
            assert function_responses[0]["functionResponse"]["name"] == "soil_test_guide"
        return httpx.Response(200, json=responses[len(requests) - 1])

    original_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        llm.httpx,
        "AsyncClient",
        lambda **kwargs: original_async_client(
            transport=httpx.MockTransport(handle_request),
            **kwargs,
        ),
    )
    executed_tools: list[str] = []

    async def execute_tool(name: str, args: dict) -> str:
        executed_tools.append(name)
        return "Prueba del destornillador."

    reply, history = asyncio.run(
        llm.generate_reply(
            history=[{"role": "user", "parts": [{"text": "No sé cómo probarlo."}]}],
            api_key="test-key",
            model="test-model",
            tool_executor=execute_tool,
        )
    )

    assert reply == "Haz la prueba con cuidado."
    assert executed_tools == ["soil_test_guide"]
    assert any(
        "functionResponse" in part
        for item in history
        for part in item.get("parts", [])
    )
