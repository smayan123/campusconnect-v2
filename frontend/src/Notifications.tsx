import { useCallback, useEffect, useState } from 'react'
import { apiFetch } from './services/api'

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
type SystemNotification = {
  id: string
  title: string
  message: string
  status: string
  severity: string
  team_name?: string | null
  created_at: string
}
type HospitalityRequest = {
  id: string
  requester_name: string
  requester_type: string
  team_name?: string | null
  item: string
  quantity: number
  status: string
  updated_at: string
}
type FeedItem = {
  id: string
  team: string
  reason: string
  status: string
  delivery: string
  detail: string
  needsAttention: boolean
  acknowledgeId?: string
}

async function readAll<T>(path: string, csrfToken: string, signal: AbortSignal): Promise<T[]> {
  const items: T[] = []
  for (let offset = 0; ; offset += 200) {
    const response = await apiFetch(`${path}?limit=200&offset=${offset}`, { signal }, csrfToken)
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || `Could not load notifications (${response.status})`)
    if (!Array.isArray(data)) throw new Error('Unexpected notification response')
    items.push(...data as T[])
    if (data.length < 200) return items
  }
}

function Notifications({ csrfToken }: { csrfToken: string }) {
  const [items, setItems] = useState<FeedItem[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [filter, setFilter] = useState<'all' | 'attention'>('all')
  const load = useCallback(async (signal: AbortSignal) => {
    setLoading(true)
    setError('')
    try {
      const [rooms, incidents, dispatches, systemNotifications, hospitality] = await Promise.all([
        readAll<RoomChange>('/api/event/room-changes', csrfToken, signal),
        readAll<Incident>('/api/event/incidents', csrfToken, signal),
        readAll<Dispatch>('/api/event/dispatches', csrfToken, signal),
        readAll<SystemNotification>('/api/event/setup/notifications', csrfToken, signal),
        readAll<HospitalityRequest>('/api/event/setup/hospitality/requests', csrfToken, signal),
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
      const systemItems: FeedItem[] = systemNotifications.map(notification => ({
        id: `system:${notification.id}`,
        team: notification.team_name || 'Event operations',
        reason: notification.title,
        status: notification.status === 'resolved'
          ? 'Resolved'
          : notification.status === 'acknowledged'
          ? 'Acknowledged'
          : 'Needs attention',
        delivery: 'In-app alert',
        detail: `${notification.message} · ${notification.created_at}`,
        needsAttention: notification.status === 'open',
        acknowledgeId: notification.status === 'open' ? notification.id : undefined,
      }))
      const hospitalityItems: FeedItem[] = hospitality.map(request => ({
        id: `hospitality:${request.id}`,
        team: request.team_name || request.requester_type,
        reason: `${request.item} · Qty ${request.quantity} · ${request.requester_name}`,
        status: request.status,
        delivery: 'Organizer approval workflow',
        detail: `Updated ${request.updated_at}`,
        needsAttention: request.status === 'pending' || request.status === 'approved',
      }))
      setItems([...roomItems, ...dispatchItems, ...systemItems, ...hospitalityItems])
    } catch (err) {
      if (!signal.aborted) {
        setItems([])
        setError(err instanceof Error ? err.message : 'Could not load notifications')
      }
    } finally {
      if (!signal.aborted) setLoading(false)
    }
  }, [csrfToken])

  useEffect(() => {
    const controller = new AbortController()
    setItems([])
    setError('')
    void load(controller.signal)
    const timer = window.setInterval(() => void load(controller.signal), 8000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [load, refresh])

  const acknowledge = async (notificationId: string) => {
    try {
      const response = await apiFetch(
        `/api/event/setup/notifications/${notificationId}/acknowledge`,
        { method: 'POST' },
        csrfToken,
      )
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not acknowledge notification')
      setRefresh(value => value + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not acknowledge notification')
    }
  }

  const visible = items.filter(item => filter === 'all' || item.needsAttention)
  return (
    <section className="space-y-4 rounded-lg border border-slate-800 bg-slate-900 p-5">
      <h2 className="text-xl font-semibold">Notifications</h2>
      <p className="text-sm text-slate-400">Event alerts, room updates, participant dispatch activity and hospitality approvals. Simulated attempts do not confirm calls or SMS delivery.</p>
      <div className="flex flex-wrap gap-3">
        <button type="button" onClick={() => setRefresh(n => n + 1)} disabled={loading}
          className="rounded-lg border border-slate-700 px-3 py-2">Refresh</button>
        <select aria-label="Filter notifications" value={filter} onChange={e => setFilter(e.target.value as 'all' | 'attention')}
          className="rounded-lg border border-slate-700 bg-slate-950 p-2">
          <option value="all">All activity</option><option value="attention">Needs attention</option>
        </select>
      </div>
      {error && <p role="alert" className="text-red-300">{error}</p>}
      {loading && <p role="status">Loading activity…</p>}
      {!loading && !error && visible.length === 0 && <p className="text-sm text-slate-400">No matching activity.</p>}
      <div className="space-y-3">{visible.map(item => (
        <article key={item.id} className="rounded-lg border border-slate-800 bg-slate-950 p-4">
          <h3 className="font-semibold text-cyan-300">{item.team}</h3>
          <p className="text-sm">{item.reason}</p>
          <p className="mt-1 text-sm text-slate-300">{item.status} · {item.delivery}</p>
          <p className="mt-1 text-xs text-slate-400">{item.detail}</p>
          {item.acknowledgeId && (
            <button
              type="button"
              onClick={() => void acknowledge(item.acknowledgeId!)}
              className="mt-3 rounded-lg border border-cyan-700 px-3 py-2 text-xs text-cyan-300 hover:bg-cyan-950"
            >
              Acknowledge
            </button>
          )}
        </article>
      ))}</div>
    </section>
  )
}
export default Notifications
