
import os
import uuid
from typing import Any


def get_twilio_from_number() -> str | None:
    """Read the documented name, with the old variable retained as an alias."""
    return os.getenv("TWILIO_FROM_NUMBER") or os.getenv("TWILIO_PHONE_NUMBER")


def get_twilio_voice_url() -> str | None:
    """Use an explicit webhook URL or derive it from the documented public base."""
    configured_url = os.getenv("TWILIO_VOICE_URL")
    if configured_url:
        return configured_url
    public_base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    return f"{public_base_url}/api/voice/incoming" if public_base_url else None

# Mock mode is enabled by default; runtime admin changes are process-local.
# Every backend restart returns to the environment default (true in production).
MOCK_CALLS = os.getenv("MOCK_CALLS", "true").strip().lower() in {"1", "true", "yes", "on"}


def start_outbound_call(
    to_number: str,
    participant_name: str = "Participant",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """
    Start a simulated call by default.
    Real calls are only enabled when MOCK_CALLS=false
    and valid Twilio configuration is provided.
    """

    if MOCK_CALLS:
        return {
            "success": True,
            "mode": "mock",
            "call_sid": (
                f"MOCK-CALL-{uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key).hex.upper()}"
                if idempotency_key
                else f"MOCK-CALL-{uuid.uuid4().hex.upper()}"
            ),
            "to": to_number,
            "participant": participant_name,
            "status": "queued",
            "message": "Simulated outbound call created successfully.",
        }

    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = get_twilio_from_number()
    voice_url = get_twilio_voice_url()

    if not all([account_sid, auth_token, from_number, voice_url]):
        return {
            "success": False,
            "mode": "twilio",
            "error": "Missing Twilio configuration.",
        }

    try:
        from twilio.rest import Client

        client = Client(account_sid, auth_token)

        call = client.calls.create(
            to=to_number,
            from_=from_number,
            url=voice_url,
        )

        return {
            "success": True,
            "mode": "twilio",
            "call_sid": call.sid,
            "to": to_number,
            "participant": participant_name,
            "status": call.status,
        }

    except Exception as error:
        return {
            "success": False,
            "mode": "twilio",
            "error": str(error),
        }
