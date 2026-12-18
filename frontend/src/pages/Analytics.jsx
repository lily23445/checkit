import { ruleName } from '../lib/format'
import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, RefreshCw, Sparkles } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDateTime } from '../lib/format'
import { Badge, Button, Card, ErrorBox, PageHeader, Spinner, Stat, cx } from '../components/ui'

export default function Analytics() {
  const ev = useQuery({ queryKey: ['eval'], queryFn: () => api('/api/analytics/eval') })
  const rules = useQuery({ queryKey: ['rules-an'], queryFn: () => api('/api/analytics/rules') })
  if (ev.isLoading || rules.isLoading) return <Spinner />
  const e = ev.data
  return (
    <div>
      <PageHeader title="Accuracy" sub="Measured, not claimed: detection vs. planted ground truth in the demo dataset, and reviewer feedback per rule." />
      <ModelCard />
      {e.available && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Planted scenarios caught" value={`${e.scenarios_caught}/${e.scenarios_total}`} sub={`recall ${Math.round(e.recall * 100)}%`} tone="green" />
            <Stat label="Legit look-alikes left alone" value={`${e.legit.filter(l => l.ok).length}/${e.legit.length}`} sub="gate down, hostel, leave, OD, roll call…" />
            <Stat label="Rules / models" value={e.rules.length} />
            <Stat label="Core-rule precision" value={`${Math.round(100 * avg(e.rules.filter(r => ['P2', 'C2', 'C3', 'T1', 'Q2', 'B1', 'C4'].includes(r.rule)).map(r => r.precision)))}%`} sub="P2 C2 C3 T1 Q2 B1 C4" />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Planted proxy scenarios" pad={false}>
              <table className="w-full text-sm"><tbody>{e.scenarios.map((s, i) => (
                <tr key={i} className="border-t border-zinc-100"><td className="px-3 py-1.5"><Badge>{s.scenario}</Badge></td><td className="text-xs">{s.description}</td>
                  <td className="text-xs">{s.caught_by.map(r => <Badge key={r} tone={s.expected_rules.includes(r) ? 'green' : 'slate'} className="mr-0.5">{r}</Badge>)}</td>
                  <td>{s.caught ? <Badge tone="green">caught</Badge> : <Badge tone="red">missed</Badge>}</td></tr>))}</tbody></table>
            </Card>
            <div className="space-y-4">
              <Card title="Legitimate look-alikes (should stay quiet)" pad={false}>
                <table className="w-full text-sm"><tbody>{e.legit.map((l, i) => (
                  <tr key={i} className="border-t border-zinc-100"><td className="px-3 py-1.5"><Badge>{l.scenario}</Badge></td><td className="text-xs">{l.description}</td>
                    <td>{l.ok ? <Badge tone="green">quiet</Badge> : <Badge tone="amber">{l.false_alarms_from.join(',')}</Badge>}</td></tr>))}</tbody></table>
              </Card>
              <Card title="Per-rule precision on demo data" pad={false}>
                <table className="w-full text-sm"><thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1">Rule</th><th>Flags</th><th>Precision</th></tr></thead>
                  <tbody>{e.rules.map(r => <tr key={r.rule} className="border-t border-zinc-100"><td className="px-3 py-1"><span className="text-sm">{ruleName(r.rule)}</span></td><td>{r.flags}</td><td>{r.precision != null ? `${Math.round(r.precision * 100)}%` : '—'}</td></tr>)}</tbody></table>
              </Card>
            </div>
          </div>
        </>
      )}
      <Card title="Reviewer feedback loop (live)" className="mt-4" pad={false}>
        <table className="w-full text-sm">
          <thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1.5">Rule</th><th>Raised</th><th>Open</th><th>Confirmed</th><th>Dismissed</th><th>Suppressed</th><th>Reviewed precision</th><th>Dismiss reasons</th></tr></thead>
          <tbody>{rules.data.map(r => (
            <tr key={r.rule} className="border-t border-zinc-100">
              <td className="px-3 py-1"><span className="text-sm">{ruleName(r.rule)}</span></td><td>{r.raised}</td><td>{r.open}</td><td>{r.confirmed}</td><td>{r.dismissed}</td><td>{r.suppressed}</td>
              <td>{r.reviewed_precision != null ? `${Math.round(r.reviewed_precision * 100)}%` : '—'} {r.needs_tuning && <Badge tone="amber">tune</Badge>}</td>
              <td className="text-xs text-zinc-500">{Object.entries(r.dismiss_reasons).map(([k, v]) => `${k}:${v}`).join(' ')}</td>
            </tr>))}</tbody>
        </table>
      </Card>
    </div>
  )
}

const avg = (a) => { const x = a.filter(v => v != null); return x.length ? x.reduce((s, v) => s + v, 0) / x.length : 0 }

