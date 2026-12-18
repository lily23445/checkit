import { ruleName } from '../lib/format'
import { fmtDate, fmtDateTime, fmtTime, SOURCE_NAMES } from '../lib/format'
import { Link } from 'react-router-dom'
import { Badge, Card, SevBadge, Stat, StatusBadge, StrengthBadge, cx } from './ui'

export function CalendarHeat({ calendar }) {
  return (
    <div className="flex flex-wrap gap-1">
      {calendar.map(d => {
        const p = d.total ? d.attended / d.total : 0
        const c = !d.total ? 'bg-zinc-100' : p >= 0.9 ? 'bg-emerald-500' : p >= 0.6 ? 'bg-emerald-300' : p > 0 ? 'bg-amber-300' : 'bg-rose-300'
        return (
          <div key={d.day} title={`${fmtDate(d.day)}: ${d.attended}/${d.total}${d.weak ? `, ${d.weak} weak` : ''}`} className={cx('relative h-8 w-8 rounded text-[9px] leading-8 text-center text-zinc-800', c)}>
            {d.day.slice(8)}
            {d.weak > 0 && <span className="absolute right-0.5 top-0.5 h-1.5 w-1.5 rounded-full bg-amber-700" />}
          </div>
        )
      })}
    </div>
  )
}

export default function AttendanceView({ data, onOverride, subjectView }) {
  const s = data.summary
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Attendance" value={s.percent != null ? `${s.percent}%` : '—'} sub={`${s.attended} of ${s.sessions} sessions`} tone={s.percent != null && s.percent < 75 ? 'red' : 'green'} />
        <Stat label="Courses below 75%" value={data.by_course.filter(c => c.percent != null && c.percent < 75).length} />
        <Stat label="Flags (all time)" value={data.flags?.length ?? 0} sub={`${data.flags?.filter(f => f.status === 'open').length ?? 0} open`} />
        <Stat label="Exceptions" value={data.exceptions.length} sub="leave / OD" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Daily attendance (dot = weak-evidence marks)"><CalendarHeat calendar={data.calendar} /></Card>
        <Card title="By course" pad={false}>
          <table className="w-full text-sm"><tbody>{data.by_course.map(c => (
            <tr key={c.course} className="border-t border-zinc-100"><td className="px-3 py-1.5">{c.course}</td><td className="tabular-nums">{c.attended}/{c.total}</td>
              <td className={cx('tabular-nums font-medium', c.percent < 75 && 'text-rose-600')}>{c.percent}%</td><td className="text-xs text-zinc-400">{c.excused ? `${c.excused} excused` : ''}</td></tr>))}</tbody></table>
        </Card>
      </div>
      {data.flags?.length > 0 && (
        <Card title={subjectView ? 'Irregularities recorded about you' : 'Flags'}>
          {subjectView && <p className="mb-2 text-xs text-zinc-500">These are signals for review, not decisions. A reviewer looks at each one. You can add an explanation.</p>}
          <ul className="space-y-2 text-sm">{data.flags.map(f => {
            const details = <>
              <div className="flex items-center gap-2"><SevBadge s={f.severity} /><span className="text-sm font-medium">{ruleName(f.rule)}</span><StatusBadge s={f.status} /><span className="ml-auto text-xs text-zinc-400">{f.day ? fmtDate(f.day) : ''}</span></div>
              <div className="mt-1">{f.reason}</div>
              {f.notes?.map((n, i) => <div key={i} className="mt-1 text-xs text-zinc-500"><b>{n.by}</b>: {n.text}</div>)}
            </>
            return (
              <li key={f.id} className="rounded-lg border border-zinc-100 p-2">
                {f.case_id
                  ? <Link to={`/flags?case=${encodeURIComponent(f.case_id)}`} className="block rounded hover:text-brand-700">{details}</Link>
                  : <div>{details}</div>}
                {subjectView && f.status === 'open' && onOverride && <AppealBox flagId={f.id} onDone={onOverride} />}
              </li>
            )
          })}</ul>
        </Card>
      )}
      <Card title="Recent sessions" pad={false}>
        <div className="max-h-96 overflow-y-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-2">When</th><th>Course</th><th>Status</th><th>Evidence</th><th>Sources</th>{!subjectView && <th></th>}</tr></thead>
            <tbody>{data.sessions.slice().reverse().map(r => (
              <tr key={r.session_id} className="border-t border-zinc-100">
                <td className="px-3 py-1.5 tabular-nums">{fmtDate(r.start_ts)} {fmtTime(r.start_ts)}</td><td>{r.course}</td>
                <td><StatusBadge s={r.status} />{r.manual_override && <Badge tone="violet" className="ml-1">corrected</Badge>}</td>
                <td><StrengthBadge s={r.strength} /></td>
                <td className="text-xs text-zinc-500">{r.sources.map(x => SOURCE_NAMES[x] || x).join('+')}{r.signals?.gate ? ' · gate' : ''}{r.first_seen ? ` · ${fmtTime(r.first_seen)}` : ''}</td>
                {!subjectView && <td>{onOverride && <OverrideMenu r={r} onOverride={onOverride} />}</td>}
              </tr>))}</tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

function OverrideMenu({ r, onOverride }) {
  return (
    <select className="rounded border border-zinc-200 text-xs" value="" onChange={e => e.target.value && onOverride(r.session_id, e.target.value)}>
      <option value="">correct…</option>
      <option value="absent">mark absent</option><option value="present">mark present</option><option value="excused">mark excused</option><option value="clear">clear correction</option>
    </select>
  )
}

function AppealBox({ flagId, onDone }) {
  return (
    <form className="mt-2 flex gap-2" onSubmit={async e => { e.preventDefault(); const t = e.target.text.value; if (!t) return; await onDone(flagId, t); e.target.reset() }}>
      <input name="text" placeholder="Add your explanation (e.g. I was at the dentist, certificate attached)" className="flex-1 rounded border border-zinc-300 px-2 py-1 text-xs" />
      <button className="rounded bg-zinc-900 px-2 text-xs text-white">Send</button>
    </form>
  )
}

export function fmtEntry(e) { return `${fmtDateTime(e.ts)} ${e.gate} ${e.direction}` }
