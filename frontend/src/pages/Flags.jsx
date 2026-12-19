import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AlertTriangle, ArrowUpRight, Check, ChevronDown, FileArchive, Inbox, RotateCcw, Search, ShieldCheck, Sparkles, X } from 'lucide-react'
import { api, download } from '../lib/api'
import { DISMISS, RULES, fmtDate, fmtDateTime, ruleName } from '../lib/format'
import { useMode } from '../lib/auth'
import { L } from '../lib/format'
import Timeline from '../components/Timeline'
import { Avatar, Badge, Button, Card, ConfBar, Empty, ErrorBox, Input, PageHeader, RiskChip, Segmented, Select, SevBadge, SevDot, Spinner, StatusBadge, cx } from '../components/ui'

// Pattern cases have no single day; show the period from the pattern key (e.g. "B1:2026-11:…" → "Nov 2026").
function casePeriod(c) {
  if (c.day) return fmtDate(c.day)
  const m = (c.pattern_key || '').match(/:(\d{4})-(\d{2})(?:-(\d{2}))?:/)
  if (m) {
    const d = new Date(+m[1], +m[2] - 1, m[3] ? +m[3] : 1)
    return d.toLocaleDateString(undefined, m[3] ? { day: 'numeric', month: 'short', year: 'numeric' } : { month: 'short', year: 'numeric' })
  }
  return 'Pattern'
}

