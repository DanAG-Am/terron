"""Focused tests for Terrón's field guide and SMS safety checks."""

import pytest

from app.tools import PLAN_SMS, send_plan_sms, soil_test_guide


class FakeMessages:
    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def create(self, *, to: str, from_: str, body: str) -> None:
        self.sent.append({"to": to, "from": from_, "body": body})


class FakeClient:
    def __init__(self) -> None:
        self.messages = FakeMessages()


def test_soil_test_guide_contains_safe_test_and_interpretation() -> None:
    guide = soil_test_guide()

    assert "húmeda, no encharcada" in guide
    assert "10 centímetros" in guide
    assert "20 centímetros" in guide


def test_send_plan_sms_sends_fixed_plan_to_confirmed_caller() -> None:
    client = FakeClient()

    result = send_plan_sms(
        "+5215551234567",
        PLAN_SMS,
        caller_number="+5215551234567",
        authorized=True,
        client=client,
        from_number="+14155550123",
    )

    assert result == "Plan enviado por SMS."
    assert client.messages.sent == [
        {
            "to": "+5215551234567",
            "from": "+14155550123",
            "body": PLAN_SMS,
        }
    ]
    assert len(PLAN_SMS) < 160


@pytest.mark.parametrize(
    ("to", "authorized"),
    [
        ("+5215559999999", True),
        ("+5215551234567", False),
    ],
)
def test_send_plan_sms_rejects_unconfirmed_or_other_recipient(
    to: str, authorized: bool
) -> None:
    client = FakeClient()

    with pytest.raises(PermissionError):
        send_plan_sms(
            to,
            PLAN_SMS,
            caller_number="+5215551234567",
            authorized=authorized,
            client=client,
            from_number="+14155550123",
        )

    assert client.messages.sent == []


def test_send_plan_sms_rejects_model_written_or_oversized_content() -> None:
    client = FakeClient()

    with pytest.raises(ValueError):
        send_plan_sms(
            "+5215551234567",
            "Use un producto químico.",
            caller_number="+5215551234567",
            authorized=True,
            client=client,
            from_number="+14155550123",
        )

    assert client.messages.sent == []
