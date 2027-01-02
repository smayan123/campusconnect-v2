import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { apiFetch } from './services/api'

type Participant = { id: string; name: string }
type Team = { id: string; name: string; participants: Participant[] }
type Judge = { id: string; name: string }
type HospitalityRequest = {
  id: string
  requester_type: 'judge' | 'participant'
  requester_id: string
  requester_name: string
  team_name?: string | null
  category: string
  item: string
  quantity: number
  note: string
  status: 'pending' | 'approved' | 'rejected' | 'fulfilled'
  created_at: string
  decided_by?: string
  fulfilled_by?: string
  timeline: Array<{ event: string; at: string; by?: string; note?: string }>
}

const panel = 'rounded-lg border border-slate-800 bg-slate-900 p-4'
const button = 'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 hover:border-cyan-500 disabled:opacity-50'
const field = 'mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-2.5 text-sm text-white'

export default function Hospitality({ csrfToken }: { csrfToken: string }) {
  const [requests, setRequests] = useState<HospitalityRequest[]>([])
  const [teams, setTeams] = useState<Team[]>([])
  const [judges, setJudges] = useState<Judge[]>([])
  const [requesterType, setRequesterType] = useState<'participant' | 'judge'>('participant')
  const [teamId, setTeamId] = useState('')
  const [participantId, setParticipantId] = useState('')
  const [judgeId, setJudgeId] = useState('')
  const [category, setCategory] = useState('water')
  const [item, setItem] = useState('Drinking water')
  const [quantity, setQuantity] = useState(1)
  const [note, setNote] = useState('')
  const [organizer, setOrganizer] = useState('')
  const [fulfilledBy, setFulfilledBy] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const refreshInFlight = useRef(false)

  const selectedTeam = useMemo(() => teams.find(team => team.id === teamId), [teams, teamId])

  const refresh = useCallback(async () => {
    if (!csrfToken || refreshInFlight.current) return
    refreshInFlight.current = true
    try {
      const [requestResponse, teamResponse, judgeResponse] = await Promise.all([
        apiFetch('/api/event/setup/hospitality/requests', {}, csrfToken),
        apiFetch('/api/event/teams', {}, csrfToken),
        apiFetch('/api/event/setup/judges', {}, csrfToken),
      ])
      const [requestData, teamData, judgeData] = await Promise.all([
        requestResponse.json(), teamResponse.json(), judgeResponse.json(),
      ])
      if (!requestResponse.ok || !teamResponse.ok || !judgeResponse.ok) {
        throw new Error(requestData.detail || teamData.detail || judgeData.detail || 'Could not load hospitality')
      }
      setRequests(requestData)
      setTeams(teamData)
      setJudges(judgeData)
      setError('')
      if (!teamData.some((team: Team) => team.id === teamId)) setTeamId('')
      if (!judgeData.some((judge: Judge) => judge.id === judgeId)) setJudgeId('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load hospitality requests')
    } finally {
      refreshInFlight.current = false
    }
  }, [csrfToken, teamId, judgeId])

  useEffect(() => {
    void refresh()
    const interval = window.setInterval(() => void refresh(), 15000)
    return () => window.clearInterval(interval)
  }, [refresh])

  async function createRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const requesterId = requesterType === 'judge' ? judgeId : participantId
    if (!requesterId) {
      setError('Select the person requesting hospitality.')
      return
    }
    setBusy(true); setError(''); setNotice('')
    try {
      const response = await apiFetch('/api/event/setup/hospitality/requests', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          requester_type: requesterType,
          requester_id: requesterId,
          team_id: requesterType === 'participant' ? teamId : null,
          category,
          item,
          quantity,
          note,
        }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not create hospitality request')
      setNote('')
      setNotice(`Request ${data.id} added to the approval queue.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create hospitality request')
    } finally {
      setBusy(false)
    }
  }

  async function decide(request: HospitalityRequest, status: 'approved' | 'rejected') {
    if (!organizer.trim()) {
      setError('Enter the organizer name before approving or rejecting a request.')
      return
    }
    setBusy(true); setError(''); setNotice('')
    try {
      const response = await apiFetch(`/api/event/setup/hospitality/requests/${encodeURIComponent(request.id)}/decision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status, organizer, note: '' }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not update request')
      setNotice(`${request.id} ${status}.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update request')
    } finally {
      setBusy(false)
    }
  }

  async function fulfill(request: HospitalityRequest) {
    if (!fulfilledBy.trim()) {
      setError('Enter who is fulfilling the request.')
      return
    }
    setBusy(true); setError(''); setNotice('')
    try {
      const response = await apiFetch(`/api/event/setup/hospitality/requests/${encodeURIComponent(request.id)}/fulfill`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fulfilled_by: fulfilledBy, note: '' }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not mark request fulfilled')
      setNotice(`${request.id} marked fulfilled.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not fulfill request')
    } finally {
      setBusy(false)
    }
  }

  const pending = requests.filter(request => request.status === 'pending').length
  const approved = requests.filter(request => request.status === 'approved').length

  return (
    <section className="space-y-4">
      <div className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Hospitality requests</h2>
            <p className="mt-1 text-sm text-slate-400">Track participant and judge refreshments or meals. Every request requires organizer approval.</p>
          </div>
          <div className="flex gap-2 text-xs">
            <span className="rounded-md bg-slate-950 px-3 py-2 text-slate-300">{pending} pending</span>
            <span className="rounded-md bg-slate-950 px-3 py-2 text-slate-300">{approved} approved</span>
          </div>
        </div>
        {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
        {notice && <p role="status" className="mt-3 text-sm text-emerald-300">{notice}</p>}
        <form onSubmit={createRequest} className="mt-4 grid gap-3 md:grid-cols-2">
          <label className="text-sm text-slate-300">Requester type
            <select className={field} value={requesterType} onChange={event => { setRequesterType(event.target.value as 'participant' | 'judge'); setParticipantId(''); setJudgeId('') }}>
              <option value="participant">Participant</option>
              <option value="judge">Judge</option>
            </select>
          </label>
          {requesterType === 'participant' ? <>
            <label className="text-sm text-slate-300">Team
              <select className={field} value={teamId} onChange={event => { setTeamId(event.target.value); setParticipantId('') }} required>
                <option value="">Select team</option>
                {teams.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
              </select>
            </label>
            <label className="text-sm text-slate-300">Participant
              <select className={field} value={participantId} onChange={event => setParticipantId(event.target.value)} required>
                <option value="">Select participant</option>
                {(selectedTeam?.participants || []).map(person => <option key={person.id} value={person.id}>{person.name}</option>)}
              </select>
            </label>
          </> : (
            <label className="text-sm text-slate-300">Judge
              <select className={field} value={judgeId} onChange={event => setJudgeId(event.target.value)} required>
                <option value="">Select judge</option>
                {judges.map(judge => <option key={judge.id} value={judge.id}>{judge.name}</option>)}
              </select>
            </label>
          )}
          <label className="text-sm text-slate-300">Category
            <select className={field} value={category} onChange={event => setCategory(event.target.value)}>
              <option value="water">Water</option>
              <option value="juice">Juice</option>
              <option value="food">Food</option>
              <option value="lunch">Lunch</option>
              <option value="snack">Snack</option>
              <option value="other">Other</option>
            </select>
          </label>
          <label className="text-sm text-slate-300">Item / request
            <input className={field} value={item} onChange={event => setItem(event.target.value)} maxLength={120} required />
          </label>
          <label className="text-sm text-slate-300">Quantity
            <input className={field} type="number" min={1} max={100} value={quantity} onChange={event => setQuantity(Number(event.target.value))} required />
          </label>
          <label className="text-sm text-slate-300 md:col-span-2">Note
            <textarea className={field} value={note} onChange={event => setNote(event.target.value)} maxLength={500} rows={2} />
          </label>
          <div className="md:col-span-2">
            <button className={button} type="submit" disabled={busy || (requesterType === 'judge' ? !judgeId : !teamId || !participantId)}>{busy ? 'Saving…' : 'Create request'}</button>
          </div>
        </form>
      </div>

      <div className={panel}>
        <h3 className="font-semibold">Organizer approval queue</h3>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <label className="text-sm text-slate-300">Organizer name
            <input className={field} value={organizer} onChange={event => setOrganizer(event.target.value)} placeholder="Who is approving requests?" />
          </label>
          <label className="text-sm text-slate-300">Fulfilled by
            <input className={field} value={fulfilledBy} onChange={event => setFulfilledBy(event.target.value)} placeholder="Hospitality volunteer name" />
          </label>
        </div>
        <div className="mt-4 space-y-3">
          {requests.length === 0 ? <p className="text-sm text-slate-500">No hospitality requests yet.</p> : requests.map(request => (
            <article key={request.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="font-medium">{request.item} · Qty {request.quantity}</p>
                  <p className="mt-1 text-xs text-slate-400">{request.requester_type === 'judge' ? 'Judge' : request.team_name || 'Participant'} · {request.requester_name} · {request.category}</p>
                  {request.note && <p className="mt-1 text-sm text-slate-400">{request.note}</p>}
                </div>
                <span className="rounded-md bg-slate-900 px-2 py-1 text-xs capitalize text-cyan-300">{request.status}</span>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {request.status === 'pending' && <>
                  <button className={button} type="button" onClick={() => void decide(request, 'approved')} disabled={busy}>Approve</button>
                  <button className={button} type="button" onClick={() => void decide(request, 'rejected')} disabled={busy}>Reject</button>
                </>}
                {request.status === 'approved' && <button className={button} type="button" onClick={() => void fulfill(request)} disabled={busy}>Mark fulfilled</button>}
                {request.status === 'fulfilled' && <span className="text-xs text-emerald-300">Fulfilled by {request.fulfilled_by || 'hospitality team'}</span>}
                {request.status === 'rejected' && <span className="text-xs text-amber-300">Rejected by {request.decided_by || 'organizer'}</span>}
              </div>
              {request.timeline?.length ? <p className="mt-2 text-xs text-slate-500">Last update: {request.timeline[request.timeline.length - 1].event.replaceAll('_', ' ')}</p> : null}
            </article>
          ))}
        </div>
      </div>
      <p className="text-xs text-slate-500">Hospitality requests are records only. Approval and fulfilment are tracked here; no calls or messages are sent.</p>
    </section>
  )
}
