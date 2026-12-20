
from backend.app.ai.agent import process_participant_response


# Three sample CampusConnect participant conversations
sample_conversations = [
    {
        "participant": "Participant 12B",
        "message": "I'm running 20 minutes late. Please inform the organizer."
    },
    {
        "participant": "Participant 08A",
        "message": "Sorry, I cannot attend the event today."
    },
    {
        "participant": "Participant 04A",
        "message": "I have reached the venue."
    }
]


def run_sample_conversations():
    print("\n===== CAMPUSCONNECT AI CONVERSATIONS =====\n")

    for conversation in sample_conversations:
        print("Participant:", conversation["participant"])
        print("Message:", conversation["message"])

        result = process_participant_response(
            conversation["message"]
        )

        print("AI Analysis:")
        print("Intent:", result["intent"])
        print("ETA:", result["eta_minutes"])
        print("Available:", result["available"])
        print("Needs Help:", result["needs_help"])

        print("-" * 45)


if __name__ == "__main__":
    run_sample_conversations()
