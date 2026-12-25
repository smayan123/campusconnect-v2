
import os
from uuid import uuid4
from typing import Any

# Mock mode is enabled by default.
# Real Twilio calls require explicit configuration.
MOCK_CALLS = os.getenv("MOCK_CALLS", "true").lower() == "true"


def start_outbound_call(
    to_number: str,
    participant_name: str = "Participant",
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
            "call_sid": f"MOCK-CALL-{uuid4().hex}",
            "to": to_number,
            "participant": participant_name,
            "status": "queued",
            "message": "Simulated outbound call created successfully.",
        }

    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_PHONE_NUMBER")
    voice_url = os.getenv("TWILIO_VOICE_URL")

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
