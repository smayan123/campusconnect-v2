import { useEffect, useState } from 'react'
import { API_BASE_URL } from './services/api'

type PublicJudge = {
  judge_id: string
  judge_name: string
  company: string
  title: string
  submitted: boolean
  submitted_at: string | null
}

export default function JudgeCheckIn() {
  const token = window.location.pathname.split('/').filter(Boolean).pop() || ''
  const [judge, setJudge] = useState<PublicJudge | null>(null)
  const [note, setNote] = useState('')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [submissionUncertain, setSubmissionUncertain] = useState(false)

  useEffect(() => {
    let active = true
    fetch(`${API_BASE_URL}/api/public/judge-check-in/${encodeURIComponent(token)}`)
      .then(async response => {
        if (!response.ok) {
          let detail = 'This check-in link is unavailable.'
          try {
            const data = await response.json()
            if (typeof data.detail === 'string') detail = data.detail
          } catch { /* Gateways may return non-JSON error pages. */ }
          throw new Error(detail)
        }
        const data = await response.json()
        if (active) setJudge(data)
      })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Could not load check-in') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [token])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setSubmitting(true)
    setError('')
    setMessage('')
    try {
      const response = await fetch(`${API_BASE_URL}/api/public/judge-check-in/${encodeURIComponent(token)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ note }),
      })
      if (!response.ok) {
        let detail = 'Could not submit arrival.'
        try {
          const data = await response.json()
          if (typeof data.detail === 'string') detail = data.detail
        } catch {
          setSubmissionUncertain(true)
          throw new Error('Could not confirm whether your arrival was recorded. Refresh this page before trying again.')
        }
        throw new Error(detail)
      }
      const data = await response.json()
      setMessage(data.message)
      setJudge(previous => previous ? { ...previous, submitted: true, submitted_at: data.submitted_at } : previous)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not submit arrival')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <section className="w-full max-w-xl space-y-4 rounded-xl border border-slate-800 bg-slate-900 p-6">
        <p className="text-xs uppercase tracking-wider text-cyan-300">CampusConnect · Judge arrival</p>
        {loading ? <p className="text-sm text-slate-400">Loading secure check-in…</p> : judge ? <>
          <h1 className="text-2xl font-semibold">Welcome, {judge.judge_name}</h1>
          <p className="text-sm text-slate-400">{judge.company} · {judge.title}</p>
          {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
          {message && <p role="status" className="text-sm text-emerald-300">{message}</p>}
          {judge.submitted ? <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-200">
            Your arrival has been submitted. Please visit the event desk for volunteer verification and room assignment.
          </div> : <form onSubmit={submit} className="space-y-4">
            <p className="text-sm text-slate-300">Confirm that you have arrived at the venue. A volunteer will verify your arrival before your check-in is finalized and a room is assigned.</p>
            <label className="block text-sm">Note for the event team (optional)
              <textarea value={note} onChange={event => setNote(event.target.value)} maxLength={500} rows={3} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-white" />
            </label>
            <button type="submit" disabled={submitting || submissionUncertain} className="rounded-lg bg-cyan-500 px-4 py-3 text-sm font-semibold text-slate-950 disabled:opacity-50">{submitting ? 'Submitting…' : 'Confirm my arrival'}</button>
          </form>}
        </> : <p role="alert" className="text-sm text-red-300">{error || 'This check-in link is unavailable.'}</p>}
        <p className="text-xs text-slate-500">Submitting this form does not mark you present or assign a room. A volunteer must verify your arrival.</p>
      </section>
    </main>
  )
}
