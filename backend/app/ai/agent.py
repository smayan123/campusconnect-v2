
import re


def process_participant_response(message: str) -> dict:
    """
    Analyze participant messages and extract event information.
    Rule-based processing; no paid AI API required.
    """

    text = message.lower().strip()

    result = {
        "intent": "unknown",
        "eta_minutes": None,
        "available": None,
        "needs_help": False,
        "notify_team": False,
        "room_number": None,
        "original_message": message,
    }

    # 1. Extract room number
    room_match = re.search(
        r"\broom\s*[-#:]?\s*(\d+[a-z]?)\b",
        text,
        re.IGNORECASE,
    )

    if room_match:
        result["room_number"] = room_match.group(1).upper()

    # 2. Detect requests for help
    help_phrases = [
        "cannot find",
        "can't find",
        "cannot locate",
        "can't locate",
        "where is",
        "guide me",
        "need help",
        "help me",
        "lost",
        "stuck",
        "problem",
        "issue",
    ]

    if any(phrase in text for phrase in help_phrases):
        result["intent"] = "help_request"
        result["needs_help"] = True

    # 3. Detect inability to attend
    if any(phrase in text for phrase in [
        "can't attend",
        "cannot attend",
        "not coming",
        "won't come",
        "unable to attend",
        "i am sick",
        "i'm sick",
    ]):
        result["intent"] = "not_attending"
        result["available"] = False
        return result

    # 4. Detect late arrival or future arrival with ETA
    eta_match = re.search(
        r"\b(\d{1,3})\s*(minutes?|mins?|hours?|hrs?)\b",
        text,
    )

    arrival_phrases = [
        "arrive",
        "arriving",
        "reach",
        "reaching",
        "on my way",
        "running late",
        "be there",
        "get there",
    ]

    has_arrival_context = any(
        phrase in text for phrase in arrival_phrases
    )

    if eta_match and has_arrival_context:
        amount = int(eta_match.group(1))
        unit = eta_match.group(2)

        if unit.startswith("hour") or unit.startswith("hr"):
            result["eta_minutes"] = amount * 60
        else:
            result["eta_minutes"] = amount

        result["intent"] = "late_arrival"
        result["available"] = True

    elif any(word in text for word in [
        "late",
        "delay",
        "delayed",
    ]):
        result["intent"] = "late_arrival"
        result["available"] = True

    # 5. Detect arrival
    elif result["intent"] == "unknown" and any(
        phrase in text for phrase in [
            "reached",
            "arrived",
            "i am here",
            "i'm here",
            "i have reached",
            "i have arrived",
        ]
    ):
        result["intent"] = "arrived"
        result["available"] = True

    # 6. Detect requests to notify the team
    if any(phrase in text for phrase in [
        "inform my team",
        "notify my team",
        "tell my team",
        "let my team know",
        "inform the team",
    ]):
        result["notify_team"] = True

    return result
