import { useEffect, useState } from 'react'
import { API_BASE_URL, apiFetch } from './services/api'

type Participant = { id: string; name: string; status: string; checked_in_at?: string | null }
type Team = { id: string; name: string; room?: string; leader_check_in?: { leader_name: string; arrived: boolean; submitted_at: string; reported_participant_ids: string[]; note: string } | null; participants: Participant[] }
type PublicTeam = { team_id: string; team_name: string; participants: Array<{ id: string; name: string }>; submitted: boolean }

const panel = 'rounded-lg border border-slate-800 bg-slate-900 p-4'
const button = 'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm hover:border-cyan-500 disabled:opacity-50'

export default function TeamCheckIn({ csrfToken }: { csrfToken: string }) {
  const token = window.location.pathname.startsWith('/team-check-in/')
    ? window.location.pathname.split('/').filter(Boolean).pop() || ''
    : ''
  const [teams, setTeams] = useState<Team[]>([])
  const [publicTeam, setPublicTeam] = useState<PublicTeam | null>(null)
  const [leaderName, setLeaderName] = useState('')
  const [arrived, setArrived] = useState(true)
  const [reported, setReported] = useState<string[]>([])
  const [note, setNote] = useState('')
  const [verifier, setVerifier] = useState('')
  const [links, setLinks] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function refresh() {
    const response = await apiFetch('/api/event/check-in/teams', {}, csrfToken)
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || 'Could not load check-in roster')
    setTeams(data)
  }

  useEffect(() => {
    if (token) {
      fetch(`${API_BASE_URL}/api/public/team-check-in/${encodeURIComponent(token)}`)
        .then(async response => {
          const data = await response.json()
          if (!response.ok) throw new Error(data.detail || 'Invalid check-in link')
          setPublicTeam(data)
          setLeaderName(data.participants[0]?.name || '')
        })
        .catch(err => setError(err instanceof Error ? err.message : 'Could not load team'))
      return
    }
    void refresh().catch(err => setError(err instanceof Error ? err.message : 'Could not load roster'))
  }, [token, csrfToken])

  async function createLink(teamId: string) {
    setBusy(teamId); setError(''); setNotice('')
    try {
      const response = await apiFetch(`/api/event/check-in/${teamId}/link`, { method: 'POST' }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not create link')
      const url = `${window.location.origin}/team-check-in/${data.token}`
      setLinks(previous => ({ ...previous, [teamId]: url }))
      setNotice(`A new private check-in link was generated for ${teamId}. The previous link is now invalid.`)
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not create link') }
    finally { setBusy('') }
  }

  async function verify(teamId: string, participantId: string, status: 'present' | 'absent') {
    if (!verifier.trim()) { setError('Enter the volunteer name before verifying attendance.'); return }
    setBusy(participantId); setError(''); setNotice('')
    try {
      const response = await apiFetch(`/api/event/check-in/${teamId}/verify`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ participant_id: participantId, status, verifier }),
      }, csrfToken)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not verify attendance')
      setNotice(data.incident
        ? `${participantId} marked absent. Incident ${data.incident.id} created and added to the Incident Queue; outreach still requires organizer approval.`
        : `${participantId} marked ${status} by ${verifier}.`)
      await refresh()
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not verify attendance') }
    finally { setBusy('') }
  }

  async function submitLeaderCheckIn(event: React.FormEvent) {
    event.preventDefault()
    if (!publicTeam) return
    setBusy('submit'); setError(''); setNotice('')
    try {
      const response = await fetch(`${API_BASE_URL}/api/public/team-check-in/${encodeURIComponent(token)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ leader_name: leaderName, arrived, reported_participant_ids: reported, note }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not submit check-in')
      setNotice(data.message)
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not submit check-in') }
    finally { setBusy('') }
  }

  if (token) return (
    <main className="grid min-h-screen place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <form onSubmit={submitLeaderCheckIn} className="w-full max-w-xl space-y-4 rounded-xl border border-slate-800 bg-slate-900 p-6">
        <p className="text-xs uppercase tracking-wider text-cyan-300">CampusConnect · Team arrival</p>
        <h1 className="text-2xl font-semibold">{publicTeam?.team_name || 'Team check-in'}</h1>
        <p className="text-sm text-slate-400">Submit your team's arrival and report which members are with you. This does not mark anyone present; a volunteer must verify each participant.</p>
        {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
        {notice && <p role="status" className="text-sm text-emerald-300">{notice}</p>}
        {publicTeam && <>
          <label className="block text-sm">Team leader name<input required value={leaderName} onChange={e => setLeaderName(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-3" /></label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={arrived} onChange={e => setArrived(e.target.checked)} /> Our team has arrived at the venue</label>
          <fieldset className="space-y-2"><legend className="mb-2 text-sm font-medium">Members currently with you (report only)</legend>
            {publicTeam.participants.map(person => <label key={person.id} className="flex items-center gap-2 rounded-lg border border-slate-800 p-3 text-sm"><input type="checkbox" checked={reported.includes(person.id)} onChange={e => setReported(old => e.target.checked ? [...old, person.id] : old.filter(id => id !== person.id))} />{person.name}</label>)}
          </fieldset>
          <label className="block text-sm">Note (optional)<textarea value={note} onChange={e => setNote(e.target.value)} maxLength={500} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-3" /></label>
          <button className={button} disabled={busy === 'submit' || !publicTeam}>{busy === 'submit' ? 'Submitting…' : 'Submit team check-in'}</button>
        </>}
      </form>
    </main>
  )

  return <section className="space-y-4">
    <div className={panel}>
      <h2 className="text-lg font-semibold">Team check-in</h2>
      <p className="mt-1 text-sm text-slate-400">Generate private leader links, review arrival submissions and verify each participant manually.</p>
      <label className="mt-3 block max-w-sm text-sm">Volunteer name<input value={verifier} onChange={e => setVerifier(e.target.value)} placeholder="Enter your name before verifying" className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-2" /></label>
      {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
      {notice && <p role="status" className="mt-3 text-sm text-emerald-300">{notice}</p>}
    </div>
    {teams.map(team => <div key={team.id} className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-2"><div><h3 className="font-semibold">{team.name}</h3><p className="text-xs text-slate-500">{team.id} · Room {team.room || 'Unassigned'}</p></div>
        <button className={button} disabled={busy === team.id} onClick={() => void createLink(team.id)}>{busy === team.id ? 'Generating…' : 'Generate leader link'}</button>
      </div>
      {links[team.id] && <div className="mt-2 break-all text-xs text-cyan-300"><a href={links[team.id]} target="_blank" rel="noreferrer">{links[team.id]}</a></div>}
      <p className="mt-2 text-xs text-slate-400">{team.leader_check_in ? `Leader submission: ${team.leader_check_in.arrived ? 'Arrived' : 'Not arrived'} · ${new Date(team.leader_check_in.submitted_at).toLocaleString()}` : 'Awaiting leader submission'}</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">{team.participants.map(person => <div key={person.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
        <div className="flex items-center justify-between gap-2"><span className="text-sm">{person.name}</span><span className="text-xs text-slate-400">{person.status}</span></div>
        <div className="mt-2 flex gap-2"><button className={button} disabled={busy === person.id || person.status === 'present'} onClick={() => void verify(team.id, person.id, 'present')}>Verify present</button><button className={button} disabled={busy === person.id || person.status === 'absent'} onClick={() => void verify(team.id, person.id, 'absent')}>Mark absent</button></div>
      </div>)}</div>
    </div>)}
  </section>
}
