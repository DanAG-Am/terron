"""Local soil guidance and the guarded SMS action."""

import re
from typing import Protocol


PLAN_SMS = (
    "1) Afloja sin voltear la tierra. "
    "2) Añade composta u hojarasca. "
    "3) Evita pisar; usa camas elevadas si puedes."
)
_E164_PATTERN = re.compile(r"^\+[1-9]\d{7,14}$")


def is_e164_number(number: str) -> bool:
    return bool(_E164_PATTERN.fullmatch(number))


class MessageCreator(Protocol):
    def create(self, *, to: str, from_: str, body: str) -> object: ...


def soil_test_guide() -> str:
    """Return practical, cautious instructions for the screwdriver field test."""
    return (
        "Prueba del destornillador: espera a que la tierra esté húmeda, no "
        "encharcada; no la pruebes justo después de una lluvia fuerte. Empuja "
        "un destornillador plano o una varilla delgada recto hacia abajo. Anota "
        "hasta dónde entra y si requiere mucha fuerza o se dobla. Si se detiene "
        "antes de unos 10 centímetros o exige mucha fuerza, probablemente hay "
        "compactación. Si entra fácilmente más de 20 centímetros, probablemente "
        "la tierra está suelta."
    )


def send_plan_sms(
    to: str,
    summary: str,
    *,
    caller_number: str,
    authorized: bool,
    client: MessageCreator,
    from_number: str,
) -> str:
    """Send only the fixed plan, only to the caller, after explicit confirmation."""
    if not authorized:
        raise PermissionError("Caller consent and number confirmation are required.")
    if not is_e164_number(caller_number):
        raise ValueError("The caller number is unavailable or invalid for SMS.")
    if to != caller_number:
        raise PermissionError("Terrón may send an SMS only to the current caller.")
    if summary != PLAN_SMS or len(summary) > 160:
        raise ValueError("Only Terrón's fixed, safe action plan may be sent.")
    if not is_e164_number(from_number):
        raise ValueError("The configured Twilio sending number is invalid.")

    client.messages.create(to=caller_number, from_=from_number, body=PLAN_SMS)
    return "Plan enviado por SMS."
