import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { apiFetch } from './services/api'

type Participant = {
  id: string
  name: string
  status?: string
}

type Team = {
  id: string
  name: string
  room: string
  presentation_at?: string
  participants: Participant[]
}

type Incident = {
  id: string
  team_id: string
  team_name: string
  participant_id?: string | null
  participant_name?: string
  judge_id?: string
  judge_name?: string
  kind: string
  description: string
  priority: number
  status: string
  timeline: Array<{ event: string; at: string; [key: string]: unknown }>
}

type Dispatch = {
  id: string
  incident_id: string
  team_id: string
  participant_id?: string | null
  participant_name: string
  status: string
  attempts: number
  eta_minutes: number | null
  followup_action_id?: string
  participant_call_action_id?: string
  call_sid?: string
  timeline: Array<{ event: string; at: string; [key: string]: unknown }>
}

type RoomDispatch = {
  id: string
  team_id: string
  team_name: string
  presentation_at?: string
  message: string
  status: 'pending' | 'acknowledged' | 'unreachable' | 'cancelled'
  acknowledged_by?: string
  acknowledged_at?: string
  notification_attempts?: Array<{ attempt: number; recipient_type: string; recipient_name: string; outcome: string; at: string }>
}

type RoomChange = {
  id: string
  old_room: string
  new_room: string
  reason: string
  status: 'in_progress' | 'completed' | 'cancelled'
  total_teams: number
  acknowledged: number
  dispatches: RoomDispatch[]
}

type Room = { room_number: string; status: string; team_id: string | null }

type Summary = {
  teams: number
  open_incidents: number
  active_dispatches: number
  room_changes: number
  room_notifications_acknowledged: number
  room_notifications_total: number
}

async function request<T>(
  path: string,
  csrfToken: string,
  init?: RequestInit,
): Promise<T> {
  const response = await apiFetch(path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  }, csrfToken)
  const result = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(result.detail || result.message || `Request failed (${response.status})`)
  }
  return result as T
}

const buttonClass =
  'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm font-medium text-slate-100 transition hover:border-cyan-500 hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50'
const fieldClass =
  'mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-2.5 text-sm text-white outline-none focus:border-cyan-400'

