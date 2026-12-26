import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


_NUMBER_WORDS = {
    # Longer phrases must be replaced before their component words.
    "half an hour": "0.5 hours", "half hour": "0.5 hours",
    "twenty five": "25", "forty five": "45",
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "twelve": "12", "fifteen": "15", "twenty": "20", "thirty": "30",
    "forty": "40", "fifty": "50", "sixty": "60", "half": "0.5",
}


def contains_phrase(text: str, phrases: list[str]) -> bool:
    """Match whole phrases without accidental substring matches."""
    return any(
        re.search(
            rf"(?<!\w){re.escape(phrase)}(?!\w)",
            text,
            re.IGNORECASE,
        )
        for phrase in phrases
    )


def parse_eta_minutes(message: str | None, *, allow_bare: bool = False) -> int | None:
    """Parse compound ETA durations and round halves up.

    A bare number is accepted only for the dedicated follow-up prompt and only
    when the entire response is a number (optionally prefixed with 'in').
    Clock times such as '3pm' and ambiguous message numbers are rejected.
    """
    if not message:
        return None
    text = message.lower().replace("’", "'").strip()
    if re.search(r"\b(seconds?|secs?)\b", text):
        return None

    for phrase, number in sorted(_NUMBER_WORDS.items(), key=lambda item: -len(item[0])):
        text = re.sub(rf"\b{re.escape(phrase)}\b", number, text)

    hour_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(hours?|hrs?)\b", text)
    minute_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(minutes?|mins?)\b", text)
    if hour_match or minute_match:
        try:
            total = Decimal("0")
            if hour_match:
                total += Decimal(hour_match.group(1)) * Decimal(60)
            if minute_match:
                total += Decimal(minute_match.group(1))
            if not total.is_finite() or total <= 0 or total > Decimal(24 * 60):
                return None
            rounded = int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        except (InvalidOperation, ValueError, OverflowError):
            return None
        return rounded if 0 < rounded <= 24 * 60 else None

    if allow_bare:
        bare_match = re.fullmatch(r"(?:in\s+)?(\d{1,3})", text)
        if bare_match:
            value = int(bare_match.group(1))
            return value if 0 < value <= 240 else None
    return None


def process_participant_response(message: str) -> dict:
    """Extract multiple independent facts from a participant response."""
    text = message.lower().replace("’", "'").strip()

    result = {
        "intent": "unknown",
        "eta_minutes": None,
        "available": None,
        "needs_help": False,
        "notify_team": False,
        "room_number": None,
        "original_message": message,
    }

    room_match = re.search(
        r"\broom\s*[-#:]?\s*(\d+[a-z]?)\b",
        text,
        re.IGNORECASE,
    )
    if room_match:
        result["room_number"] = room_match.group(1).upper()

    result["notify_team"] = contains_phrase(
        text,
        [
            "inform my team", "notify my team", "tell my team",
            "let my team know", "inform the team", "notify the team",
            "tell the team",
        ],
    )

    not_attending_phrases = [
        "can't attend", "cannot attend", "can not attend",
        "not coming", "won't come", "will not come",
        "unable to attend", "i am sick", "i'm sick",
        "i am unable to come", "i can't come", "i cannot come",
    ]
    if contains_phrase(text, not_attending_phrases):
        result["intent"] = "not_attending"
        result["available"] = False
        return result

    help_phrases = [
        "cannot find", "can't find", "cannot locate", "can't locate",
        "where is", "guide me", "need help", "help me", "lost",
        "stuck", "problem", "issue", "locked", "locked out", "cannot get in", "can’t get in", "can't get in", "access denied", "door will not open",
    ]
    # Negated reassurance ("no problem", "not an issue") is not a help
    # request. Strip those phrases before matching positive help signals.
    help_detection_text = re.sub(
        r"\b(?:no|not\s+(?:a|an)|not\s+any|without(?:\s+any)?)\s+(?:problems?|issues?)\b",
        " ",
        text,
    )
    result["needs_help"] = contains_phrase(help_detection_text, help_phrases)
    if result["needs_help"]:
        result["intent"] = "help_request"

    past_arrival = contains_phrase(
        text,
        [
            "ago", "already arrived", "already reached",
            "arrived earlier", "reached earlier",
            "i arrived", "i have arrived", "i've arrived",
            "i reached", "i have reached", "i've reached",
        ],
    )

    eta = parse_eta_minutes(text)
    arrival_context = contains_phrase(
        text,
        [
            "arrive", "arriving", "reach", "reaching",
            "on my way", "running late", "be there", "get there",
            "almost there", "coming over", "heading over",
        ],
    )
    if eta is not None and arrival_context and not past_arrival:
        result["eta_minutes"] = eta
        result["available"] = True
        # Keep help intent when both facts are present. needs_help and
        # eta_minutes are independent signals used to create both actions.
        if not result["needs_help"]:
            result["intent"] = "late_arrival"
    elif contains_phrase(text, ["late", "delay", "delayed", "on my way", "almost there", "running late"]) and not past_arrival:
        if not result["needs_help"]:
            result["intent"] = "late_arrival"
        result["available"] = True
    elif not result["needs_help"] and contains_phrase(
        text,
        [
            "reached", "arrived", "i am here", "i'm here",
            "i have reached", "i have arrived",
        ],
    ):
        result["intent"] = "arrived"
        result["available"] = True

    return result
