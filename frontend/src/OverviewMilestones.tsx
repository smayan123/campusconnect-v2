import { useEffect, useState } from 'react'
import { apiFetch } from './services/api'

type Milestone = { id: string; title: string; day: 1 | 2; time: string }
type SetupSummary = {
  config: { timezone: string; event_start_date: string | null; milestones: Milestone[] }
  teams: number
  rooms: number
  judges: number
  organizer_contacts: number
}

function milestoneTarget(startDate: string, milestone: Milestone): Date {
  const [year, month, day] = startDate.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day + milestone.day - 1))
  const targetDate = [
    date.getUTCFullYear(),
    String(date.getUTCMonth() + 1).padStart(2, '0'),
    String(date.getUTCDate()).padStart(2, '0'),
  ].join('-')
  return new Date(`${targetDate}T${milestone.time}:00+05:30`)
}

function countdown(target: Date, now: number): string {
  const totalSeconds = Math.max(0, Math.floor((target.getTime() - now) / 1000))
  const days = Math.floor(totalSeconds / 86400)
  const hours = Math.floor((totalSeconds % 86400) / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  return days > 0
    ? `${days}d ${hours}h ${minutes}m`
    : hours > 0
      ? `${hours}h ${minutes}m ${seconds}s`
      : `${minutes}m ${seconds}s`
}

export default function OverviewMilestones({ csrfToken }: { csrfToken: string }) {
  const [summary, setSummary] = useState<SetupSummary | null>(null)
  const [now, setNow] = useState(Date.now())
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void apiFetch('/api/event/setup/summary', {}, csrfToken)
      .then(async response => {
        const data = await response.json()
        if (!response.ok) throw new Error(data.detail || 'Could not load event milestones')
        if (active) setSummary(data)
      })
      .catch(err => {
        if (active) setError(err instanceof Error ? err.message : 'Could not load event milestones')
      })
    return () => { active = false }
  }, [csrfToken])

  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(interval)
  }, [])

  const upcoming = summary?.config.event_start_date
    ? summary.config.milestones
        .map(milestone => ({ milestone, target: milestoneTarget(summary.config.event_start_date as string, milestone) }))
        .filter(item => item.target.getTime() > now)
        .sort((a, b) => a.target.getTime() - b.target.getTime())
        .slice(0, 4)
    : []

  return (
    <section className="rounded-lg border border-slate-800 bg-slate-900 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">Event overview & countdowns</h3>
          <p className="mt-1 text-sm text-slate-400">Live milestones in Asia/Kolkata time.</p>
        </div>
        {summary && <p className="text-xs text-slate-500">{summary.teams} teams · {summary.judges} judges · {summary.rooms} rooms</p>}
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
      {!summary?.config.event_start_date ? (
        <p className="mt-4 rounded-lg border border-slate-800 bg-slate-950 p-4 text-sm text-slate-400">
          Set the confirmed event start date in Event Foundation to activate the check-in, judging and milestone countdowns.
        </p>
      ) : upcoming.length === 0 ? (
        <p className="mt-4 text-sm text-slate-400">All configured milestones have passed.</p>
      ) : (
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {upcoming.map(({ milestone, target }) => (
            <div key={milestone.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
              <p className="text-sm font-medium text-slate-200">{milestone.title}</p>
              <p className="mt-1 text-xs text-slate-500">Day {milestone.day} · {milestone.time} IST</p>
              <p className="mt-3 text-xl font-semibold tabular-nums text-cyan-300">{countdown(target, now)}</p>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
