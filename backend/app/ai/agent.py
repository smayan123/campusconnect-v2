
import re


def process_participant_response(message: str) -> dict:
    """
    Understand a participant's response and extract useful event information.
    Uses simple rule-based logic without paid AI APIs.
    """

    text = message.lower().strip()

    result = {
        "intent": "unknown",
        "eta_minutes": None,
        "available": None,
        "needs_help": False,
        "original_message": message
    }

    # Detect late arrival and extract ETA
    if any(word in text for word in ["late", "delay", "delayed"]):
        result["intent"] = "late_arrival"

        match = re.search(r"(\d+)\s*(?:minutes|min|mins)", text)
        if match:
            result["eta_minutes"] = int(match.group(1))

        result["available"] = True

    # Detect inability to attend
    elif any(phrase in text for phrase in [
        "can't attend", "cannot attend", "not coming",
        "won't come", "unable to attend"
    ]):
        result["intent"] = "not_attending"
        result["available"] = False

    # Detect arrival
    elif any(phrase in text for phrase in [
        "reached", "arrived", "i am here", "i'm here"
    ]):
        result["intent"] = "arrived"
        result["available"] = True

    # Detect requests for help
    if any(word in text for word in ["help", "problem", "issue", "stuck"]):
        result["needs_help"] = True

    return result
