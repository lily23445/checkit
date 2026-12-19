import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowRight, CheckCircle2, DoorOpen, ShieldCheck, ShieldQuestion, Users } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth, useMode } from '../lib/auth'
import { L, fmtDate } from '../lib/format'
import { Card, ErrorBox, PageHeader, SevDot, Spinner, Stat, cx } from '../components/ui'

const tip = { contentStyle: { borderRadius: 10, border: '1px solid var(--chart-border)', backgroundColor: 'var(--chart-surface)', color: 'var(--color-ink)', fontSize: 12, boxShadow: '0 12px 32px rgba(0,0,0,.2)' } }

export default function Dashboard() {
  const s = useAuth()
  const mode = useMode()
  const d = useQuery({ queryKey: ['dashboard'], queryFn: () => api('/api/dashboard'), refetchInterval: 10000 })
  const alarms = useQuery({ queryKey: ['alarms'], queryFn: () => api('/api/alarms'), refetchInterval: 300000 })
  if (d.isLoading) return <Spinner />
  if (d.error) return <ErrorBox error={d.error} />
  const x = d.data
  const present = (x.status.present || 0) + (x.status.late || 0) + (x.status.disputed || 0)
  const strong = x.strength.strong || 0, weak = x.strength.weak || 0
  const oc = x.open_cases
  const hour = new Date().getHours()
  const hi = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const first = (s?.user?.name || '').replace(/^(Prof\.|Dr\.)\s*/, '').split(' ')[0]
  const canReview = ['admin', 'reviewer', 'oversight'].includes(s?.user?.role)

  return (
    <div>
      <PageHeader title={`${hi}, ${first}`} sub={`${fmtDate(x.day)} · ${x.live_sessions ? `${x.live_sessions} ${L(mode, 'session').toLowerCase()}${x.live_sessions > 1 ? 'es' : ''} live now` : `no ${L(mode, 'sessions').toLowerCase()} live right now`}`} />

      {alarms.data?.alarms?.map((a, i) => (
        <div key={i} role="alert" className="mb-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
          <div className="font-semibold">System check: {a.message}</div>
          <div className="mt-0.5">{a.likely_cause}</div>
          {a.kind === 'attendance_drop' && <Link to="/exceptions" className="mt-1 inline-block font-medium underline">Add the day to the event calendar</Link>}
        </div>
      ))}
      {canReview && (
        <Link to="/flags" className="group mb-6 flex flex-col justify-between gap-4 rounded-2xl bg-zinc-900 p-6 text-white shadow-sm ring-1 ring-zinc-200/80 transition hover:bg-zinc-800 sm:flex-row sm:items-center">
          <div className="flex items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-white/10"><ShieldQuestion className="h-6 w-6" /></div>
            <div>
              <div className="text-lg font-semibold">{oc.high ? `${oc.high} high-priority case${oc.high > 1 ? 's' : ''} need your review` : 'Nothing urgent to review'}</div>
              <div className="mt-0.5 text-sm text-zinc-400">{oc.med} medium and {oc.low} low priority are also waiting · {x.suppressed_today} honest look-alikes were cleared automatically today</div>
            </div>
          </div>
          <span className="inline-flex items-center gap-2 self-start rounded-lg bg-[#ffffff] px-4 py-2 text-sm font-medium text-[#0f172a] sm:self-auto">Open review queue <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" /></span>
        </Link>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat icon={Users} label="Attendance today" value={x.attendance_pct != null ? `${x.attendance_pct}%` : '—'} sub={`${present.toLocaleString()} present · ${(x.status.absent || 0).toLocaleString()} absent`} />
        <Stat icon={ShieldCheck} label="Well-evidenced marks" value={present ? `${Math.round(100 * strong / present)}%` : '—'} sub="confirmed by 2+ independent sources" tone="green" />
        <Stat icon={ShieldQuestion} label="Weakly-evidenced marks" value={weak} sub="only one weak source behind them" tone={weak ? 'amber' : undefined} />
        <Stat icon={CheckCircle2} label="Auto-cleared today" value={x.suppressed_today} sub="gate down, leave, hostel, late…" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Attendance over the last 30 days" subtitle="Green: attendance %. Amber: share of marks with weak evidence.">
          <div className="h-64">
            <ResponsiveContainer>
              <ComposedChart data={x.trend} margin={{ left: -18, right: 6, top: 8 }}>
                <defs><linearGradient id="g1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--chart-ok)" stopOpacity={0.25} /><stop offset="1" stopColor="var(--chart-ok)" stopOpacity={0} /></linearGradient></defs>
                <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                <XAxis dataKey="day" tickFormatter={fmtDate} fontSize={11} tickLine={false} axisLine={false} minTickGap={24} />
                <YAxis fontSize={11} domain={[0, 100]} unit="%" tickLine={false} axisLine={false} />
                <Tooltip labelFormatter={fmtDate} {...tip} />
                <Area dataKey="pct" name="Attendance %" fill="url(#g1)" stroke="var(--chart-ok)" strokeWidth={2} />
                <Line dataKey="weak_pct" name="Weak-evidence %" stroke="var(--chart-warn)" strokeWidth={2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card title="What was flagged today" subtitle="Grouped by the kind of irregularity">
          {x.flags_by_rule.length ? (
            <ul className="divide-y divide-zinc-100">
              {x.flags_by_rule.map(r => (
                <li key={r.rule}>
                  <Link to={`/flags?rule=${r.rule}`} className="-mx-2 flex items-center gap-3 rounded-lg px-2 py-2.5 text-sm hover:bg-zinc-50">
                    <SevDot s={['P2', 'C2', 'C3', 'C4', 'T1', 'Q1'].includes(r.rule) ? 'high' : 'med'} />
                    <span className="flex-1 text-zinc-700">{r.label}</span>
                    <span className="font-medium tabular-nums text-zinc-900">{r.count}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : <div className="py-8 text-center text-sm text-zinc-500">Nothing flagged today.</div>}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Attendance by department">
          <div className="h-52">
            <ResponsiveContainer>
              <BarChart data={x.departments} margin={{ left: -18, right: 6, top: 8 }}>
                <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                <XAxis dataKey="department" fontSize={12} tickLine={false} axisLine={false} />
                <YAxis fontSize={11} domain={[0, 100]} unit="%" tickLine={false} axisLine={false} />
                <Tooltip cursor={{ fill: 'var(--chart-cursor)' }} {...tip} />
                <Bar dataKey="pct" name="Attendance %" fill="var(--chart-accent)" radius={[6, 6, 0, 0]} maxBarSize={56} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Entry gates" subtitle="If a gate goes quiet during the morning rush, we treat it as down and don't blame anyone for missing scans.">
          <ul className="space-y-2">
            {x.gates.map(g => {
              const low = g.wired && g.scans === 0
              return (
                <li key={g.id} className="flex items-center gap-3 rounded-xl border border-zinc-100 px-4 py-3">
                  <DoorOpen className="h-4 w-4 text-zinc-400" />
                  <span className="flex-1 text-sm font-medium">{g.name}</span>
                  <span className={cx('flex items-center gap-1.5 text-xs', !g.wired ? 'text-zinc-400' : low ? 'text-amber-600' : 'text-emerald-600')}>
                    <span className={cx('h-1.5 w-1.5 rounded-full', !g.wired ? 'bg-zinc-300' : low ? 'bg-amber-500' : 'bg-emerald-500')} />
                    {!g.wired ? 'Not connected' : low ? 'No scans today' : `${g.scans} scans`}
                  </span>
                </li>
              )
            })}
          </ul>
        </Card>
      </div>
    </div>
  )
}
