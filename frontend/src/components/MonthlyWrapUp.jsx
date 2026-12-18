import { useMode } from '../lib/auth'
import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Mail, Plus, Send, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { Button, Card, Input, Select, Spinner } from './ui'

const thisMonth = () => new Date().toISOString().slice(0, 7)

function MailStatus({ mail }) {
  if (!mail) return null
  return mail.configured
    ? <p className="text-xs text-emerald-700">Email is set up: sending from {mail.sender} via {mail.host}.</p>
    : <p className="rounded-lg bg-amber-50 p-2 text-xs text-amber-900">Email isn't set up on the server yet, so you can preview but not send. Add <code>SMTP_HOST</code>, <code>SMTP_PORT</code>, <code>SMTP_USER</code>, <code>SMTP_PASSWORD</code> and <code>SMTP_FROM</code> to <code>.env</code> (Gmail: smtp.gmail.com, 587, an app password) and restart the backend.</p>
}

// Editable list of {name, email, department}
function Recipients({ value, onChange, depts, withDept = true }) {
  const org = useMode() === 'organization'
  const set = (i, k, v) => onChange(value.map((r, j) => (j === i ? { ...r, [k]: v } : r)))
  return (
    <div className="space-y-2">
      {value.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <Input placeholder={org ? 'Name / role (e.g. HR Manager)' : 'Name / role (e.g. HOD IT)'} value={r.name || ''} onChange={e => set(i, 'name', e.target.value)} className="min-w-0 flex-1 basis-36" />
          <Input type="email" placeholder={org ? 'name@company.com' : 'email@college.edu'} value={r.email || ''} onChange={e => set(i, 'email', e.target.value)} className="min-w-0 flex-1 basis-48" />
          {withDept && <Select value={r.department || ''} onChange={v => set(i, 'department', v || null)} options={[{ value: '', label: 'Whole institution (HR / principal)' }, ...depts.map(d => ({ value: d, label: `${d} department only` }))]} />}
          <button type="button" onClick={() => onChange(value.filter((_, j) => j !== i))} className="rounded p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-rose-600" aria-label="Remove recipient"><Trash2 className="h-4 w-4" /></button>
        </div>
      ))}
      <Button size="sm" variant="secondary" onClick={() => onChange([...value, { name: '', email: '', department: null }])}><Plus className="h-4 w-4" />Add recipient</Button>
    </div>
  )
}

export default function MonthlyWrapUp({ isAdmin }) {
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api('/api/setup/source-config') })
  const groups = useQuery({ queryKey: ['groups'], queryFn: () => api('/api/groups') })
  const depts = [...new Set((groups.data || []).map(g => g.department).filter(Boolean))]
  const [month, setMonth] = useState(thisMonth())
  const [dept, setDept] = useState('')
  const rep = useQuery({ queryKey: ['monthly', month, dept], queryFn: () => api(`/api/reports/monthly?month=${month}&html=true${dept ? `&department=${dept}` : ''}`) })
  const saved = cfg.data?.config?.monthly_report || { auto: false, recipients: [] }
  const [rec, setRec] = useState(null)
  const [auto, setAuto] = useState(false)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (cfg.data && rec === null) { setRec(saved.recipients || []); setAuto(!!saved.auto) } }, [cfg.data])
  const save = async () => {
    setMsg(null)
    try { await api('/api/setup/source-config', { method: 'POST', body: { config: { monthly_report: { auto, recipients: (rec || []).filter(r => r.email) } } } }); qc.invalidateQueries({ queryKey: ['config'] }); setMsg({ ok: true, t: 'Recipients saved.' }) }
    catch (e) { setMsg({ ok: false, t: e.message }) }
  }
  const send = async () => {
    setBusy(true); setMsg(null)
    try {
      const r = await api('/api/reports/monthly/send', { method: 'POST', body: { month } })
      setMsg({ ok: r.results.every(x => x.ok), t: r.results.map(x => `${x.department || 'Institution'} → ${x.to.join(', ')}: ${x.ok ? 'sent' : x.error}`).join(' · ') })
    } catch (e) { setMsg({ ok: false, t: e.message }) } finally { setBusy(false) }
  }
  const m = rep.data
  return (
    <Card title={m?.org ? 'Monthly wrap-up to HR' : 'Monthly wrap-up to HOD / HR'} subtitle={m?.org ? "The month's overview by email: paid attendance, loss of pay, late marks, missing punches, employees needing attention (payroll CSV attached), cases and decisions." : "The month's dashboard overview by email: attendance trend, departments or classes, students below the minimum (CSV attached), cases and decisions."}>
      <div className="grid gap-4 2xl:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] [&>*]:min-w-0">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Input type="month" value={month} max={thisMonth()} onChange={e => setMonth(e.target.value)} aria-label="Month" />
            <Select value={dept} onChange={setDept} options={[{ value: '', label: 'Whole institution' }, ...depts.map(d => ({ value: d, label: d }))]} />
          </div>
          {m && (
            <dl className="grid grid-cols-2 gap-2 text-sm">
              {m.org ? <>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">Paid attendance</dt><dd className="font-semibold tabular-nums">{m.org.paid_percent ?? '—'}%</dd></div>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">Loss-of-pay days</dt><dd className="font-semibold tabular-nums">{m.org.totals.lop_days ?? 0}</dd></div>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">New cases</dt><dd className="font-semibold tabular-nums">{m.cases.new} ({m.cases.high} high)</dd></div>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">Late marks / no exit</dt><dd className="font-semibold tabular-nums">{m.org.totals.late_marks ?? 0} / {m.org.totals.missing_punches ?? 0}</dd></div>
            </> : <>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">Attendance</dt><dd className="font-semibold tabular-nums">{m.attendance.percent ?? '—'}%{m.attendance.delta != null && <span className={m.attendance.delta >= 0 ? 'ml-1 text-xs text-emerald-700' : 'ml-1 text-xs text-rose-700'}>{m.attendance.delta >= 0 ? '▲' : '▼'}{Math.abs(m.attendance.delta)}</span>}</dd></div>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">Below {m.threshold}%</dt><dd className="font-semibold tabular-nums">{m.defaulter_count} / {m.people_counted}</dd></div>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">New cases</dt><dd className="font-semibold tabular-nums">{m.cases.new} ({m.cases.high} high)</dd></div>
              <div className="rounded-lg bg-zinc-50 p-2"><dt className="text-xs text-zinc-500">Late / left early</dt><dd className="font-semibold tabular-nums">{m.attendance.late} / {m.attendance.left_early}</dd></div>
            </>}
            </dl>
          )}
          <MailStatus mail={m?.mail} />
          {isAdmin ? (
            <div className="space-y-3 border-t border-zinc-100 pt-3">
              <div className="text-sm font-medium">Recipients</div>
              {rec !== null && <Recipients value={rec} onChange={setRec} depts={depts} />}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} />Send last month's wrap-up automatically on the 1st</label>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={save}>Save recipients</Button>
                <Button onClick={send} disabled={busy || !m?.mail?.configured || !(saved.recipients || []).length} title={!m?.mail?.configured ? 'Set up email on the server first' : ''}><Send className="h-4 w-4" />{busy ? 'Sending…' : `Send ${m?.month_label || ''} now`}</Button>
              </div>
              <p className="text-xs text-zinc-500">Each department HOD gets their department's numbers; "whole institution" recipients get everything. Save before sending.</p>
            </div>
          ) : <p className="text-xs text-zinc-500">Your administrator manages who receives it.</p>}
          {msg && <p role="status" className={msg.ok ? 'text-sm text-emerald-700' : 'text-sm text-rose-700'}>{msg.t}</p>}
        </div>
        <div className="min-h-[24rem] overflow-hidden rounded-xl ring-1 ring-zinc-200">
          <div className="flex items-center gap-2 border-b border-zinc-100 bg-zinc-50 px-3 py-1.5 text-xs text-zinc-500"><Mail className="h-3.5 w-3.5" />Email preview</div>
          {rep.isLoading ? <Spinner /> : m?.html ? <iframe title="Monthly wrap-up email preview" srcDoc={m.html} sandbox="" className="h-[36rem] w-full bg-zinc-100" /> : <p className="p-4 text-sm text-rose-700">{rep.error?.message}</p>}
        </div>
      </div>
    </Card>
  )
}

