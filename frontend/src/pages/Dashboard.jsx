import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis, ComposedChart } from 'recharts'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { Badge, Card, ErrorBox, PageHeader, Spinner, Stat } from '../components/ui'

export default function Dashboard() {
  const d = useQuery({ queryKey: ['dashboard'], queryFn: () => api('/api/dashboard'), refetchInterval: 10000 })
  if (d.isLoading) return <Spinner />
  if (d.error) return <ErrorBox error={d.error} />
  const x = d.data
  const present = (x.status.present || 0) + (x.status.late || 0) + (x.status.disputed || 0)
  const strong = x.strength.strong || 0, weak = x.strength.weak || 0
  return (
    <div>
      <PageHeader title="Dashboard" sub={`Showing ${fmtDate(x.day)} · ${x.live_sessions} live session(s)`}
        actions={<Link to="/flags" className="rounded-lg bg-slate-900 px-3.5 py-2 text-sm font-medium text-white">Open review queue →</Link>} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="Attendance" value={x.attendance_pct != null ? `${x.attendance_pct}%` : '—'} sub={`${present} marks · ${x.status.absent || 0} absent · ${x.status.excused || 0} excused`} />
        <Stat label="Strong evidence" value={present ? `${Math.round(100 * strong / present)}%` : '—'} sub="marks backed by ≥2 independent sources" tone="green" />
        <Stat label="Weak evidence" value={weak} sub="marks with a single weak source" tone={weak ? 'amber' : undefined} />
        <Stat label="Open cases" value={x.open_cases.high + x.open_cases.med + x.open_cases.low} sub={`${x.open_cases.high} high · ${x.open_cases.med} med · ${x.open_cases.low} low`} tone={x.open_cases.high ? 'red' : undefined} />
        <Stat label="Auto-suppressed today" value={x.suppressed_today} sub="known-legit (gate down, leave, hostel…)" />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Attendance & weak-evidence share (30 days)">
          <div className="h-60">
            <ResponsiveContainer>
              <ComposedChart data={x.trend} margin={{ left: -20, right: 8, top: 8 }}>
                <CartesianGrid stroke="#f1f5f9" />
                <XAxis dataKey="day" tickFormatter={fmtDate} fontSize={11} />
                <YAxis fontSize={11} domain={[0, 100]} unit="%" />
                <Tooltip labelFormatter={fmtDate} />
                <Area dataKey="pct" name="Attendance %" fill="#d1fae5" stroke="#059669" />
                <Line dataKey="weak_pct" name="Weak-evidence %" stroke="#d97706" dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Signals raised that day">
          {x.flags_by_rule.length ? (
            <ul className="space-y-1.5 text-sm">
              {x.flags_by_rule.map(r => (
                <li key={r.rule} className="flex items-center justify-between gap-2">
                  <span className="truncate"><Badge>{r.rule}</Badge> {r.label}</span><span className="tabular-nums text-slate-500">{r.count}</span>
                </li>
              ))}
            </ul>
          ) : <div className="text-sm text-slate-500">No signals.</div>}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title="Attendance by department">
          <div className="h-48">
            <ResponsiveContainer>
              <BarChart data={x.departments} margin={{ left: -20, right: 8, top: 8 }}>
                <CartesianGrid stroke="#f1f5f9" />
                <XAxis dataKey="department" fontSize={11} />
                <YAxis fontSize={11} domain={[0, 100]} unit="%" />
                <Tooltip />
                <Bar dataKey="pct" name="Attendance %" fill="#334155" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Gate health (entry scans that day)">
          <table className="w-full text-sm">
            <tbody>
              {x.gates.map(g => (
                <tr key={g.id} className="border-b border-slate-50">
                  <td className="py-1.5">{g.name}</td>
                  <td className="py-1.5">{g.wired ? <Badge tone="green">connected</Badge> : <Badge>not wired</Badge>}</td>
                  <td className="py-1.5 text-right tabular-nums text-slate-600">{g.wired ? g.scans : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-slate-500">A wired gate that goes silent during the morning rush is treated as down, and "no gate entry" signals are suppressed for that window.</p>
        </Card>
      </div>
    </div>
  )
}
