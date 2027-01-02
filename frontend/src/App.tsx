
import { useEffect, useRef, useState } from 'react'
import './App.css'
import EventOperations from './EventOperations'
import EventFoundation from './EventFoundation'
import TeamCheckIn from './TeamCheckIn'
import JudgeCheckIn from './JudgeCheckIn'
import Hospitality from './Hospitality'
import OverviewMilestones from './OverviewMilestones'
import Notifications from './Notifications'
import WorkflowGuide from './WorkflowGuide'
import Datasets from './Datasets'
import {
  apiFetch,
  getCalls,
  createOutboundCall,
  analyzeParticipantResponse,
  getParticipantResponses,
  getActions,
  type CallRecord,
  type OutboundCallResponse,
  type ParticipantAnalysis,
  type ActionRecord,
  getCallModeSettings,
  updateCallMode,
  type CallModeSettings,
} from './services/api'

type Page =
  | 'Overview'
  | 'Event Intelligence'
  | 'Incidents'
  | 'Live calls'
  | 'Approvals'
  | 'Room changes'
  | 'Notifications'
  | 'AI Tester'
  | 'Action Queue'
  | 'Workflow'
  | 'Call Configuration'
  | 'Datasets'
  | 'Hospitality'

type DetailedCall = CallRecord & {
  phoneNumber?: string
  createdAt?: string
}

type ActionExecution = {
  mode?: string
  status?: string
  success?: boolean
  message?: string
  started_at?: string
  completed_at?: string
  real_world_action_performed?: boolean
  call_sid?: string
  to_number_masked?: string
}

type DashboardAction = ActionRecord & {
  team?: string
  team_name?: string
  execution?: ActionExecution | null
}

type Incident = {
  id: string
  type: string
  team: string
  priority: 'High' | 'Medium' | 'Low'
  status:
    | 'Detected'
    | 'Decided'
    | 'Calling'
    | 'Awaiting approval'
    | 'Resolved'
    | 'Unknown'
  action: string
  timeline: string[]
}

type RoomChange = {
  team: string
  current: string
  requested: string
  status:
    | 'Pending approval'
    | 'Approved'
    | 'Notification sent'
    | 'Completed'
}

type CallStatus = 'Calling' | 'Connected' | 'Waiting' | 'Queued'

const navigation: Page[] = [
  'Overview',
  'Event Intelligence',
  'Incidents',
  'Live calls',
  'Approvals',
  'Room changes',
  'Notifications',
  'AI Tester',
  'Action Queue',
  'Workflow',
  'Call Configuration',
  'Datasets',
  'Hospitality',
]

const roomStages: RoomChange['status'][] = [
  'Pending approval',
  'Approved',
  'Notification sent',
  'Completed',
]

const callStatuses: CallStatus[] = [
  'Calling',
  'Connected',
  'Waiting',
  'Queued',
]

