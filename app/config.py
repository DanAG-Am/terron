"""Environment-backed application settings."""

from dataclasses import dataclass
import os
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    public_base_url: str
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_phone_number: str
    gemini_api_key: str
    gemini_model: str
    voice_rate_limit_per_minute: int

    @classmethod
    def from_env(cls) -> "Settings":
        raw_url = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
        if raw_url:
            parsed_url = urlsplit(raw_url)
            if parsed_url.scheme != "https" or not parsed_url.netloc:
                raise ValueError("PUBLIC_BASE_URL must be an absolute https URL.")
            if parsed_url.path not in ("", "/") or parsed_url.query or parsed_url.fragment:
                raise ValueError("PUBLIC_BASE_URL must contain only the public origin.")

        raw_rate_limit = os.getenv("VOICE_RATE_LIMIT_PER_MINUTE", "").strip() or "5"
        try:
            rate_limit = int(raw_rate_limit)
        except ValueError as exc:
            raise ValueError("VOICE_RATE_LIMIT_PER_MINUTE must be an integer.") from exc
        if rate_limit < 1:
            raise ValueError("VOICE_RATE_LIMIT_PER_MINUTE must be positive.")
        gemini_model = os.getenv("GEMINI_MODEL", "").strip()
        if gemini_model and not re.fullmatch(r"[A-Za-z0-9._-]+", gemini_model):
            raise ValueError("GEMINI_MODEL must be a model identifier, not a URL.")

        return cls(
            public_base_url=raw_url,
            twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID", "").strip(),
            twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
            twilio_phone_number=os.getenv("TWILIO_PHONE_NUMBER", "").strip(),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=gemini_model,
            voice_rate_limit_per_minute=rate_limit,
        )

    def require_public_base_url(self) -> str:
        if not self.public_base_url:
            raise ValueError("PUBLIC_BASE_URL is required for Twilio signature validation.")
        return self.public_base_url

    def require_gemini(self) -> tuple[str, str]:
        if not self.gemini_api_key or not self.gemini_model:
            raise ValueError("GEMINI_API_KEY and GEMINI_MODEL must be configured.")
        return self.gemini_api_key, self.gemini_model

    def require_twilio_messaging(self) -> tuple[str, str, str]:
        if not all(
            (self.twilio_account_sid, self.twilio_auth_token, self.twilio_phone_number)
        ):
            raise ValueError(
                "TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_PHONE_NUMBER "
                "must be configured to send SMS."
            )
        return (
            self.twilio_account_sid,
            self.twilio_auth_token,
            self.twilio_phone_number,
        )