const METRICS = [
  ['avg_precision', 'Average precision', 'How well real cases rank above false alarms'],
  ['precision_at_k', 'Precision in the top of the queue', 'Share of the top-ranked cases that were real'],
  ['roc_auc', 'ROC AUC', 'Chance a real case scores above a false alarm'],
]
const SERIES = [
  ['model', 'Trained model', 'bg-brand-600', 'text-brand-700'],
  ['model_without_history', 'Model without past-flag history', 'bg-brand-300', 'text-brand-600'],
  ['rules_only', 'Rules only (no model)', 'bg-zinc-300', 'text-zinc-500'],
]

function ModelCard() {
  const s = useAuth()
  const qc = useQueryClient()
  const [err, setErr] = useState(null)
  const [kick, setKick] = useState(false)
  const st = useQuery({ queryKey: ['ml-status'], queryFn: () => api('/api/ml/status'), refetchInterval: q => (q.state.data?.training || kick ? 2000 : false) })
  const canTrain = ['admin', 'oversight'].includes(s?.user?.role)
  const m = st.data
  const training = m?.training || kick
  useEffect(() => {
    // training finished once status reports not-training with a new trained_at (or an error)
    if (kick && m && !m.training && (m.trained_at !== kick || m.last_error)) { setKick(false); qc.invalidateQueries({ queryKey: ['cases'] }) }
  }, [kick, m, qc])
  const train = async () => {
    setErr(null)
    try { await api('/api/ml/train', { method: 'POST' }); setKick(m?.trained_at || 'none'); st.refetch() } catch (e) { setErr(e) }
  }
  if (st.isLoading) return <Card className="mb-6"><Spinner label="Loading model status…" /></Card>
  if (st.error) return <ErrorBox error={st.error} />
  const ls = m.label_sources || {}
  const maxImp = Math.max(...(m.top_features || []).map(f => f.importance), 1e-9)
  return (
    <Card className="mb-6" title={<span className="inline-flex items-center gap-2"><Sparkles className="h-4 w-4 text-brand-600" />Risk model</span>}
      subtitle={m.trained ? `Trained ${fmtDateTime(m.trained_at)} on ${m.cases} cases (${m.positives} confirmed proxies), tested on ${m.test_cases ?? '—'} held-out cases` : 'Not trained yet'}
      actions={canTrain && <Button size="sm" variant="secondary" disabled={training} onClick={train}>{training ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}{training ? 'Training…' : 'Retrain from reviewer decisions'}</Button>}>
      <ErrorBox error={err} />
      {m.last_error && <ErrorBox error={`Last training run failed: ${m.last_error}`} />}
      {m.trained && (
        <div className="grid gap-8 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div>
            <div className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-500">
              {SERIES.map(([k, l, c]) => <span key={k} className="inline-flex items-center gap-1.5"><span className={cx('h-2 w-2 rounded-full', c)} />{l}</span>)}
            </div>
            <div className="space-y-4">
              {METRICS.map(([k, label, hint]) => (
                <div key={k}>
                  <div className="mb-1.5 flex items-baseline gap-2"><span className="text-sm font-medium text-zinc-900">{label}</span><span className="text-xs text-zinc-400">{hint}</span></div>
                  <div className="space-y-1">
                    {SERIES.map(([sk, sl, bar, txt]) => {
                      const v = m[sk]?.[k]
                      if (v == null) return null
                      return (
                        <div key={sk} className="flex items-center gap-3" title={sl}>
                          <div className="h-2 flex-1 rounded-full bg-zinc-100"><div className={cx('h-2 rounded-full', bar)} style={{ width: `${Math.round(v * 100)}%` }} /></div>
                          <span className={cx('w-10 text-right text-xs font-semibold tabular-nums', txt)}>{Math.round(v * 100)}%</span>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div>
            <div className="mb-2 text-sm font-medium text-zinc-900">What the model relies on most</div>
            <ul className="space-y-2">
              {(m.top_features || []).map(f => (
                <li key={f.feature || f.label} className="text-[13px]">
                  <div className="mb-1 truncate text-zinc-700">{f.label}</div>
                  <div className="h-1.5 rounded-full bg-zinc-100"><div className="h-1.5 rounded-full bg-brand-500" style={{ width: `${Math.max(4, (f.importance / maxImp) * 100)}%` }} /></div>
                </li>
              ))}
            </ul>
            <div className="mt-5 rounded-xl bg-zinc-50 px-4 py-3 text-xs text-zinc-600">
              <div className="mb-1 font-medium text-zinc-900">Where the labels came from</div>
              {(ls.reviewer ?? 0).toLocaleString()} reviewer decisions · {(ls.ground_truth ?? 0).toLocaleString()} planted demo cases · {(ls.unlabelled_noise ?? 0).toLocaleString()} unreviewed, treated as not-proxy
            </div>
          </div>
        </div>
      )}
    </Card>
  )
}