function App() {
  const [authStatus, setAuthStatus] = useState<'checking' | 'anonymous' | 'authenticated'>('checking')
  const [csrfToken, setCsrfToken] = useState('')
  const [callModeSettings, setCallModeSettings] = useState<CallModeSettings | null>(null)
  const [callModeLoading, setCallModeLoading] = useState(false)
  const [callModeError, setCallModeError] = useState('')
  const [callModeNotice, setCallModeNotice] = useState('')
  const [adminPassword, setAdminPassword] = useState('')
  const [loginError, setLoginError] = useState('')
  const [loginLoading, setLoginLoading] = useState(false)
  const participantIdempotencyKeys = useRef(new Map<string, string>())
  const [activePage, setActivePage] = useState<Page>('Event Intelligence')

  const [calls, setCalls] = useState<DetailedCall[]>([])
  const [callsLoading, setCallsLoading] = useState(false)
  const [callsError, setCallsError] = useState('')
  const [callFilter, setCallFilter] = useState('All')

  const [actions, setActions] = useState<DashboardAction[]>([])
  const [actionsLoading, setActionsLoading] = useState(false)
  const [actionsError, setActionsError] = useState('')
  const [actionUpdatingId, setActionUpdatingId] = useState<string | null>(null)
  const [actionUpdateError, setActionUpdateError] = useState('')
  const [actionExecutingId, setActionExecutingId] = useState<string | null>(null)
  const [actionExecutionError, setActionExecutionError] = useState('')
  const [actionPhoneNumbers, setActionPhoneNumbers] = useState<Record<string, string>>({})
  const [actionParticipantNames, setActionParticipantNames] = useState<Record<string, string>>({})

  const [incidents, setIncidents] = useState<Incident[]>([])
  const [incidentsLoading, setIncidentsLoading] = useState(false)
  const [incidentsError, setIncidentsError] = useState('')

  const [incidentFilter, setIncidentFilter] = useState('All')
  const [selectedIncident, setSelectedIncident] = useState<string | null>(null)

  const [phoneNumber, setPhoneNumber] = useState('')
  const [participantName, setParticipantName] = useState('')
  const [teamName, setTeamName] = useState('Team 12')
  const [calling, setCalling] = useState(false)
  const [callResult, setCallResult] =
    useState<OutboundCallResponse | null>(null)
  const [callError, setCallError] = useState('')

  const [aiMessage, setAiMessage] = useState('')
  const [aiResult, setAiResult] =
    useState<ParticipantAnalysis | null>(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState('')
  const [participantResponses, setParticipantResponses] =
    useState<ParticipantAnalysis[]>([])
  const [responsesLoading, setResponsesLoading] = useState(false)
  const [responsesError, setResponsesError] = useState('')

  const [roomChanges, setRoomChanges] = useState<(RoomChange & { id: string })[]>([])
  const [roomChangesLoading, setRoomChangesLoading] = useState(false)
  const [roomChangesError, setRoomChangesError] = useState('')
  const roomChangeInFlightRef = useRef<Set<string>>(new Set())
  const [roomChangeUpdatingIds, setRoomChangeUpdatingIds] = useState<Set<string>>(
    () => new Set(),
  )

  async function loadCalls() {
    setCallsLoading(true)
    setCallsError('')

    try {
      const data = await getCalls(csrfToken)
      setCalls(data)
    } catch (error) {
      setCallsError(
        error instanceof Error ? error.message : 'Could not load calls'
      )
    } finally {
      setCallsLoading(false)
    }
  }

  async function loadActions() {
    setActionsLoading(true)
    setActionsError('')

    try {
      const data = await getActions(csrfToken)
      setActions(data)
    } catch (error) {
      setActionsError(
        error instanceof Error ? error.message : 'Could not load actions'
      )
    } finally {
      setActionsLoading(false)
    }
  }

  async function loadIncidents() {
    setIncidentsLoading(true)
    setIncidentsError('')

    try {
      const [legacyResponse, eventResponse] = await Promise.all([
        apiFetch('/api/incidents'),
        apiFetch('/api/event/incidents'),
      ])
      const [legacyData, eventData] = await Promise.all([
        legacyResponse.json(),
        eventResponse.json(),
      ])

      if (!legacyResponse.ok) {
        throw new Error(legacyData.detail || 'Could not load legacy incidents')
      }
      if (!eventResponse.ok) {
        throw new Error(eventData.detail || 'Could not load event incidents')
      }

      const eventIncidents: Incident[] = eventData.map((item: {
        id: string
        kind: string
        team_name: string
        priority: number
        status: string
        description: string
        timeline?: Array<{ event: string; at?: string; status?: string }>
      }) => ({
        id: item.id,
        type: item.kind.replaceAll('_', ' '),
        team: item.team_name,
        priority: item.priority <= 2 ? 'High' : item.priority === 3 ? 'Medium' : 'Low',
        status: item.status === 'arrived' || item.status === 'resolved'
          ? 'Resolved'
          : item.status === 'open'
            ? 'Detected'
            : item.status === 'contact_pending'
              ? 'Calling'
                : item.status === 'followup_completed'
                  ? 'Awaiting participant'
                  : item.status === 'needs_help' || item.status === 'needs_clarification'
                    ? 'Organizer action required'
                    : item.status === 'eta_received'
                      ? 'Decided'
                      : 'Unknown',
        action: item.description,
        timeline: (item.timeline || []).map((entry) =>
          `${entry.event.replaceAll('_', ' ')}${entry.status ? ` · ${entry.status}` : ''}${entry.at ? ` · ${new Date(entry.at).toLocaleString()}` : ''}`
        ),
      }))

      setIncidents([...eventIncidents, ...legacyData])
    } catch (error) {
      setIncidentsError(
        error instanceof Error ? error.message : 'Could not load incidents'
      )
    } finally {
      setIncidentsLoading(false)
    }
  }

  async function loadRoomChanges() {
    setRoomChangesLoading(true)
    setRoomChangesError('')

    try {
      const [response, eventResponse] = await Promise.all([
        apiFetch('/api/room-changes'),
        apiFetch('/api/event/room-changes'),
      ])
      const data = await response.json()
      const eventData = eventResponse ? await eventResponse.json() : []

      if (!response.ok) {
        throw new Error(data.detail || 'Could not load room changes')
      }
      if (eventResponse && !eventResponse.ok) {
        throw new Error(eventData.detail || 'Could not load event room changes')
      }

      const eventRows = eventData.flatMap((change: {
        id: string
        old_room: string
        new_room: string
        dispatches: Array<{ id: string; team_name: string; status: string }>
      }) => change.dispatches.map((dispatch) => ({
        id: `event:${change.id}:${dispatch.id}`,
        team: dispatch.team_name,
        current: change.old_room,
        requested: change.new_room,
        status: dispatch.status === 'acknowledged' ? 'Completed' : 'Notification sent',
      })))
      setRoomChanges([...eventRows, ...data])
    } catch (error) {
      setRoomChangesError(
        error instanceof Error ? error.message : 'Could not load room changes'
      )
    } finally {
      setRoomChangesLoading(false)
    }
  }

  async function advanceRoomChange(id: string, status: RoomChange['status']) {
    // A ref closes the same-render double-click window. A Set in state tracks
    // each card independently so overlapping saves cannot unlock one another.
    if (roomChangeInFlightRef.current.has(id)) return
    roomChangeInFlightRef.current.add(id)
    setRoomChangeUpdatingIds((previous) => new Set(previous).add(id))
    setRoomChangesError('')

    try {
      const response = await apiFetch(
        `/api/room-changes/${encodeURIComponent(id)}/status`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status }),
        },
        csrfToken,
      )
      const result = await response.json()

      if (!response.ok) {
        throw new Error(result.detail || 'Could not update room change')
      }

      await loadRoomChanges()
    } catch (error) {
      setRoomChangesError(
        error instanceof Error ? error.message : 'Could not update room change'
      )
    } finally {
      roomChangeInFlightRef.current.delete(id)
      setRoomChangeUpdatingIds((previous) => {
        const next = new Set(previous)
        next.delete(id)
        return next
      })
    }
  }

  function saveEventDaySnapshot() {
    const snapshot = {
      product: 'CampusConnect',
      saved_at: new Date().toISOString(),
      timezone: 'Asia/Kolkata',
      incidents,
      calls,
      room_changes: roomChanges,
      actions,
    }
    const blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `campusconnect-event-day-${new Date().toISOString().slice(0, 10)}.json`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }

  async function handleCallModeChange(mode: 'mock' | 'live') {
    if (mode === 'live' && !window.confirm('Switch to LIVE mode? This will not place a call. Individual real calls still require separate organizer confirmation.')) return
    setCallModeLoading(true); setCallModeError(''); setCallModeNotice('')
    try {
      const settings = await updateCallMode(mode, csrfToken, mode === 'live')
      setCallModeSettings(settings)
      setCallModeNotice(mode === 'mock' ? 'Mock mode is active. No real phone calls will be placed.' : 'Live mode selected. Each real call still requires explicit confirmation.')
    } catch (error) {
      setCallModeError(error instanceof Error ? error.message : 'Could not update call mode')
    } finally { setCallModeLoading(false) }
  }

  async function handleActionStatusUpdate(
    actionId: string,
    status: 'Approved' | 'Rejected'
  ) {
    setActionUpdatingId(actionId)
    setActionUpdateError('')

    try {
      const response = await apiFetch(
        `/api/actions/${encodeURIComponent(actionId)}/status`,
        {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ status }),
        },
        csrfToken,
      )

      const result = await response.json()

      if (!response.ok) {
        throw new Error(
          result.detail || `Could not ${status.toLowerCase()} action`
        )
      }

      await loadActions()
    } catch (error) {
      setActionUpdateError(
        error instanceof Error
          ? error.message
          : 'Could not update action status'
      )
    } finally {
      setActionUpdatingId(null)
    }
  }

  async function handleExecuteAction(action: DashboardAction) {
    const isHelpIncident = action.type === 'help_incident'
    const isCallAction = ['help_incident', 'participant_call', 'team_lead_followup'].includes(action.type)
    const toNumber = (actionPhoneNumbers[action.id] || '').trim()
    const participant = (actionParticipantNames[action.id] || '').trim()

    if (isCallAction && callModeSettings?.mode === 'live' && !window.confirm(
      'Place a REAL phone call through Twilio to the selected recipient? Make sure the recipient has agreed to receive this call.'
    )) return

    if (isHelpIncident && !toNumber) {
      setActionExecutionError(`Enter a phone number for ${action.id} before starting the mock call.`)
      return
    }

    if (isHelpIncident && !/^\+[1-9]\d{7,14}$/.test(toNumber)) {
      setActionExecutionError('Enter the phone number in international format, for example +919876543210.')
      return
    }

    setActionExecutingId(action.id)
    setActionExecutionError('')

    try {
      const requestBody = isHelpIncident
        ? {
            to_number: toNumber,
            participant_name: participant || 'CampusConnect Participant',
            confirm_real_call: isCallAction && callModeSettings?.mode === 'live',
          }
        : { confirm_real_call: isCallAction && callModeSettings?.mode === 'live' }

      const response = await apiFetch(
        `/api/actions/${encodeURIComponent(action.id)}/execute`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',

          },
          body: JSON.stringify(requestBody),
        },
        csrfToken,
      )

      const result = await response.json()

      if (!response.ok) {
        throw new Error(result.detail || 'Could not execute action')
      }

      await loadActions()
    } catch (error) {
      setActionExecutionError(
        error instanceof Error ? error.message : 'Could not execute action'
      )
    } finally {
      setActionExecutingId(null)
    }
  }

  useEffect(() => {
    let active = true
    void apiFetch('/api/auth/session')
      .then(async (response) => {
        if (!response.ok) throw new Error('No active session')
        return response.json() as Promise<{ csrf_token: string }>
      })
      .then((session) => {
        if (!active) return
        setCsrfToken(session.csrf_token)
        setAuthStatus('authenticated')
      })
      .catch(() => {
        if (active) setAuthStatus('anonymous')
      })
    return () => { active = false }
  }, [])

  useEffect(() => {
    const onExpired = () => {
      setCsrfToken('')
      setAdminPassword('')
      setAuthStatus('anonymous')
      setLoginError('Your session expired. Log in again to continue.')
    }
    window.addEventListener('campusconnect:session-expired', onExpired)
    return () => window.removeEventListener('campusconnect:session-expired', onExpired)
  }, [])

  useEffect(() => {
    if (authStatus !== 'authenticated') return
    void loadCalls()
    void loadRoomChanges()
    void loadActions()
    void getCallModeSettings(csrfToken).then(setCallModeSettings).catch((error) => setCallModeError(error instanceof Error ? error.message : 'Could not load call mode'))
  }, [authStatus, csrfToken])

  useEffect(() => {
    if (authStatus !== 'authenticated') return
    if (activePage === 'Incidents') {
      loadIncidents()
    }

    if (activePage === 'Live calls') {
      loadCalls()
    }

    if (activePage === 'Room changes') {
      loadRoomChanges()
    }

    if (activePage === 'AI Tester') {
      loadParticipantResponses()
    }

    if (activePage === 'Approvals' || activePage === 'Action Queue') {
      loadActions()
    }
  }, [activePage, authStatus, csrfToken])

  useEffect(() => {
    if (authStatus !== 'authenticated') return
    const interval = window.setInterval(() => {
      void loadActions()
      void loadCalls()
      void loadIncidents()
      void loadRoomChanges()
    }, 8000)
    return () => window.clearInterval(interval)
  }, [authStatus, csrfToken])

  async function handleLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setLoginLoading(true)
    setLoginError('')
    try {
      const response = await apiFetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: adminPassword }),
      })
      const result = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(result.detail || 'Login failed. Check your password and try again.')
      }
      setCsrfToken(result.csrf_token)
      setAdminPassword('')
      setAuthStatus('authenticated')
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : 'Could not log in.')
    } finally {
      setLoginLoading(false)
    }
  }

  async function handleLogout() {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' }, csrfToken)
    } finally {
      setCsrfToken('')
      setAdminPassword('')
      setAuthStatus('anonymous')
      setActivePage('Event Intelligence')
    }
  }

  async function handleCreateCall(
    event: React.FormEvent<HTMLFormElement>
  ) {
    event.preventDefault()
    setCalling(true)
    setCallError('')
    setCallResult(null)

    try {
      const result = await createOutboundCall(
        phoneNumber,
        participantName,
        csrfToken
      )
      setCallResult(result)

      if (result.success) {
        // The backend is the source of truth for call history.
        await loadCalls()
        setPhoneNumber('')
        setParticipantName('')
      }
    } catch (error) {
      setCallError(
        error instanceof Error
          ? error.message
          : 'Could not create call'
      )
    } finally {
      setCalling(false)
    }
  }

  async function loadParticipantResponses() {
    setResponsesLoading(true)
    setResponsesError('')

    try {
      const data = await getParticipantResponses(csrfToken)
      setParticipantResponses(data)
    } catch (error) {
      setResponsesError(
        error instanceof Error
          ? error.message
          : 'Could not load participant responses'
      )
    } finally {
      setResponsesLoading(false)
    }
  }

  async function handleAnalyzeMessage(
    event: React.FormEvent<HTMLFormElement>
  ) {
    event.preventDefault()
    setAiLoading(true)
    setAiError('')
    setAiResult(null)

    try {
      const messageKey = aiMessage.trim().toLowerCase()
      let idempotencyKey = participantIdempotencyKeys.current.get(messageKey)
      if (!idempotencyKey) {
        idempotencyKey = crypto.randomUUID()
        participantIdempotencyKeys.current.set(messageKey, idempotencyKey)
      }
      const result = await analyzeParticipantResponse(
        aiMessage,
        csrfToken,
        idempotencyKey
      )
      setAiResult(result)
      await loadParticipantResponses()
      await loadActions()
    } catch (error) {
      setAiError(
        error instanceof Error
          ? error.message
          : 'Could not analyze message'
      )
    } finally {
      setAiLoading(false)
    }
  }

  function getCallCount(status: CallStatus) {
    return calls.filter(
      (call) => String(call.status).toLowerCase() === status.toLowerCase()
    ).length
  }

  const filteredCalls = calls.filter(
    (call) =>
      callFilter === 'All' ||
      String(call.status).toLowerCase() === callFilter.toLowerCase()
  )

  const cardClass =
    'rounded-lg border border-slate-800 bg-slate-900 p-5'

  const buttonClass =
    'rounded-md bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 hover:bg-cyan-400'

  if (window.location.pathname.startsWith('/team-check-in/')) {
    return <TeamCheckIn csrfToken="" />
  }

  if (window.location.pathname.startsWith('/judge-check-in/')) {
    return <JudgeCheckIn />
  }

  if (authStatus === 'checking') {
    return (
      <main className="grid min-h-screen place-items-center bg-slate-950 text-slate-100">
        <p role="status" className="text-sm text-slate-300">Checking administrator session…</p>
      </main>
    )
  }

  if (authStatus === 'anonymous') {
    return (
      <main className="grid min-h-screen place-items-center bg-slate-950 px-5 text-slate-100">
        <section className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-8 shadow-xl">
          <h1 className="text-2xl font-semibold">CampusConnect</h1>
          <p className="mt-2 text-sm text-slate-400">Sign in with the administrator password to open the organizer console.</p>
          <form className="mt-6 space-y-4" onSubmit={handleLogin}>
            <label className="block text-sm text-slate-300">
              Administrator password
              <input
                type="password"
                autoComplete="current-password"
                required
                value={adminPassword}
                onChange={(event) => setAdminPassword(event.target.value)}
                className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
              />
            </label>
            {loginError && <p role="alert" className="text-sm text-red-300">{loginError}</p>}
            <button
              type="submit"
              disabled={loginLoading || !adminPassword}
              className="w-full rounded-lg bg-cyan-500 px-4 py-3 font-medium text-slate-950 hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {loginLoading ? 'Signing in…' : 'Log in'}
            </button>
          </form>
        </section>
      </main>
    )
  }

  return (
    <div className="ops-console min-h-screen bg-slate-950 text-slate-100 md:flex">
      <aside className="flex w-full flex-col border-r border-slate-800 bg-slate-900 p-5 md:min-h-screen md:w-64">
        <div className="mb-8">
          <h1 className="text-xl font-semibold text-slate-100">
            CampusConnect
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Organizer console
          </p>
        </div>

        <nav className="flex flex-wrap gap-2 md:flex-col">
          {navigation.map((page) => (
            <button
              key={page}
              onClick={() => setActivePage(page)}
              className={`rounded-md px-3 py-2.5 text-left text-sm font-medium transition-colors ${
                activePage === page
                  ? 'bg-slate-800 text-cyan-300'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-white'
              }`}
            >
              {page}
            </button>
          ))}
        </nav>

        <div className="mt-auto hidden pt-10 text-xs text-slate-500 md:block">
          CampusConnect · v2
        </div>
      </aside>

      <main className="min-w-0 flex-1 p-5 md:p-8">
        <header className="console-header mb-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-sm text-slate-400">Organizer console /</p>
            <h2 className="mt-1 text-2xl font-semibold">{activePage}</h2>
          </div>

          <div className="flex items-center gap-3">
            <span className="rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300">
              Demo workspace
            </span>
            <button type="button" onClick={() => void handleLogout()} className="rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:border-cyan-500 hover:text-white">
              Log out
            </button>
          </div>
        </header>

        {/* OVERVIEW / OPS BOARD */}
        {activePage === 'Overview' && (
          <div className="space-y-8">
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {[
                [
                  'Active incidents',
                  String(
                    incidents.filter((i) => i.status !== 'Resolved').length
                  ),
                ],
                [
                  'High-priority incidents',
                  String(
                    incidents.filter(
                      (i) =>
                        i.priority === 'High' && i.status !== 'Resolved'
                    ).length
                  ),
                ],
                [
                  'Pending approvals',
                  String(
                    actions.filter((action) => action.status.toLowerCase() === 'pending').length
                  ),
                ],
                ['Live calls', String(calls.length)],
              ].map(([label, value]) => (
                <div className={cardClass} key={label}>
                  <p className="text-sm text-slate-400">{label}</p>
                  <p className="mt-2 text-3xl font-semibold text-slate-100">
                    {value}
                  </p>
                </div>
              ))}
            </section>

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900 p-4">
              <div><h3 className="font-semibold">Save the Event Day</h3><p className="mt-1 text-xs text-slate-400">Export the current incident, call, room-change and action history as a portable JSON snapshot.</p></div>
              <button type="button" className={buttonClass} onClick={saveEventDaySnapshot}>Download event-day snapshot</button>
            </div>

            <OverviewMilestones csrfToken={csrfToken} />

            <section className={cardClass}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold">
                    Incidents needing attention
                  </h3>
                  <p className="mt-1 text-sm text-slate-400">
                    Problems that may need organizer action.
                  </p>
                </div>

                <button
                  className={buttonClass}
                  onClick={() => setActivePage('Incidents')}
                >
                  View all incidents
                </button>
              </div>

              <div className="mt-5 space-y-3">
                {incidents
                  .filter((incident) => incident.status !== 'Resolved')
                  .map((incident) => (
                    <div
                      key={incident.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 p-4"
                    >
                      <div>
                        <p className="font-semibold text-cyan-300">
                          {incident.id} · {incident.team}
                        </p>
                        <p className="mt-1 text-sm text-slate-300">
                          {incident.type}
                        </p>
                        <p className="mt-1 text-sm text-slate-500">
                          {incident.action}
                        </p>
                      </div>

                      <div className="text-right">
                        <p
                          className={`text-sm font-semibold ${
                            incident.priority === 'High'
                              ? 'text-red-400'
                              : incident.priority === 'Medium'
                              ? 'text-amber-400'
                              : 'text-emerald-400'
                          }`}
                        >
                          {incident.priority} priority
                        </p>
                        <p className="mt-1 text-xs text-slate-400">
                          {incident.status}
                        </p>
                      </div>
                    </div>
                  ))}
              </div>
            </section>

            <section className={cardClass}>
              <h3 className="text-lg font-semibold">
                Operations overview
              </h3>
              <p className="mt-3 text-sm leading-6 text-slate-400">
                Monitor participant calls, review organizer approvals,
                track room changes, and analyze participant responses.
              </p>

              <div className="mt-5 flex flex-wrap gap-3">
                <button
                  className={buttonClass}
                  onClick={() => setActivePage('Event Intelligence')}
                >
                  Open Event Intelligence
                </button>
                <button
                  className={buttonClass}
                  onClick={() => setActivePage('Live calls')}
                >
                  View live calls
                </button>

                <button
                  className={buttonClass}
                  onClick={() => setActivePage('Approvals')}
                >
                  Review approvals
                </button>

                <button
                  className={buttonClass}
                  onClick={() => setActivePage('Action Queue')}
                >
                  View action queue
                </button>
              </div>
            </section>
          </div>
        )}

        {activePage === 'Workflow' && <WorkflowGuide onNavigate={(page) => setActivePage(page as Page)} />}
        {activePage === 'Call Configuration' && (
          <section className={cardClass}>
            <div className="flex flex-wrap items-start justify-between gap-4"><div><h3 className="text-lg font-semibold">Outbound call mode</h3><p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">Switch between simulated calls and Twilio. Mock mode is the safe default and returns to the backend environment setting after a restart.</p></div><span className={`rounded-full px-3 py-1 text-xs font-semibold ${callModeSettings?.mode === 'mock' ? 'bg-emerald-500/10 text-emerald-300' : 'bg-amber-500/10 text-amber-300'}`}>{callModeSettings ? (callModeSettings.mode === 'mock' ? 'MOCK MODE' : 'LIVE MODE') : 'Loading mode…'}</span></div>
            {callModeError && <p role="alert" className="mt-4 rounded-lg bg-red-500/10 p-3 text-sm text-red-300">{callModeError}</p>}{callModeNotice && <p role="status" className="mt-4 rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-300">{callModeNotice}</p>}
            <div className="mt-6 grid gap-4 md:grid-cols-2">
              <button type="button" disabled={callModeLoading || !callModeSettings || callModeSettings.mode === 'mock'} onClick={() => void handleCallModeChange('mock')} className={`rounded-xl border p-5 text-left ${callModeSettings?.mode === 'mock' ? 'border-emerald-500/50 bg-emerald-500/10' : 'border-slate-700 bg-slate-950 hover:border-cyan-500'}`}><p className="font-semibold text-emerald-300">Mock calls · ON</p><p className="mt-2 text-sm leading-6 text-slate-400">Simulates calls, creates mock records and never contacts a phone number.</p><p className="mt-4 text-xs text-slate-500">Recommended for development, demos and testing.</p></button>
              <button type="button" disabled={callModeLoading || !callModeSettings?.live_calls_allowed || callModeSettings.mode === 'live'} onClick={() => void handleCallModeChange('live')} className={`rounded-xl border p-5 text-left ${callModeSettings?.mode === 'live' ? 'border-amber-500/50 bg-amber-500/10' : 'border-slate-700 bg-slate-950 hover:border-amber-500 disabled:cursor-not-allowed disabled:opacity-50'}`}><p className="font-semibold text-amber-300">Live Twilio calls · OFF</p><p className="mt-2 text-sm leading-6 text-slate-400">Uses the configured Twilio number to place real calls. Requires server-side ALLOW_REAL_CALLS=true and Twilio credentials.</p><p className="mt-4 text-xs text-slate-500">{callModeSettings?.live_calls_allowed ? 'Available with explicit confirmation.' : 'Locked by backend safety configuration.'}</p></button>
            </div><p className="mt-5 text-xs leading-5 text-slate-500">Changing this setting does not place a call. Live calling remains locked until the backend operator deliberately enables it. Each real action still requires separate confirmation.</p>
          </section>
        )}
        {activePage === 'Notifications' && <Notifications csrfToken={csrfToken} />}
        {activePage === 'Datasets' && <><Datasets csrfToken={csrfToken} /><EventFoundation csrfToken={csrfToken} /></>}
        {activePage === 'Event Intelligence' && <><TeamCheckIn csrfToken={csrfToken} /><EventOperations csrfToken={csrfToken} /></>}
        {activePage === 'Hospitality' && <Hospitality csrfToken={csrfToken} />}

        {/* INCIDENTS */}
        {activePage === 'Incidents' && (
          <section className={cardClass}>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold">
                  Incident monitoring
                </h3>
                <p className="mt-2 text-sm text-slate-400">
                  Monitor and track event problems in real time.
                </p>
              </div>

              <select
                value={incidentFilter}
                onChange={(event) =>
                  setIncidentFilter(event.target.value)
                }
                className="rounded-lg border border-slate-700 bg-slate-950 p-2 text-white"
              >
                <option value="All">All incidents</option>
                <option value="High">High priority</option>
                <option value="Medium">Medium priority</option>
                <option value="Low">Low priority</option>
              </select>
            </div>

            {incidentsLoading && (
              <p className="mt-4 text-sm text-slate-400">Loading incidents...</p>
            )}
            {incidentsError && (
              <p className="mt-4 rounded-lg bg-red-500/10 p-3 text-red-300">{incidentsError}</p>
            )}
            {!incidentsLoading && !incidentsError && incidents.length === 0 && (
              <p className="mt-4 rounded-lg border border-slate-800 p-4 text-sm text-slate-400">
                No incidents have been recorded yet. Participant help and review requests will appear here.
              </p>
            )}

            <div className="mt-5 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-slate-400">
                  <tr className="border-b border-slate-700">
                    <th className="p-3">Incident ID</th>
                    <th className="p-3">Type</th>
                    <th className="p-3">Team</th>
                    <th className="p-3">Priority</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Assigned action</th>
                  </tr>
                </thead>

                <tbody>
                  {incidents
                    .filter(
                      (incident) =>
                        incidentFilter === 'All' ||
                        incident.priority === incidentFilter
                    )
                    .map((incident) => (
                      <tr
                        key={incident.id}
                        onClick={() =>
                          setSelectedIncident(
                            selectedIncident === incident.id
                              ? null
                              : incident.id
                          )
                        }
                        className="cursor-pointer border-b border-slate-800 hover:bg-slate-800/60"
                      >
                        <td className="p-3 font-medium text-cyan-300">
                          {incident.id}
                        </td>
                        <td className="p-3">{incident.type}</td>
                        <td className="p-3">{incident.team}</td>
                        <td
                          className={`p-3 font-semibold ${
                            incident.priority === 'High'
                              ? 'text-red-400'
                              : incident.priority === 'Medium'
                              ? 'text-amber-400'
                              : 'text-emerald-400'
                          }`}
                        >
                          {incident.priority}
                        </td>
                        <td className="p-3 text-cyan-300">
                          {incident.status}
                        </td>
                        <td className="p-3 text-slate-400">
                          {incident.action}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>

            {selectedIncident && (
              <div className="mt-6 rounded-lg border border-slate-700 p-5">
                {incidents
                  .filter(
                    (incident) => incident.id === selectedIncident
                  )
                  .map((incident) => (
                    <div key={incident.id}>
                      <h4 className="text-lg font-semibold text-cyan-300">
                        {incident.id} · {incident.team}
                      </h4>
                      <p className="mt-2 text-sm text-slate-400">
                        Current action: {incident.action}
                      </p>
                      <h5 className="mt-5 font-semibold">
                        Incident timeline
                      </h5>

                      <div className="mt-3 space-y-3">
                        {incident.timeline.map((event, index) => (
                          <div
                            key={index}
                            className="flex gap-3 text-sm"
                          >
                            <span className="text-cyan-400">●</span>
                            <span className="text-slate-300">
                              {event}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </section>
        )}

        {/* LIVE CALLS */}
        {activePage === 'Live calls' && (
          <div className="space-y-6">
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {callStatuses.map((status) => (
                <button
                  key={status}
                  onClick={() =>
                    setCallFilter(
                      callFilter === status ? 'All' : status
                    )
                  }
                  className={`rounded-xl border p-5 text-left transition ${
                    callFilter === status
                      ? 'border-cyan-400 bg-cyan-500/10'
                      : 'border-slate-800 bg-slate-900 hover:border-cyan-500/50'
                  }`}
                >
                  <p className="text-sm text-slate-400">
                    {status} calls
                  </p>
                  <p className="mt-3 text-3xl font-bold text-cyan-300">
                    {getCallCount(status)}
                  </p>
                  <p className="mt-2 text-xs text-slate-500">
                    Click to filter
                  </p>
                </button>
              ))}
            </section>

            <section className={cardClass}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold">
                    Live call records
                  </h3>
                  <p className="mt-1 text-sm text-slate-400">
                    Review participant call history and status.
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  <select
                    value={callFilter}
                    onChange={(event) =>
                      setCallFilter(event.target.value)
                    }
                    className="rounded-lg border border-slate-700 bg-slate-950 p-2 text-white"
                  >
                    <option value="All">All calls</option>
                    <option value="Calling">Calling</option>
                    <option value="Connected">Connected</option>
                    <option value="Waiting">Waiting</option>
                    <option value="Queued">Queued</option>
                  </select>

                  <button
                    className={buttonClass}
                    onClick={loadCalls}
                    disabled={callsLoading}
                  >
                    {callsLoading ? 'Loading...' : 'Refresh calls'}
                  </button>
                </div>
              </div>

              {callsLoading && (
                <p className="mt-5 text-slate-400">
                  Loading call records...
                </p>
              )}

              {callsError && (
                <p className="mt-5 rounded-lg bg-red-500/10 p-3 text-red-300">
                  {callsError}
                </p>
              )}

              {!callsLoading && !callsError && (
                <div className="mt-5 overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="text-slate-400">
                      <tr className="border-b border-slate-800">
                        <th className="p-3">Call ID</th>
                        <th className="p-3">Participant</th>
                        <th className="p-3">Phone Number</th>
                        <th className="p-3">Team</th>
                        <th className="p-3">Status</th>
                        <th className="p-3">Created At</th>
                      </tr>
                    </thead>

                    <tbody>
                      {filteredCalls.map((call) => (
                        <tr
                          key={call.id}
                          className="border-b border-slate-800 hover:bg-slate-800/50"
                        >
                          <td className="p-3">{call.id}</td>
                          <td className="p-3">{call.name}</td>
                          <td className="p-3">
                            {call.phoneNumber || '—'}
                          </td>
                          <td className="p-3">{call.team}</td>
                          <td className="p-3">
                            <span className="rounded-full bg-cyan-500/10 px-3 py-1 text-cyan-300">
                              {call.status}
                            </span>
                          </td>
                          <td className="p-3 text-slate-400">
                            {call.createdAt || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  {filteredCalls.length === 0 && (
                    <p className="p-4 text-slate-400">
                      No calls found for this status.
                    </p>
                  )}
                </div>
              )}

              <p className="mt-4 text-xs text-slate-500">
                Showing {filteredCalls.length} of {calls.length} call records.
              </p>
            </section>

            <section className={cardClass}>
              <h3 className="text-lg font-semibold">
                Create outbound call
              </h3>
              <p className="mt-1 text-sm text-slate-400">
                Test the outbound-call API using demo mode.
              </p>

              <form
                onSubmit={handleCreateCall}
                className="mt-5 grid gap-4 sm:grid-cols-2"
              >
                <label className="text-sm text-slate-300">
                  Participant name
                  <input
                    required
                    value={participantName}
                    onChange={(event) =>
                      setParticipantName(event.target.value)
                    }
                    placeholder="Participant 12B"
                    className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
                  />
                </label>

                <label className="text-sm text-slate-300">
                  Phone number
                  <input
                    required
                    type="tel"
                    value={phoneNumber}
                    onChange={(event) =>
                      setPhoneNumber(event.target.value)
                    }
                    placeholder="+919876543210"
                    className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
                  />
                </label>

                <label className="text-sm text-slate-300 sm:col-span-2">
                  Assign team
                  <select
                    value={teamName}
                    onChange={(event) =>
                      setTeamName(event.target.value)
                    }
                    className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
                  >
                    <option value="Team 12">Team 12</option>
                    <option value="Team 08">Team 08</option>
                    <option value="Team 04">Team 04</option>
                    <option value="Team 01">Team 01</option>
                    <option value="Not assigned">Not assigned</option>
                  </select>
                </label>

                <div className="sm:col-span-2">
                  <button
                    type="submit"
                    disabled={calling}
                    className={buttonClass}
                  >
                    {calling
                      ? 'Creating call...'
                      : 'Create outbound call'}
                  </button>
                </div>
              </form>

              {callError && (
                <p className="mt-4 rounded-lg bg-red-500/10 p-3 text-red-300">
                  {callError}
                </p>
              )}

              {callResult && (
                <div className="mt-5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4">
                  <p className="font-semibold text-emerald-300">
                    {callResult.message}
                  </p>
                  <p className="mt-2 text-sm text-slate-300">
                    Mode: {callResult.mode} · Status: {callResult.status}
                  </p>
                  <p className="mt-1 text-sm text-slate-400">
                    Call ID: {callResult.call_sid}
                  </p>
                </div>
              )}

              <p className="mt-4 text-xs text-amber-300">
                Demo mode: this creates a simulated call record. It
                does not place a real phone call through Twilio.
              </p>
            </section>
          </div>
        )}

        {/* APPROVALS */}
        {activePage === 'Approvals' && (
          <section className={cardClass}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-semibold">Organizer approvals</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Decisions are saved to the backend Action Queue and remain after refresh.
                </p>
              </div>
              <button type="button" className={buttonClass} onClick={loadActions} disabled={actionsLoading}>
                {actionsLoading ? 'Refreshing…' : 'Refresh approvals'}
              </button>
            </div>

            {actionsError && <p role="alert" className="mt-4 rounded-lg bg-red-500/10 p-3 text-sm text-red-300">{actionsError}</p>}
            {actionUpdateError && <p role="alert" className="mt-4 rounded-lg bg-red-500/10 p-3 text-sm text-red-300">{actionUpdateError}</p>}
            {!actionsLoading && actions.length === 0 && (
              <p className="mt-4 rounded-lg border border-slate-800 p-4 text-sm text-slate-400">
                No approval requests yet. Use Event Intelligence to create a team-lead follow-up.
              </p>
            )}

            <div className="mt-5 space-y-3">
              {actions.map((item) => (
                <article key={item.id} className="rounded-lg border border-slate-800 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="font-semibold text-cyan-300">{item.id}</p>
                      <p className="mt-1 text-sm capitalize text-slate-300">{item.type.replaceAll('_', ' ')}</p>
                    </div>
                    <span className="rounded-full bg-slate-800 px-3 py-1 text-xs text-cyan-300">{item.status}</span>
                  </div>
                  <p className="mt-3 text-sm text-slate-200">{item.description}</p>
                  <p className="mt-2 text-xs text-slate-500">
                    {item.team_name || item.team || 'Event operations'} · {item.created_at ? new Date(item.created_at).toLocaleString() : 'Time unavailable'}
                  </p>
                  {item.status.toLowerCase() === 'pending' && (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <button type="button" className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium hover:bg-emerald-500 disabled:opacity-50" disabled={actionUpdatingId === item.id} onClick={() => void handleActionStatusUpdate(item.id, 'Approved')}>
                        {actionUpdatingId === item.id ? 'Saving…' : 'Approve'}
                      </button>
                      <button type="button" className="rounded-lg bg-red-600 px-3 py-2 text-sm font-medium hover:bg-red-500 disabled:opacity-50" disabled={actionUpdatingId === item.id} onClick={() => void handleActionStatusUpdate(item.id, 'Rejected')}>
                        {actionUpdatingId === item.id ? 'Saving…' : 'Reject'}
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          </section>
        )}

        {/* ROOM CHANGES */}
        {activePage === 'Room changes' && (
          <section className={cardClass}>
            <h3 className="text-lg font-semibold">
              Room change tracking
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              Move each room-change request through its workflow.
            </p>

            {roomChangesLoading && (
              <p className="mt-4 text-sm text-slate-400">Loading room changes...</p>
            )}
            {roomChangesError && (
              <p className="mt-4 rounded-lg bg-red-500/10 p-3 text-red-300">{roomChangesError}</p>
            )}
            {!roomChangesLoading && !roomChangesError && roomChanges.length === 0 && (
              <p className="mt-4 rounded-lg border border-slate-800 p-4 text-sm text-slate-400">
                No room changes have been saved yet.
              </p>
            )}

            <div className="mt-5 space-y-5">
              {roomChanges.map((item) => {
                const currentStage = roomStages.indexOf(item.status)
                const isCompleted = item.status === 'Completed'

                return (
                  <div
                    key={item.id}
                    className="rounded-lg border border-slate-800 p-5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <h4 className="font-semibold">{item.team}</h4>
                      <span className="rounded-full bg-cyan-500/10 px-3 py-1 text-sm text-cyan-300">
                        {item.status}
                      </span>
                    </div>

                    <div className="mt-4 grid gap-3 sm:grid-cols-2">
                      <div className="rounded-lg bg-slate-800 p-3">
                        <p className="text-xs text-slate-400">
                          Current room
                        </p>
                        <p className="mt-1">{item.current}</p>
                      </div>

                      <div className="rounded-lg bg-slate-800 p-3">
                        <p className="text-xs text-slate-400">
                          Requested room
                        </p>
                        <p className="mt-1 text-cyan-300">
                          {item.requested}
                        </p>
                      </div>
                    </div>

                    <div className="mt-5">
                      <p className="mb-3 text-sm font-medium text-slate-300">
                        Progress
                      </p>

                      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                        {roomStages.map((stage, index) => (
                          <div
                            key={stage}
                            className={`rounded-lg p-3 text-center text-xs ${
                              index <= currentStage
                                ? 'bg-emerald-500/15 text-emerald-300'
                                : 'bg-slate-800 text-slate-500'
                            }`}
                          >
                            {index <= currentStage ? '✓ ' : ''}
                            {stage}
                          </div>
                        ))}
                      </div>
                    </div>

                    {item.id.startsWith('event:') ? (
                      <p className="mt-5 text-sm text-slate-400">Tracked in Event Intelligence · {isCompleted ? 'Acknowledged' : 'Awaiting team acknowledgement'}</p>
                    ) : !isCompleted ? (
                      <button
                        className={`${buttonClass} mt-5`}
                        disabled={item.id.startsWith('event:') || roomChangeUpdatingIds.has(item.id)}
                        onClick={() => {
                          const nextStage = roomStages[currentStage + 1]
                          if (nextStage) {
                            void advanceRoomChange(item.id, nextStage)
                          }
                        }}
                      >
                        {roomChangeUpdatingIds.has(item.id) ? 'Updating…' : item.status === 'Pending approval' ?
                          'Approve room change' : null}
                        {!roomChangeUpdatingIds.has(item.id) && item.status === 'Approved' &&
                          'Mark notification sent'}
                        {!roomChangeUpdatingIds.has(item.id) && item.status === 'Notification sent' &&
                          'Mark as completed'}
                      </button>
                    ) : (
                      <p className="mt-5 text-sm font-medium text-emerald-400">
                        Room change completed successfully!
                      </p>
                    )}
                  </div>
                )
              })}
            </div>
          </section>
        )}

        {/* AI TESTER */}
        {activePage === 'AI Tester' && (
          <div className="space-y-6">
            <section className={cardClass}>
              <h3 className="text-lg font-semibold">
                AI Participant Response Analyzer
              </h3>
              <p className="mt-2 text-sm text-slate-400">
                Enter a participant message. The backend will identify
                their intent and extract useful information.
              </p>

              <form
                onSubmit={handleAnalyzeMessage}
                className="mt-5 space-y-4"
              >
                <label className="block text-sm text-slate-300">
                  Participant message
                  <textarea
                    required
                    rows={4}
                    value={aiMessage}
                    onChange={(event) =>
                      setAiMessage(event.target.value)
                    }
                    placeholder="Example: I am running 20 minutes late and need help finding the venue."
                    className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
                  />
                </label>

                <button
                  type="submit"
                  disabled={aiLoading}
                  className={buttonClass}
                >
                  {aiLoading
                    ? 'Analyzing...'
                    : 'Analyze participant response'}
                </button>
              </form>

              {aiError && (
                <p className="mt-4 rounded-lg bg-red-500/10 p-3 text-red-300">
                  {aiError}
                </p>
              )}
            </section>

            {/* LATEST ANALYSIS RESULTS */}
            {aiResult && (
              <section className={cardClass}>
                <h3 className="text-lg font-semibold text-cyan-300">
                  Analysis Results
                </h3>

                <div className="mt-5 grid gap-4 sm:grid-cols-2">
                  <div className="rounded-lg bg-slate-800 p-4">
                    <p className="text-sm text-slate-400">
                      Detected intent
                    </p>
                    <p className="mt-2 text-xl font-semibold capitalize">
                      {(aiResult.intent || 'unknown').replaceAll('_', ' ')}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-800 p-4">
                    <p className="text-sm text-slate-400">
                      Estimated arrival time
                    </p>
                    <p className="mt-2 text-xl font-semibold">
                      {aiResult.eta_minutes !== null
                        ? `${aiResult.eta_minutes} minutes`
                        : 'Not specified'}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-800 p-4">
                    <p className="text-sm text-slate-400">
                      Availability
                    </p>
                    <p className="mt-2 text-xl font-semibold">
                      {aiResult.available === null
                        ? 'Unknown'
                        : aiResult.available
                        ? 'Available'
                        : 'Not available'}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-800 p-4">
                    <p className="text-sm text-slate-400">
                      Needs help?
                    </p>
                    <p className="mt-2 text-xl font-semibold">
                      {aiResult.needs_help ? 'Yes' : 'No'}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-800 p-4">
                    <p className="text-sm text-slate-400">
                      Notify team?
                    </p>
                    <p className="mt-2 text-xl font-semibold">
                      {aiResult.notify_team ? 'Yes' : 'No'}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-800 p-4">
                    <p className="text-sm text-slate-400">
                      Room mentioned
                    </p>
                    <p className="mt-2 text-xl font-semibold">
                      {aiResult.room_number
                        ? `Room ${aiResult.room_number}`
                        : 'No room mentioned'}
                    </p>
                  </div>
                </div>

                <div className="mt-4 rounded-lg border border-slate-700 p-4">
                  <p className="text-sm text-slate-400">
                    Original participant message
                  </p>
                  <p className="mt-2">
                    {aiResult.original_message}
                  </p>
                </div>

                {(aiResult.needs_review ||
                  aiResult.status === 'needs_review') && (
                  <p className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-amber-300">
                    This response needs organizer review.
                  </p>
                )}
              </section>
            )}

            {/* SAVED PARTICIPANT RESPONSES */}
            <section className={cardClass}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold">
                    Participant response history
                  </h3>
                  <p className="mt-1 text-sm text-slate-400">
                    Saved responses from the backend, including items that need organizer review.
                  </p>
                </div>

                <button
                  type="button"
                  className={buttonClass}
                  onClick={loadParticipantResponses}
                  disabled={responsesLoading}
                >
                  {responsesLoading ? 'Refreshing...' : 'Refresh history'}
                </button>
              </div>

              {responsesError && (
                <p className="mt-4 rounded-lg bg-red-500/10 p-3 text-red-300">
                  {responsesError}
                </p>
              )}

              {responsesLoading && participantResponses.length === 0 && (
                <p className="mt-4 text-sm text-slate-400">
                  Loading saved responses...
                </p>
              )}

              {!responsesLoading &&
                !responsesError &&
                participantResponses.length === 0 && (
                  <p className="mt-4 rounded-lg border border-slate-800 p-4 text-sm text-slate-400">
                    No participant responses saved yet. Submit a message above to create the first record.
                  </p>
                )}

              <div className="mt-4 space-y-3">
                {participantResponses.map((item, index) => (
                  <div
                    key={`${item.original_message}-${index}`}
                    className="rounded-lg border border-slate-800 p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold capitalize text-cyan-300">
                        {(item.intent || 'unknown').replaceAll('_', ' ')}
                      </span>

                      <span
                        className={`rounded-full px-3 py-1 text-xs ${
                          item.needs_review || item.status === 'needs_review'
                            ? 'bg-amber-500/10 text-amber-300'
                            : 'bg-emerald-500/10 text-emerald-300'
                        }`}
                      >
                        {item.needs_review || item.status === 'needs_review'
                          ? 'Needs organizer review'
                          : 'Processed'}
                      </span>
                    </div>

                    <p className="mt-3 text-sm text-slate-200">
                      {item.original_message || 'No original message returned.'}
                    </p>

                    <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-400">
                      <span>
                        ETA:{' '}
                        {item.eta_minutes !== null &&
                        item.eta_minutes !== undefined
                          ? `${item.eta_minutes} min`
                          : 'Not specified'}
                      </span>

                      <span>
                        Available:{' '}
                        {item.available === null ||
                        item.available === undefined
                          ? 'Unknown'
                          : item.available
                          ? 'Yes'
                          : 'No'}
                      </span>

                      <span>
                        Needs help: {item.needs_help ? 'Yes' : 'No'}
                      </span>

                      <span>
                        Notify team: {item.notify_team ? 'Yes' : 'No'}
                      </span>

                      <span>
                        Room:{' '}
                        {item.room_number
                          ? item.room_number
                          : 'Not specified'}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}

        {/* ACTION QUEUE */}
        {activePage === 'Action Queue' && (
          <section className={cardClass}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-semibold">
                  Backend-generated actions
                </h3>
                <p className="mt-1 text-sm text-slate-400">
                  Actions created automatically from participant responses.
                </p>
              </div>

              <button
                type="button"
                className={buttonClass}
                onClick={loadActions}
                disabled={actionsLoading}
              >
                {actionsLoading ? 'Refreshing...' : 'Refresh actions'}
              </button>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-3">
              <div className="rounded-lg bg-slate-800 p-4">
                <p className="text-sm text-slate-400">Total actions</p>
                <p className="mt-2 text-2xl font-bold text-cyan-300">
                  {actions.length}
                </p>
              </div>

              <div className="rounded-lg bg-slate-800 p-4">
                <p className="text-sm text-slate-400">Pending actions</p>
                <p className="mt-2 text-2xl font-bold text-amber-300">
                  {actions.filter(
                    (action) => action.status.toLowerCase() === 'pending'
                  ).length}
                </p>
              </div>

              <div className="rounded-lg bg-slate-800 p-4">
                <p className="text-sm text-slate-400">Other statuses</p>
                <p className="mt-2 text-2xl font-bold text-emerald-300">
                  {actions.filter(
                    (action) => action.status.toLowerCase() !== 'pending'
                  ).length}
                </p>
              </div>
            </div>

            {actionsError && (
              <p className="mt-5 rounded-lg bg-red-500/10 p-3 text-red-300">
                {actionsError}
              </p>
            )}

            {actionUpdateError && (
              <p className="mt-5 rounded-lg bg-red-500/10 p-3 text-red-300">
                {actionUpdateError}
              </p>
            )}

            {actionExecutionError && (
              <p className="mt-5 rounded-lg bg-red-500/10 p-3 text-red-300">
                {actionExecutionError}
              </p>
            )}

            {actionsLoading && actions.length === 0 && (
              <p className="mt-5 text-sm text-slate-400">
                Loading actions from backend...
              </p>
            )}

            {!actionsLoading &&
              !actionsError &&
              actions.length === 0 && (
                <div className="mt-5 rounded-lg border border-slate-800 p-6 text-center">
                  <p className="font-medium text-slate-300">
                    No actions in the queue yet.
                  </p>
                  <p className="mt-2 text-sm text-slate-400">
                    Open AI Tester and submit a participant message that
                    requires help or team notification.
                  </p>
                  <button
                    className={`${buttonClass} mt-4`}
                    onClick={() => setActivePage('AI Tester')}
                  >
                    Open AI Tester
                  </button>
                </div>
              )}

            <div className="mt-5 space-y-4">
              {actions.map((action) => (
                <article
                  key={action.id}
                  className="rounded-lg border border-slate-800 p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="font-semibold text-cyan-300">
                        {action.id}
                      </p>
                      <p className="mt-1 text-sm capitalize text-slate-300">
                        {action.type.replaceAll('_', ' ')}
                      </p>
                    </div>

                    <span
                      className={`rounded-full px-3 py-1 text-xs font-medium ${
                        action.status.toLowerCase() === 'pending'
                          ? 'bg-amber-500/10 text-amber-300'
                          : 'bg-emerald-500/10 text-emerald-300'
                      }`}
                    >
                      {action.status}
                    </span>
                  </div>

                  <p className="mt-4 text-sm text-slate-200">
                    {action.description}
                  </p>

                  <div className="mt-4 rounded-lg bg-slate-800 p-4">
                    <p className="text-xs text-slate-400">
                      Original participant message
                    </p>
                    <p className="mt-2 text-sm text-slate-200">
                      {action.original_message}
                    </p>
                  </div>

                  <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-400">
                    <span>
                      Room:{' '}
                      {action.room_number
                        ? `Room ${action.room_number}`
                        : 'Not specified'}
                    </span>
                    <span>
                      Created:{' '}
                      {action.created_at
                        ? new Date(action.created_at).toLocaleString()
                        : 'Not available'}
                    </span>
                  </div>

                  {action.execution && (
                    <div className="mt-4 rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-medium text-cyan-300">
                          Execution result
                        </p>
                        <span className="rounded-full bg-cyan-500/10 px-3 py-1 text-xs text-cyan-300">
                          {action.execution.status || 'Recorded'}
                        </span>
                      </div>
                      <p className="mt-2 text-sm text-slate-200">
                        {action.execution.message || 'Execution result recorded.'}
                      </p>
                      <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-400">
                        <span>
                          Mode: {action.execution.mode || 'Not specified'}
                        </span>
                        <span>
                          Success: {action.execution.success ? 'Yes' : 'No'}
                        </span>
                        <span>
                          Real-world action: {action.execution.real_world_action_performed ? 'Yes' : 'No'}
                        </span>
                        {action.execution.completed_at && (
                          <span>
                            Completed:{' '}
                            {new Date(action.execution.completed_at).toLocaleString()}
                          </span>
                        )}
                      </div>
                    </div>
                  )}

                  {action.status.toLowerCase() === 'approved' &&
                    !action.execution && (
                      <div className="mt-5 space-y-3">
                          {action.type === 'help_incident' && (
                          <div className="grid gap-3 sm:grid-cols-2">
                            <label className="text-sm text-slate-300">
                              Participant name
                              <input
                                type="text"
                                value={actionParticipantNames[action.id] || ''}
                                onChange={(event) =>
                                  setActionParticipantNames((previous) => ({
                                    ...previous,
                                    [action.id]: event.target.value,
                                  }))
                                }
                                placeholder="CampusConnect Test Participant"
                                className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
                              />
                            </label>
                            <label className="text-sm text-slate-300">
                              Participant phone number
                              <input
                                type="tel"
                                value={actionPhoneNumbers[action.id] || ''}
                                onChange={(event) =>
                                  setActionPhoneNumbers((previous) => ({
                                    ...previous,
                                    [action.id]: event.target.value,
                                  }))
                                }
                                placeholder="+919876543210"
                                className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white outline-none focus:border-cyan-400"
                              />
                            </label>
                          </div>
                        )}
                        <button
                          type="button"
                          disabled={actionExecutingId === action.id}
                          onClick={() => handleExecuteAction(action)}
                          className="rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {actionExecutingId === action.id
                            ? 'Executing...'
                            : action.type === 'help_incident' || action.type === 'participant_call'
                            ? 'Start mock outbound call'
                            : 'Execute simulation'}
                        </button>
                        {action.type === 'help_incident' && (
                          <p className="text-xs text-amber-300">
                            Mock mode only: this sends the number to the backend simulator. It does not dial the participant.
                          </p>
                        )}
                      </div>
                    )}

                  {action.status.toLowerCase() === 'pending' && (
                    <div className="mt-5 flex flex-wrap gap-3">
                      <button
                        type="button"
                        disabled={actionUpdatingId === action.id}
                        onClick={() =>
                          handleActionStatusUpdate(action.id, 'Approved')
                        }
                        className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {actionUpdatingId === action.id
                          ? 'Updating...'
                          : 'Approve'}
                      </button>

                      <button
                        type="button"
                        disabled={actionUpdatingId === action.id}
                        onClick={() =>
                          handleActionStatusUpdate(action.id, 'Rejected')
                        }
                        className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-red-500 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {actionUpdatingId === action.id
                          ? 'Updating...'
                          : 'Reject'}
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>

            <p className="mt-5 text-xs text-slate-500">
              Approved help incidents can be run through the outbound-call simulator.
              Other approved actions run in simulation mode. These dashboard tests do
              not place real calls or send real notifications.
            </p>
          </section>
        )}
      </main>
    </div>
  )
}

export default App
