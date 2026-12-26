import { useCallback, useEffect, useState } from 'react'
import { API_BASE_URL } from './services/api'

type RoomChange = {
  id: string
  old_room: string
  new_room: string
  reason: string
  dispatches: Array<{
    id: string
    team_name: string
    message: string
    status: string
    acknowledged_by?: string
    acknowledged_at?: string
  }>
}
type Incident = { id: string; team_name: string; description: string; status: string }
type Dispatch = {
  id: string
  incident_id: string
  participant_name: string
  status: string
  timeline: Array<{ event: string; at: string; message?: string }>
}
type FeedItem = {
  id: string
  team: string
  reason: string
  status: string
  delivery: string
  detail: string
  needsAttention: boolean
}

async function readAll<T>(path: string, token: string, signal: AbortSignal): Promise<T[]> {
  const items: T[] = []
  for (let offset = 0; ; offset += 200) {
    const response = await fetch(`${API_BASE_URL}${path}?limit=200&offset=${offset}`, {
      headers: { 'X-Organizer-Token': token },
      signal,
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || `Could not load notifications (${response.status})`)
    if (!Array.isArray(data)) throw new Error('Unexpected notification response')
    items.push(...data as T[])
    if (data.length < 200) return items
  }
}

function Notifications({ organizerToken, setOrganizerToken }: {
  organizerToken: string
  setOrganizerToken: (value: string) => void
}) {
  const [items, setItems] = useState<FeedItem[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [filter, setFilter] = useState<'all' | 'attention'>('all')
  const load = useCallback(async (signal: AbortSignal) => {
    const token = organizerToken.trim()
    if (!token) return
    setLoading(true)
    setError('')
    try {
      const [rooms, incidents, dispatches] = await Promise.all([
        readAll<RoomChange>('/api/event/room-changes', token, signal),
        readAll<Incident>('/api/event/incidents', token, signal),
        readAll<Dispatch>('/api/event/dispatches', token, signal),
      ])
      if (signal.aborted) return
      const roomItems: FeedItem[] = rooms.flatMap(change => change.dispatches.map(d => ({
        id: `room:${change.id}:${d.id}`,
        team: d.team_name,
        reason: change.reason,
        status: d.status === 'acknowledged' ? 'Acknowledged' : 'Awaiting acknowledgement',
        delivery: 'Demo record only',
        detail: `${change.old_room} → ${change.new_room} · ${d.message}${d.acknowledged_by ? ` · ${d.acknowledged_by}` : ''}${d.acknowledged_at ? ` · ${d.acknowledged_at}` : ''}`,
        needsAttention: d.status !== 'acknowledged',
      })))
      const incidentMap = new Map(incidents.map(i => [i.id, i]))
      const dispatchItems: FeedItem[] = dispatches.map(d => {
        const incident = incidentMap.get(d.incident_id)
        const last = d.timeline?.[d.timeline.length - 1]
        return {
          id: `dispatch:${d.id}`,
          team: incident?.team_name || d.incident_id,
          reason: incident?.description || 'Participant dispatch',
          status: d.status.replaceAll('_', ' '),
          delivery: 'Dispatch record (not proof of delivery)',
          detail: `${d.participant_name}${last?.message ? ` · ${last.message}` : ''}${last?.at ? ` · ${last.at}` : ''}`,
          needsAttention: ['needs_help', 'needs_clarification', 'queued', 'pending', 'contact_pending'].includes(d.status),
        }
      })
      setItems([...roomItems, ...dispatchItems])
    } catch (err) {
      if (!signal.aborted) {
        setItems([])
        setError(err instanceof Error ? err.message : 'Could not load notifications')
      }
    } finally {
      if (!signal.aborted) setLoading(false)
    }
  }, [organizerToken])

  useEffect(() => {
    const controller = new AbortController()
    setItems([])
    setError('')
    if (!organizerToken.trim()) { setLoading(false); return () => controller.abort() }
    void load(controller.signal)
    const timer = window.setInterval(() => void load(controller.signal), 8000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [load, refresh, organizerToken])

  const visible = items.filter(item => filter === 'all' || item.needsAttention)
  return (
    <section className="space-y-4 rounded-lg border border-slate-800 bg-slate-900 p-5">
      <h2 className="text-xl font-semibold">Notifications</h2>
      <p className="text-sm text-slate-400">Team room updates and participant dispatch activity. Demo records do not confirm calls or SMS delivery.</p>
      {!organizerToken.trim() && <label className="block text-sm">Organizer access token
        <input type="password" autoComplete="off" value={organizerToken} onChange={e => setOrganizerToken(e.target.value)}
          className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 p-2" />
      </label>}
      <div className="flex flex-wrap gap-3">
        <button type="button" onClick={() => setRefresh(n => n + 1)} disabled={!organizerToken.trim() || loading}
          className="rounded-lg border border-slate-700 px-3 py-2">Refresh</button>
        <select aria-label="Filter notifications" value={filter} onChange={e => setFilter(e.target.value as 'all' | 'attention')}
          className="rounded-lg border border-slate-700 bg-slate-950 p-2">
          <option value="all">All activity</option><option value="attention">Needs attention</option>
        </select>
      </div>
      {error && <p role="alert" className="text-red-300">{error}</p>}
      {loading && <p role="status">Loading activity…</p>}
      {!loading && !error && visible.length === 0 && <p className="text-sm text-slate-400">{organizerToken.trim() ? 'No matching activity.' : 'Enter your organizer token to view activity.'}</p>}
      <div className="space-y-3">{visible.map(item => (
        <article key={item.id} className="rounded-lg border border-slate-800 bg-slate-950 p-4">
          <h3 className="font-semibold text-cyan-300">{item.team}</h3>
          <p className="text-sm">{item.reason}</p>
          <p className="mt-1 text-sm text-slate-300">{item.status} · {item.delivery}</p>
          <p className="mt-1 text-xs text-slate-400">{item.detail}</p>
        </article>
      ))}</div>
    </section>
  )
}
export default Notifications
