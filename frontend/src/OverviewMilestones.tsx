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
type OperationsSummary = {
  participants_present: number
  participants_absent: number
  participants_unchecked: number
  judges_present: number
  judges_absent: number
  judges_unchecked: number
  hospitality_pending: number
  hospitality_approved: number
  open_incidents: number
  room_changes_pending: number
}

const DEFAULT_EVENT_TIME_ZONE = 'Asia/Kolkata'
const formatterCache = new Map<string, Intl.DateTimeFormat>()

function effectiveTimeZone(timeZone: string | null | undefined): string {
  const requested = timeZone?.trim() || DEFAULT_EVENT_TIME_ZONE
  try {
    if (!formatterCache.has(requested)) {
      formatterCache.set(requested, new Intl.DateTimeFormat('en-GB', { timeZone: requested }))
    }
    return requested
  } catch {
    if (!formatterCache.has(DEFAULT_EVENT_TIME_ZONE)) {
      formatterCache.set(
        DEFAULT_EVENT_TIME_ZONE,
        new Intl.DateTimeFormat('en-GB', { timeZone: DEFAULT_EVENT_TIME_ZONE }),
      )
    }
    return DEFAULT_EVENT_TIME_ZONE
  }
}

function formatterFor(timeZone: string): Intl.DateTimeFormat {
  const cached = formatterCache.get(timeZone)
  if (cached) return cached
  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
  formatterCache.set(timeZone, formatter)
  return formatter
}

function milestoneTarget(startDate: string, milestone: Milestone, timeZone: string): Date {
  const [year, month, day] = startDate.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day + milestone.day - 1))
  const [hour, minute] = milestone.time.split(':').map(Number)
  const desiredUtc = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate(), hour, minute)
  const formatter = formatterFor(effectiveTimeZone(timeZone))
  let guess = desiredUtc
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const parts = formatter.formatToParts(new Date(guess))
    const values = Object.fromEntries(parts.map(part => [part.type, part.value]))
    const representedUtc = Date.UTC(
      Number(values.year), Number(values.month) - 1, Number(values.day),
      Number(values.hour), Number(values.minute),
    )
    guess = desiredUtc - (representedUtc - guess)
  }
  return new Date(guess)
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
  const [operations, setOperations] = useState<OperationsSummary | null>(null)
  const [now, setNow] = useState(Date.now())
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const [setupResponse, operationsResponse] = await Promise.all([
          apiFetch('/api/event/setup/summary', {}, csrfToken),
          apiFetch('/api/event/summary', {}, csrfToken),
        ])
        const [setupData, operationsData] = await Promise.all([
          setupResponse.json(), operationsResponse.json(),
        ])
        if (!setupResponse.ok || !operationsResponse.ok) {
          throw new Error(setupData.detail || operationsData.detail || 'Could not load event overview')
        }
        if (active) {
          setSummary(setupData)
          setOperations(operationsData)
          setError('')
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : 'Could not load event overview')
      }
    }
    void load()
    const interval = window.setInterval(() => void load(), 15000)
    return () => { active = false; window.clearInterval(interval) }
  }, [csrfToken])

  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(interval)
  }, [])

  const timeZone = effectiveTimeZone(summary?.config.timezone)

  const upcoming = summary?.config.event_start_date
    ? summary.config.milestones
        .map(milestone => ({ milestone, target: milestoneTarget(summary.config.event_start_date as string, milestone, timeZone) }))
        .filter(item => item.target.getTime() > now)
        .sort((a, b) => a.target.getTime() - b.target.getTime())
        .slice(0, 4)
    : []

  return (
    <section className="rounded-lg border border-slate-800 bg-slate-900 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">Event overview & countdowns</h3>
          <p className="mt-1 text-sm text-slate-400">Live milestones in {timeZone}.</p>
        </div>
        {summary && <p className="text-xs text-slate-500">{summary.teams} teams · {summary.judges} judges · {summary.rooms} rooms</p>}
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
      {operations && (
        <div className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <p className="text-xs text-slate-500">Participant attendance</p>
            <p className="mt-1 text-sm text-slate-200">{operations.participants_present} present · {operations.participants_absent} absent</p>
            <p className="text-xs text-slate-500">{operations.participants_unchecked} not yet verified</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <p className="text-xs text-slate-500">Judge check-in</p>
            <p className="mt-1 text-sm text-slate-200">{operations.judges_present} present · {operations.judges_absent} absent</p>
            <p className="text-xs text-slate-500">{operations.judges_unchecked} not yet verified</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <p className="text-xs text-slate-500">Open incidents</p>
            <p className="mt-1 text-xl font-semibold text-cyan-300">{operations.open_incidents}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <p className="text-xs text-slate-500">Hospitality · Room changes</p>
            <p className="mt-1 text-sm text-slate-200">{operations.hospitality_pending} pending hospitality</p>
            <p className="text-xs text-slate-500">{operations.room_changes_pending} room changes pending</p>
          </div>
        </div>
      )}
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
              <p className="mt-1 text-xs text-slate-500">Day {milestone.day} · {milestone.time} {timeZone}</p>
              <p className="mt-3 text-xl font-semibold tabular-nums text-cyan-300">{countdown(target, now)}</p>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
