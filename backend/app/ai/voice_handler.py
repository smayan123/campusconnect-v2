
import re
from twilio.twiml.voice_response import VoiceResponse, Gather

from app.ai.agent import process_participant_response


def create_greeting() -> str:
    return (
        "Hello! This is CampusConnect calling. "
        "We are checking your event attendance. "
        "Are you on your way, have you arrived, "
        "or are you unable to attend? "
        "You can also tell us if you need help."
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
    """Extract estimated arrival time from speech."""

    response = VoiceResponse()

    match = re.search(
        r"\b(\d{1,3})\s*(minutes?|mins?|hours?|hrs?)?\b",
        speech_result.lower()
    )

    if match:
        eta = int(match.group(1))
        unit = match.group(2) or "minutes"

        if unit.startswith("hour") or unit.startswith("hr"):
            eta = eta * 60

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

    return {
        "analysis": analysis,
        "twiml": str(response),
    }


def process_voice_response(speech_result: str) -> dict:
    """Process participant speech and generate a voice response."""

    analysis = process_participant_response(speech_result)
    response = VoiceResponse()

    intent = analysis.get("intent", "unknown")

    if intent == "late_arrival":

        eta = analysis.get("eta_minutes")

        if eta is not None:
            response.say(
                f"Thank you. We understand you will arrive in "
                f"{eta} minutes. We will inform the event organizer.",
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

    elif intent == "arrived":

        response.say(
            "Thank you. We have recorded that you have arrived. "
            "Have a great event!",
            language="en-IN",
        )

    elif intent == "not_attending":

        response.say(
            "Thank you for informing us. "
            "We will notify the event organizer so they can "
            "make the necessary arrangements.",
            language="en-IN",
        )

    elif intent == "help_request":

        room = analysis.get("room_number")

        if room:
            response.say(
                f"We understand you need help finding Room {room}. "
                "We will notify the event organizer so someone "
                "can guide you to the correct location.",
                language="en-IN",
            )
        else:
            response.say(
                "We understand that you need help. "
                "We will notify the event organizer so someone "
                "can assist you.",
                language="en-IN",
            )

    else:

        response.say(
            "Thank you for your response. "
            "We have recorded your message. "
            "The event organizer may follow up with you.",
            language="en-IN",
        )

    return {
        "analysis": analysis,
        "twiml": str(response),
    }
