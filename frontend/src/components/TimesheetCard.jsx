import { AlertTriangle } from 'lucide-react'
import { fmtDate, fmtTime } from '../lib/format'
import { Badge, Card, Table } from './ui'

// Day status → [tone, label]. Organization-only (colleges use the attendance planner).
export const DAY = {
  present: ['green', 'Present'], late: ['amber', 'Late'], half_day: ['amber', 'Half day'], short_hours: ['red', 'Short hours'],
  absent: ['red', 'Absent (LOP)'], missing_punch: ['violet', 'No exit punch'], present_no_punch: ['green', 'Present (no gate)'],
  leave: ['blue', 'Leave'], on_duty: ['blue', 'On duty / WFH'], weekly_off: ['zinc', 'Weekly off'], weekly_off_worked: ['brand', 'Worked off day'],
}
export const DayBadge = ({ s, leave }) => <Badge tone={DAY[s]?.[0] || 'zinc'}>{DAY[s]?.[1] || s}{leave && s === 'leave' ? ` · ${leave}` : ''}</Badge>

export function Alerts({ alerts }) {
  if (!alerts?.length) return null
  return (
    <ul className="mb-3 space-y-1">
      {alerts.map(a => <li key={a.kind} className="flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-1.5 text-xs text-amber-800"><AlertTriangle className="h-3.5 w-3.5" />{a.text}</li>)}
    </ul>
  )
}

const Mini = ({ label, value, tone }) => (
  <div className="rounded-xl bg-zinc-50 px-3 py-2">
    <div className="text-[11px] text-zinc-500">{label}</div>
    <div className={`text-lg font-semibold tabular-nums ${tone || ''}`}>{value ?? '—'}</div>
  </div>
)

/** One employee's month: shift policy, payable days, late marks, overtime, and every day's punches. */
export default function TimesheetCard({ data, title = 'My timesheet' }) {
  const r = data?.row
  if (!r) return null
  const p = data.policy
  return (
    <Card title={`${title} — ${data.month}`} subtitle={`Shift ${p.shift_start}–${p.shift_end} · ${p.grace_minutes} min grace · ${p.late_marks_per_half_day} late marks = ½ day LOP · full day ≥ ${p.full_day_hours} h`}>
      <Alerts alerts={r.alerts} />
      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
        <Mini label="Payable days" value={`${r.payable_days}/${r.working_days}`} tone="text-emerald-600" />
        <Mini label="Loss of pay" value={r.lop_days} tone={r.lop_days ? 'text-rose-600' : ''} />
        <Mini label="Late marks" value={r.late_marks} tone={r.late_marks >= p.late_marks_per_half_day ? 'text-amber-600' : ''} />
        <Mini label="Half days" value={r.half_days} />
        <Mini label="Leave / on duty" value={`${r.leave} / ${r.on_duty}`} />
        <Mini label="Avg hours" value={r.avg_hours} />
        <Mini label="Overtime" value={`${r.overtime_h} h`} />
      </div>
      <Table head={['Day', 'Status', 'In', 'Out', 'Hours', 'Late', 'Early', 'OT']}>
        {[...r.days].reverse().map(d => (
          <tr key={d.day} className={d.status === 'weekly_off' ? 'text-zinc-400' : ''}>
            <td>{fmtDate(d.day)}</td>
            <td><DayBadge s={d.status} leave={d.leave} /></td>
            <td className="tabular-nums">{fmtTime(d.in)}</td>
            <td className="tabular-nums">{fmtTime(d.out)}</td>
            <td className="tabular-nums">{d.hours ?? '—'}</td>
            <td className="tabular-nums">{d.late ? `${d.late_min} min` : d.late_excused ? 'excused' : ''}</td>
            <td className="tabular-nums">{d.early ? `${d.early_min} min` : ''}</td>
            <td className="tabular-nums">{d.overtime_h ? `${d.overtime_h} h` : ''}</td>
          </tr>
        ))}
      </Table>
      <p className="mt-3 text-xs text-zinc-500">Hours run from your first gate punch-in to your last punch-out. A missing exit punch counts the day but needs regularization by HR. Approved sick, casual, earned leave and comp-off are paid; WFH and client visits count as on duty.</p>
    </Card>
  )
}
