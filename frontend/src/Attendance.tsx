import { useEffect, useState } from 'react'
import { API_BASE_URL } from './services/api'

type Team = { id: string; team: string; status: string; eta_minutes: number | null }
export default function Attendance() {
  const leaderId = new URLSearchParams(window.location.search).get('team')
  const [teams, setTeams] = useState<Team[]>([])
  const [name, setName] = useState('')
  const [eta, setEta] = useState('20')
  const [error, setError] = useState('')
  async function request(path: string, body?: object) {
    const res = await fetch(`${API_BASE_URL}/api/attendance${path}`, body ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    } : undefined)
    if (!res.ok) throw new Error('Attendance request failed')
    return res.json()
  }
  async function refresh() {
    try { setTeams(await request('')); setError('') }
    catch (e) { setError(String(e)) }
  }
  useEffect(() => { void refresh() }, [])
  async function act(path: string, body: object) {
    try { await request(path, body); await refresh() }
    catch (e) { setError(String(e)) }
  }
  const visible = leaderId ? teams.filter(t => t.id === leaderId) : teams
  return <section className="space-y-4 p-4">
    <h2 className="text-xl font-semibold">{leaderId ? 'Team check-in' : 'Team attendance'}</h2>
    {error && <p role="alert">{error}</p>}
    {!leaderId && <form onSubmit={e => { e.preventDefault(); void act('', {team: name}) }}>
      <input required value={name} onChange={e => setName(e.target.value)} placeholder="Team name" className="border p-2" />
      <button className="p-2">Create team</button>
    </form>}
    {leaderId && visible.length === 0 && <p>Team not found or loading.</p>}
    {visible.map(t => <div key={t.id} className="border rounded p-3 space-y-2">
      <p>{t.team} — {t.status}{t.eta_minutes ? ` (${t.eta_minutes} min)` : ''}</p>
      {leaderId ? t.status !== 'Verified present' && <>
        <button onClick={() => void act('/'+t.id+'/report', {status:'Arrived'})}>Report arrival</button>
        <div><input type="number" min="1" max="1440" value={eta} onChange={e => setEta(e.target.value)} className="border w-20" />
        <button onClick={() => void act('/'+t.id+'/report', {status:'Delayed', eta_minutes:Number(eta)})}>Report ETA (minutes)</button></div>
      </> : <>
        <a className="underline" href={`?team=${t.id}`} target="_blank" rel="noreferrer">Leader check-in link</a>
        {t.status === 'Arrival reported' && <button onClick={() => void act('/'+t.id+'/verify', {})}>Verify actual arrival</button>}
      </>}
    </div>)}
    <button onClick={() => void refresh()}>Refresh</button>
  </section>
}