export default function Flags() {
  const [sp] = useSearchParams()
  const caseId = sp.get('case')
  const mode = useMode()
  const [tab, setTab] = useState('queue')
  const [status, setStatus] = useState(caseId ? 'all' : 'open')
  const [severity, setSeverity] = useState('')
  const [rule, setRule] = useState(sp.get('rule') || '')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(caseId)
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

  useEffect(() => {
    if (caseId) {
      setTab('queue')
      setStatus('all')
      setSel(caseId)
    }
  }, [caseId])
  // Auto-open the first case only on large screens (side-by-side); on phones keep the list so "Back" works.
  useEffect(() => {
    const desktop = typeof window !== 'undefined' && window.matchMedia('(min-width: 1280px)').matches
    if (desktop && !caseId && (!sel || idx === -1) && items.length) setSel(items[0].id)
  }, [items, sel, idx, caseId])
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
  const sevOpts = [{ value: '', label: 'All', count: s ? s.high + s.med + s.low : null }, { value: 'high', label: 'High', count: s?.high }, { value: 'med', label: 'Medium', count: s?.med }, { value: 'low', label: 'Low', count: s?.low }]

  return (
    <div>
      <PageHeader title="Review queue"
        sub={`Each case collects every signal about the same ${L(mode, 'subjects').toLowerCase()} on the same day. Nothing changes until you decide.`}
        actions={<Segmented value={tab} onChange={setTab} options={[{ value: 'queue', label: 'Needs review' }, { value: 'suppressed', label: 'Auto-cleared' }]} />} />

      {tab === 'suppressed' ? <Suppressed /> : (
        <div className="grid gap-6 xl:grid-cols-[400px_minmax(0,1fr)]">
          {/* list — on phones it gives way to the detail once a case is picked */}
          <div className={cx('min-w-0', sel && 'hidden xl:block')}>
            <div className="mb-3 space-y-2">
              {status === 'open' && <Segmented value={severity} onChange={setSeverity} options={sevOpts} className="w-full [&>button]:flex-1" />}
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-zinc-400" />
                  <Input placeholder="Search by name" value={q} onChange={e => setQ(e.target.value)} className="w-full pl-9" />
                </div>
                <Select value={status} onChange={setStatus} options={[{ value: 'open', label: 'Open' }, { value: 'confirmed', label: 'Confirmed' }, { value: 'dismissed', label: 'Dismissed' }, { value: 'all', label: 'All' }]} />
              </div>
              <Select value={rule} onChange={setRule} className="w-full" options={[{ value: '', label: 'Any kind of signal' }, ...Object.entries(RULES).map(([k, v]) => ({ value: k, label: v }))]} />
            </div>

            {checked.size > 0 && (
              <div className="mb-2 flex items-center gap-2 rounded-xl bg-zinc-900 px-3 py-2 text-sm text-white">
                <span className="font-medium">{checked.size} selected</span>
                <button className="ml-auto rounded-md px-2 py-1 text-xs hover:bg-white/10" onClick={() => bulk('confirm')}>Confirm</button>
                <button className="rounded-md px-2 py-1 text-xs hover:bg-white/10" onClick={() => bulk('dismiss', 'false_positive_rule')}>Dismiss</button>
                <button className="rounded-md p-1 hover:bg-white/10" onClick={() => setChecked(new Set())}><X className="h-3.5 w-3.5" /></button>
              </div>
            )}
            <ErrorBox error={list.error} />
            <div className="scroll-thin overflow-hidden rounded-2xl border border-zinc-200 bg-white xl:max-h-[calc(100vh-260px)] xl:overflow-y-auto">
              {list.isLoading && <Spinner />}
              {!list.isLoading && !items.length && <Empty icon={Inbox} title="All caught up">No cases match these filters.</Empty>}
              <ul className="divide-y divide-zinc-100">
                {items.map(c => {
                  const person = c.people?.[0]?.name || c.title.split(' — ')[0]
                  const extra = (c.people?.length || 1) - 1
                  const active = sel === c.id
                  return (
                    <li key={c.id} onClick={() => setSel(c.id)}
                      className={cx('group relative flex cursor-pointer gap-3 px-4 py-3.5 transition', active ? 'bg-brand-50/60' : 'hover:bg-zinc-50', c.stale && 'opacity-60')}>
                      {active && <span className="absolute inset-y-0 left-0 w-0.5 bg-brand-600" />}
                      <input type="checkbox" aria-label="Select case" className={cx('mt-1 h-4 w-4 rounded accent-brand-600', !checked.size && 'opacity-0 group-hover:opacity-100')} checked={checked.has(c.id)} onClick={e => e.stopPropagation()}
                        onChange={e => { const n = new Set(checked); e.target.checked ? n.add(c.id) : n.delete(c.id); setChecked(n) }} />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <SevDot s={c.severity} />
                          <span className="truncate text-sm font-semibold text-zinc-900">{person}{extra > 0 && <span className="font-normal text-zinc-500"> +{extra}</span>}</span>
                          <span className="ml-auto shrink-0 text-xs text-zinc-400">{casePeriod(c)}</span>
                        </div>
                        <div className="mt-0.5 truncate text-[13px] font-medium text-zinc-700">{ruleName(c.rules[0])}{c.rules.length > 1 && <span className="font-normal text-zinc-400"> · +{c.rules.length - 1} more signal{c.rules.length > 2 ? 's' : ''}</span>}</div>
                        <div className="mt-0.5 line-clamp-2 text-xs leading-relaxed text-zinc-500">{c.headline}</div>
                        {(c.ml_score != null || c.assigned_role === 'oversight' || c.stale) && (
                          <div className="mt-1.5 flex flex-wrap gap-1.5">
                            <RiskChip v={c.ml_score} />
                            {c.assigned_role === 'oversight' && <Badge tone="violet">About staff · {L(mode, 'oversight')}</Badge>}
                            {c.stale && <Badge tone="blue">New evidence arrived</Badge>}
                          </div>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ul>
            </div>
            {items.length > 0 && <p className="mt-2 hidden text-center text-xs text-zinc-400 xl:block">Press <kbd className="rounded border border-zinc-200 bg-white px-1">J</kbd> / <kbd className="rounded border border-zinc-200 bg-white px-1">K</kbd> to move between cases</p>}
          </div>

          {/* detail — full width on phones, side panel on large screens */}
          <div className={cx('min-w-0', !sel && 'hidden xl:block')}>{sel ? <CaseDetail id={sel} mlScore={items[idx]?.ml_score} onChange={refresh} onBack={() => setSel(null)} onNext={() => idx < items.length - 1 && setSel(items[idx + 1].id)} /> : <Card><Empty icon={Inbox}>Select a case to see its evidence.</Empty></Card>}</div>
        </div>
      )}
    </div>
  )
}

const PRETTY = {
  gap_min: 'Time between', need_min: 'Minimum travel time', distance_m: 'Distance (m)', overlap_min: 'Overlap (min)', code_age_s: 'Code age (s)',
  threshold_s: 'Allowed (s)', marked: 'Marked present', supported: 'Backed by evidence', ratio: 'Ratio', z: 'Deviation score', baseline: 'Usual',
  current: 'Now', support_days: 'Days together', lift: 'Times more than normal', concentration: 'Concentration', score: 'Anomaly score',
  people: 'People', gap_s: 'Gap (s)', accuracy_m: 'GPS accuracy (m)',
}
function Numbers({ obj }) {
  if (!obj) return null
  const entries = Object.entries(obj).filter(([, v]) => v !== null && typeof v !== 'object').slice(0, 8)
  if (!entries.length) return null
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-zinc-100 bg-zinc-100 sm:grid-cols-4">
      {entries.map(([k, v]) => (
        <div key={k} className="bg-white px-3 py-2">
          <dt className="truncate text-[11px] text-zinc-500">{PRETTY[k] || k.replaceAll('_', ' ')}</dt>
          <dd className="mt-0.5 truncate text-sm font-semibold tabular-nums text-zinc-900">{typeof v === 'number' ? Math.round(v * 100) / 100 : String(v)}</dd>
        </div>
      ))}
    </dl>
  )
}

function Signal({ f, sessions, onAction, conflict }) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const ev = f.evidence || {}
  const comp = ev.computed || {}
  const act = async (action, reason_code = null) => {
    setBusy(true); setErr(null)
    try { await api(`/api/flags/${f.id}/${action}`, { method: 'POST', body: { reason_code, note: null, version: f.version } }); onAction() }
    catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const sess = f.session_id && sessions[f.session_id] ? { [f.session_id]: sessions[f.session_id] } : {}
  return (
    <div className="py-5 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2">
        <SevDot s={f.severity} />
        <h3 className="text-[15px] font-semibold text-zinc-900">{ruleName(f.rule)}</h3>
        {f.status !== 'open' && <StatusBadge s={f.status} />}
        <span className="ml-auto"><ConfBar v={f.confidence} /></span>
      </div>
      <p className="mt-1.5 text-sm leading-relaxed text-zinc-600">{f.reason}</p>

      {(ev.events?.length || ev.entry_logs?.length) ? <div className="mt-4 rounded-xl border border-zinc-100 bg-zinc-50/50 p-3"><Timeline events={ev.events || []} entries={ev.entry_logs || []} sessions={sess} /></div> : null}
      <div className="mt-3"><Numbers obj={comp} /></div>
      {comp.unsupported_people && <p className="mt-3 text-sm text-zinc-600"><span className="font-medium text-zinc-900">Marked present with no supporting evidence:</span> {comp.unsupported_people.join(', ')}</p>}
      {comp.drivers && <p className="mt-3 text-sm text-zinc-600"><span className="font-medium text-zinc-900">What stood out:</span> {comp.drivers.map(d => `${d.feature.replaceAll('_', ' ')} ${d.value} (usually ${d.typical})`).join(' · ')}</p>}
      {comp.series && (
        <div className="mt-3 flex flex-wrap gap-2">
          {comp.series.map(s => (
            <div key={s.week} className="rounded-lg border border-zinc-100 px-3 py-2 text-xs">
              <div className="text-zinc-400">Week {s.week.slice(-2)}</div>
              <div className="font-medium">{Math.round(s.attendance * 100)}% present</div>
              <div className="text-amber-700">{Math.round(s.unsupported * 100)}% unbacked</div>
            </div>
          ))}
        </div>
      )}
      {comp.examples && <p className="mt-3 text-xs text-zinc-500">Examples: {comp.examples.slice(0, 4).map(x => `${fmtDateTime(x.a_ts)} (${x.gap_s}s apart)`).join(' · ')}</p>}

      {ev.events?.length > 0 && (
        <details className="group mt-3 text-xs">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-zinc-500 hover:text-zinc-800"><ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" />Show raw records ({ev.events.length})</summary>
          <div className="mt-2 overflow-x-auto rounded-lg border border-zinc-100">
            <table className="w-full">
              <thead className="bg-zinc-50 text-left text-zinc-500"><tr>{['Time', 'Person', 'Source', 'Device', 'Network', 'Result'].map(h => <th key={h} className="px-2.5 py-1.5 font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-zinc-100">{ev.events.map(e => {
                const to = `/records/event/${encodeURIComponent(e.id)}`
                const open = () => navigate(to)
                return (
                  <tr key={e.id} role="link" tabIndex={0} aria-label={`Open attendance event at ${fmtDateTime(e.ts)}`}
                    onClick={open} onKeyDown={x => { if (x.key === 'Enter' || x.key === ' ') { x.preventDefault(); open() } }}
                    className="cursor-pointer hover:bg-zinc-50 [&>td]:px-2.5 [&>td]:py-1.5">
                    <td><Link to={to} onClick={x => x.stopPropagation()} className="underline decoration-zinc-300 underline-offset-2">{fmtDateTime(e.ts)}</Link></td>
                    <td>{e.person}</td><td>{e.source}</td><td className="font-mono">{e.device ? '…' + e.device.slice(-6) : '—'}</td>
                    <td>{e.ip || '—'}{e.on_campus_network === false && <span className="ml-1 text-amber-600">off-site</span>}</td>
                    <td>{e.accepted ? 'accepted' : <span className="text-rose-600">{e.reject_reason?.replaceAll('_', ' ')}</span>}</td>
                  </tr>
                )
              })}</tbody>
            </table>
          </div>
        </details>
      )}
      {f.notes?.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {f.notes.map((n, i) => <li key={i} className={cx('rounded-lg px-3 py-2 text-xs', n.type === 'appeal' ? 'bg-violet-50 text-violet-900' : n.by === 'system' ? 'bg-sky-50 text-sky-900' : 'bg-zinc-50 text-zinc-700')}><span className="font-medium">{n.by === 'system' ? 'System' : n.by}{n.type === 'appeal' && ' (appeal)'}:</span> {n.text}</li>)}
        </ul>
      )}
      <ErrorBox error={err} />
      {!conflict && f.status !== 'open' && <Button size="sm" variant="ghost" className="mt-2" disabled={busy} onClick={() => act('reopen')}><RotateCcw className="h-3.5 w-3.5" />Reopen this signal</Button>}
    </div>
  )
}

function CaseDetail({ id, mlScore, onChange, onNext, onBack }) {
  const qc = useQueryClient()
  const mode = useMode()
  const [dismissing, setDismissing] = useState(false)
  const [reason, setReason] = useState('legit_exception')
  const [busy, setBusy] = useState(false)
  const d = useQuery({ queryKey: ['case', id], queryFn: () => api(`/api/cases/${id}`) })
  useEffect(() => setDismissing(false), [id])
  if (d.isLoading) return <Card><Spinner /></Card>
  if (d.error) return <ErrorBox error={d.error} />
  const c = d.data
  const reload = () => { qc.invalidateQueries({ queryKey: ['case', id] }); onChange() }
  const all = async (action, reason_code) => { setBusy(true); try { await api(`/api/cases/${id}/${action}`, { method: 'POST', body: { reason_code } }); reload(); onNext() } finally { setBusy(false) } }
  const canAct = c.status === 'open' && !c.conflict_of_interest

  return (
    <div className="overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] xl:sticky xl:top-8">
      {/* header */}
      <div className="border-b border-zinc-100 px-6 pt-5 pb-4">
        {onBack && <button type="button" onClick={onBack} className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-zinc-600 hover:text-zinc-900 xl:hidden"><ChevronDown className="h-4 w-4 rotate-90" />Back to list</button>}
        <div className="flex flex-wrap items-center gap-2">
          <SevBadge s={c.severity} />
          {c.status !== 'open' && <StatusBadge s={c.status} />}
          <RiskChip v={c.ml_score ?? mlScore} />
          <span className="text-xs text-zinc-400">{c.day ? fmtDate(c.day) : `Pattern · ${casePeriod(c)}`} · {c.flag_count} signal{c.flag_count > 1 ? 's' : ''} · {Math.round(c.confidence * 100)}% combined confidence</span>
          <button type="button" onClick={() => download(`/api/cases/${id}/evidence-pack`, `evidence_${id}.zip`)}
            className="ml-auto inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-zinc-600 ring-1 ring-zinc-200 hover:bg-zinc-50"><FileArchive className="h-3.5 w-3.5" />Evidence pack</button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {c.people.map(p => (
            <Link key={p.id} to={`/people/${p.id}`} className="group inline-flex items-center gap-2.5 rounded-xl border border-zinc-200 py-1.5 pr-3 pl-1.5 hover:border-zinc-300 hover:bg-zinc-50">
              <Avatar name={p.name} className="h-7 w-7" />
              <span><span className="block text-sm leading-tight font-semibold">{p.name}</span><span className="block text-[11px] text-zinc-500">{p.external_id}</span></span>
              <ArrowUpRight className="h-3.5 w-3.5 text-zinc-400 group-hover:text-zinc-700" />
            </Link>
          ))}
        </div>
        {c.assigned_role === 'oversight' && <p className="mt-3 rounded-lg bg-violet-50 px-3 py-2 text-xs text-violet-800">This case is about a staff member, so it goes to the {L(mode, 'oversight')} and not their own department.</p>}
        {c.conflict_of_interest && <p className="mt-3 flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800"><AlertTriangle className="h-4 w-4" />This case involves you, so someone else has to review it.</p>}
      </div>

      <CaseSummary key={id} id={id} />
      <ModelWhy items={c.ml_explanation} score={c.ml_score ?? mlScore} />

      {/* evidence */}
      <div className="divide-y divide-zinc-100 px-6 py-5">
        {c.flags.map(f => <Signal key={f.id} f={f} sessions={c.sessions} onAction={reload} conflict={c.conflict_of_interest} />)}
      </div>

      {/* sticky decision bar */}
      <div className="border-t border-zinc-200 bg-zinc-50/80 px-6 py-4">
        {canAct ? (!dismissing ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="danger" disabled={busy} onClick={() => all('confirm')}><Check className="h-4 w-4" />Confirm irregularity</Button>
            <Button variant="secondary" disabled={busy} onClick={() => setDismissing(true)}><X className="h-4 w-4" />Dismiss…</Button>
            <span className="ml-auto hidden text-xs text-zinc-500 sm:block">Confirming doesn't change attendance by itself.</span>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">Why is this fine?</span>
            <Select value={reason} onChange={setReason} options={DISMISS} className="min-w-56 flex-1" />
            <Button variant="dark" disabled={busy} onClick={() => all('dismiss', reason)}>Dismiss case</Button>
            <Button variant="ghost" onClick={() => setDismissing(false)}>Cancel</Button>
          </div>
        )) : (
          <p className="flex items-center gap-2 text-sm text-zinc-500"><ShieldCheck className="h-4 w-4" />{c.conflict_of_interest ? 'Read-only for you.' : 'This case has been reviewed. You can reopen individual signals above.'}</p>
        )}
      </div>
    </div>
  )
}

/** "Why the model scored this": per-feature contributions, signed. Direction falls back to the sign of `effect`. */
// Plain-language summary of the evidence below (AI wording when configured, otherwise rule-based). Wording only:
// it never changes the flags, scores or decision.
function CaseSummary({ id }) {
  const [on, setOn] = useState(false)
  const q = useQuery({ queryKey: ['case-summary', id], queryFn: () => api(`/api/cases/${id}/summary`), enabled: on, staleTime: 10 * 60 * 1000 })
  return (
    <div className="border-b border-zinc-100 px-6 py-3">
      {!on ? (
        <button type="button" onClick={() => setOn(true)} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:text-brand-800">
          <Sparkles className="h-4 w-4" />Summarise this case
        </button>
      ) : q.isLoading ? <p className="text-sm text-zinc-500">Writing a summary of the evidence…</p>
        : q.error ? <p className="text-sm text-rose-700">{q.error.message}</p> : (
        <div className="space-y-2 text-[13px] leading-relaxed text-zinc-700" aria-live="polite">
          <div className="flex items-center gap-2 text-sm font-medium text-zinc-900"><Sparkles className="h-4 w-4 text-brand-600" />Summary
            <span className="font-normal text-zinc-400">· {q.data.source === 'ai' ? 'AI wording of the evidence below; check before acting' : 'from the rules'}</span></div>
          <p>{q.data.summary}</p>
          <p><span className="font-medium text-zinc-900">Next step: </span>{q.data.next_step}</p>
          {q.data.caution && <p className="text-zinc-500"><span className="font-medium">Could be a false alarm if: </span>{q.data.caution}</p>}
          {q.data.note && <p className="text-xs text-amber-700">{q.data.note}</p>}
        </div>
      )}
    </div>
  )
}

function ModelWhy({ items, score }) {
  if (score == null) return null
  const rows = (items || []).map(x => ({ ...x, up: x.direction ? x.direction === 'raises risk' : x.effect >= 0, mag: Math.abs(x.effect || 0) }))
    .sort((a, b) => b.mag - a.mag).slice(0, 6)
  const max = Math.max(...rows.map(r => r.mag), 1e-9)
  const fmtVal = v => typeof v !== 'number' ? String(v) : Number.isInteger(v) ? v : Math.round(v * 100) / 100
  return (
    <details className="group border-b border-zinc-100 px-6 py-3" open={rows.length > 0}>
      <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-medium text-zinc-900">
        <ChevronDown className="h-4 w-4 text-zinc-400 transition group-open:rotate-180" />Why the model scored this
        <span className="font-normal text-zinc-400">· trained on past reviewer decisions</span>
      </summary>
      {rows.length ? (
        <ul className="mt-3 space-y-2 pb-1">
          {rows.map((r, i) => (
            <li key={i} className="grid grid-cols-[minmax(0,1fr)_140px_72px] items-center gap-3 text-[13px]">
              <span className="truncate text-zinc-700">{r.label}{r.value != null && <span className="text-zinc-400"> = {fmtVal(r.value)}</span>}</span>
              <span className="h-1.5 rounded-full bg-zinc-100"><span className={cx('block h-1.5 rounded-full', r.up ? 'bg-rose-500' : 'bg-emerald-500')} style={{ width: `${Math.max(6, (r.mag / max) * 100)}%` }} /></span>
              <span className={cx('text-right text-xs font-medium', r.up ? 'text-rose-600' : 'text-emerald-600')}>{r.up ? 'raises risk' : 'lowers risk'}</span>
            </li>
          ))}
        </ul>
      ) : <p className="mt-2 pb-1 text-[13px] text-zinc-500">No single factor stood out; the score comes from the overall pattern of signals in this case.</p>}
    </details>
  )
}

const SUP_LABEL = { hostel_gate_unwired: 'Hostel gate not connected', capturer_device: 'Teacher took roll call on their own device', gate_degraded: 'Gate was down', exception_od: 'Approved on-duty', exception_medical: 'Approved medical leave', late_arrival: 'Just arrived late' }
// Organization-mode overrides (education labels above stay untouched).
const SUP_LABEL_ORG = { hostel_gate_unwired: 'Entry point not wired', capturer_device: 'Shift lead recorded on their own device', gate_degraded: 'Entry point was down' }
function Suppressed() {
  const mode = useMode()
  const supLabel = k => (mode === 'organization' && SUP_LABEL_ORG[k]) || SUP_LABEL[k] || k.replaceAll('_', ' ')
  const d = useQuery({ queryKey: ['suppressions'], queryFn: () => api('/api/suppressions?limit=150') })
  if (d.isLoading) return <Spinner />
  return (
    <div className="space-y-6">
      <div>
        <p className="mb-4 max-w-2xl text-sm text-zinc-600"><b className="text-zinc-900">{d.data.total.toLocaleString()} possible flags were never raised</b> because an honest explanation was already on record. This is how the queue stays short.</p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(d.data.by_reason).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
            <div key={k} className="rounded-2xl border border-zinc-200 bg-white p-4">
              <div className="text-2xl font-semibold tabular-nums">{v.toLocaleString()}</div>
              <div className="mt-1 text-sm text-zinc-600">{supLabel(k)}</div>
            </div>
          ))}
        </div>
      </div>
      <Card title="Most recent" pad={false}>
        <ul className="divide-y divide-zinc-100">
          {d.data.items.map(s => (
            <li key={s.id} className="flex items-start gap-4 px-5 py-3 text-sm">
              <span className="w-16 shrink-0 text-xs text-zinc-400">{fmtDate(s.day)}</span>
              <span className="flex-1 text-zinc-700">{s.detail}</span>
              <Badge tone="green">{ruleName(s.rule)} skipped</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
