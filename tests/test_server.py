"""Tests for voice rate limiting and webhook response security."""

from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.config import Settings
from app.server import VoiceRateLimiter, create_app


def test_rate_limiter_expires_entries_at_window_boundary() -> None:
    limiter = VoiceRateLimiter(limit=2, window_seconds=60)

    assert limiter.allow("source", now=10)
    assert limiter.allow("source", now=20)
    assert not limiter.allow("source", now=30)
    assert limiter.allow("source", now=70)


def test_voice_rejects_missing_signature_configuration() -> None:
    app = create_app(
        Settings(
            public_base_url="",
            twilio_account_sid="",
            twilio_auth_token="",
            twilio_phone_number="",
            gemini_api_key="",
            gemini_model="",
            voice_rate_limit_per_minute=5,
        )
    )
    client = TestClient(app)

    response = client.post("/voice")

    assert response.status_code == 503
    assert "authentication" in response.text.lower()


def test_signed_voice_webhook_returns_conversation_relay_twiml() -> None:
    token = "test-auth-token"
    app = create_app(
        Settings(
            public_base_url="https://terron.example",
            twilio_account_sid="",
            twilio_auth_token=token,
            twilio_phone_number="",
            gemini_api_key="",
            gemini_model="",
            voice_rate_limit_per_minute=5,
        )
    )
    client = TestClient(app)
    form = {"CallSid": "CA123", "From": "+5215551234567", "To": "+5215550000000"}
    signature = RequestValidator(token).compute_signature(
        "https://terron.example/voice", form
    )

    response = client.post(
        "/voice",
        data=form,
        headers={"X-Twilio-Signature": signature},
    )

    assert response.status_code == 200
    assert "wss://terron.example/ws" in response.text
    assert "transcriptionLanguage" in response.text
    assert "interruptible" in response.text


def test_signed_voice_webhook_rate_limits_repeated_source() -> None:
    token = "test-auth-token"
    app = create_app(
        Settings(
            public_base_url="https://terron.example",
            twilio_account_sid="",
            twilio_auth_token=token,
            twilio_phone_number="",
            gemini_api_key="",
            gemini_model="",
            voice_rate_limit_per_minute=1,
        )
    )
    client = TestClient(app)
    form = {"CallSid": "CA123"}
    signature = RequestValidator(token).compute_signature(
        "https://terron.example/voice", form
    )
    headers = {"X-Twilio-Signature": signature}

    first = client.post("/voice", data=form, headers=headers)
    second = client.post("/voice", data=form, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 429
