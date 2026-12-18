import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { AlarmClock, Banknote, CalendarX, Download, Timer, Users } from 'lucide-react'
import { api, download } from '../lib/api'
import { Alerts } from '../components/TimesheetCard'
import { Button, Card, ErrorBox, Input, PageHeader, Segmented, Spinner, Stat, Table } from '../components/ui'

const thisMonth = () => new Date().toISOString().slice(0, 7)
const FILTERS = [{ value: 'all', label: 'Everyone' }, { value: 'alerts', label: 'HR alerts' }, { value: 'lop', label: 'Loss of pay' }, { value: 'late', label: 'Late marks' }, { value: 'ot', label: 'Overtime' }]

/** Organization: month timesheet for HR — payable days, late marks, LOP, overtime — and the payroll CSV. */
export default function Timesheets() {
  const [month, setMonth] = useState(thisMonth())
  const [dept, setDept] = useState('')
  const [filter, setFilter] = useState('all')
  const q = useQuery({ queryKey: ['timesheet', month, dept], queryFn: () => api(`/api/workforce/timesheet?month=${month}${dept ? `&department=${dept}` : ''}`) })
  if (q.isLoading) return <Spinner />
  if (q.error) return <ErrorBox error={q.error} />
  const t = q.data
  const depts = [...new Set(t.rows.map(r => r.department).filter(Boolean))]
  const rows = t.rows.filter(r => filter === 'all' || (filter === 'alerts' && r.alerts.length) || (filter === 'lop' && r.lop_days > 0)
    || (filter === 'late' && r.late_marks > 0) || (filter === 'ot' && r.overtime_h > 0))
    .sort((a, b) => filter === 'late' ? b.late_marks - a.late_marks : filter === 'ot' ? b.overtime_h - a.overtime_h : b.lop_days - a.lop_days || a.name.localeCompare(b.name))
  const p = t.policy
  return (
    <div>
      <PageHeader title="Timesheets & payroll" sub={`Shift ${p.shift_start}–${p.shift_end}, ${p.grace_minutes} min grace. Every ${p.late_marks_per_half_day} late marks cost half a day; under ${p.full_day_hours} h is a half day, under ${p.half_day_hours} h is absent. ${t.from} → ${t.to}${t.partial ? ' (month in progress)' : ''}.`}
        actions={<>
          <Input type="month" value={month} onChange={e => setMonth(e.target.value)} />
          <Button variant="secondary" onClick={() => download(`/api/workforce/timesheet?month=${month}&format=csv${dept ? `&department=${dept}` : ''}`, `payroll_${month}.csv`)}><Download className="h-4 w-4" />Payroll CSV</Button>
        </>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat icon={Users} label="Attendance (paid)" value={t.attendance_percent == null ? '—' : `${t.attendance_percent}%`} sub={`${t.employees} employees · ${t.days_counted} working days`} tone="brand" />
        <Stat icon={Banknote} label="Loss-of-pay days" value={t.totals.lop_days ?? 0} sub={`${t.totals.absent ?? 0} absences, ${t.totals.half_days ?? 0} half days`} tone={t.totals.lop_days ? 'red' : undefined} />
        <Stat icon={AlarmClock} label="Late marks" value={t.totals.late_marks ?? 0} sub={`${t.alerts.habitual_late || 0} habitual latecomers`} tone="amber" />
        <Stat icon={CalendarX} label="Missing exit punches" value={t.totals.missing_punches ?? 0} sub={`${t.alerts.missing_punch || 0} need regularization`} />
        <Stat icon={Timer} label="Overtime" value={`${t.totals.overtime_h ?? 0} h`} sub={`${t.alerts.overtime || 0} above ${p.overtime_alert_hours} h`} />
      </div>
      <Card pad={false} title="Employees" actions={<div className="flex flex-wrap items-center gap-2">
        {depts.length > 1 || dept ? <select className="h-8 rounded-lg px-2 text-sm ring-1 ring-zinc-200" value={dept} onChange={e => setDept(e.target.value)}><option value="">All departments</option>{(dept ? [dept] : depts).map(d => <option key={d}>{d}</option>)}</select> : null}
        <Segmented value={filter} onChange={setFilter} options={FILTERS} />
      </div>}>
        <Table head={['Employee', 'Team', 'Payable', 'Present', 'Half', 'Absent', 'Leave', 'Late', 'Early', 'No exit', 'Avg h', 'OT h', 'LOP', 'HR alerts']}>
          {rows.map(r => (
            <tr key={r.person_id}>
              <td><Link to={`/people/${r.person_id}`} className="font-medium hover:text-brand-600">{r.name}</Link><div className="text-xs text-zinc-500">{r.employee_id}</div></td>
              <td className="text-xs">{r.team}</td>
              <td className="tabular-nums">{r.payable_days}/{r.working_days}</td>
              <td className="tabular-nums">{r.present}</td>
              <td className="tabular-nums">{r.half_days || ''}</td>
              <td className="tabular-nums">{r.absent || ''}</td>
              <td className="tabular-nums">{r.leave + r.on_duty || ''}</td>
              <td className="tabular-nums">{r.late_marks || ''}</td>
              <td className="tabular-nums">{r.early_leaves || ''}</td>
              <td className="tabular-nums">{r.missing_punches || ''}</td>
              <td className="tabular-nums">{r.avg_hours ?? '—'}</td>
              <td className="tabular-nums">{r.overtime_h || ''}</td>
              <td className={`tabular-nums font-medium ${r.lop_days ? 'text-rose-600' : ''}`}>{r.lop_days || ''}</td>
              <td className="min-w-48">{r.alerts.length ? <Alerts alerts={r.alerts} /> : ''}</td>
            </tr>
          ))}
        </Table>
        {!rows.length && <p className="p-5 text-sm text-zinc-500">Nobody matches this filter.</p>}
      </Card>
    </div>
  )
}
