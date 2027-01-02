
const defaultApiHost = typeof window === 'undefined'
  ? '127.0.0.1'
  : window.location.hostname

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || `http://${defaultApiHost}:8000`
).replace(/\/+$/, '')

export function apiFetch(
  path: string,
  init: RequestInit = {},
  csrfToken = '',
): Promise<Response> {
  const headers = new Headers(init.headers)
  const method = (init.method || 'GET').toUpperCase()
  if (!['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method) && csrfToken) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  return fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    credentials: 'include',
  }).then((response) => {
    if (
      response.status === 401 &&
      path !== '/api/auth/login' &&
      path !== '/api/auth/session'
    ) {
      window.dispatchEvent(new Event('campusconnect:session-expired'))
    }
    return response
  })
}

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

export async function getCalls(csrfToken = ''): Promise<CallRecord[]> {
  const response = await apiFetch('/api/calls', {}, csrfToken);

  if (!response.ok) {
    throw new Error('Failed to fetch calls');
  }

  return response.json();
}

export async function createOutboundCall(
  to_number: string,
  participant_name: string,
  csrfToken = ''
): Promise<OutboundCallResponse> {
  const response = await apiFetch('/api/calls/outbound', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ to_number, participant_name }),
  }, csrfToken);

  if (!response.ok) {
    throw new Error('Failed to create call');
  }

  return response.json();
}

export async function analyzeParticipantResponse(
  message: string,
  csrfToken = '',
  idempotencyKey = ''
): Promise<ParticipantAnalysis> {
  const response = await apiFetch('/api/participant-response', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
    },
    body: JSON.stringify({ message }),
  }, csrfToken);

  if (!response.ok) {
    throw new Error('Failed to analyze participant response');
  }

  return response.json();
}

export async function getParticipantResponses(csrfToken = ''): Promise<ParticipantAnalysis[]> {
  const response = await apiFetch('/api/participant-responses', {}, csrfToken);

  if (!response.ok) {
    throw new Error('Failed to fetch participant responses');
  }

  return response.json();
}

export async function getActions(csrfToken = ''): Promise<ActionRecord[]> {
  const response = await apiFetch('/api/actions', {}, csrfToken);

  if (!response.ok) {
    throw new Error('Failed to fetch actions');
  }

  return response.json();
}


export interface CallModeSettings { mode: 'mock' | 'live'; mock_calls: boolean; live_calls_allowed: boolean }
export async function getCallModeSettings(csrfToken = ''): Promise<CallModeSettings> {
  const response = await apiFetch('/api/settings/call-mode', {}, csrfToken)
  const result = await response.json()
  if (!response.ok) throw new Error(result.detail || 'Could not load call mode settings')
  return result as CallModeSettings
}
export async function updateCallMode(mode: 'mock' | 'live', csrfToken = '', confirmLiveMode = false): Promise<CallModeSettings> {
  const response = await apiFetch('/api/settings/call-mode', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode, confirm_live_mode: confirmLiveMode }) }, csrfToken)
  const result = await response.json()
  if (!response.ok) throw new Error(result.detail || 'Could not update call mode')
  return result as CallModeSettings
}
