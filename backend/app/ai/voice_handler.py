import re
from twilio.twiml.voice_response import VoiceResponse, Gather

from backend.app.ai.agent import process_participant_response


def create_greeting() -> str:
    return (
        "Hello! This is CampusConnect calling. "
        "We are checking your event attendance. "
        "Are you on your way, have you arrived, "
        "or are you unable to attend?"
    )


def build_voice_greeting() -> str:
    response = VoiceResponse()

    gather = Gather(
        input="speech",
        action="/api/voice/respond",
        method="POST",
        speech_timeout="auto",
        timeout=5,
    )

    gather.say(create_greeting(), language="en-IN")
    response.append(gather)

    response.say(
        "Sorry, I could not hear your response. "
        "Please contact the event organizer. Goodbye.",
        language="en-IN",
    )

    return str(response)


def process_eta_response(speech_result: str) -> dict:
    """Interpret a participant's estimated arrival time."""
    response = VoiceResponse()

    match = re.search(r"\b(\d{1,3})\b", speech_result)

    if match:
        eta = int(match.group(1))
        message = (
            f"Thank you. We understand you will arrive in "
            f"{eta} minutes. We will inform the event organizer."
        )
        analysis = {
            "intent": "late_arrival",
            "eta_minutes": eta,
            "available": True,
            "needs_help": False,
            "original_message": speech_result,
        }
    else:
        message = (
            "Sorry, I could not understand your estimated arrival time. "
            "Please contact the event organizer."
        )
        analysis = {
            "intent": "unknown",
            "eta_minutes": None,
            "available": None,
            "needs_help": False,
            "original_message": speech_result,
        }

    response.say(message, language="en-IN")

    return {"analysis": analysis, "twiml": str(response)}


def process_voice_response(speech_result: str) -> dict:
    analysis = process_participant_response(speech_result)
    response = VoiceResponse()

    if analysis["intent"] == "late_arrival":
        if analysis["eta_minutes"] is not None:
            response.say(
                f"Thank you. We understand you will arrive in "
                f"{analysis['eta_minutes']} minutes. "
                "We will inform the event organizer.",
                language="en-IN",
            )
        else:
            gather = Gather(
                input="speech",
                action="/api/voice/eta",
                method="POST",
                speech_timeout="auto",
                timeout=5,
            )
            gather.say(
                "Thank you for letting us know you are delayed. "
                "Could you share your estimated arrival time in minutes?",
                language="en-IN",
            )
            response.append(gather)
            response.say(
                "Sorry, I could not hear your estimated arrival time. "
                "Please contact the event organizer. Goodbye.",
                language="en-IN",
            )

    elif analysis["intent"] == "arrived":
        response.say(
            "Thank you. We have recorded that you have arrived.",
            language="en-IN",
        )

    elif analysis["intent"] == "not_attending":
        response.say(
            "Thank you for informing us. "
            "We will notify the event organizer.",
            language="en-IN",
        )

    else:
        response.say(
            "Thank you for your response. "
            "The event organizer may follow up with you.",
            language="en-IN",
        )

    return {"analysis": analysis, "twiml": str(response)}