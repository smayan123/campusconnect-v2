import { useCallback, useEffect, useState } from 'react'
import { apiFetch } from './services/api'

type Milestone = { id: string; title: string; day: 1 | 2; time: string }
type SetupSummary = {
  config: { timezone: string; event_start_date: string | null; milestones: Milestone[] }
  teams: number
  rooms: number
  judges: number
  organizer_contacts: number
}
type Room = { room_number: string; floor: number; status: string; team_id: string | null }
type Judge = { id: string; name: string; email: string | null; phone: string | null; assigned_room: string | null; check_in_status: string }

const panel = 'rounded-lg border border-slate-800 bg-slate-900 p-4'
const button = 'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm hover:border-cyan-500 disabled:opacity-50'

export default function EventFoundation({ csrfToken }: { csrfToken: string }) {
  const [summary, setSummary] = useState<SetupSummary | null>(null)
  const [rooms, setRooms] = useState<Room[]>([])
  const [judges, setJudges] = useState<Judge[]>([])
  const [judgeNames, setJudgeNames] = useState<Record<string, string>>({})
  const [judgeRooms, setJudgeRooms] = useState<Record<string, string>>({})
  const [volunteerName, setVolunteerName] = useState('')
  const [eventDate, setEventDate] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [summaryResponse, roomsResponse, judgesResponse] = await Promise.all([
        apiFetch('/api/event/setup/summary', {}, csrfToken),
        apiFetch('/api/event/setup/rooms', {}, csrfToken),
        apiFetch('/api/event/setup/judges', {}, csrfToken),
      ])
      const [summaryData, roomData, judgeData] = await Promise.all([
        summaryResponse.json(), roomsResponse.json(), judgesResponse.json(),
      ])
      if (!summaryResponse.ok || !roomsResponse.ok || !judgesResponse.ok) {
        throw new Error(summaryData.detail || roomData.detail || judgeData.detail || 'Could not load event foundation')
      }
      setSummary(summaryData)
      setRooms(roomData)
      setJudges(judgeData)
      setJudgeNames(Object.fromEntries(judgeData.map((judge: Judge) => [judge.id, judge.name])))
      setJudgeRooms(Object.fromEntries(judgeData.map((judge: Judge) => [judge.id, judge.assigned_room || ''])))
      setEventDate(summaryData.config.event_start_date || '')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load event foundation')
    } finally {
      setLoading(false)
    }
  }, [csrfToken])

  useEffect(() => { void refresh() }, [refresh])

  async function seed() {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch('/api/event/setup/seed', { method: 'POST' }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not seed event foundation')
      setNotice(`Created ${data.teams} teams, ${data.participants} participants, ${data.rooms} rooms, ${data.judges} judges and ${data.organizer_contacts} organizer contacts.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not seed event foundation')
    } finally {
      setSaving(false)
    }
  }

  async function saveJudge(judge: Judge) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch(`/api/event/setup/judges/${encodeURIComponent(judge.id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: (judgeNames[judge.id] || '').trim(),
          assigned_room: judgeRooms[judge.id] || null,
        }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not save judge')
      setNotice(`${data.name} assignment saved.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save judge')
    } finally {
      setSaving(false)
    }
  }

  async function verifyJudge(judge: Judge, status: 'present' | 'absent') {
    if (!volunteerName.trim()) {
      setError('Enter the volunteer name before verifying judge attendance.')
      return
    }
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch(`/api/event/setup/judges/${encodeURIComponent(judge.id)}/check-in`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status, verifier: volunteerName.trim() }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not verify judge check-in')
      setNotice(data.incident
        ? `${judge.name} marked absent. No-show incident ${data.incident.id} added to the Incident Queue.`
        : `${judge.name} marked present by ${volunteerName.trim()}.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not verify judge check-in')
    } finally {
      setSaving(false)
    }
  }

  async function saveDate() {
    if (!summary) return
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch('/api/event/setup/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          event_start_date: eventDate || null,
          milestones: summary.config.milestones,
        }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not save event date')
      setSummary(previous => previous ? { ...previous, config: data } : previous)
      setNotice('Event date saved. Countdown milestones now have a calendar anchor.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save event date')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="space-y-4">
      <div className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Event foundation</h2>
            <p className="mt-1 text-sm text-slate-400">Persistent event setup · Asia/Kolkata · synthetic placeholder records</p>
          </div>
          <div className="flex gap-2">
            <button type="button" className={button} onClick={() => void refresh()} disabled={loading || saving}>Refresh</button>
            <button type="button" className={button} onClick={() => void seed()} disabled={saving}>{saving ? 'Working…' : 'Seed / repair demo dataset'}</button>
          </div>
        </div>
        {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
        {notice && <p role="status" className="mt-3 text-sm text-emerald-300">{notice}</p>}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ['Teams', summary?.teams ?? '—'],
            ['Rooms', summary?.rooms ?? '—'],
            ['Judges', summary?.judges ?? '—'],
            ['Organizer contacts', summary?.organizer_contacts ?? '—'],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
              <p className="text-xs text-slate-400">{label}</p>
              <p className="mt-1 text-2xl font-semibold">{loading ? '…' : value}</p>
            </div>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <label className="text-sm text-slate-300">Event start date
            <input type="date" value={eventDate} onChange={event => setEventDate(event.target.value)}
              className="mt-1 block rounded-lg border border-slate-700 bg-slate-950 p-2 text-white" />
          </label>
          <button type="button" className={button} onClick={() => void saveDate()} disabled={saving || !summary}>Save event date</button>
          <p className="text-xs text-slate-500">Leave unset until the official date is confirmed. All milestones use IST.</p>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <div className={panel}>
          <h3 className="mb-2 font-semibold">Room inventory</h3>
          <p className="mb-3 text-xs text-slate-500">101–135 and 201–235. First 50 rooms are uniquely assigned; 20 remain spare.</p>
          <div className="max-h-72 overflow-auto">
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0 bg-slate-900 text-xs text-slate-400"><tr><th className="py-2">Room</th><th>Floor</th><th>Assignment</th></tr></thead>
              <tbody>{rooms.map(room => <tr key={room.room_number} className="border-t border-slate-800">
                <td className="py-2">{room.room_number}</td><td>{room.floor}</td>
                <td className={room.team_id ? 'text-cyan-300' : 'text-slate-500'}>{room.team_id || 'Available'}</td>
              </tr>)}</tbody>
            </table>
          </div>
        </div>
        <div className={panel}>
          <h3 className="mb-2 font-semibold">Judge directory</h3>
          <p className="mb-3 text-xs text-slate-500">Synthetic placeholders only. Add real judge details after the roster is confirmed.</p>
          <label className="mb-3 block text-sm text-slate-300">Volunteer name
            <input value={volunteerName} onChange={event => setVolunteerName(event.target.value)} placeholder="Name of volunteer verifying check-in" className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-2 text-white" />
          </label>
          <div className="space-y-2">
            {judges.map(judge => <div key={judge.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="text-xs text-slate-400">Judge name
                  <input value={judgeNames[judge.id] ?? judge.name} onChange={event => setJudgeNames(old => ({ ...old, [judge.id]: event.target.value }))} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 p-2 text-sm text-white" />
                </label>
                <label className="text-xs text-slate-400">Assigned room
                  <select value={judgeRooms[judge.id] ?? ''} onChange={event => setJudgeRooms(old => ({ ...old, [judge.id]: event.target.value }))} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 p-2 text-sm text-white">
                    <option value="">Unassigned</option>
                    {rooms.map(room => <option key={room.room_number} value={room.room_number}>{room.room_number}</option>)}
                  </select>
                </label>
              </div>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs text-slate-400">Check-in: {judge.check_in_status}</span>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className={button} onClick={() => void saveJudge(judge)} disabled={saving || !(judgeNames[judge.id] || '').trim()}>Save assignment</button>
                  <button type="button" className={button} onClick={() => void verifyJudge(judge, 'present')} disabled={saving || judge.check_in_status === 'present'}>Verify present</button>
                  <button type="button" className={button} onClick={() => void verifyJudge(judge, 'absent')} disabled={saving || judge.check_in_status === 'absent'}>Mark absent</button>
                </div>
              </div>
            </div>)}
            {!loading && judges.length === 0 && <p className="text-sm text-slate-500">No judges seeded yet.</p>}
          </div>
        </div>
      </div>
      <p className="text-xs text-slate-500">Participant names and judge names are placeholders. All 200 participants start as unchecked; nobody is pre-marked present or missing. No real phone calls or messages are sent.</p>
    </section>
  )
}
