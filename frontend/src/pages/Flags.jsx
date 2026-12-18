import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { AlertTriangle, Check, ChevronRight, RotateCcw, X } from 'lucide-react'
import { api } from '../lib/api'
import { fmtDate, fmtDateTime } from '../lib/format'
import { useAuth } from '../lib/auth'
import Timeline from '../components/Timeline'
import { Badge, Button, Card, ConfBar, Empty, ErrorBox, Input, PageHeader, Select, SevBadge, Spinner, StatusBadge, cx } from '../components/ui'

const RULES = ['', 'P2', 'C2', 'C3', 'T1', 'B1', 'ML1', 'ML2', 'Q1', 'Q2', 'C1', 'C4', 'C5', 'C6', 'I1', 'P1', 'P3', 'P5', 'DB1']

export default function Flags() {
  const [tab, setTab] = useState('queue')
  const [status, setStatus] = useState('open')
  const [severity, setSeverity] = useState('')
  const [rule, setRule] = useState('')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(null)
  const [checked, setChecked] = useState(new Set())
  const qc = useQueryClient()
  const params = new URLSearchParams({ status, limit: '100' })
  if (severity) params.set('severity', severity)
  if (rule) params.set('rule', rule)
  if (q) params.set('q', q)
  const list = useQuery({ queryKey: ['cases', status, severity, rule, q], queryFn: () => api(`/api/cases?${params}`), refetchInterval: 5000, enabled: tab === 'queue' })
  const sum = useQuery({ queryKey: ['cases-summary'], queryFn: () => api('/api/cases/summary'), refetchInterval: 5000 })
  const items = list.data?.items || []
  const idx = items.findIndex(c => c.id === sel)

  useEffect(() => { if (!sel && items.length) setSel(items[0].id) }, [items, sel])
  useEffect(() => {
    const h = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return
      if (e.key === 'j' && idx < items.length - 1) setSel(items[idx + 1].id)
      if (e.key === 'k' && idx > 0) setSel(items[idx - 1].id)
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [idx, items])

  const refresh = () => { qc.invalidateQueries({ queryKey: ['cases'] }); qc.invalidateQueries({ queryKey: ['cases-summary'] }); qc.invalidateQueries({ queryKey: ['case'] }) }
  const bulk = async (action, reason_code) => {
    await api('/api/flags/bulk-action', { method: 'POST', body: { case_ids: [...checked], action, reason_code } })
    setChecked(new Set()); refresh()
  }
  const s = sum.data?.open
  return (
    <div>
      <PageHeader title="Review queue" sub="Cases group every signal about the same people and day. Sorted by severity, then confidence. Keys: J / K to move."
        actions={<>
          {s && <span className="text-sm text-slate-500"><b className="text-rose-600">{s.high}</b> high · <b className="text-amber-600">{s.med}</b> med · <b>{s.low}</b> low open</span>}
          <div className="flex rounded-lg border border-slate-300 bg-white p-0.5 text-sm">
            {['queue', 'suppressed'].map(t => <button key={t} onClick={() => setTab(t)} className={cx('rounded-md px-3 py-1', tab === t ? 'bg-slate-900 text-white' : 'text-slate-600')}>{t === 'queue' ? 'Queue' : 'Auto-suppressed'}</button>)}
          </div>
        </>} />
      {tab === 'suppressed' ? <Suppressed /> : (
        <div className="grid gap-4 xl:grid-cols-[minmax(340px,440px)_1fr]">
          <div>
            <div className="mb-2 flex flex-wrap gap-2">
              <Select value={status} onChange={setStatus} options={['open', 'confirmed', 'dismissed', 'mixed', 'all']} />
              <Select value={severity} onChange={setSeverity} options={[{ value: '', label: 'Any severity' }, { value: 'high', label: 'High' }, { value: 'med', label: 'Medium' }, { value: 'low', label: 'Low' }]} />
              <Select value={rule} onChange={setRule} options={RULES.map(r => ({ value: r, label: r || 'Any rule' }))} />
              <Input placeholder="Search name" value={q} onChange={e => setQ(e.target.value)} className="w-32" />
            </div>
            {checked.size > 0 && (
              <div className="mb-2 flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">
                {checked.size} selected
                <Button size="sm" variant="secondary" onClick={() => bulk('confirm')}>Confirm all</Button>
                <Button size="sm" variant="secondary" onClick={() => bulk('dismiss', 'false_positive_rule')}>Dismiss all</Button>
                <button className="ml-auto text-xs underline" onClick={() => setChecked(new Set())}>clear</button>
              </div>
            )}
            <ErrorBox error={list.error} />
            <div className="max-h-[calc(100vh-220px)] space-y-1.5 overflow-y-auto pr-1">
              {list.isLoading && <Spinner />}
              {!list.isLoading && !items.length && <Empty>Nothing here. 🎉</Empty>}
              {items.map(c => (
                <div key={c.id} onClick={() => setSel(c.id)} className={cx('cursor-pointer rounded-lg border bg-white p-3 transition', sel === c.id ? 'border-slate-900 ring-1 ring-slate-900' : 'border-slate-200 hover:border-slate-400', c.stale && 'opacity-60')}>
                  <div className="flex items-start gap-2">
                    <input type="checkbox" className="mt-1" checked={checked.has(c.id)} onClick={e => e.stopPropagation()}
                      onChange={e => { const n = new Set(checked); e.target.checked ? n.add(c.id) : n.delete(c.id); setChecked(n) }} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <SevBadge s={c.severity} />
                        {c.assigned_role === 'oversight' && <Badge tone="violet">to Dean</Badge>}
                        {c.stale && <Badge tone="blue">new evidence</Badge>}
                        <span className="ml-auto text-[11px] text-slate-400">{c.day ? fmtDate(c.day) : 'pattern'}</span>
                      </div>
                      <div className="mt-1 truncate text-sm font-medium">{c.title}</div>
                      <div className="mt-0.5 line-clamp-2 text-xs text-slate-500">{c.headline}</div>
                      <div className="mt-1.5 flex items-center gap-1.5">
                        {c.rules.map(r => <Badge key={r}>{r}</Badge>)}
                        <span className="ml-auto"><ConfBar v={c.confidence} /></span>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div>{sel ? <CaseDetail id={sel} onChange={refresh} onNext={() => idx < items.length - 1 && setSel(items[idx + 1].id)} /> : <Card><Empty>Select a case.</Empty></Card>}</div>
        </div>
      )}
    </div>
  )
}

function KV({ obj }) {
  if (!obj) return null
  const entries = Object.entries(obj).filter(([k, v]) => !['series', 'examples', 'days', 'drivers', 'unsupported_people', 'sessions', 'gates_checked', 'registered_devices'].includes(k) && typeof v !== 'object')
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
      {entries.map(([k, v]) => <div key={k}><dt className="text-slate-400">{k.replaceAll('_', ' ')}</dt><dd className="font-medium tabular-nums">{String(v)}</dd></div>)}
    </dl>
  )
}

function FlagCard({ f, sessions, onAction, conflict }) {
  const [reason, setReason] = useState('false_positive_rule')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const ev = f.evidence || {}
  const comp = ev.computed || {}
  const act = async (action) => {
    setBusy(true); setErr(null)
    try { await api(`/api/flags/${f.id}/${action}`, { method: 'POST', body: { reason_code: action === 'dismiss' ? reason : null, note: note || null, version: f.version } }); onAction() }
    catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const sess = f.session_id && sessions[f.session_id] ? { [f.session_id]: sessions[f.session_id] } : {}
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="slate">{f.rule}</Badge><span className="text-sm font-semibold">{f.rule_label}</span>
        <SevBadge s={f.severity} /><StatusBadge s={f.status} />
        <span className="ml-auto"><ConfBar v={f.confidence} /></span>
      </div>
      <p className="mt-2 text-sm text-slate-800">{f.reason}</p>
      {(ev.events?.length || ev.entry_logs?.length) ? <div className="mt-3"><Timeline events={ev.events || []} entries={ev.entry_logs || []} sessions={sess} /></div> : null}
      {comp && Object.keys(comp).length > 0 && <div className="mt-3 rounded-md bg-slate-50 p-2"><KV obj={comp} /></div>}
      {comp.unsupported_people && <div className="mt-2 text-xs text-slate-600"><b>Marked without evidence:</b> {comp.unsupported_people.join(', ')}</div>}
      {comp.drivers && <div className="mt-2 text-xs text-slate-600"><b>Model drivers:</b> {comp.drivers.map(d => `${d.feature} ${d.value} (typical ${d.typical})`).join(' · ')}</div>}
      {comp.series && (
        <div className="mt-2 flex gap-1 text-[11px]">
          {comp.series.map(s => <div key={s.week} className="rounded bg-slate-100 px-1.5 py-1 text-center"><div className="text-slate-400">{s.week.slice(-3)}</div><div>{Math.round(s.attendance * 100)}% att</div><div className="text-amber-700">{Math.round(s.unsupported * 100)}% no-evid.</div></div>)}
        </div>
      )}
      {comp.examples && <div className="mt-2 text-xs text-slate-500">Examples: {comp.examples.slice(0, 4).map(x => `${fmtDateTime(x.a_ts)} (gap ${x.gap_s}s)`).join(' · ')}</div>}
      {ev.events?.length > 0 && (
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer text-slate-500">Raw events ({ev.events.length})</summary>
          <table className="mt-1 w-full">
            <thead className="text-left text-slate-400"><tr><th>time</th><th>person</th><th>source</th><th>device</th><th>network</th><th>result</th></tr></thead>
            <tbody>{ev.events.map(e => <tr key={e.id} className="border-t border-slate-100"><td>{fmtDateTime(e.ts)}</td><td>{e.person}</td><td>{e.source}</td><td className="font-mono">{e.device ? '…' + e.device.slice(-6) : '—'}</td><td>{e.ip || '—'} {e.on_campus_network === false && <Badge tone="amber">off</Badge>}</td><td>{e.accepted ? 'accepted' : e.reject_reason}</td></tr>)}</tbody>
          </table>
        </details>
      )}
      {f.notes?.length > 0 && (
        <ul className="mt-2 space-y-1">
          {f.notes.map((n, i) => <li key={i} className={cx('rounded-md px-2 py-1 text-xs', n.type === 'appeal' ? 'bg-violet-50 text-violet-800' : n.by === 'system' ? 'bg-sky-50 text-sky-800' : 'bg-slate-50')}><b>{n.by === 'system' ? 'System' : n.by}</b> {n.type === 'appeal' && '(appeal)'}: {n.text}</li>)}
        </ul>
      )}
      <ErrorBox error={err} />
      {!conflict && (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
          {f.status === 'open' ? <>
            <Button size="sm" variant="danger" disabled={busy} onClick={() => act('confirm')}><Check className="h-3.5 w-3.5" />Confirm irregularity</Button>
            <Select value={reason} onChange={setReason} options={[
              { value: 'false_positive_rule', label: 'Rule fired wrongly' }, { value: 'legit_exception', label: 'Legit leave / OD / permission' },
              { value: 'device_issue', label: 'Device / gate issue' }, { value: 'data_error', label: 'Data error' }, { value: 'other', label: 'Other' }]} className="text-xs" />
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => act('dismiss')}><X className="h-3.5 w-3.5" />Dismiss</Button>
            <Input placeholder="note (optional)" value={note} onChange={e => setNote(e.target.value)} className="min-w-0 flex-1 text-xs" />
          </> : <Button size="sm" variant="ghost" disabled={busy} onClick={() => act('reopen')}><RotateCcw className="h-3.5 w-3.5" />Reopen</Button>}
        </div>
      )}
    </div>
  )
}

function CaseDetail({ id, onChange, onNext }) {
  const qc = useQueryClient()
  const d = useQuery({ queryKey: ['case', id], queryFn: () => api(`/api/cases/${id}`) })
  if (d.isLoading) return <Card><Spinner /></Card>
  if (d.error) return <ErrorBox error={d.error} />
  const c = d.data
  const reload = () => { qc.invalidateQueries({ queryKey: ['case', id] }); onChange() }
  const all = async (action, reason_code) => { await api(`/api/cases/${id}/${action}`, { method: 'POST', body: { reason_code } }); reload(); onNext() }
  return (
    <Card title={<span className="flex items-center gap-2"><SevBadge s={c.severity} />{c.title}</span>}
      actions={c.status === 'open' && !c.conflict_of_interest && <>
        <Button size="sm" variant="danger" onClick={() => all('confirm')}>Confirm case</Button>
        <Button size="sm" variant="secondary" onClick={() => all('dismiss', 'false_positive_rule')}>Dismiss case</Button>
      </>}>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        {c.people.map(p => <Link key={p.id} to={`/people/${p.id}`} className="inline-flex items-center gap-0.5 rounded-md bg-slate-100 px-2 py-0.5 hover:bg-slate-200">{p.name}<span className="text-[10px] text-slate-500">{p.external_id}</span><ChevronRight className="h-3 w-3" /></Link>)}
        <span className="text-slate-400">·</span><span className="text-slate-500">{c.day ? fmtDate(c.day) : 'Pattern across weeks'}</span>
        <span className="text-slate-400">·</span><span className="text-slate-500">combined confidence <b>{Math.round(c.confidence * 100)}%</b> from {c.flag_count} signal(s)</span>
        {c.assigned_role === 'oversight' && <Badge tone="violet">Implicates a capturer → routed to Dean</Badge>}
      </div>
      {c.conflict_of_interest && <div className="mb-3 flex items-center gap-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-800"><AlertTriangle className="h-4 w-4" />This case involves you. Someone else must review it.</div>}
      <div className="space-y-3">{c.flags.map(f => <FlagCard key={f.id} f={f} sessions={c.sessions} onAction={reload} conflict={c.conflict_of_interest} />)}</div>
      <p className="mt-3 text-xs text-slate-400">The platform flags irregularities; it never labels anyone as a proxy. Confirming does not change attendance — use the person's page to correct a record.</p>
    </Card>
  )
}

function Suppressed() {
  const d = useQuery({ queryKey: ['suppressions'], queryFn: () => api('/api/suppressions?limit=150') })
  if (d.isLoading) return <Spinner />
  return (
    <Card title={`${d.data.total} potential flags were NOT raised because a legitimate explanation exists`}>
      <div className="mb-3 flex flex-wrap gap-2">{Object.entries(d.data.by_reason).map(([k, v]) => <Badge key={k} tone="green">{k.replaceAll('_', ' ')}: {v}</Badge>)}</div>
      <ul className="divide-y divide-slate-100 text-sm">
        {d.data.items.map(s => <li key={s.id} className="flex gap-3 py-1.5"><Badge>{s.rule}</Badge><span className="flex-1">{s.detail}</span><span className="text-xs text-slate-400">{fmtDate(s.day)}</span></li>)}
      </ul>
    </Card>
  )
}
