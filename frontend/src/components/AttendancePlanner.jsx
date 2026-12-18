import { useState } from 'react'
import { CalendarClock, ShieldAlert, ShieldCheck, TriangleAlert } from 'lucide-react'
import { Badge, Card, cx } from './ui'

// Status → label, tone, icon. Icon + text always accompany the colour.
const ST = {
  safe: { label: 'On track', tone: 'green', icon: ShieldCheck, bar: 'bg-emerald-500' },
  borderline: { label: 'Borderline', tone: 'amber', icon: TriangleAlert, bar: 'bg-amber-500' },
  at_risk: { label: 'Below the line', tone: 'red', icon: ShieldAlert, bar: 'bg-rose-500' },
  defaulter: { label: 'Defaulter risk', tone: 'red', icon: ShieldAlert, bar: 'bg-rose-600' },
  no_data: { label: 'No classes yet', tone: 'zinc', icon: CalendarClock, bar: 'bg-zinc-300' },
}

const pctOf = (a, t) => (t ? Math.round((1000 * a) / t) / 10 : null)

function StatusChip({ s }) {
  const x = ST[s] || ST.no_data
  const I = x.icon
  return <Badge tone={x.tone}><I className="h-3 w-3" />{x.label}</Badge>
}

// Horizontal meter: current %, the minimum line, and (optionally) a projected %.
function Meter({ value, projected, line, status }) {
  const v = Math.max(0, Math.min(100, value ?? 0))
  return (
    <div className="relative h-3 w-full rounded-full bg-zinc-100" role="img"
      aria-label={`${value ?? 0}% attended, minimum ${line}%${projected != null ? `, projected ${projected}%` : ''}`}>
      {projected != null && projected !== value && (
        <div className="absolute inset-y-0 left-0 rounded-full bg-zinc-300/70" style={{ width: `${Math.max(0, Math.min(100, projected))}%` }} />
      )}
      <div className={cx('absolute inset-y-0 left-0 rounded-full', ST[status]?.bar || 'bg-zinc-400')} style={{ width: `${v}%` }} />
      <div className="absolute -inset-y-1 w-0.5 rounded bg-zinc-900" style={{ left: `${line}%` }} />
    </div>
  )
}

// "If I attend k of the n remaining" → projected end-of-term %
function WhatIf({ attended, total, remaining, line, label = 'classes left this term' }) {
  const need = Math.max(0, Math.ceil((line / 100) * (total + remaining) - attended - 1e-9))
  const [k, setK] = useState(Math.min(remaining, need))
  if (!remaining) return null
  const proj = pctOf(attended + k, total + remaining)
  const ok = proj >= line
  return (
    <div className="rounded-lg bg-zinc-50 p-3">
      <label className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
        <span>If I attend <b className="tabular-nums">{k}</b> of the <span className="tabular-nums">{remaining}</span> {label}</span>
        <span className={cx('font-semibold tabular-nums', ok ? 'text-emerald-700' : 'text-rose-700')}>
          {proj}% {ok ? '✓ above' : '✗ below'} {line}%
        </span>
      </label>
      <input type="range" min={0} max={remaining} value={k} onChange={e => setK(Number(e.target.value))}
        className="mt-2 w-full accent-brand-600" aria-label="Classes I will attend" />
      <div className="flex justify-between text-[11px] text-zinc-500">
        <span>miss all: {pctOf(attended, total + remaining)}%</span>
        <span>need at least {need > remaining ? `${need} (not possible)` : need}</span>
        <span>attend all: {pctOf(attended + remaining, total + remaining)}%</span>
      </div>
    </div>
  )
}

