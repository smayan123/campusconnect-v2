import { useCallback, useEffect, useState } from 'react'
import { apiFetch } from './services/api'

type Participant = { id: string; name: string; status?: string; phone?: string | null }
type Team = { id: string; name: string; room?: string; participants: Participant[] }
type Volunteer = { id: string; name: string; role: string; phone?: string | null }
type Judge = { id: string; name: string; company: string; title: string; assigned_room: string | null; check_in_status: string }
type Tab = 'Participants' | 'Judges' | 'Volunteers'
const panel = 'rounded-lg border border-slate-800 bg-slate-900 p-4'
const button = 'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm hover:border-cyan-500 disabled:opacity-50'

export default function Datasets({ csrfToken }: { csrfToken: string }) {
  const [tab, setTab] = useState<Tab>('Participants')
  const [teams, setTeams] = useState<Team[]>([])
  const [volunteers, setVolunteers] = useState<Volunteer[]>([])
  const [judges, setJudges] = useState<Judge[]>([])
  const [name, setName] = useState('')
  const [role, setRole] = useState('Event volunteer')
  const [phone, setPhone] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [teamResponse, volunteerResponse, judgeResponse] = await Promise.all([
        apiFetch('/api/event/teams?limit=200&offset=0', {}, csrfToken),
        apiFetch('/api/event/setup/volunteers', {}, csrfToken),
        apiFetch('/api/event/setup/judges', {}, csrfToken),
      ])
      const [teamData, volunteerData, judgeData] = await Promise.all([teamResponse.json(), volunteerResponse.json(), judgeResponse.json()])
      if (!teamResponse.ok || !volunteerResponse.ok || !judgeResponse.ok) throw new Error(teamData.detail || volunteerData.detail || judgeData.detail || 'Could not load datasets')
      setTeams(teamData); setVolunteers(volunteerData); setJudges(judgeData)
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not load datasets') }
    finally { setLoading(false) }
  }, [csrfToken])

  useEffect(() => { void refresh() }, [refresh])

  async function addVolunteer() {
    if (!name.trim()) { setError('Enter the volunteer name.'); return }
    setSaving(true); setError(''); setNotice('')
    try {
      const response = await apiFetch('/api/event/setup/volunteers', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name.trim(), role, phone: phone.trim() || null }) }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not add volunteer')
      setName(''); setPhone(''); setNotice('Volunteer added to the directory.'); await refresh()
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not add volunteer') }
    finally { setSaving(false) }
  }

  async function removeVolunteer(id: string) {
    if (!window.confirm('Remove this volunteer from the directory?')) return
    setSaving(true); setError(''); setNotice('')
    try {
      const response = await apiFetch('/api/event/setup/volunteers/' + encodeURIComponent(id), { method: 'DELETE' }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not remove volunteer')
      setNotice('Volunteer removed.'); await refresh()
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not remove volunteer') }
    finally { setSaving(false) }
  }

  const participants = teams.flatMap(team => team.participants.map(person => ({ ...person, team: team.name, teamId: team.id, room: team.room || 'Unassigned' })))
  return <section className="space-y-4">
    <div className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-lg font-semibold">Event datasets</h2><p className="mt-1 text-sm text-slate-400">Manage participant, judge and volunteer records separately. Demo participant records are synthetic.</p></div><button type="button" className={button} onClick={() => void refresh()} disabled={loading || saving}>Refresh datasets</button></div>
      {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}{notice && <p role="status" className="mt-3 text-sm text-emerald-300">{notice}</p>}
      <div className="mt-4 flex flex-wrap gap-2">{(['Participants','Judges','Volunteers'] as Tab[]).map(item => <button type="button" key={item} onClick={() => setTab(item)} className={tab === item ? 'rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950' : button}>{item}{item === 'Participants' ? ' · ' + participants.length : item === 'Volunteers' ? ' · ' + volunteers.length : ''}</button>)}</div>
    </div>
    {tab === 'Participants' && <div className={panel}><div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Participants</h3><span className="text-xs text-slate-500">{teams.length} teams · {participants.length} participants</span></div><div className="max-h-[560px] overflow-auto"><table className="w-full text-left text-sm"><thead className="sticky top-0 bg-slate-900 text-xs text-slate-400"><tr><th className="p-2">Participant</th><th>Team</th><th>Team ID</th><th>Room</th><th>Attendance</th></tr></thead><tbody>{participants.map(person => <tr key={person.id} className="border-t border-slate-800"><td className="p-2">{person.name}</td><td>{person.team}</td><td className="text-slate-400">{person.teamId}</td><td>{person.room}</td><td><span className="rounded bg-slate-800 px-2 py-1 text-xs">{person.status || 'unchecked'}</span></td></tr>)}</tbody></table>{!loading && participants.length === 0 && <p className="p-4 text-sm text-slate-500">No participant records yet. Seed the event foundation from Event Intelligence.</p>}</div></div>}
    {tab === 'Judges' && <div className={panel}><div className="mb-3 flex items-center justify-between"><h3 className="font-semibold">Judges</h3><span className="text-xs text-slate-500">{judges.length} records</span></div><div className="overflow-auto"><table className="w-full text-left text-sm"><thead className="bg-slate-900 text-xs text-slate-400"><tr><th className="p-2">Judge</th><th>Company / role</th><th>Assigned room</th><th>Check-in</th></tr></thead><tbody>{judges.map(judge => <tr key={judge.id} className="border-t border-slate-800"><td className="p-2"><span className="font-medium">{judge.name}</span><span className="block text-xs text-slate-500">{judge.id}</span></td><td>{judge.company} · {judge.title}</td><td>{judge.assigned_room || 'Pending verification'}</td><td><span className="rounded bg-slate-800 px-2 py-1 text-xs">{judge.check_in_status}</span></td></tr>)}</tbody></table>{!loading && judges.length === 0 && <p className="p-4 text-sm text-slate-500">No judge records yet. Seed the event foundation from this page’s Event Foundation panel.</p>}</div><p className="mt-3 text-xs text-slate-500">Use the Event Foundation panel below to edit judge names, generate check-in links and verify attendance.</p></div>}
    {tab === 'Volunteers' && <div className={panel}><h3 className="font-semibold">Volunteer directory</h3><div className="mt-3 grid gap-2 md:grid-cols-4"><input aria-label="Volunteer name" value={name} onChange={event => setName(event.target.value)} placeholder="Volunteer name" className="rounded-lg border border-slate-700 bg-slate-950 p-2 text-sm"/><input aria-label="Volunteer role" value={role} onChange={event => setRole(event.target.value)} placeholder="Role" className="rounded-lg border border-slate-700 bg-slate-950 p-2 text-sm"/><input aria-label="Volunteer phone" value={phone} onChange={event => setPhone(event.target.value)} placeholder="Phone (optional)" className="rounded-lg border border-slate-700 bg-slate-950 p-2 text-sm"/><button type="button" className={button} onClick={() => void addVolunteer()} disabled={saving}>Add volunteer</button></div><div className="mt-4 space-y-2">{volunteers.map(person => <div key={person.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950 p-3"><div><p className="font-medium">{person.name}</p><p className="mt-1 text-xs text-slate-400">{person.role}{person.phone ? ' · ' + person.phone : ''}</p></div><button type="button" className={button} onClick={() => void removeVolunteer(person.id)} disabled={saving}>Remove</button></div>)}{!loading && volunteers.length === 0 && <p className="text-sm text-slate-500">No volunteers added yet.</p>}</div></div>}
  </section>
}
