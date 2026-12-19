
import { useEffect, useState } from 'react'
import './App.css'
import {
  getCalls,
  createOutboundCall,
  analyzeParticipantResponse,
  type CallRecord,
  type OutboundCallResponse,
  type ParticipantAnalysis,
} from './services/api'

type Page =
  | 'Overview'
  | 'Incidents'
  | 'Live calls'
  | 'Approvals'
  | 'Room changes'
  | 'AI Tester'

type DetailedCall = CallRecord & {
  phoneNumber?: string
  createdAt?: string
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
  'Incidents',
  'Live calls',
  'Approvals',
  'Room changes',
  'AI Tester',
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
  const [activePage, setActivePage] = useState<Page>('Overview')

  const [calls, setCalls] = useState<DetailedCall[]>([])
  const [callsLoading, setCallsLoading] = useState(false)
  const [callsError, setCallsError] = useState('')
  const [callFilter, setCallFilter] = useState('All')

  const [incidents] = useState<Incident[]>([
    {
      id: 'INC-012',
      type: 'Missing participant',
      team: 'Team 12',
      priority: 'High',
      status: 'Calling',
      action: 'Calling missing participant to confirm ETA',
      timeline: [
        'Participant shortage detected',
        'High priority assigned',
        'Outbound call initiated',
      ],
    },
    {
      id: 'INC-013',
      type: 'Incomplete check-in',
      team: 'Team 08',
      priority: 'Medium',
      status: 'Detected',
      action: 'Waiting for operations review',
      timeline: ['Incomplete check-in detected'],
    },
    {
      id: 'INC-014',
      type: 'Room change',
      team: 'Team 05',
      priority: 'High',
      status: 'Awaiting approval',
      action: 'Waiting for organizer approval',
      timeline: [
        'Room change detected',
        'Affected team identified',
        'Organizer approval requested',
      ],
    },
  ])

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

  const [approvals, setApprovals] = useState([
    {
      id: 1,
      team: 'Team 12',
      request: 'Additional space required',
      room: 'Room 301',
      status: 'Pending',
    },
    {
      id: 2,
      team: 'Team 08',
      request: 'Room change requested',
      room: 'Room 204',
      status: 'Pending',
    },
  ])

  const [roomChanges, setRoomChanges] = useState<RoomChange[]>([
    {
      team: 'Team 12',
      current: 'Room 105',
      requested: 'Room 210',
      status: 'Pending approval',
    },
    {
      team: 'Team 08',
      current: 'Room 204',
      requested: 'Room 301',
      status: 'Pending approval',
    },
  ])

  async function loadCalls() {
    setCallsLoading(true)
    setCallsError('')

    try {
      const data = await getCalls()
      setCalls(data)
    } catch (error) {
      setCallsError(
        error instanceof Error ? error.message : 'Could not load calls'
      )
    } finally {
      setCallsLoading(false)
    }
  }

  useEffect(() => {
    loadCalls()
  }, [])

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
        participantName
      )
      setCallResult(result)

      if (result.success) {
        const newCall: DetailedCall = {
          id: result.call_sid,
          name: participantName,
          team: teamName,
          status: 'Queued',
          phoneNumber,
          createdAt: new Date().toLocaleString(),
        }

        setCalls((previous) => [newCall, ...previous])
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

  async function handleAnalyzeMessage(
    event: React.FormEvent<HTMLFormElement>
  ) {
    event.preventDefault()
    setAiLoading(true)
    setAiError('')
    setAiResult(null)

    try {
      const result = await analyzeParticipantResponse(aiMessage)
      setAiResult(result)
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

  function updateApproval(
    id: number,
    status: 'Approved' | 'Rejected'
  ) {
    setApprovals((previous) =>
      previous.map((item) =>
        item.id === id ? { ...item, status } : item
      )
    )
  }

  function advanceRoomChange(team: string) {
    setRoomChanges((previous) =>
      previous.map((item) => {
        if (item.team !== team) return item

        const index = roomStages.indexOf(item.status)

        if (index === -1 || index === roomStages.length - 1) {
          return item
        }

        return {
          ...item,
          status: roomStages[index + 1],
        }
      })
    )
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
    'rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-sm'

  const buttonClass =
    'rounded-lg bg-cyan-500 px-4 py-2 font-medium text-slate-950 hover:bg-cyan-400'

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 md:flex">
      <aside className="flex w-full flex-col border-r border-slate-800 bg-slate-900 p-5 md:min-h-screen md:w-64">
        <div className="mb-10">
          <h1 className="text-2xl font-bold text-cyan-400">
            CampusConnect
          </h1>
          <p className="mt-1 text-xs tracking-widest text-slate-400">
            AUTONOMOUS EVENT OPERATIONS
          </p>
        </div>

        <nav className="flex flex-wrap gap-2 md:flex-col">
          {navigation.map((page) => (
            <button
              key={page}
              onClick={() => setActivePage(page)}
              className={`rounded-lg px-4 py-3 text-left transition ${
                activePage === page
                  ? 'bg-cyan-500/15 text-cyan-300'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-white'
              }`}
            >
              {page}
            </button>
          ))}
        </nav>

        <div className="mt-auto hidden pt-10 text-xs text-slate-500 md:block">
          CampusConnect v2 · Demo
        </div>
      </aside>

      <main className="min-w-0 flex-1 p-5 md:p-8">
        <header className="mb-8 flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-sm text-slate-400">Event operations</p>
            <h2 className="mt-1 text-3xl font-bold">{activePage}</h2>
          </div>

          <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-sm text-emerald-400">
            System online · Demo
          </span>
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
                    approvals.filter((a) => a.status === 'Pending').length
                  ),
                ],
                ['Live calls', String(calls.length)],
              ].map(([label, value]) => (
                <div className={cardClass} key={label}>
                  <p className="text-sm text-slate-400">{label}</p>
                  <p className="mt-3 text-3xl font-bold text-cyan-300">
                    {value}
                  </p>
                </div>
              ))}
            </section>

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
              </div>
            </section>
          </div>
        )}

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
            {/* CALL STATUS SUMMARY */}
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

            {/* CALL HISTORY */}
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

            {/* CREATE OUTBOUND CALL */}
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
            <h3 className="text-lg font-semibold">
              Organizer approvals
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              Review and respond to participant requests.
            </p>

            <div className="mt-5 space-y-4">
              {approvals.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-800 p-4"
                >
                  <div>
                    <p className="font-semibold">{item.team}</p>
                    <p className="mt-1 text-sm text-slate-400">
                      {item.request} · {item.room}
                    </p>
                    <p className="mt-2 text-sm text-cyan-300">
                      Status: {item.status}
                    </p>
                  </div>

                  {item.status === 'Pending' && (
                    <div className="flex gap-2">
                      <button
                        className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium hover:bg-emerald-500"
                        onClick={() =>
                          updateApproval(item.id, 'Approved')
                        }
                      >
                        Approve
                      </button>
                      <button
                        className="rounded-lg bg-red-600 px-3 py-2 text-sm font-medium hover:bg-red-500"
                        onClick={() =>
                          updateApproval(item.id, 'Rejected')
                        }
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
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

            <div className="mt-5 space-y-5">
              {roomChanges.map((item) => {
                const currentStage = roomStages.indexOf(item.status)
                const isCompleted = item.status === 'Completed'

                return (
                  <div
                    key={item.team}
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

                    {!isCompleted ? (
                      <button
                        className={`${buttonClass} mt-5`}
                        onClick={() => advanceRoomChange(item.team)}
                      >
                        {item.status === 'Pending approval' &&
                          'Approve room change'}
                        {item.status === 'Approved' &&
                          'Mark notification sent'}
                        {item.status === 'Notification sent' &&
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
                    <p className="mt-2 text-xl font-semibold">
                      {aiResult.intent.replaceAll('_', ' ')}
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
                </div>

                <div className="mt-4 rounded-lg border border-slate-700 p-4">
                  <p className="text-sm text-slate-400">
                    Original participant message
                  </p>
                  <p className="mt-2">
                    {aiResult.original_message}
                  </p>
                </div>
              </section>
            )}
          </div>
        )}
      </main>
    </div>
  )
}

export default App
