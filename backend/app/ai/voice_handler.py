from twilio.twiml.voice_response import VoiceResponse, Gather

from app.ai.agent import parse_eta_minutes, process_participant_response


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
        language="en-IN",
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
    """Extract an ETA from the participant's dedicated follow-up response."""
    response = VoiceResponse()
    eta = parse_eta_minutes(speech_result, allow_bare=True)
    if eta is not None:
        analysis = {
            "intent": "late_arrival",
            "eta_minutes": eta,
            "available": True,
            "needs_help": False,
            "original_message": speech_result,
        }
        message = (
            f"Thank you. We have recorded your estimated arrival time as "
            f"{eta} minutes. We will update the event organizer. Goodbye."
        )
    else:
        analysis = {
            "intent": "unknown",
            "eta_minutes": None,
            "available": None,
            "needs_help": False,
            "original_message": speech_result,
        }
        message = (
            "Sorry, I could not understand your estimated arrival time. "
            "Please contact the event organizer. Goodbye."
        )

    response.say(message, language="en-IN")
    return {"analysis": analysis, "twiml": str(response)}


def process_voice_response(speech_result: str) -> dict:
    """Classify the caller's response and ask a follow-up when an ETA is missing."""
    analysis = process_participant_response(speech_result)
    response = VoiceResponse()
    intent = analysis.get("intent", "unknown")
    eta = analysis.get("eta_minutes")

    if intent == "late_arrival":
        if eta is not None:
            response.say(
                f"Thank you. We understand you will arrive in {eta} minutes. "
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
                language="en-IN",
            )
            gather.say(
                "Thank you for letting us know you are delayed. "
                "Could you share your estimated arrival time, for example "
                "15 minutes or 1 hour 30 minutes?",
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
            "Thank you for informing us. We will notify the event organizer "
            "so they can make the necessary arrangements.",
            language="en-IN",
        )
    elif intent == "help_request":
        room = analysis.get("room_number")
        if room:
            help_message = (
                f"We understand you need help finding Room {room}. "
            )
        else:
            help_message = "We understand that you need help. "
        eta_message = (
            f"We also recorded that you expect to arrive in {eta} minutes. "
            if eta is not None else ""
        )
        response.say(
            help_message + eta_message
            + "We will notify the event organizer so someone can assist you.",
            language="en-IN",
        )
    else:
        response.say(
            "Thank you for your response. We have recorded your message. "
            "The event organizer may follow up with you. Goodbye.",
            language="en-IN",
        )

    return {"analysis": analysis, "twiml": str(response)}