function EventOperations({ csrfToken }: {
  csrfToken: string
}) {
  const [teams, setTeams] = useState<Team[]>([])
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [dispatches, setDispatches] = useState<Dispatch[]>([])
  const [roomChanges, setRoomChanges] = useState<RoomChange[]>([])
  const [rooms, setRooms] = useState<Room[]>([])
  const [summary, setSummary] = useState<Summary | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [teamId, setTeamId] = useState('')
  const [participantId, setParticipantId] = useState('')
  const [description, setDescription] = useState('Participant verified absent at check-in')
  const [priority, setPriority] = useState(1)
  const [responses, setResponses] = useState<Record<string, string>>({})

  const [roomTeamId, setRoomTeamId] = useState('')
  const [newRoom, setNewRoom] = useState('')

  const eventRequest = useCallback(
    <T,>(path: string, init?: RequestInit) =>
      request<T>(path, csrfToken, init),
    [csrfToken],
  )

  const selectedTeam = useMemo(
    () => teams.find((team) => team.id === teamId),
    [teams, teamId],
  )

  const selectedRoomTeam = useMemo(
    () => teams.find((team) => team.id === roomTeamId),
    [teams, roomTeamId],
  )

  const availableRooms = useMemo(
    () => rooms.filter((room) => room.status === 'available' && room.room_number !== selectedRoomTeam?.room),
    [rooms, selectedRoomTeam],
  )

  const refresh = useCallback(async () => {
    if (!csrfToken) return
    setLoading(true)
    setError('')
    try {
      const [teamData, incidentData, dispatchData, roomData, summaryData, inventoryData] =
        await Promise.all([
          eventRequest<Team[]>('/api/event/teams'),
          eventRequest<Incident[]>('/api/event/incidents'),
          eventRequest<Dispatch[]>('/api/event/dispatches'),
          eventRequest<RoomChange[]>('/api/event/room-changes'),
          eventRequest<Summary>('/api/event/summary'),
          eventRequest<Room[]>('/api/event/setup/rooms'),
        ])
      setTeams(teamData)
      setIncidents(incidentData)
      setDispatches(dispatchData)
      setRoomChanges(roomData)
      setRooms(inventoryData)
      setSummary(summaryData)
      if (!teamData.some((team) => team.id === roomTeamId)) setRoomTeamId('')
      if (!teamData.some((team) => team.id === teamId)) {
        setTeamId(teamData[0]?.id || '')
        setParticipantId('')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load event operations')
    } finally {
      setLoading(false)
    }
  }, [teamId, roomTeamId, eventRequest, csrfToken])

  useEffect(() => {
    if (!csrfToken) return
    void refresh()
    const interval = window.setInterval(() => void refresh(), 8000)
    return () => window.clearInterval(interval)
  }, [refresh, csrfToken])

   async function createIncident(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest('/api/event/incidents', {
        method: 'POST',
        body: JSON.stringify({
          team_id: teamId,
          participant_id: participantId || null,
          kind: 'missing_participant',
          description,
          priority,
        }),
      })
      setDescription('Participant verified absent at check-in')
      setParticipantId('')
      await refresh()
      setNotice('Incident saved. Dispatch it below when ready.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create incident')
    } finally {
      setSaving(false)
    }
  }

  async function dispatchIncident(incidentId: string) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest(`/api/event/incidents/${encodeURIComponent(incidentId)}/dispatch`, {
        method: 'POST',
      })
      await refresh()
      setNotice('Participant dispatch queued in demo mode. No call or SMS was sent.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not queue dispatch')
    } finally {
      setSaving(false)
    }
  }

  async function recordResponse(
    dispatch: Dispatch,
    kind: 'eta' | 'arrived' | 'help',
  ) {
    const message = kind === 'arrived'
      ? 'I have arrived.'
      : kind === 'help'
        ? 'I need help.'
        : (responses[dispatch.id] || '').trim()
    if (kind === 'eta' && !message) {
      setError('Enter the participant ETA before saving the response.')
      return
    }
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest(`/api/event/dispatches/${encodeURIComponent(dispatch.id)}/response`, {
        method: 'POST',
        body: JSON.stringify({
          message,
          eta: kind === 'eta' ? message : null,
          arrived: kind === 'arrived',
          needs_help: kind === 'help',
        }),
      })
      setResponses((previous) => ({ ...previous, [dispatch.id]: '' }))
      await refresh()
      setNotice('Participant response saved to the dispatch timeline.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save participant response')
    } finally {
      setSaving(false)
    }
  }

  async function requestLeadFollowup(dispatch: Dispatch) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const result = await eventRequest<{ organizer_action: { id: string } }>(
        `/api/event/dispatches/${encodeURIComponent(dispatch.id)}/follow-up`,
        { method: 'POST' },
      )
      await refresh()
      setNotice(`Organizer approval ${result.organizer_action.id} added to the Action Queue.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create team-lead follow-up')
    } finally {
      setSaving(false)
    }
  }

  async function createRoomChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest('/api/event/room-changes', {
        method: 'POST',
        body: JSON.stringify({
          old_room: selectedRoomTeam?.room,
          new_room: newRoom,
          affected_team_ids: [roomTeamId],
          reason: 'Organizer room update',
        }),
      })
      await refresh()
      setNewRoom('')
      setNotice('Room change saved. Destination room is reserved until the team notification is acknowledged.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create room change')
    } finally {
      setSaving(false)
    }
  }

  async function cancelRoomChange(change: RoomChange) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest(`/api/event/room-changes/${encodeURIComponent(change.id)}/cancel`, {
        method: 'POST',
      })
      await refresh()
      setNotice(`Room change ${change.id} cancelled. Its reserved destination room has been released.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not cancel room change')
    } finally {
      setSaving(false)
    }
  }

  async function attemptRoomNotification(
    change: RoomChange,
    dispatch: RoomDispatch,
    outcome: 'no_answer' | 'acknowledged',
  ) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const result = await eventRequest<{
        dispatch: RoomDispatch
        next_recipient: { type: string; name: string } | null
      }>(
        `/api/event/room-changes/${encodeURIComponent(change.id)}/notify/${encodeURIComponent(dispatch.id)}/attempt`,
        {
          method: 'POST',
          body: JSON.stringify({ outcome, force: true }),
        },
      )
      await refresh()
      if (result.dispatch.status === 'acknowledged') {
        setNotice(`${dispatch.team_name} acknowledged the room update through the simulated ${result.dispatch.acknowledged_by} contact. No call or SMS was sent.`)
      } else if (result.dispatch.status === 'unreachable') {
        setNotice(`No response from ${dispatch.team_name} after the team-lead retry and member attempts. Room move remains pending.`)
      } else {
        const latest = result.dispatch.notification_attempts?.slice(-1)[0]
        setNotice(`Simulated attempt ${latest?.attempt ?? '—'}: no answer from ${latest?.recipient_name ?? 'recipient'}. Next: ${result.next_recipient?.name ?? '—'}.`)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record room notification attempt')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="event-console">
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900 p-5">
        <div>
          <h3 className="text-lg font-semibold">Event workspace</h3>
          <p className="mt-1 text-sm text-slate-400">
            Manage check-ins, dispatches and room updates.
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" className={buttonClass} onClick={() => void refresh()} disabled={loading || saving}>
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
         </div>
      </section>

      {error && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">{error}</p>}
      {notice && <p role="status" className="rounded-lg border border-emerald-500/20 bg-emerald-500/10 p-3 text-sm text-emerald-300">{notice}</p>}

      <section className="event-stats grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Teams seeded', summary?.teams ?? 0],
          ['Open incidents', summary?.open_incidents ?? 0],
          ['Active dispatches', summary?.active_dispatches ?? 0],
          ['Room acknowledgements', `${summary?.room_notifications_acknowledged ?? 0}/${summary?.room_notifications_total ?? 0}`],
        ].map(([label, value]) => (
          <div key={String(label)} className="rounded-lg border border-slate-800 bg-slate-900 p-4">
            <p className="text-sm text-slate-400">{label}</p>
            <p className="mt-2 text-2xl font-semibold text-slate-100">{value}</p>
          </div>
        ))}
      </section>

      <div className="operations-grid">
      <section className="allocation-panel rounded-lg border border-slate-800 bg-slate-900 p-5">
        <h3 className="mb-3 text-lg font-semibold">Room allocation</h3>
        {teams.length === 0 ? <p className="text-sm text-slate-500">No teams loaded.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs text-slate-500"><tr><th className="py-2">Team</th><th>Room</th><th>Presentation</th></tr></thead>
              <tbody>{teams.map(team => <tr key={team.id} className="border-b border-slate-800"><td className="py-3 font-medium">{team.name}</td><td>{team.room}</td><td>{team.presentation_at || '—'}</td></tr>)}</tbody>
            </table>
          </div>
        )}
      </section>

      <section className="queue-panel incident-workspace rounded-lg border border-slate-800 bg-slate-900 p-5">
        <div className="queue-heading mb-4">
          <h3 className="text-lg font-semibold">Incident queue</h3>
          <p className="mt-1 text-sm text-slate-400">
            Review incidents and dispatches, or create a new incident below.
          </p>
        </div>
        {teams.length === 0 ? (
          <p className="rounded-lg border border-slate-800 p-4 text-sm text-slate-400">
            No event teams found. Seed or import the event roster in Event Foundation first.
          </p>
        ) : (
          <details className="create-incident"><summary>+ Create incident</summary><form onSubmit={createIncident} className="grid gap-3 md:grid-cols-2">
            <label className="text-sm text-slate-300">
              Team
              <select className={fieldClass} value={teamId} onChange={(event) => { setTeamId(event.target.value); setParticipantId('') }} required>
                <option value="">Select a team</option>
                {teams.map((team) => <option key={team.id} value={team.id}>{team.name} · {team.room}</option>)}
              </select>
            </label>
            <label className="text-sm text-slate-300">
              Participant
              <select className={fieldClass} value={participantId} onChange={(event) => setParticipantId(event.target.value)} required>
                <option value="">Select the participant</option>
                {(selectedTeam?.participants || []).map((participant) => (
                  <option key={participant.id} value={participant.id}>{participant.name} · {participant.status || 'unchecked'}</option>
                ))}
              </select>
            </label>
            <label className="text-sm text-slate-300">
              Incident description
              <input className={fieldClass} value={description} onChange={(event) => setDescription(event.target.value)} required />
            </label>
            <label className="text-sm text-slate-300">
              Priority (1 = highest)
              <select className={fieldClass} value={priority} onChange={(event) => setPriority(Number(event.target.value))}>
                <option value={1}>1 · Critical</option>
                <option value={2}>2 · High</option>
                <option value={3}>3 · Normal</option>
                <option value={4}>4 · Low</option>
                <option value={5}>5 · Lowest</option>
              </select>
            </label>
            <div className="md:col-span-2">
              <button type="submit" className={buttonClass} disabled={saving || !teamId || !participantId}>
                {saving ? 'Saving…' : 'Create incident'}
              </button>
            </div>
          </form></details>
        )}

        <div className="mt-5 space-y-3">
          {incidents.length === 0 ? (
            <p className="text-sm text-slate-500">No event incidents created yet.</p>
          ) : incidents.map((incident) => {
            const related = dispatches.filter((dispatch) => dispatch.incident_id === incident.id)
            return (
              <article key={incident.id} className="rounded-lg border border-slate-800 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold text-cyan-300">{incident.id} · {incident.team_name}</p>
                    <p className="mt-1 text-sm text-slate-300">{incident.description}</p>
                    <p className="mt-1 text-xs text-slate-500">
                      {incident.judge_name ? `Judge: ${incident.judge_name}` : `Participant: ${incident.participant_name || incident.participant_id || 'Team-level'}`} · Priority {incident.priority}
                    </p>
                  </div>
                  <span className="rounded-md bg-slate-800 px-3 py-1 text-xs text-cyan-300">{incident.status}</span>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {incident.kind !== 'judge_no_show' && (
                    <button type="button" className={buttonClass} onClick={() => void dispatchIncident(incident.id)} disabled={saving}>
                      Queue participant dispatch
                    </button>
                  )}
                </div>
                {related.map((dispatch) => (
                  <div key={dispatch.id} className="mt-4 rounded-lg bg-slate-950 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold">{dispatch.id} · {dispatch.participant_name}</p>
                        <p className="text-xs text-slate-500">Attempts: {dispatch.attempts} · ETA: {dispatch.eta_minutes ?? '—'} min</p>
                      </div>
                      <span className="rounded-full border border-slate-700 px-3 py-1 text-xs text-cyan-300">{dispatch.status}</span>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <input
                        className="min-w-48 flex-1 rounded-lg border border-slate-700 bg-slate-900 p-2 text-sm text-white"
                        value={responses[dispatch.id] || ''}
                        onChange={(event) => setResponses((previous) => ({ ...previous, [dispatch.id]: event.target.value }))}
                        placeholder="ETA, e.g. 10 minutes or 1 hour 30 minutes"
                      />
                      <button type="button" className={buttonClass} onClick={() => void recordResponse(dispatch, 'eta')} disabled={saving}>Save ETA</button>
                      <button type="button" className={buttonClass} onClick={() => void recordResponse(dispatch, 'arrived')} disabled={saving}>Mark arrived</button>
                      <button type="button" className={buttonClass} onClick={() => void recordResponse(dispatch, 'help')} disabled={saving}>Needs help</button>
                    </div>
                    {!dispatch.followup_action_id && (
                      <button type="button" className="mt-3 rounded-lg border border-amber-500/30 px-3 py-2 text-sm text-amber-300 hover:bg-amber-500/10 disabled:opacity-50" onClick={() => void requestLeadFollowup(dispatch)} disabled={saving}>
                        Request team-lead follow-up approval
                      </button>
                    )}
                    {dispatch.followup_action_id && (
                      <p className="mt-3 text-xs text-emerald-300">
                        Follow-up action {dispatch.followup_action_id} is persisted in the Action Queue.
                      </p>
                    )}
                    {dispatch.participant_call_action_id && (
                      <p className="mt-2 text-xs text-cyan-300">
                        Participant call approval {dispatch.participant_call_action_id} is in Approvals.
                        {dispatch.call_sid ? ` Mock call: ${dispatch.call_sid}.` : ''}
                      </p>
                    )}
                  </div>
                ))}
              </article>
            )
          })}
        </div>
      </section>

      </div>
      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5">
        <div className="mb-4">
          <h3 className="text-lg font-semibold">Room changes</h3>
          <p className="mt-1 text-sm text-slate-400">
            Move one team at a time. Only an available room can be selected, and the destination is reserved while acknowledgement is pending. No calls or SMS are sent.
          </p>
        </div>
        <form onSubmit={createRoomChange} className="grid gap-3 md:grid-cols-2">
          <label className="text-sm text-slate-300">
            Team
            <select className={fieldClass} value={roomTeamId} onChange={(event) => { setRoomTeamId(event.target.value); setNewRoom('') }} required>
              <option value="">Select a team</option>
              {teams.map(team => <option key={team.id} value={team.id}>{team.name} · {team.room}</option>)}
            </select>
          </label>
          <label className="text-sm text-slate-300">
            Current room
            <input className={fieldClass} value={selectedRoomTeam?.room || ''} readOnly placeholder="Select a team first" />
          </label>
          <label className="text-sm text-slate-300">
            Available destination room
            <select className={fieldClass} value={newRoom} onChange={(event) => setNewRoom(event.target.value)} required disabled={!roomTeamId}>
              <option value="">Select an available room</option>
              {availableRooms.map(room => <option key={room.room_number} value={room.room_number}>{room.room_number}</option>)}
            </select>
          </label>
          <div className="md:col-span-2">
            <button type="submit" className={buttonClass} disabled={saving || !roomTeamId || !selectedRoomTeam?.room || !newRoom}>
              Create room change
            </button>
          </div>
        </form>

        <div className="mt-5 space-y-4">
          {roomChanges.length === 0 ? (
            <p className="text-sm text-slate-500">No room changes created yet.</p>
          ) : roomChanges.map((change) => (
            <article key={change.id} className="rounded-lg border border-slate-800 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-cyan-300">{change.old_room} → {change.new_room}</p>
                  <p className="text-xs text-slate-500">{change.reason} · {change.total_teams} affected teams</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={change.status === 'completed'
                    ? 'rounded-full bg-emerald-500/10 px-3 py-1 text-xs text-emerald-300'
                    : change.status === 'cancelled'
                      ? 'rounded-full bg-slate-700 px-3 py-1 text-xs text-slate-300'
                      : 'rounded-full bg-amber-500/10 px-3 py-1 text-xs text-amber-300'}>
                    {change.status} · {change.acknowledged}/{change.total_teams}
                  </span>
                  {change.status === 'in_progress' && (
                    <button type="button" className="rounded-lg border border-rose-500/40 px-3 py-2 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50" onClick={() => void cancelRoomChange(change)} disabled={saving}>
                      Cancel and release room
                    </button>
                  )}
                </div>
              </div>
              {change.total_teams === 0 ? (
                <p className="mt-3 text-sm text-slate-400">No teams matched the selected room and team filters.</p>
              ) : (
                <div className="mt-3 space-y-2">
                  {change.dispatches.map((dispatch, index) => (
                    <div key={dispatch.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-slate-950 p-3">
                      <div>
                        <p className="text-sm font-medium">{index + 1}. {dispatch.team_name}</p>
                        <p className="mt-1 text-xs text-slate-500">{dispatch.message}</p>
                        <p className="mt-1 text-xs text-slate-500">Presentation: {dispatch.presentation_at || 'not set'}</p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {dispatch.notification_attempts?.length ? (
                          <span className="text-xs text-slate-400">{dispatch.notification_attempts.length} simulated attempt(s)</span>
                        ) : null}
                        {dispatch.status === 'acknowledged' ? (
                          <span className="text-xs text-emerald-300">Acknowledged by {dispatch.acknowledged_by || 'team'}</span>
                        ) : dispatch.status === 'unreachable' ? (
                          <span className="text-xs text-amber-300">No response · follow-up needed</span>
                        ) : dispatch.status === 'cancelled' ? (
                          <span className="text-xs text-slate-400">Cancelled</span>
                        ) : (
                          <>
                            <button type="button" className={buttonClass} onClick={() => void attemptRoomNotification(change, dispatch, 'no_answer')} disabled={saving}>
                              Simulate no answer
                            </button>
                            <button type="button" className={buttonClass} onClick={() => void attemptRoomNotification(change, dispatch, 'acknowledged')} disabled={saving}>
                              Simulate answered
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </article>
          ))}
        </div>
      </section>

      <p className="text-xs text-slate-500">
        Demo safety: dispatches and room notifications are records only. This page does not send calls or SMS. Real Twilio delivery remains disabled until consent, opt-out, quiet-hour, approval and callback safeguards are in place.
      </p>
    </div>
  )
}

export default EventOperations