export default function AttendancePlanner({ plan, title = 'Stay off the defaulter list' }) {
  const o = plan.overall
  const line = plan.threshold
  const [open, setOpen] = useState(null)
  const sorted = [...plan.courses].sort((a, b) =>
    ['defaulter', 'at_risk', 'borderline', 'safe', 'no_data'].indexOf(a.status) - ['defaulter', 'at_risk', 'borderline', 'safe', 'no_data'].indexOf(b.status))
  return (
    <Card title={title} subtitle={`Minimum ${line}% in every course · term ends ${new Date(plan.term_end).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}${plan.term_end_set ? '' : ' (estimated)'}`}>
      <div className="grid gap-4 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">Overall right now</div>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="text-4xl font-semibold tabular-nums">{o.percent ?? '—'}{o.percent != null && '%'}</span>
            <StatusChip s={o.status} />
          </div>
          <div className="mt-1 text-xs text-zinc-500 tabular-nums">{o.attended} of {o.total} classes · {o.hours_attended} of {o.hours_total} h</div>
          <div className="mt-3"><Meter value={o.percent} line={line} status={o.status} /></div>
          <div className="relative mt-1 h-4 text-[11px] text-zinc-500"><span className="absolute left-0">0%</span><span className="absolute -translate-x-1/2 whitespace-nowrap font-medium text-zinc-700" style={{ left: `${line}%` }}>{line}% minimum</span><span className="absolute right-0">100%</span></div>
        </div>
        <div className="space-y-3">
          <p className={cx('rounded-lg p-3 text-sm', o.status === 'safe' ? 'bg-emerald-50 text-emerald-900' : o.status === 'borderline' ? 'bg-amber-50 text-amber-900' : 'bg-rose-50 text-rose-900')}>{plan.headline}</p>
          <WhatIf key={`all-${o.remaining}`} attended={o.attended} total={o.total} remaining={o.remaining} line={line} />
        </div>
      </div>

      <h3 className="mb-2 mt-5 text-sm font-semibold">Course by course</h3>
      <ul className="divide-y divide-zinc-100 rounded-xl ring-1 ring-zinc-100">
        {sorted.map(c => {
          const isOpen = open === c.course_id
          return (
            <li key={c.course_id}>
              <button type="button" onClick={() => setOpen(isOpen ? null : c.course_id)} aria-expanded={isOpen}
                className="grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 px-3 py-3 text-left hover:bg-zinc-50 sm:grid-cols-[9rem_minmax(0,1fr)_4rem_auto]">
                <span className="min-w-0"><span className="block truncate font-medium">{c.code}</span><span className="block truncate text-xs text-zinc-500">{c.name}</span></span>
                <span className="order-3 col-span-2 sm:order-none sm:col-span-1"><Meter value={c.percent} line={line} status={c.status} /></span>
                <span className="hidden text-right font-semibold tabular-nums sm:block">{c.percent ?? '—'}{c.percent != null && '%'}</span>
                <span className="flex items-center gap-2"><span className="font-semibold tabular-nums sm:hidden">{c.percent ?? '—'}%</span><StatusChip s={c.status} /></span>
              </button>
              <div className="px-3 pb-3 text-sm text-zinc-700">
                <p>{c.advice}</p>
                {isOpen && (
                  <div className="mt-3 space-y-3">
                    <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                      <Mini k="Attended" v={`${c.attended} / ${c.total}`} />
                      <Mini k={c.must_attend_in_row ? 'Attend in a row' : 'Can miss now'} v={c.must_attend_in_row || c.can_miss_now} />
                      <Mini k="Need of remaining" v={c.reachable ? `${c.need_of_remaining} / ${c.remaining}` : 'not reachable'} />
                      <Mini k="Hours" v={`${c.hours_attended} h done · ${c.hours_needed} h needed`} />
                    </div>
                    <WhatIf attended={c.attended} total={c.total} remaining={c.remaining} line={line} label={`${c.code} classes left`} />
                    {c.next_classes.length > 0 && (
                      <div>
                        <div className="mb-1 text-xs font-medium text-zinc-500">Next {c.code} classes{c.projected ? ' (expected from the timetable)' : ''}</div>
                        <div className="flex flex-wrap gap-1.5">{c.next_classes.map((n, i) => (
                          <span key={i} className="rounded-md bg-white px-2 py-1 text-xs ring-1 ring-zinc-200 tabular-nums">{n.day} · {n.time}{n.kind === 'lab' ? ' · lab' : ''}</span>))}</div>
                      </div>
                    )}
                    {(c.late > 0 || c.excused > 0 || c.left_early > 0) && <p className="text-xs text-zinc-500">{c.late ? `${c.late} late arrivals (still counted as attended). ` : ''}{c.left_early ? `Left early ${c.left_early} time(s) (gate exit during class). ` : ''}{c.excused ? `${c.excused} excused by approved leave (not counted either way).` : ''}</p>}
                  </div>
                )}
                {!isOpen && <button type="button" onClick={() => setOpen(c.course_id)} className="mt-1 text-xs font-medium text-brand-600 hover:underline">Plan this course</button>}
              </div>
            </li>
          )
        })}
      </ul>
      <p className="mt-3 text-xs text-zinc-500">Approved medical or OD leave is excused and doesn't count against you. Request it below. Upcoming classes are taken from the timetable{plan.courses.some(c => c.projected) ? ' (repeated from the last two weeks where the timetable isn\'t loaded yet)' : ''}.</p>
    </Card>
  )
}

const Mini = ({ k, v }) => <div className="rounded-lg bg-zinc-50 px-2 py-1.5"><div className="text-zinc-500">{k}</div><div className="font-semibold tabular-nums text-zinc-900">{v}</div></div>
