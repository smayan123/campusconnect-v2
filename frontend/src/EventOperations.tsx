import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { API_BASE_URL } from './services/api'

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
  timeline: Array<{ event: string; at: string; [key: string]: unknown }>
}

type RoomDispatch = {
  id: string
  team_id: string
  team_name: string
  presentation_at?: string
  message: string
  status: 'pending' | 'acknowledged'
  acknowledged_by?: string
  acknowledged_at?: string
}

type RoomChange = {
  id: string
  old_room: string
  new_room: string
  reason: string
  status: 'in_progress' | 'completed'
  total_teams: number
  acknowledged: number
  dispatches: RoomDispatch[]
}

type Summary = {
  teams: number
  open_incidents: number
  active_dispatches: number
  room_changes: number
  room_notifications_acknowledged: number
  room_notifications_total: number
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  })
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

function EventOperations({ organizerToken, setOrganizerToken }: {
  organizerToken: string
  setOrganizerToken: (value: string) => void
}) {
  const [teams, setTeams] = useState<Team[]>([])
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [dispatches, setDispatches] = useState<Dispatch[]>([])
  const [roomChanges, setRoomChanges] = useState<RoomChange[]>([])
  const [summary, setSummary] = useState<Summary | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [teamId, setTeamId] = useState('TEAM-12')
  const [participantId, setParticipantId] = useState('P12-B')
  const [description, setDescription] = useState('Participant missing at check-in')
  const [priority, setPriority] = useState(1)
  const [responses, setResponses] = useState<Record<string, string>>({})

  const [oldRoom, setOldRoom] = useState('A-204')
  const [newRoom, setNewRoom] = useState('C-301')
  const [roomScope, setRoomScope] = useState<'all' | 'selected' | 'none'>('all')
  const [selectedRoomTeams, setSelectedRoomTeams] = useState<string[]>([])

  const eventRequest = useCallback(
    <T,>(path: string, init?: RequestInit) =>
      request<T>(path, {
        ...init,
        headers: {
          ...(init?.headers || {}),
          'X-Organizer-Token': organizerToken.trim(),
        },
      }),
    [organizerToken],
  )

  const selectedTeam = useMemo(
    () => teams.find((team) => team.id === teamId),
    [teams, teamId],
  )

  const teamsInOldRoom = useMemo(
    () => teams.filter((team) => team.room.toLowerCase() === oldRoom.trim().toLowerCase()),
    [teams, oldRoom],
  )

  const refresh = useCallback(async () => {
    if (!organizerToken.trim()) return
    setLoading(true)
    setError('')
    try {
      const [teamData, incidentData, dispatchData, roomData, summaryData] =
        await Promise.all([
          eventRequest<Team[]>('/api/event/teams'),
          eventRequest<Incident[]>('/api/event/incidents'),
          eventRequest<Dispatch[]>('/api/event/dispatches'),
          eventRequest<RoomChange[]>('/api/event/room-changes'),
          eventRequest<Summary>('/api/event/summary'),
        ])
      setTeams(teamData)
      setIncidents(incidentData)
      setDispatches(dispatchData)
      setRoomChanges(roomData)
      setSummary(summaryData)
      if (!teamData.some((team) => team.id === teamId) && teamData[0]) {
        setTeamId(teamData[0].id)
        const suggested = teamData[0].participants.find((p) => p.status === 'missing')
          || teamData[0].participants[0]
        setParticipantId(suggested?.id || '')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load event operations')
    } finally {
      setLoading(false)
    }
  }, [teamId, eventRequest, organizerToken])

  useEffect(() => {
    if (!organizerToken.trim()) return
    void refresh()
    const interval = window.setInterval(() => void refresh(), 8000)
    return () => window.clearInterval(interval)
  }, [refresh, organizerToken])

  useEffect(() => {
    if (!selectedTeam) return
    if (!selectedTeam.participants.some((participant) => participant.id === participantId)) {
      const suggested = selectedTeam.participants.find((p) => p.status === 'missing')
        || selectedTeam.participants[0]
      setParticipantId(suggested?.id || '')
    }
  }, [selectedTeam, participantId])

  async function seedDemo() {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest('/api/event/seed-demo', { method: 'POST' })
      await refresh()
      setNotice('Synthetic demo teams loaded. No participants have been contacted.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not seed demo data')
    } finally {
      setSaving(false)
    }
  }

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
      setDescription('Participant missing at check-in')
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
          old_room: oldRoom.trim(),
          new_room: newRoom.trim(),
          reason: 'Organizer room update',
          ...(roomScope === 'all' ? {} : {
            affected_team_ids: roomScope === 'none' ? [] : selectedRoomTeams.filter(id => teamsInOldRoom.some(team => team.id === id)),
          }),
        }),
      })
      await refresh()
      setSelectedRoomTeams([])
      setNotice('Room change saved. Pending notifications require acknowledgement.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create room change')
    } finally {
      setSaving(false)
    }
  }

  async function acknowledge(change: RoomChange, dispatch: RoomDispatch) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await eventRequest(
        `/api/event/room-changes/${encodeURIComponent(change.id)}/ack/${encodeURIComponent(dispatch.id)}`,
        {
          method: 'POST',
          headers: { 'X-Organizer-Token': organizerToken },
          body: JSON.stringify({ acknowledged_by: 'Organizer demo acknowledgement' }),
        },
      )
      await refresh()
      setNotice(`${dispatch.team_name} acknowledged the room update.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record acknowledgement')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="event-console">
      <details className="workspace-settings"><summary>Workspace access &amp; demo setup</summary><section className="flex flex-wrap items-center justify-between gap-3 p-5">
        <div className="min-w-64 flex-1">
          <h3 className="text-lg font-semibold">Event workspace</h3>
          <p className="mt-1 text-sm text-slate-400">
            Manage check-ins, dispatches and room updates.
          </p>
          <label className="mt-3 block max-w-xl text-sm text-slate-300">
            Organizer access token
            <input
              type="password"
              autoComplete="off"
              value={organizerToken}
              onChange={(event) => setOrganizerToken(event.target.value)}
              placeholder="Enter CAMPUSCONNECT_ORGANIZER_TOKEN to unlock event data"
              className={fieldClass}
            />
            <span className="mt-1 block text-xs text-slate-500">
              Required for all Event Intelligence reads and writes. The token stays in dashboard memory until you refresh or close it.
            </span>
          </label>
        </div>
        <div className="flex gap-2">
          <button type="button" className={buttonClass} onClick={() => void refresh()} disabled={loading || saving || !organizerToken.trim()}>
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
          <button type="button" className={buttonClass} onClick={() => void seedDemo()} disabled={saving || !organizerToken.trim()}>
            {saving ? 'Working…' : 'Seed synthetic demo'}
          </button>
        </div>
      </section></details>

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
            No demo teams found. Use “Seed synthetic demo” to load the sample event first.
          </p>
        ) : (
          <details className="create-incident"><summary>+ Create incident</summary><form onSubmit={createIncident} className="grid gap-3 md:grid-cols-2">
            <label className="text-sm text-slate-300">
              Team
              <select className={fieldClass} value={teamId} onChange={(event) => setTeamId(event.target.value)}>
                {teams.map((team) => <option key={team.id} value={team.id}>{team.name} · {team.room}</option>)}
              </select>
            </label>
            <label className="text-sm text-slate-300">
              Participant
              <select className={fieldClass} value={participantId} onChange={(event) => setParticipantId(event.target.value)}>
                <option value="">Team-level issue</option>
                {(selectedTeam?.participants || []).map((participant) => (
                  <option key={participant.id} value={participant.id}>{participant.name} · {participant.status || 'unknown'}</option>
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
              <button type="submit" className={buttonClass} disabled={saving || !teamId}>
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
                      Participant: {incident.participant_id || 'Team-level'} · Priority {incident.priority}
                    </p>
                  </div>
                  <span className="rounded-md bg-slate-800 px-3 py-1 text-xs text-cyan-300">{incident.status}</span>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button type="button" className={buttonClass} onClick={() => void dispatchIncident(incident.id)} disabled={saving}>
                    Queue participant dispatch
                  </button>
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
            Choose which teams in the old room are affected. Notifications are queued for acknowledgement; no calls or SMS are sent.
          </p>
        </div>
        <form onSubmit={createRoomChange} className="grid gap-3 md:grid-cols-2">
          <label className="text-sm text-slate-300">
            Current room
            <input className={fieldClass} value={oldRoom} onChange={(event) => { setOldRoom(event.target.value); setSelectedRoomTeams([]) }} required />
          </label>
          <label className="text-sm text-slate-300">
            New room
            <input className={fieldClass} value={newRoom} onChange={(event) => setNewRoom(event.target.value)} required />
          </label>
          <label className="text-sm text-slate-300">
            Affected teams
            <select className={fieldClass} value={roomScope} onChange={(event) => setRoomScope(event.target.value as 'all' | 'selected' | 'none')}>
              <option value="all">All teams in current room</option>
              <option value="selected">Choose teams</option>
              <option value="none">No teams</option>
            </select>
          </label>
          {roomScope === 'selected' && (
            <fieldset className="space-y-2 text-sm text-slate-300">
              <legend>Select teams to notify</legend>
              {teamsInOldRoom.length === 0 && <p>No teams in this room.</p>}
              {teamsInOldRoom.map(team => (
                <label key={team.id} className="flex items-center gap-2">
                  <input type="checkbox" checked={selectedRoomTeams.includes(team.id)}
                    onChange={event => setSelectedRoomTeams(previous => event.target.checked
                      ? [...previous, team.id] : previous.filter(id => id !== team.id))} />
                  {team.name}
                </label>
              ))}
            </fieldset>
          )}
          <div className="md:col-span-2">
            <button type="submit" className={buttonClass} disabled={saving || !oldRoom.trim() || !newRoom.trim() || (roomScope === 'selected' && !selectedRoomTeams.some(id => teamsInOldRoom.some(team => team.id === id)))}>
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
                <span className={change.status === 'completed'
                  ? 'rounded-full bg-emerald-500/10 px-3 py-1 text-xs text-emerald-300'
                  : 'rounded-full bg-amber-500/10 px-3 py-1 text-xs text-amber-300'}>
                  {change.status} · {change.acknowledged}/{change.total_teams}
                </span>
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
                      {dispatch.status === 'acknowledged' ? (
                        <span className="text-xs text-emerald-300">Acknowledged by {dispatch.acknowledged_by || 'team'}</span>
                      ) : (
                        <button type="button" className={buttonClass} onClick={() => void acknowledge(change, dispatch)} disabled={saving}>
                          Record acknowledgement
                        </button>
                      )}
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
