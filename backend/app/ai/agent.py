
import re


def contains_phrase(text: str, phrases: list[str]) -> bool:
    """Match phrases without accidental substring matches."""
    return any(
        re.search(
            rf"(?<!\w){re.escape(phrase)}(?!\w)",
            text,
            re.IGNORECASE,
        )
        for phrase in phrases
    )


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

    # 2. Detect team notification requests FIRST.
    # This must happen before any early return.
    notify_phrases = [
        "inform my team",
        "notify my team",
        "tell my team",
        "let my team know",
        "inform the team",
        "notify the team",
        "tell the team",
    ]

    result["notify_team"] = contains_phrase(text, notify_phrases)

    # 3. Detect inability to attend
    not_attending_phrases = [
        "can't attend",
        "cannot attend",
        "can not attend",
        "not coming",
        "won't come",
        "will not come",
        "unable to attend",
        "i am sick",
        "i'm sick",
        "i am unable to come",
        "i can't come",
        "i cannot come",
    ]

    if contains_phrase(text, not_attending_phrases):
        result["intent"] = "not_attending"
        result["available"] = False
        return result

    # 4. Detect actual requests for help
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

    if contains_phrase(text, help_phrases):
        result["intent"] = "help_request"
        result["needs_help"] = True

    # 5. Detect whether an ETA refers to the past.
    past_arrival_phrases = [
        "ago",
        "already arrived",
        "already reached",
        "arrived earlier",
        "reached earlier",
        "i arrived",
        "i have arrived",
        "i've arrived",
        "i reached",
        "i have reached",
        "i've reached",
    ]

    past_arrival = contains_phrase(text, past_arrival_phrases)

    # 6. Extract integer or decimal ETA
    eta_match = re.search(
        r"\b(\d+(?:\.\d+)?)\s*"
        r"(minutes?|mins?|hours?|hrs?)\b",
        text,
        re.IGNORECASE,
    )

    arrival_phrases = [
        "arrive",
        "arriving",
        "reach",
        "reaching",
        "on my way",
        "running late",
        "minutes late",
        "minute late",
        "mins late",
        "hours late",
        "hour late",
        "be there",
        "get there",
    ]

    has_arrival_context = contains_phrase(text, arrival_phrases)

    # 7. Classify future ETA only when it is not a past arrival.
    if (
        eta_match
        and has_arrival_context
        and not past_arrival
    ):
        amount = float(eta_match.group(1))
        unit = eta_match.group(2).lower()

        if unit.startswith("hour") or unit.startswith("hr"):
            amount *= 60

        result["eta_minutes"] = round(amount)
        result["intent"] = "late_arrival"
        result["available"] = True

    # 8. Detect late arrival using whole words.
    elif contains_phrase(text, ["late", "delay", "delayed"]):
        if not past_arrival:
            result["intent"] = "late_arrival"
            result["available"] = True

    # 9. Detect arrival
    elif result["intent"] == "unknown" and contains_phrase(
        text,
        [
            "reached",
            "arrived",
            "i am here",
            "i'm here",
            "i have reached",
            "i have arrived",
        ],
    ):
        result["intent"] = "arrived"
        result["available"] = True

    return result
