
export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '');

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
  notify_team: boolean;
  room_number: string | null;
  original_message: string;
  needs_review: boolean;
  status: string;
}

export interface ActionRecord {
  id: string;
  type: string;
  description: string;
  original_message: string;
  room_number: string | null;
  status: string;
  created_at: string;
}

export async function getCalls(organizerToken = ''): Promise<CallRecord[]> {
  const response = await fetch(`${API_BASE_URL}/api/calls`, {
    headers: organizerToken ? { 'X-Organizer-Token': organizerToken } : undefined,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch calls');
  }

  return response.json();
}

export async function createOutboundCall(
  to_number: string,
  participant_name: string,
  organizerToken = ''
): Promise<OutboundCallResponse> {
  const response = await fetch(`${API_BASE_URL}/api/calls/outbound`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(organizerToken ? { 'X-Organizer-Token': organizerToken } : {}),
    },
    body: JSON.stringify({ to_number, participant_name }),
  });

  if (!response.ok) {
    throw new Error('Failed to create call');
  }

  return response.json();
}

export async function analyzeParticipantResponse(
  message: string,
  organizerToken = '',
  idempotencyKey = ''
): Promise<ParticipantAnalysis> {
  const response = await fetch(`${API_BASE_URL}/api/participant-response`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(organizerToken ? { 'X-Organizer-Token': organizerToken } : {}),
      ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
    },
    body: JSON.stringify({ message }),
  });

  if (!response.ok) {
    throw new Error('Failed to analyze participant response');
  }

  return response.json();
}

export async function getParticipantResponses(organizerToken = ''): Promise<ParticipantAnalysis[]> {
  const response = await fetch(`${API_BASE_URL}/api/participant-responses`, {
    headers: organizerToken ? { 'X-Organizer-Token': organizerToken } : undefined,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch participant responses');
  }

  return response.json();
}

export async function getActions(organizerToken = ''): Promise<ActionRecord[]> {
  const response = await fetch(`${API_BASE_URL}/api/actions`, {
    headers: organizerToken ? { 'X-Organizer-Token': organizerToken } : undefined,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch actions');
  }

  return response.json();
}