export function DailyDigest({ isAdmin }) {
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api('/api/setup/source-config') })
  const dg = useQuery({ queryKey: ['digest'], queryFn: () => api('/api/reports/digest') })
  const saved = cfg.data?.config?.daily_digest || { auto: false, recipients: [], hour: 8 }
  const [rec, setRec] = useState(null)
  const [auto, setAuto] = useState(false)
  const [hour, setHour] = useState(8)
  const [msg, setMsg] = useState(null)
  const [show, setShow] = useState(false)
  useEffect(() => { if (cfg.data && rec === null) { setRec(saved.recipients || []); setAuto(!!saved.auto); setHour(saved.hour ?? 8) } }, [cfg.data])
  const save = async () => {
    try { await api('/api/setup/source-config', { method: 'POST', body: { config: { daily_digest: { auto, hour: Number(hour), recipients: (rec || []).filter(r => r.email) } } } }); qc.invalidateQueries({ queryKey: ['config'] }); setMsg({ ok: true, t: 'Saved.' }) }
    catch (e) { setMsg({ ok: false, t: e.message }) }
  }
  const send = async () => {
    try { const r = await api('/api/reports/digest/send', { method: 'POST', body: {} }); setMsg({ ok: true, t: `Sent to ${r.to.join(', ')}.` }) }
    catch (e) { setMsg({ ok: false, t: e.message }) }
  }
  const d = dg.data
  return (
    <Card title="Daily digest for reviewers" subtitle="Yesterday in one email: new cases by priority, what's waiting, and any system alarm. Review once a day instead of watching the queue.">
      {d && <p className="text-sm">Yesterday ({d.day_label}): attendance <b>{d.attendance ?? '—'}%</b>, new cases <b>{d.new_cases.high} high</b> · {d.new_cases.med} medium · {d.new_cases.low} low; waiting {d.open_cases.high} high.{d.alarms.length > 0 && <span className="text-rose-700"> {d.alarms.length} system alarm(s).</span>} <button type="button" className="font-medium text-brand-600 hover:underline" onClick={() => setShow(!show)}>{show ? 'Hide' : 'Preview'} email</button></p>}
      {show && d?.html && <iframe title="Daily digest preview" srcDoc={d.html} sandbox="" className="mt-3 h-[28rem] w-full rounded-xl ring-1 ring-zinc-200" />}
      {isAdmin && rec !== null && (
        <div className="mt-4 space-y-3 border-t border-zinc-100 pt-3">
          <Recipients value={rec} onChange={setRec} depts={[]} withDept={false} />
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} />Send every day at</label>
            <Input type="number" min={0} max={23} value={hour} onChange={e => setHour(e.target.value)} className="w-16" aria-label="Hour" />:00
            <Button variant="secondary" onClick={save}>Save</Button>
            <Button onClick={send} disabled={!(saved.recipients || []).length}><Send className="h-4 w-4" />Send yesterday's now</Button>
          </div>
        </div>
      )}
      {msg && <p role="status" className={msg.ok ? 'mt-2 text-sm text-emerald-700' : 'mt-2 text-sm text-rose-700'}>{msg.t}</p>}
    </Card>
  )
}
