
const API_BASE_URL = 'http://127.0.0.1:8001';

export interface CallRecord {
  id: string;
  name: string;
  team: string;
  status: string;
}

export interface OutboundCallResponse {
  success: boolean;
  mode: string;
  call_sid: string;
  to: string;
  participant: string;
  status: string;
  message: string;
}

export interface ParticipantAnalysis {
  intent: string;
  eta_minutes: number | null;
  available: boolean | null;
  needs_help: boolean;
  original_message: string;
}

export async function getCalls(): Promise<CallRecord[]> {
  const response = await fetch(`${API_BASE_URL}/api/calls`);

  if (!response.ok) {
    throw new Error('Failed to fetch calls');
  }

  return response.json();
}

export async function createOutboundCall(
  to_number: string,
  participant_name: string
): Promise<OutboundCallResponse> {
  const response = await fetch(`${API_BASE_URL}/api/calls/outbound`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      to_number,
      participant_name,
    }),
  });

  if (!response.ok) {
    throw new Error('Failed to create call');
  }

  return response.json();
}

export async function analyzeParticipantResponse(
  message: string
): Promise<ParticipantAnalysis> {
  const response = await fetch(`${API_BASE_URL}/api/participant-response`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ message }),
  });

  if (!response.ok) {
    throw new Error('Failed to analyze participant response');
  }

  return response.json();
}
